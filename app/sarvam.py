"""Sarvam speech and document parsing."""

import asyncio
import base64
import gzip
import json
import os
import re
import unicodedata
from io import BytesIO
from urllib.parse import quote
from zipfile import BadZipFile, ZipFile

import httpx

from .redact import PAN

BASE = "https://api.sarvam.ai"
SUPPORTED_LANGS = ("en", "hi", "kn", "gu", "bn", "mr", "te", "ta", "pa", "ml")
SARVAM_LANGS = {code: f"{code}-IN" for code in SUPPORTED_LANGS}
# Valid bulbul:v3 speaker voices for each supported language.
SARVAM_SPEAKERS = {
    "en": "priya",
    "hi": "priya",
    "kn": "kavitha",
    "gu": "ritu",
    "bn": "ishita",
    "mr": "ritu",
    "te": "kavitha",
    "ta": "kavitha",
    "pa": "simran",
    "ml": "suhani",
}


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


def sarvam_speaker(lang: str | None) -> str:
    """Return a valid bulbul:v3 speaker name for the language."""
    return SARVAM_SPEAKERS[normalize_lang(lang)]
# Verhoeff tables for extracting an Aadhaar number from OCR text into the vault.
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
_ID_RUN = re.compile(
    r"\d++(?:(?:(?:[^\w\n]|_){1,3}"
    r"|(?:[^\w\n]|_)*+\n(?:[^\w\n]|_)*+"
    r"|(?:[^\w\r\n]|_)*+\r(?:[^\w\r\n]|_)*+)\d++)*"
)
_DIGIT_GROUP = re.compile(r"\d+")


def _is_aadhaar(digits: str) -> bool:
    if len(digits) != 12 or not digits.isascii() or not digits.isdecimal() or digits[0] in "01":
        return False
    checksum = 0
    for i, digit in enumerate(reversed(digits)):
        checksum = _D[checksum][_P[i % 8][int(digit)]]
    return checksum == 0


def _aadhaar_matches(text: str):
    for run in _ID_RUN.finditer(text):
        groups = list(_DIGIT_GROUP.finditer(text, run.start(), run.end()))
        for first in range(len(groups)):
            digits = ""
            for index in range(first, len(groups)):
                group = groups[index]
                digits += "".join(str(unicodedata.decimal(c)) for c in group[0] if c.isdecimal())
                if len(digits) >= 12:
                    if _is_aadhaar(digits) and text[groups[first].start():group.end()].count("\n") <= 1:
                        yield groups[first].start(), group.end(), digits
                    break
AUDIO_FILES = {
    "audio/webm": "audio.webm", "audio/ogg": "audio.ogg", "audio/mp4": "audio.m4a",
    "audio/mpeg": "audio.mp3", "audio/wav": "audio.wav", "audio/x-wav": "audio.wav",
    "audio/aac": "audio.aac", "audio/opus": "audio.opus", "audio/flac": "audio.flac",
    "video/webm": "audio.webm",
}
IMAGE_FILES = {"image/jpeg": "page.jpg", "image/png": "page.png", "image/jpg": "page.jpg"}
DOCUMENT_KINDS = ("aadhaar", "pan", "passbook")
MAX_MARKDOWN_BYTES = 2 * 1024 * 1024
PAN_NUMBER = re.compile(rf"(?ai:{PAN})")
BANK_NUMBER = re.compile(r"(?<![0-9])[0-9](?:[ -]*[0-9]){8,17}(?![ -]*[0-9])")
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
        self.stt_model = os.getenv("SARVAM_STT_MODEL", "").strip() or "saaras:v3"
        self.tts_model = os.getenv("SARVAM_TTS_MODEL", "").strip() or "bulbul:v3"

    async def stt(self, audio: bytes, mime: str, lang: str | None = None) -> tuple[str, str]:
        mime = mime.split(";", 1)[0].strip().lower()
        language_code = sarvam_lang(lang) if lang is not None else "unknown"
        response = await self.client.post(
            f"{BASE}/speech-to-text",
            headers=self.headers,
            data={"model": self.stt_model, "mode": "transcribe", "language_code": language_code},
            files={"file": (AUDIO_FILES.get(mime, "audio.bin"), audio, mime)},
        )
        response.raise_for_status()
        body = response.json()
        return body.get("transcript") or "", body.get("language_code") or ""

    async def tts(self, text: str, lang: str) -> bytes:
        code = normalize_lang(lang)
        response = await self.client.post(
            f"{BASE}/text-to-speech",
            headers=self.headers,
            json={
                "text": text[:1500],
                "language_code": SARVAM_LANGS[code],
                "speaker": SARVAM_SPEAKERS[code],
                "model": self.tts_model,
                "output_audio_codec": "mp3",
            },
        )
        response.raise_for_status()
        return b"".join(base64.b64decode(audio) for audio in response.json().get("audios") or [])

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

            result = await self.client.get(f"{job}/results", headers=self.headers, params={"format": "md"})
            result.raise_for_status()
            return extract_fields(result_text(result.content), kind)


def result_text(data: bytes) -> str:
    if data.startswith(b"\x1f\x8b"):
        data = gzip.decompress(data)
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
        if match := next(_aadhaar_matches(text), None):
            fields["aadhaar"] = match[2]
    elif kind == "pan" and (match := PAN_NUMBER.search(
        "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    )):
        fields["pan"] = match[0].upper()
    elif kind == "passbook":
        account = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in fields.pop("bank_account", ""))
        if match := BANK_NUMBER.search(account):
            fields["bank_account"] = re.sub(r"[^0-9]", "", match[0])
        if match := IFSC_CODE.search(text):
            fields["ifsc"] = match[0].upper()
    return fields
