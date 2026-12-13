"""Sarvam duplex: make the hands-free cascade (Sarvam STT -> model -> Sarvam TTS) behave as close to full
duplex as it can. On when hands-free is on, `LIVE_DUPLEX` is not 0 and the Sarvam client can stream PCM.

- Reply audio streams as raw PCM (`live_out_audio`) the moment Sarvam's TTS stream yields it, instead of one
  MP3 clip per finished sentence.
- The owner talking over a reply first only lowers its volume (`live_out_duck`). A backchannel ("haan",
  "hmm", "accha"...) leaves the reply playing and starts no turn; anything else, or speech that goes on,
  stops it (`live_out_clear`). A "haan" after the reply finished asking about a card is still a yes.
- The turn ends sooner (shorter VAD silence), but an utterance that sounds unfinished waits a little longer
  for the rest, and speech that resumes before any reply audio merges into one turn.
- History keeps only what the owner heard: the browser reports played milliseconds (`live_played`).
No words are logged here; timings and flags only.
"""

from __future__ import annotations

import asyncio
import base64
import os
import re
import secrets
import time

from contextlib import suppress

from .sarvam import BASE, V3_MODEL, v3_speaker

PCM_RATE = 24000
BARGE_AFTER_S = 2.0  # Speech over the reply longer than this is an interruption, whatever the words.
HOLD_S = 0.9  # Extra wait for the rest of an utterance that sounds unfinished.
ACK_AFTER_S = 0.6  # No answer audio this long after the owner finished: say a short "जी।" first.
CARD_TAIL_S = 1.0  # A "haan" that starts this close to the end of a reply asking about a card is an answer.
PLAYED_WAIT_S = 0.15  # Max wait for live_played after live_out_clear before falling back to elapsed playback.
WORD = re.compile(r"[\w\u0900-\u0963\u0966-\u0DFF]+")  # Indic letters, not the danda.

# Short acknowledgements per language (romanized and native), said while listening, not to take a turn.
BACKCHANNEL_WORDS = frozenset("""
hmm hm hmmm mm mmm mhm uh huh uhhuh ok okay okk achha accha acha achcha haan han haa ha haanji hanji ji jee
theek thik hai right yes yeah yep sure fine alright cool nice good great correct sahi bilkul ho hoy hoi barobar
sari aama aamaa seri avunu sare haudu howdu sari houdu hya ho ji haanjee shari athe aanu sheri
हम्म हम हाँ हां हा जी अच्छा ठीक है सही बिल्कुल ओके हो हाे बरोबर हम्म्म
হ্যাঁ হুম আচ্ছা ঠিক আছে জি
ਹਾਂ ਜੀ ਅੱਛਾ ਠੀਕ ਹੈ ਹਮ
હા હમ્મ સારું બરાબર જી ઓકે
ஆமா ஆமாம் சரி ம்ம் ஓகே
అవును సరే ఊ హా ఓకే
ಹೌದು ಸರಿ ಹಾ ಓಕೆ ಹೂಂ
അതെ ശരി ആ ഓക്കെ ഉം
""".split())
# Words an utterance rarely ends on when the speaker is done (conjunctions, possessives, "is"...).
TRAILING_WORDS = frozenset("""
and or but so because the a an my our your is was to of with for in at from that which number
aur ya lekin par to ki ka ke ko se me mein mera meri mere hamara hamari humara apna apni ek jo jaise
और या लेकिन पर तो कि का के की को से में मेरा मेरी मेरे हमारा हमारी अपना अपनी एक जो जैसे यानी
""".split())
# Hums however STT spells them, partials included: hm, hmmm, mm, हम, हम्, हम्म, हूँ, ऊँ.
HUM = re.compile(r"^(?:h*m+h*m*|uh+|u*h+u*m+|ह+म+्?म*्?|हू+[ंँ]?|हु[ंँ]|ऊ+ँ?|उं+|म्+|हं)$")
NUMBER_WORDS = frozenset("""
zero one two three four five six seven eight nine shunya ek do teen char paanch chhe saat aath nau
शून्य एक दो तीन चार पाँच पांच छह छः सात आठ नौ
""".split())


# Short acknowledgements per language, made once with the reply voice and reused (they hold no owner data).
ACKS = {
    "hi": ["जी।", "अच्छा।", "हम्म, ठीक है।"], "en": ["Okay.", "Right.", "Got it."], "bn": ["আচ্ছা।", "ঠিক আছে।"],
    "ta": ["சரி.", "ஆமா."], "te": ["సరే.", "అలాగే."], "kn": ["ಸರಿ.", "ಆಯ್ತು."], "mr": ["बरं.", "ठीक आहे."],
    "gu": ["સારું.", "બરાબર."], "pa": ["ਅੱਛਾ।", "ਠੀਕ ਹੈ।"], "ml": ["ശരി.", "ആ."],
}
ACK_CACHE: dict[tuple[str, str], bytes] = {}


def acks_enabled() -> bool:
    return os.getenv("LIVE_DUPLEX_ACK", "1").strip() != "0"


async def ack_pcm(sarvam, lang: str, turn: int) -> bytes:
    options = ACKS.get(lang) or ACKS["hi"]
    text = options[turn % len(options)]
    key = (lang, text)
    if key not in ACK_CACHE:
        ACK_CACHE[key] = b"".join([chunk async for chunk in pcm_chunks(sarvam, text, lang)])
    return ACK_CACHE[key]


def duplex_enabled() -> bool:
    return os.getenv("LIVE_DUPLEX", "1").strip() != "0"


def capable(sarvam) -> bool:
    """A Sarvam client that can stream PCM (the real one, or a test fake with `tts_pcm`)."""
    return hasattr(sarvam, "tts_pcm") or (hasattr(sarvam, "tts_payload") and hasattr(sarvam, "client"))


def silence_ms() -> int:
    return int(os.getenv("LIVE_DUPLEX_SILENCE_MS", "").strip() or 600)


def words(text: str) -> list[str]:
    return WORD.findall(text.casefold())


def is_backchannel(text: str) -> bool:
    found = words(text)
    return 0 < len(found) <= 4 and all(word in BACKCHANNEL_WORDS or HUM.match(word) for word in found)


def looks_unfinished(text: str) -> bool:
    """True when the owner probably paused mid-thought: a trailing '...', comma, connector, or a number
    being read out digit by digit."""
    stripped = text.strip()
    if not stripped:
        return False
    if stripped.endswith(("...", "…", ",", "-", "–")):
        return True
    found = words(stripped)
    if not found:
        return False
    last = found[-1]
    if last in TRAILING_WORDS:
        return True
    tail = found[-3:]
    return len(tail) >= 2 and all(w in NUMBER_WORDS or w.isdigit() for w in tail)


def heard_text(spoken: list[tuple[str, int]], heard_ms: int) -> str:
    """The part of a reply the owner heard, from (sentence, audio ms) pairs and the played milliseconds."""
    out, left = [], heard_ms
    for sentence, ms in spoken:
        if left <= 0:
            break
        if left >= ms:
            out.append(sentence)
            left -= ms
            continue
        parts = sentence.split()
        keep = max(1, int(len(parts) * left / max(ms, 1)))
        out.append(" ".join(parts[:keep]) + " …")
        break
    return " ".join(out).strip()


async def pcm_chunks(sarvam, text: str, lang: str):
    """Yield PCM16 mono at PCM_RATE as Sarvam's TTS stream produces it (even-length chunks)."""
    if hasattr(sarvam, "tts_pcm"):
        async for chunk in sarvam.tts_pcm(text, lang):
            yield chunk
        return
    payload = {**sarvam.tts_payload(text, lang, codec="linear16"), "speech_sample_rate": PCM_RATE}
    for attempt in (payload, {**payload, "model": V3_MODEL, "speaker": v3_speaker()}):
        carry = b""
        async with sarvam.client.stream(
            "POST", f"{BASE}/text-to-speech/stream", headers=sarvam.headers, json=attempt,
        ) as response:
            if response.status_code == 400 and attempt is payload and payload["model"] != V3_MODEL:
                await response.aread()
                continue  # A persona v4 rejects: one retry with the v3 voice.
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                chunk = carry + chunk
                cut = len(chunk) - len(chunk) % 2
                carry = chunk[cut:]
                if cut:
                    yield chunk[:cut]
        return


def trim_history(session, reply) -> None:
    """Update the assistant entry in session.history to keep only what the owner heard."""
    full = reply.shown.strip()
    if not full:
        return
    heard = reply.history_text(full)
    for i in range(len(session.history) - 1, max(-1, len(session.history) - 5), -1):
        item = session.history[i]
        if item.get("role") == "assistant" and item.get("content") == full:
            if heard:
                item["content"] = heard
            else:
                session.history.pop(i)
            break


class Floor:
    """Who has the floor in hands-free duplex mode. The Listener hands it VAD and transcript events."""

    def __init__(self, listener):
        self.listener = listener
        self.over = None  # The reply that was audible when the owner started talking.
        self.cleared_reply = None  # The reply most recently cleared via barge(), awaiting live_played.
        self.speech_at = 0.0
        self.speech_end_at: float | None = None  # Partials keep arriving after VAD says speech ended.
        self.barged = False
        self.pending = ""  # Words of an utterance that sounded unfinished, waiting for the rest.
        self.pending_card: str | None = None
        self.hold: asyncio.Task | None = None
        self.carry = ""  # An utterance whose reply was cut before it said anything.
        self.last_submit = ""  # The last utterance handed to the model.
        self.text_out, self.card_out = "", None  # What `final` decided to submit.
        self.ack: asyncio.Task | None = None
        self.turns = 0

    @property
    def session(self):
        return self.listener.session

    async def send(self, event: dict) -> None:
        await self.listener.send(event)

    def audible(self):
        now = time.monotonic()
        for reply in (self.session.reply, self.session.last_spoken):
            if reply is not None and not reply.cancelled and reply.play_until > now:
                return reply
        return None

    def talked(self) -> float:
        """Seconds the owner has actually been speaking (VAD), not counting transcript lag."""
        return (self.speech_end_at or time.monotonic()) - self.speech_at

    async def speech_end(self) -> None:
        self.speech_end_at = time.monotonic()

    async def speech_start(self) -> None:
        self.speech_at, self.speech_end_at = time.monotonic(), None
        if self.hold is not None:  # The rest of an unfinished utterance is coming.
            self.hold.cancel()
            self.hold = None
        reply = self.audible()
        if reply is not None and self.over is None:
            self.over, self.barged = reply, False
            await self.send({"type": "live_out_duck", "id": reply.id, "on": True})

    async def partial(self, text: str) -> None:
        if self.over is None:
            reply = self.audible()
            if reply is not None:
                self.speech_at = self.speech_at or time.monotonic()
                self.over, self.barged = reply, False
                await self.send({"type": "live_out_duck", "id": reply.id, "on": True})
        if self.over is not None:
            if not self.barged and (not is_backchannel(text) or self.talked() > BARGE_AFTER_S):
                await self.barge()
            return
        current = self.session.reply
        if current is not None and not current.cancelled:
            # Still thinking, nothing audible yet: the owner went on talking. Merge into one turn.
            if not current.raw.strip() and self.last_submit:
                self.carry = self.last_submit
            current.cancel()

    async def barge(self) -> None:
        reply, self.barged = self.over, True
        if reply is None:
            return
        reply.cancel()
        reply.mark_cleared()
        self.cleared_reply = reply
        await self.send({"type": "live_out_clear", "id": reply.id})

    async def _unduck(self) -> tuple[object | None, bool]:
        over, barged = self.over, self.barged
        self.over, self.barged = None, False
        if over is not None and not barged:
            await self.send({"type": "live_out_duck", "id": over.id, "on": False})
        return over, barged

    async def dismiss(self, utterance: str = "", language: str = "") -> None:
        """Restore ducking and re-arm any held unfinished utterance when a final is empty or deduped."""
        await self._unduck()
        if self.pending and self.hold is None:
            self.hold = asyncio.create_task(self._release(utterance, language))

    async def wait_played(self) -> None:
        """Wait briefly for live_played after live_out_clear, or apply a conservative elapsed estimate."""
        reply, self.cleared_reply = self.cleared_reply, None
        if reply is None:
            return
        if not reply.played_event.is_set() and reply.heard_ms is None:
            elapsed = 0.0 if reply.cleared_at is None else time.monotonic() - reply.cleared_at
            left = max(0.0, PLAYED_WAIT_S - elapsed)
            if left > 0:
                with suppress(TimeoutError):
                    await asyncio.wait_for(reply.played_event.wait(), timeout=left)
        if reply.heard_ms is None:
            reply.heard_ms = reply.conservative_heard_ms()
            reply.played_event.set()
            trim_history(self.session, reply)

    async def final(self, text: str, card: str | None, language: str, utterance: str) -> bool:
        """Decide what a final transcript means. Returns True if the Listener should submit it now
        (with self.text_out), False if it was a backchannel or is being held."""
        over, barged = await self._unduck()
        if over is not None and not barged:
            card_answer = self.session.readback_card is not None and over.play_until - self.speech_at < CARD_TAIL_S
            if is_backchannel(text) and not card_answer:
                return False
            if not card_answer:
                self.over = over
                await self.barge()
                self.over = None
        merged = " ".join(part for part in (self.carry, self.pending, text) if part).strip()
        if self.pending or self.carry:
            card = self.pending_card if self.pending else card
        self.carry = ""
        if looks_unfinished(text):
            self.pending, self.pending_card = merged, card
            self.hold = asyncio.create_task(self._release(utterance, language))
            return False
        self.pending, self.pending_card = "", None
        self.text_out, self.card_out = merged, card
        return True

    async def _release(self, utterance: str, language: str) -> None:
        await asyncio.sleep(HOLD_S)
        text, card = self.pending, self.pending_card
        self.pending, self.pending_card, self.hold = "", None, None
        if text:
            await self.listener.submit_live(utterance or f"live-{secrets.token_hex(4)}", text, card, language)

    def submitted(self, text: str) -> None:
        self.last_submit = text
        self.turns += 1
        if self.ack is not None:
            self.ack.cancel()
        if acks_enabled():
            self.ack = asyncio.create_task(self._acknowledge(time.monotonic(), self.session.reply))

    async def _acknowledge(self, at: float, before) -> None:
        """Say a short acknowledgement if the answer is slow to start, the way people do."""
        sarvam = self.listener.sarvam
        try:
            pcm = await ack_pcm(sarvam, self.session.lang, self.turns - 1)
        except Exception:
            return
        await asyncio.sleep(max(0.0, at + ACK_AFTER_S - time.monotonic()))
        reply = self.session.reply
        answering = reply is not None and reply is not before and (reply.chunks or reply.raw.strip())
        talking = self.speech_at > at and self.speech_end_at is None
        if not pcm or answering or talking or self.session.secure_open or self.audible() is not None:
            return
        ack_id = f"ack-{secrets.token_hex(3)}"
        await self.send({"type": "live_out_audio", "id": ack_id, "seq": 0, "rate": PCM_RATE,
                         "b64": base64.b64encode(pcm).decode("ascii")})
        await self.send({"type": "live_out_done", "id": ack_id})

    async def stop(self) -> None:
        for task in (self.hold, self.ack):
            if task is not None:
                task.cancel()
        self.hold, self.pending, self.carry, self.over, self.cleared_reply = None, "", "", None, None

