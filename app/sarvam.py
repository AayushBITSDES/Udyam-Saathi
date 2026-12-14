"""Sarvam AI: speech-to-text, text-to-speech, document OCR, and which model and speaker reads a reply aloud
(with the voice's gender for the prompt)."""

import asyncio
import gzip
import json
import logging
import os
import re
import unicodedata
import zlib
from io import BytesIO
from urllib.parse import quote
from zipfile import BadZipFile, ZipFile

import httpx

from .lookup import PIN, STATES

# ------------------------------------------------------------------------------------------------------------
# Which Sarvam model and speaker reads a reply aloud, and the voice's gender for the prompt. bulbul:v4-flash
# personas are named <name>_<language>_<style>; `enhi` personas speak code-mixed Hinglish. v3 short names
# (shubh, priya) only work with bulbul:v3 and vice versa. Malayalam has no v4 personas yet, so it always uses
# v3. Persona ids are from docs.sarvam.ai (checked 30 Nov 2026).

V4_MODEL = "bulbul:v4-flash"
V3_MODEL = "bulbul:v3"
DEFAULT_HINGLISH = "shubh_enhi_ads"  # The owner's pick; also Sarvam's v4 default.
# One male voice family across languages, so the Hindi verb forms in the prompt match every voice.
V4_SPEAKERS = {
    "hi": DEFAULT_HINGLISH,
    "en": DEFAULT_HINGLISH,
    "bn": "arnab_bn_conversation",
    "gu": "bhavik_gu_conversation",
    "kn": "chetan_kn_conversation",
    "mr": "nilesh_mr_conversation",
    "pa": "anand_pa_conversation",
    "ta": "aravind_ta_ads",
    "te": "tarun_te_narration",
}
# bulbul:v3 speakers cover every language, Malayalam included.
V3_SPEAKERS = {"male": "shubh", "female": "priya"}
FEMALE_NAMES = frozenset("""
aarti aditi amelia aparna chaitra chandrika chhavi ishita kavitha kavya mrunal neha nupur payal pooja priya
ritu roopa rupali sanchita sarika shabana shalini shilpa shreya shruti simran sophia suchitra suhani suman
tanya vandana zarina
""".split())


def tts_model() -> str:
    return os.getenv("SARVAM_TTS_MODEL", "").strip() or V4_MODEL


def hinglish_speaker() -> str:
    """The voice for Hindi, English and Hinglish replies (SARVAM_TTS_SPEAKER overrides it)."""
    return os.getenv("SARVAM_TTS_SPEAKER", "").strip() or DEFAULT_HINGLISH


def speaker_gender(speaker: str) -> str:
    return "female" if speaker.split("_", 1)[0].lower() in FEMALE_NAMES else "male"


def voice_gender() -> str:
    """Gender of the main voice, so the model's Hindi verb forms agree with what the owner hears."""
    override = os.getenv("SARVAM_TTS_GENDER", "").strip().lower()
    if override in ("male", "female"):
        return override
    model = tts_model()
    return speaker_gender(hinglish_speaker() if model.startswith("bulbul:v4") else V3_SPEAKERS["male"])


def voice_for(lang: str, model: str | None = None) -> tuple[str, str]:
    """Return (model, speaker) for a language. Falls back to bulbul:v3 where v4 has no persona."""
    model = model or tts_model()
    if model.startswith("bulbul:v4"):
        if lang in ("hi", "en"):
            return model, hinglish_speaker()
        if lang in V4_SPEAKERS:
            return model, V4_SPEAKERS[lang]
    return V3_MODEL, v3_speaker()


def v3_speaker() -> str:
    return V3_SPEAKERS[voice_gender()]


def gender_note() -> str:
    """One prompt line that keeps Hindi first-person verbs in the voice's gender."""
    if voice_gender() == "female":
        return ("VOICE: Your voice is female. In Hindi use feminine first-person forms: "
                "'भरवा दूँगी', 'खोल रही हूँ', 'मैं देख लेती हूँ'.")
    return ("VOICE: Your voice is male. In Hindi use masculine first-person forms: "
            "'भरवा दूँगा', 'खोल रहा हूँ', 'मैं देख लेता हूँ'.")


# ------------------------------------------------------------------------------------------------------------
# Sarvam speech and document parsing.

BASE = "https://api.sarvam.ai"
LOG = logging.getLogger(__name__)
SUPPORTED_LANGS = ("en", "hi", "kn", "gu", "bn", "mr", "te", "ta", "pa", "ml")
SARVAM_LANGS = {code: f"{code}-IN" for code in SUPPORTED_LANGS}
STT_MODEL = "saaras:v4"
# codemix writes English words in Latin and Indic words in their own script: "मेरा phone number है".
STT_MODE = "codemix"
TTS_MAX_CHARS = 1500


def normalize_lang(lang: str | None) -> str:
    """Return a supported 2-letter language code, falling back to English."""
    if isinstance(lang, str):
        code = lang.strip().lower().split("-", 1)[0]
        if code in SARVAM_LANGS:
            return code
    return "en"


def sarvam_lang(lang: str | None) -> str:
    """Map a session language code to its Sarvam BCP-47 code (default en-IN)."""
    return SARVAM_LANGS[normalize_lang(lang)]


# Verhoeff tables for recognising Aadhaar and VID in OCR text.
_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6), (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4), (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2), (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
# OCR can put punctuation or a Markdown line break between groups of an identifier.
_PHOTO_SEPARATOR = r"(?:[^\w\r\n]|_)*+(?:(?:\r\n?|\n)(?:[^\w\r\n]|_)*+)?"
_ID_RUN = re.compile(rf"\d++(?:{_PHOTO_SEPARATOR}\d++)*")
_DIGIT_GROUP = re.compile(r"\d+")


def _verhoeff(digits: str) -> bool:
    checksum = 0
    for i, digit in enumerate(reversed(digits)):
        checksum = _D[checksum][_P[i % 8][int(digit)]]
    return checksum == 0


_ID_LABEL = {
    "aadhaar": "[AADHAAR ✓ from photo]",
    "vid": "[VID ✓ from photo]",
    "pan": "[PAN ✓ from photo]",
}


PAN_NUMBER = re.compile(
    rf"[A-Za-z]{{5}}\d{{4}}[A-Za-z]|(?<![A-Za-z0-9])[A-Za-z](?:{_PHOTO_SEPARATOR}[A-Za-z]){{4}}"
    rf"{_PHOTO_SEPARATOR}\d(?:{_PHOTO_SEPARATOR}\d){{3}}{_PHOTO_SEPARATOR}[A-Za-z](?![A-Za-z0-9])"
)
_SIX_DIGITS = re.compile(r"(?<!\d)\d{6}(?!\d)")
_PIN_LABEL = re.compile(r"(?:\b(?:pin(?:\s*code)?|postal code)|पिन(?:\s*कोड)?)[\s:=-]*$", re.I)
_STATE_NAMES = "|".join(map(re.escape, STATES))
_PIN_TAIL = re.compile(
    rf"[\s,.\-]*(?:(?:{_STATE_NAMES})[\s,.]*)?(?:India[\s,.]*)?(?:$|;\s*(?:aadhaar|vid|pan|a/c)\b)", re.I,
)
_ADDRESS_CONTEXT = re.compile(
    rf"\b(?:house|flat|plot|door|unit|road|street|lane|sector|colony|nagar|village|{_STATE_NAMES})\b", re.I,
)
_HOUSE_LABEL = re.compile(r"\b(?:house|flat|plot|door|unit)(?:\s+(?:no\.?|number))?[\s:#=.-]*$", re.I)
_OTP_CONTEXT = re.compile(
    r"\b(?:o[-.\s]*t[-.\s]*p|one[\s-]*time|passcode|password|verification[\s-]+code)\b|ओटीपी|पासवर्ड|कोड",
    re.I,
)
_PRIVATE_NUMBER_LABEL = re.compile(
    r"\b(?:verification|security|atm|pass|account|a\s*/\s*c|aadhaar|vid|pan|"
    r"ref(?:erence)?|mobile|phone|token|code)\b", re.I,
)


def _decimal_digits(text: str) -> str:
    return "".join(str(unicodedata.decimal(char)) for char in text if char.isdecimal())


def _pan_value(match: re.Match[str]) -> str:
    letters = re.findall(r"[A-Za-z]", match[0].upper())
    return "".join(letters[:5]) + _decimal_digits(match[0]) + letters[5]


def _numeric_photo_ids(text: str):
    for run in _ID_RUN.finditer(text):
        groups = list(_DIGIT_GROUP.finditer(text, run.start(), run.end()))
        normalized = [_decimal_digits(group[0]) for group in groups]
        matches = []
        for first, start in enumerate(groups):
            digits = ""
            for group, part in zip(groups[first:first + 16], normalized[first:first + 16]):
                digits += part
                length = len(digits)
                if length in (12, 16) and _verhoeff(digits) and text.count("\n", start.start(), group.end()) <= 1:
                    matches.append((start.start(), group.end(), "vid" if length == 16 else "aadhaar", digits))
                if length >= 16:
                    break

        # A valid VID may contain a valid 12-digit prefix or suffix. Keep the whole VID.
        covered_until = 0
        vids = iter(hit for hit in matches if hit[2] == "vid")
        vid = next(vids, None)
        for hit in matches:
            start, end, kind, _ = hit
            while vid is not None and vid[1] <= start:
                vid = next(vids, None)
            if start < covered_until or (kind == "aadhaar" and vid is not None and vid[0] < end):
                continue
            yield hit
            covered_until = end


def _address_pin(text: str) -> tuple[int, int] | None:
    runs = list(_SIX_DIGITS.finditer(text))
    if not runs:
        return None
    last = runs[-1]
    if not PIN.fullmatch(_decimal_digits(last[0])) or not _PIN_TAIL.match(text, last.end()):
        return None

    prefix = text[:last.start()]
    label = _PIN_LABEL.search(prefix)
    context = prefix[:label.start()] if label else prefix
    # An OCR line can mix address text with a labelled private number.
    context = context.replace(_ID_LABEL["pan"], "").rstrip(" \t\r\n,;:=-.")
    preceding_words = re.split(r"[\d,;\n]", context)[-1]
    if _PRIVATE_NUMBER_LABEL.search(preceding_words):
        return None
    if label or (prefix and not prefix[-1].isalnum()
                 and not _HOUSE_LABEL.search(prefix) and _ADDRESS_CONTEXT.search(prefix)):
        return last.span()
    return None


def shield_ids(text: str) -> tuple[str | None, list[tuple[str, str]], list[str]]:
    """Mask IDs and withhold addresses with OTP context or ambiguous numbers. Also returns the digits of the
    account-like numbers it hid, which are never offered as IDs (memory only, for the privacy receipt)."""
    found = []
    accounts: list[str] = []
    has_otp_context = bool(_OTP_CONTEXT.search(text))

    def replace_pan(match: re.Match[str]) -> str:
        found.append(("pan", _pan_value(match)))
        return _ID_LABEL["pan"]

    text = PAN_NUMBER.sub(replace_pan, text)
    pin_span = _address_pin(text)
    kept_pin = False
    masked_short_number = False

    def replace_number(match: re.Match[str]) -> str:
        nonlocal kept_pin, masked_short_number
        digits = _decimal_digits(match[0])
        if len(digits) < 4:
            return match[0]
        if match.span() == pin_span:
            kept_pin = True
            return digits
        if len(digits) < 9:
            if (len(digits) <= 5 and match[0].isdecimal()
                    and not text[match.end():match.end() + 1].isalnum()
                    and _HOUSE_LABEL.search(text[:match.start()])):
                return match[0]
            masked_short_number = True
            return "[NUMBER HIDDEN]"
        ids = [(kind, value) for _, _, kind, value in _numeric_photo_ids(match[0])]
        # A valid fragment inside a longer number can still be part of an account number.
        if sum(len(value) for _, value in ids) < len(digits):
            accounts.append(digits)
            return "[BANK ACCOUNT HIDDEN]"
        found.extend(ids)
        return " ".join(_ID_LABEL[kind] for kind, _ in ids)

    masked = _ID_RUN.sub(replace_number, text)
    if has_otp_context or (not kept_pin and (masked_short_number or pin_span is not None)):
        return None, found, accounts
    return masked, found, accounts


AUDIO_FILES = {
    "audio/webm": "audio.webm", "audio/ogg": "audio.ogg", "audio/mp4": "audio.m4a",
    "audio/mpeg": "audio.mp3", "audio/wav": "audio.wav", "audio/x-wav": "audio.wav",
    "audio/aac": "audio.aac", "audio/opus": "audio.opus", "audio/flac": "audio.flac",
    "video/webm": "audio.webm",
}
# Reply audio: the codec asked of Sarvam and the mime the browser gets. Opus comes Ogg-wrapped.
TTS_MIME = {"mp3": "audio/mpeg", "opus": "audio/ogg"}
IMAGE_FILES = {"image/jpeg": "page.jpg", "image/png": "page.png", "image/jpg": "page.jpg"}
DOCUMENT_KINDS = ("aadhaar", "pan", "passbook")
MAX_MARKDOWN_BYTES = 2 * 1024 * 1024
# Hard cap on the /results body and on gzip-body expansion. The Content-Length header is never
# trusted alone: bytes are counted as they stream in and the read aborts past this size. It sits
# above MAX_MARKDOWN_BYTES so a zip or JSON container around a capped markdown still fits.
MAX_RESULT_BYTES = 8 * 1024 * 1024
IFSC_CODE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.I | re.ASCII)
LABELS = {
    "name": r"(?:(?:full|cardholder(?:'s)?|account holder(?:'s)?) +)?name|नाम",
    "dob": r"(?:(?:जन्म तिथि|जन्म तारीख)\s*[/|]\s*)?(?:dob|d\.o\.b\.?|date of birth)|जन्म तिथि|जन्म तारीख",
    "address": r"(?:residential )?address|पता",
    "bank_account": r"(?:bank )?(?:account|a/c|a\.c\.) *(?:number|no\.?)|खाता संख्या",
    "ifsc": r"ifsc(?: code)?|आईएफएससी",
}
LABEL_LINE = re.compile(
    r"^(?:" + "|".join(f"(?P<{field}>{pattern})" for field, pattern in LABELS.items())
    + r")(?=$|[ :|])(?:[ :|]+(?P<value>.*))?$", re.I,
)


class SarvamError(ValueError):
    pass


class SarvamClient:
    def __init__(self, key: str, client: httpx.AsyncClient):
        self.headers = {"api-subscription-key": key}
        self.client = client
        self.stt_model = os.getenv("SARVAM_STT_MODEL", "").strip() or STT_MODEL
        self.stt_mode = os.getenv("SARVAM_STT_MODE", "").strip() or STT_MODE
        self.tts_model = tts_model()

    def stt_form(self, lang: str | None, keyterms: list[str] | tuple[str, ...] = ()) -> dict[str, str]:
        """Multipart fields for speech-to-text. lang=None lets Sarvam detect the language."""
        form = {
            "model": self.stt_model,
            "mode": self.stt_mode,
            "language_code": sarvam_lang(lang) if lang is not None else "unknown",
        }
        if keyterms and self.stt_model.startswith("saaras:v4"):
            # v4 only: up to 50 terms of 64 characters, one JSON array in one form field.
            terms = [term for term in dict.fromkeys(keyterms) if 0 < len(term) <= 64][:50]
            if terms:
                form["keyterms"] = json.dumps(terms, ensure_ascii=False)
        return form

    async def stt(
        self, audio: bytes, mime: str, lang: str | None = None, *, keyterms: list[str] | tuple[str, ...] = (),
    ) -> tuple[str, str]:
        mime = mime.split(";", 1)[0].strip().lower()
        response = await self.client.post(
            f"{BASE}/speech-to-text",
            headers=self.headers,
            data=self.stt_form(lang, keyterms),
            files={"file": (AUDIO_FILES.get(mime, "audio.bin"), audio, mime)},
        )
        response.raise_for_status()
        body = response.json()
        return body.get("transcript") or "", body.get("language_code") or ""

    def tts_payload(self, text: str, lang: str, codec: str = "mp3") -> dict:
        code = normalize_lang(lang)
        model, speaker = voice_for(code, self.tts_model)
        # Sarvam TTS spells out hyphenated number words like "12-digit" ("1 2 d i g i t"); a space reads "twelve digit".
        spoken = re.sub(r"\b(\d+)-([A-Za-z]+)\b", r"\1 \2", text)[:TTS_MAX_CHARS]
        payload = {
            "text": spoken,
            "language_code": SARVAM_LANGS[code],
            "speaker": speaker,
            "model": model,
            "output_audio_codec": codec,
            # Reads dates and rupee amounts the way people say them.
            "enable_preprocessing": True,
        }
        if codec == "opus":
            # Opus fails at the default 22,050 Hz. 32k is plenty for speech: about a quarter of MP3's 128k.
            payload.update(speech_sample_rate=24000, output_audio_bitrate="32k")
        return payload

    async def tts(self, text: str, lang: str, codec: str = "mp3") -> bytes:
        """Audio (a TTS_MIME codec) for one sentence or reply, via the HTTP streaming endpoint."""
        payload = self.tts_payload(text, lang, codec=codec)
        audio = await self._tts_stream(payload)
        if audio is None and payload["model"] != V3_MODEL:
            # A persona the v4 model rejects: retry once with the v3 voice. Log the language only.
            LOG.info("tts_v3_fallback lang=%s", payload["language_code"])
            audio = await self._tts_stream({**payload, "model": V3_MODEL, "speaker": v3_speaker()})
        if audio is None:
            raise SarvamError("Sarvam could not read this reply aloud.")
        return audio

    async def _tts_stream(self, payload: dict) -> bytes | None:
        async with self.client.stream(
            "POST", f"{BASE}/text-to-speech/stream", headers=self.headers, json=payload,
        ) as response:
            if response.status_code == 400:
                await response.aread()
                return None
            response.raise_for_status()
            return b"".join([chunk async for chunk in response.aiter_bytes()])

    async def realtime(self, params: dict):
        """A realtime speech-to-text socket for hands-free mode (speech.Listener)."""
        from .speech import SarvamRealtime

        return await SarvamRealtime.open(self.headers, params)

    async def ocr(self, image: bytes, mime: str, kind: str) -> dict:
        mime = mime.split(";", 1)[0].strip().lower()
        if mime not in IMAGE_FILES or kind not in DOCUMENT_KINDS:
            raise SarvamError("Use a JPEG or PNG photo of the selected document.")
        # Adapted from Bizki's digitise flow. The results endpoint can return a Markdown ZIP.
        async with asyncio.timeout(90):
            created = await self.client.post(
                f"{BASE}/doc-ai/v1/job/parse",
                headers=self.headers,
                files={"file": (IMAGE_FILES[mime], image, mime)},
                data={"language": "en-IN", "output_format": "md"},
            )
            del image
            created.raise_for_status()
            job_id = created.json().get("job_id")
            if not isinstance(job_id, str) or not job_id:
                raise SarvamError("Sarvam could not start document reading.")
            job = f"{BASE}/doc-ai/v1/job/{quote(job_id, safe='')}"
            while True:
                poll = await self.client.get(f"{job}/status", headers=self.headers)
                poll.raise_for_status()
                status = poll.json().get("status", "").strip().lower()
                if status in {"completed", "partially_completed"}:
                    break
                if status in {"failed", "rejected", "cancelled"}:
                    raise SarvamError("Sarvam could not read the photo.")
                await asyncio.sleep(1)

            async with self.client.stream(
                "GET", f"{job}/results", headers={**self.headers, "Accept-Encoding": "identity, gzip"},
                params={"format": "md"},
            ) as result:
                result.raise_for_status()
                data = await _read_result_bytes(result)
            return extract_fields(result_text(data), kind)


async def _read_result_bytes(response: httpx.Response) -> bytes:
    """Read a /results body with a hard cap, counting bytes as they arrive (headers may lie)."""
    limit = MAX_RESULT_BYTES
    encoding = response.headers.get("content-encoding", "identity").strip().lower()
    if encoding not in ("identity", "gzip"):
        raise SarvamError("Sarvam returned an unreadable document.")
    try:
        declared = int(response.headers.get("content-length", "0"))
    except ValueError:
        declared = 0  # Count the actual bytes even when the header is missing or invalid.
    if declared > limit:
        raise SarvamError("Sarvam returned a document that is too large.")
    if response.is_stream_consumed:  # An in-memory transport can supply an already decoded response.
        if len(response.content) > limit:
            raise SarvamError("Sarvam returned a document that is too large.")
        return response.content

    # aiter_bytes decodes an entire transport chunk *before* splitting it into smaller pieces.
    # Cap raw bytes first, then put the same bound on gzip expansion ourselves.
    body = bytearray()
    async for chunk in response.aiter_raw():
        if len(body) + len(chunk) > limit:
            raise SarvamError("Sarvam returned a document that is too large.")
        body.extend(chunk)
    return _gunzip_bounded(body) if encoding == "gzip" else bytes(body)


def _gunzip_bounded(data: bytes | bytearray) -> bytes:
    """Bound both HTTP gzip decoding and decompression of gzip files within a response."""
    try:
        with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
            decoded = stream.read(MAX_RESULT_BYTES + 1)
    except (EOFError, OSError, zlib.error):
        raise SarvamError("Sarvam returned an unreadable document.") from None
    if len(decoded) > MAX_RESULT_BYTES:
        raise SarvamError("Sarvam returned a document that is too large.")
    return decoded


def result_text(data: bytes) -> str:
    if len(data) > MAX_RESULT_BYTES:
        raise SarvamError("Sarvam returned a document that is too large.")
    if data.startswith(b"\x1f\x8b"):
        data = _gunzip_bounded(data)
    if data.startswith(b"PK\x03\x04"):
        try:
            with ZipFile(BytesIO(data)) as archive:
                markdown = []
                remaining = MAX_MARKDOWN_BYTES
                for item in archive.infolist():
                    if not item.filename.lower().endswith(".md"):
                        continue
                    with archive.open(item) as page:
                        chunk = page.read(remaining)
                    markdown.append(chunk.decode("utf-8", errors="replace"))
                    remaining -= len(chunk)
                    if remaining == 0:
                        break
                return "\n".join(markdown)
        except BadZipFile:
            raise SarvamError("Sarvam returned an unreadable document.") from None
    text = data[:MAX_MARKDOWN_BYTES].decode("utf-8-sig")
    if not text.lstrip().startswith("{"):
        return text
    body = json.loads(text)
    chunks = [body["result"]] if isinstance(body.get("result"), str) else []
    for doc in body.get("documents") or []:
        for page in doc.get("pages") or []:
            if isinstance(page.get("content"), str):
                chunks.append(page["content"])
            for block in page.get("blocks") or []:
                if isinstance(block.get("text"), str):
                    chunks.append(block["text"])
    return "\n".join(chunks)


def extract_fields(text: str, kind: str) -> dict[str, str]:
    lines = [line.strip(" \t|*#") for line in text.replace("**", "").splitlines()]
    fields = {}
    for i, line in enumerate(lines):
        match = LABEL_LINE.fullmatch(line)
        if not match:
            continue
        field = next(field for field in LABELS if match[field])
        value = match["value"] or ""
        if not value and i + 1 < len(lines) and not LABEL_LINE.fullmatch(lines[i + 1]):
            value = lines[i + 1]
        if field == "dob" and "name" not in fields and kind in ("aadhaar", "pan") and i > 0:
            previous = lines[i - 1]
            if re.fullmatch(r"[A-Za-z][A-Za-z .'’-]{2,79}", previous) and len(previous.split()) > 1:
                if not re.search(r"government|income tax|authority|aadhaar|department", previous, re.I):
                    fields["name"] = previous
        if value:
            fields[field] = value.strip()

    if kind == "aadhaar":
        ids = _numeric_photo_ids(text)
        if aadhaar := next((value for _, _, kind, value in ids if kind == "aadhaar"), None):
            fields["aadhaar"] = aadhaar
    elif kind == "pan" and (match := PAN_NUMBER.search(text)):
        fields["pan"] = _pan_value(match)
    elif kind == "passbook":
        account = fields.pop("bank_account", "")
        if _ID_RUN.fullmatch(account) and 9 <= len(digits := _decimal_digits(account)) <= 18:
            fields["bank_account"] = digits
        if "ifsc" not in fields:
            if ifsc := next((line for line in lines if IFSC_CODE.fullmatch(line)), None):
                fields["ifsc"] = ifsc
    return fields
