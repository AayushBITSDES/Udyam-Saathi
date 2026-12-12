"""The pre-stage check's verdicts (PASS, WARN, FAIL, SKIP) and its provider checks: the model, Sarvam's voice
and speech-to-text, and the hands-free speech socket. scripts/preflight.py runs them."""

import asyncio
import difflib
import re
import time
from contextlib import suppress
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from openai import (
    APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI, AuthenticationError, NotFoundError,
    OpenAIError, PermissionDeniedError, RateLimitError,
)
from websockets.exceptions import InvalidStatus, ProxyError

from app.agent import Agent, llm_config
from app.sarvam import V3_MODEL, SarvamClient, v3_speaker
from app.speech import close_connection, live_enabled, realtime_params

# "Welcome to Udyam Saathi!" from the start screen (web/i18n-strings.js): read aloud, then heard back.
SAMPLES = {
    "en": "Welcome to Udyam Saathi!",
    "hi": "उद्यम साथी में आपका स्वागत है!",
    "gu": "ઉદ્યમ સાથીમાં આપનું સ્વાગત છે!",
    "bn": "উদ্যম সাথীতে আপনাকে স্বাগতম!",
    "mr": "उद्यम साथीमध्ये तुमचे स्वागत आहे!",
    "pa": "ਉਦਯਮ ਸਾਥੀ ਵਿੱਚ ਤੁਹਾਡਾ ਸੁਆਗਤ ਹੈ!",
    "kn": "ಉದ್ಯಮ ಸಾಥಿಗೆ ಸುಸ್ವಾಗತ!",
    "te": "ఉద్యమ్ సాథికి స్వాగతం!",
    "ta": "உத்யம் சாத்திக்கு நல்வரவு!",
    "ml": "ഉദ്യം സാഥിയിലേക്ക് സ്വാഗതം!",
}
# The script each language's speech-to-text must answer in (Unicode blocks), so an unrelated sentence in another
# script cannot pass as the sample heard back.
SCRIPTS = {
    "en": "a-zA-Z", "hi": "\u0900-\u097f", "mr": "\u0900-\u097f", "bn": "\u0980-\u09ff", "pa": "\u0a00-\u0a7f",
    "gu": "\u0a80-\u0aff", "ta": "\u0b80-\u0bff", "te": "\u0c00-\u0c7f", "kn": "\u0c80-\u0cff",
    "ml": "\u0d00-\u0d7f",
}
MODEL_PROMPT = "This is a connection check before a demo. Reply with one short sentence and use no tools."
PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"


class CheckFailed(Exception):
    """A check's own verdict: the message is the reason, written for the person about to go on stage."""


class CheckWarning(Exception):
    """The check passed, but something on stage may not work as expected."""


@dataclass
class Result:
    name: str
    status: str
    detail: str
    seconds: float = 0.0


# Every secret value (keys, access code), filled by scripts/preflight.py before any check runs. short() scrubs
# them before it cuts a text, since a cut secret would no longer match when the printed line is scrubbed.
SECRETS: list[str] = []


def scrub(text: str, secrets: list[str] | None = None) -> str:
    for secret in SECRETS if secrets is None else secrets:
        text = text.replace(secret, "***")
    return text


def short(text: str, limit: int = 70) -> str:
    text = " ".join(scrub(str(text)).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ------------------------------------------------------------------------------------------------------------
# The providers. Each check returns a one-line detail on success, or raises CheckFailed / CheckWarning.

def openai_reason(exc: Exception, model: str, base_url: str | None) -> str:
    host = urlsplit(base_url or "https://api.openai.com").hostname
    if isinstance(exc, AuthenticationError):
        return "the key was refused (401): check the key in .env"
    if isinstance(exc, PermissionDeniedError):
        return "the key may not use this model (403)"
    if isinstance(exc, NotFoundError):
        return f"model {model} was not found (404): check LLM_MODEL / OPENAI_MODEL"
    if isinstance(exc, RateLimitError):
        return "rate limited or out of credit (429)"
    if isinstance(exc, APITimeoutError):
        return f"{host} did not answer in time"
    if isinstance(exc, APIConnectionError):
        return f"cannot reach {host}: check the internet connection"
    if isinstance(exc, APIStatusError):
        return f"{host} answered HTTP {exc.status_code}: {short(exc.message, 120)}"
    return f"{type(exc).__name__}: {short(exc, 120)}"


async def check_model(client: AsyncOpenAI | None = None) -> str:
    """The app's own request (instructions, tools, reasoning, output limit), streamed if the app streams."""
    settings = llm_config()
    if not settings.ready:
        raise CheckFailed("skipped: no model key")
    own = client is None
    client = client or AsyncOpenAI(api_key=settings.api_key, base_url=settings.base_url, timeout=45, max_retries=0)
    agent = Agent(client, config=settings)
    request = agent._request([{"role": "user", "content": MODEL_PROMPT}])
    if agent.max_output_tokens:
        request["max_output_tokens"] = agent.max_output_tokens
    started = time.monotonic()
    first = None
    try:
        if agent.stream:
            response = None
            stream = await client.responses.create(**request, stream=True)
            try:
                async for event in stream:
                    kind = getattr(event, "type", "")
                    if kind == "response.output_text.delta" and first is None:
                        first = time.monotonic() - started
                    if kind in ("response.completed", "response.incomplete"):
                        response = event.response
                    elif kind == "response.failed":
                        error = getattr(event.response, "error", None)
                        raise CheckFailed(f"the model failed: {short(getattr(error, 'message', '') or 'no reason')}")
                    elif kind == "error":
                        raise CheckFailed(f"the model sent an error: {short(getattr(event, 'message', ''))}")
            finally:
                with suppress(Exception):
                    await stream.close()
            if response is None:
                raise CheckFailed("the model's stream ended before the reply was complete")
        else:
            response = await client.responses.create(**request)
    except OpenAIError as exc:
        raise CheckFailed(openai_reason(exc, settings.model, settings.base_url)) from None
    finally:
        if own:
            await client.close()
    took = time.monotonic() - started
    text = (getattr(response, "output_text", "") or "").strip()
    timing = f"first token {first:.1f}s, " if first is not None else ""
    detail = f"{settings.provider} {settings.model}: {timing}done in {took:.1f}s"
    called = any(getattr(item, "type", "") == "function_call" for item in getattr(response, "output", None) or [])
    if getattr(response, "status", "completed") == "incomplete":
        details = getattr(response, "incomplete_details", None)
        reason = getattr(details, "reason", None) or "no reason given"
        if reason == "max_output_tokens":
            cap = agent.max_output_tokens
            reason = f"it hit the output limit of {cap} tokens" if cap else "it hit the provider's output limit"
        if agent.stream:  # Agent._create raises on an incomplete stream: the owner would get no reply.
            raise CheckFailed(f"{detail}, but the reply was cut off ({reason}), so the app's turns would fail")
        if text or called:  # Without streaming the app speaks what came, or runs the tool and goes on.
            raise CheckWarning(f"{detail}, but the reply was cut off ({reason})")
        raise CheckFailed(f"{detail}, but the reply was cut off ({reason}) before any text, so the app would "
                          "say it couldn't finish")
    if not text:
        if called:
            raise CheckWarning(f"{detail}: it called a tool instead of answering (the app would go on)")
        raise CheckFailed(f"{detail}, but with no text, so the app would say it couldn't finish")
    return f'{detail}: "{short(text, 50)}"'


def sarvam_reason(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (401, 403):
            return f"Sarvam refused the key ({code}): check SARVAM_API_KEY"
        if code == 429:
            return "Sarvam rate limit or credit exhausted (429)"
        return f"Sarvam answered HTTP {code}"
    if isinstance(exc, httpx.TimeoutException):
        return "Sarvam did not answer in time"
    if isinstance(exc, httpx.HTTPError):
        return "cannot reach api.sarvam.ai: check the internet connection"
    return f"{type(exc).__name__}: {short(exc, 120)}"


async def speak(sarvam: SarvamClient, lang: str, codec: str) -> tuple[bytes, str]:
    """SarvamClient.tts step by step, so a refusal (400) is told apart from an empty answer. Returns the audio and
    a note when the v3 fallback voice was used."""
    payload = sarvam.tts_payload(SAMPLES[lang], lang, codec=codec)
    tried = [f"{payload['speaker']} ({payload['model']})"]
    note = ""
    try:
        audio = await sarvam._tts_stream(payload)
        if audio is None and payload["model"] != V3_MODEL:  # tts() falls back the same way.
            fallback = {**payload, "model": V3_MODEL, "speaker": v3_speaker()}
            tried.append(f"{fallback['speaker']} ({V3_MODEL})")
            note = f"Sarvam refused voice {payload['speaker']}, so this language uses {V3_MODEL}"
            audio = await sarvam._tts_stream(fallback)
    except httpx.HTTPError as exc:
        raise CheckFailed(f"{codec} voice: {sarvam_reason(exc)}") from None
    if audio is None:
        raise CheckFailed(f"{codec} voice: Sarvam refused {' and '.join(tried)} (400)")
    if not audio:
        raise CheckFailed(f"{codec} voice: Sarvam returned no audio for {tried[-1]}")
    return audio, note


def heard_ratio(said: str, heard: str) -> float:
    """How close the transcript is to the sentence that was spoken, ignoring case, spaces and punctuation."""
    def norm(text):
        return re.sub(r"[\W_]", "", text).lower()
    return difflib.SequenceMatcher(None, norm(said), norm(heard)).ratio()


async def check_voice(sarvam: SarvamClient, lang: str) -> str:
    """Both voices the app asks for (Ogg Opus for phones that play it, else MP3), then speech-to-text on the MP3,
    as a round trip."""
    started = time.monotonic()
    opus, note = await speak(sarvam, lang, "opus")
    if not opus.startswith(b"OggS"):  # The app labels it audio/ogg; a phone that can't decode it falls back.
        note = note or "Sarvam's Opus audio is not Ogg-wrapped: phones may use their own voice"
    mp3, mp3_note = await speak(sarvam, lang, "mp3")
    spoke = time.monotonic() - started
    started = time.monotonic()
    try:
        heard, _ = await sarvam.stt(mp3, "audio/mpeg", lang)
    except httpx.HTTPError as exc:
        raise CheckFailed(f"voice OK, speech-to-text: {sarvam_reason(exc)}") from None
    if not heard.strip():
        raise CheckFailed("voice OK, but speech-to-text heard nothing in it")
    detail = f'Opus and MP3 voice {spoke:.1f}s, heard back in {time.monotonic() - started:.1f}s: "{short(heard, 40)}"'
    # Heuristics, not measured thresholds: a mixed-script or romanized transcript can still be fine, so these warn.
    own = len(re.findall(f"[{SCRIPTS[lang]}]", heard))  # Vowel signs count: they are in the block.
    foreign = len(re.findall(f"[^\\W\\d_{SCRIPTS[lang]}]", heard))
    if own < foreign:
        raise CheckWarning(f"{detail}, mostly not in this language's script: listen to this voice before going on stage")
    if heard_ratio(SAMPLES[lang], heard) < 0.5:
        raise CheckWarning(f"{detail}, which is not the sample sentence: listen to this voice before going on stage")
    if note or mp3_note:
        raise CheckWarning(f"{detail} ({note or mp3_note})")
    return detail


async def check_realtime(sarvam: SarvamClient, wait: float = 2.0) -> str:
    """Opens the hands-free speech socket as the app does, and listens briefly for a refusal."""
    if not live_enabled():
        raise CheckWarning("skipped: LIVE_MODE=0")
    started = time.monotonic()
    try:
        conn = await sarvam.realtime(realtime_params(None, []))
        took = time.monotonic() - started
    except InvalidStatus as exc:  # Sarvam's own answer (a proxy's refusal is ProxyError, below).
        status = exc.response.status_code
        if status in (401, 403):
            raise CheckFailed(f"Sarvam refused the key ({status}): check SARVAM_API_KEY") from None
        raise CheckFailed(f"Sarvam answered HTTP {status}") from None
    except (ProxyError, OSError, TimeoutError):
        raise CheckFailed("cannot reach api.sarvam.ai: check the internet connection") from None
    except Exception as exc:
        raise CheckFailed(f"could not open the socket: {type(exc).__name__}") from None
    try:
        events = conn.events().__aiter__()
        deadline = time.monotonic() + wait
        while (left := deadline - time.monotonic()) > 0:
            try:
                event = await asyncio.wait_for(events.__anext__(), left)
            except TimeoutError:
                break
            except StopAsyncIteration:  # A clean close (1000) just after opening: hands-free would stop at once.
                raise CheckFailed("Sarvam closed the socket right after opening it") from None
            except Exception as exc:  # The socket closed on us.
                raise CheckFailed(f"the socket closed: {type(exc).__name__}") from None
            if event.get("event") == "error":
                raise CheckFailed(f"Sarvam sent an error: {short(event.get('code') or event.get('message') or '')}")
    finally:
        await close_connection(conn)
    return f"connected in {took:.1f}s"

