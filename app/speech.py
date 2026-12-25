"""Spoken replies and hands-free input: streamed text deltas with each sentence sent to Sarvam TTS in order,
and the realtime speech-to-text relay that turns a mic stream into owner turns."""

import asyncio
import base64
import json
import logging
import math
import os
import re
import secrets
import sys
import time
from array import array
from collections import deque
from contextlib import suppress
from urllib.parse import urlencode

import httpx

from .duplex import PCM_RATE, Floor, capable, duplex_enabled, heard_text, pcm_chunks, silence_ms, trim_history
from .idmask import mask_ids
from .sarvam import TTS_MAX_CHARS, TTS_MIME, sarvam_lang
from .session import Send, Session, assistant_event, reply_lang, script_lang

# ------------------------------------------------------------------------------------------------------------
# Streamed replies: text deltas to the bubble, each sentence to Sarvam TTS, audio chunks in order. Events for
# one reply (SPEC.md): assistant_start, assistant_delta*, (audio_chunk | audio_fallback)*, assistant (final,
# always sent), audio_end. A sentence whose TTS fails gets an audio_fallback in its slot, never a silent gap.
# Without the AI key the reply is a single `assistant` event, as before.

LOG = logging.getLogger(__name__)
MIN_SENTENCE = 20
TTS_PARALLEL = 3
ABBREVIATIONS = frozenset(
    "mr mrs ms dr no nos rs smt shri sh st rd vs etc approx ltd pvt co opp nr e.g i.e eg ie a.m p.m am pm".split()
)
BOUNDARY = re.compile(r"[।!?]+[\"'”’)]*\s*|\.+[\"'”’)]*(?:\s+|$)|\n+")


def timing_on() -> bool:
    return os.getenv("DEBUG_TIMING", "").strip() == "1"


def split_sentences(text: str, *, final: bool = False, min_chars: int = MIN_SENTENCE) -> tuple[list[str], str]:
    """Split off complete sentences of at least min_chars (short ones join the next) and the rest.

    `।`, `?`, `!` and a newline always end a sentence. A full stop ends one only when followed by a
    space (or the end, once the reply is final), and never after an abbreviation or an initial, or
    between digits as in 1.5 or ₹1,50,000.00.
    """
    sentences, start = [], 0
    for match in BOUNDARY.finditer(text):
        end = match.end()
        if match.group().startswith("."):
            if match.end() == len(text) and not final and not match.group()[-1].isspace():
                continue  # "1." may become "1.5" with the next delta.
            word = re.search(r"([A-Za-z.]+)$", text[:match.start()])
            if word and (word.group(1).lower().strip(".") in ABBREVIATIONS or len(word.group(1)) == 1):
                continue
        chunk = text[start:end].strip()
        if len(chunk) >= min_chars:
            sentences.append(chunk)
            start = end
    rest = text[start:]
    if final and rest.strip():
        sentences.append(rest.strip())
        rest = ""
    return [piece for sentence in sentences for piece in speakable(sentence)], rest


def speakable(sentence: str, limit: int = TTS_MAX_CHARS) -> list[str]:
    """A sentence longer than one TTS request takes, in pieces that end at a space where one exists, so every
    word is spoken rather than the end cut off."""
    pieces = []
    while len(sentence) > limit:
        cut = sentence.rfind(" ", limit // 2, limit + 1)
        cut = cut if cut > 0 else limit
        pieces.append(sentence[:cut].strip())
        sentence = sentence[cut:].strip()
    return pieces + [sentence] if sentence else pieces


class Voice:
    """Per-turn speech output. Creates the turn's Reply and keeps timings (never content): milliseconds from the
    start of the turn to its first words on screen and its first audio, and how long speech-to-text took for a
    recording."""

    def __init__(self, send: Send, session: Session, sarvam, *, live: bool):
        self.send = send
        self.session = session
        self.sarvam = sarvam
        self.live = live
        self.speak = live and sarvam is not None
        # Hands-free duplex (app/duplex.py): stream raw PCM as Sarvam makes it, not one clip per sentence.
        self.duplex = self.speak and getattr(session, "duplex", False) and capable(sarvam)
        self.limit = asyncio.Semaphore(TTS_PARALLEL)
        self.started_at = time.monotonic()
        self.replies: list["Reply"] = []
        self.on_start = None  # Set by the agent: cancels a stale card before the first word.
        # Which model answered ({provider, model}), and the one it took over from ({from, reason}) if any.
        self.route: dict | None = None
        self.failover: dict | None = None
        self.times: dict[str, int] = {}  # The first time each mark was reached, in ms since the turn started.
        self.stt_ms: int | None = None

    @property
    def used(self) -> bool:
        return bool(self.replies)

    def reply(self) -> "Reply":
        reply = Reply(self)
        self.replies.append(reply)
        # Registered now, before any word is spoken: a barge-in during the model call, its tool
        # rounds, or a delayed reply can still cancel this reply (see Agent._run).
        self.session.reply = reply
        return reply

    async def say(self, text: str, lang: str) -> None:
        """A complete reply. Without the AI key it is one plain `assistant` event."""
        if not self.live:
            self.replies.append(Reply(self))
            await self.send(assistant_event(text, lang))
            return
        reply = self.reply()
        await reply.feed(text)
        await reply.finish()

    async def drain(self) -> None:
        for reply in self.replies:
            await reply.drain()

    async def abort(self) -> None:
        """The turn failed or was cancelled (an error, Reset, a disconnect): stop every reply's audio now."""
        for reply in self.replies:
            await reply.abort()

    def stats(self) -> dict | None:
        """The `ai_stats` event for the "What the AI sees" panel: who answered and how fast. Never content."""
        if self.route is None:
            return None
        event = {"type": "ai_stats", **self.route}
        if self.failover is not None:
            event["failover"] = self.failover
        for name in ("first_words", "first_audio"):
            if name in self.times:
                event[f"{name}_ms"] = self.times[name]
        if self.stt_ms is not None:
            event["stt_ms"] = self.stt_ms
        return event

    def mark(self, name: str) -> None:
        ms = int((time.monotonic() - self.started_at) * 1000)
        self.times.setdefault(name, ms)
        if timing_on():
            LOG.info("timing %s_ms=%d", name, ms)


class Reply:
    def __init__(self, voice: Voice):
        self.voice = voice
        self.id = secrets.token_hex(4)
        self.raw = ""
        self.shown = ""
        self.pending = ""
        self.lang: str | None = None
        self.started = self.finished = False
        self.interrupted = asyncio.Event()
        self.queue: asyncio.Queue | None = None
        self.sender: asyncio.Task | None = None
        self.tasks: list[asyncio.Task] = []
        self.jobs: list = []  # Queued model PortalJobs for this reply; skipped immediately on cancel if not started.
        self.chunks = 0
        self.duplex = voice.duplex
        self.spoken: list[tuple[str, int]] = []  # (sentence, ms of audio) as sent, for what the owner heard.
        self.audio_ms = 0
        self.play_start: float | None = None
        self.cleared_at: float | None = None
        self.heard_ms: int | None = None
        self.unconfirmed = False
        self.history_entry: dict | None = None
        self.played_event: asyncio.Event = asyncio.Event()

    @property
    def play_until(self) -> float:
        """When the browser runs out of this reply's audio, assuming it plays as it arrives (duplex only)."""
        return 0.0 if self.play_start is None else self.play_start + self.audio_ms / 1000

    def mark_cleared(self) -> None:
        if self.cleared_at is None:
            self.cleared_at = time.monotonic()

    def history_text(self, text: str) -> str:
        """What history keeps: the words heard, once the browser reported how much played."""
        if self.heard_ms == 0 or self.unconfirmed:
            return ""
        if self.heard_ms is None:
            return text
        if not self.spoken:
            return ""
        return heard_text(self.spoken, self.heard_ms)

    @property
    def session(self) -> Session:
        return self.voice.session

    async def start(self) -> None:
        if self.started:
            return
        self.started = True
        if self.voice.on_start is not None:
            await self.voice.on_start()
        self.session.reply = self
        self.session.note_sent("assistant")
        await self.voice.send({"type": "assistant_start", "id": self.id, "lang": self.session.lang})
        self.voice.mark("first_text")
        if self.voice.speak:
            self.queue = asyncio.Queue()
            self.sender = asyncio.create_task(self._send_audio())

    def separate(self) -> None:
        """A new message item continues the same bubble after a space."""
        if self.raw and not self.raw[-1].isspace():
            self.raw += " "

    async def feed(self, delta: str) -> None:
        if self.cancelled or self.finished or not delta:
            return
        await self.start()
        self.raw += delta
        await self._release(final=False)

    async def _release(self, *, final: bool) -> None:
        # mask_prefix(streaming=True) only grows as raw grows, so slicing by the shown length is safe.
        text = self.session.mask_prefix(self.raw, streaming=not final)
        new = text[len(self.shown):]
        if new:
            self.shown = text
            await self.voice.send({"type": "assistant_delta", "id": self.id, "text": new})
            if new.strip():  # The owner sees words now (masking can hold them back until the end).
                self.voice.mark("first_words")
        if (new or final) and self.queue is not None and not self.cancelled:
            self.pending += new
            sentences, self.pending = split_sentences(self.pending, final=final)
            for sentence in sentences:
                self._speak(sentence)

    def _speak(self, sentence: str) -> None:
        code = script_lang(sentence, self.session.lang)
        if code and self.lang is None:
            self.lang = code
        lang = code or self.lang or reply_lang(sentence, self.session.lang)
        if self.duplex:
            chunks: asyncio.Queue = asyncio.Queue()
            task = asyncio.create_task(self._tts_pcm(sentence, lang, chunks))
            # Always emit the end-of-sentence sentinel even if cancel() hits before the task runs.
            task.add_done_callback(lambda _task, q=chunks: q.put_nowait(None))
            self.tasks.append(task)
            self.queue.put_nowait((sentence, chunks, task))
            return
        task = asyncio.create_task(self._tts(sentence, lang))
        self.tasks.append(task)
        # The sentence rides with its task: if TTS fails for it, the sender can hand the browser that exact
        # sentence (already masked, as shown) to speak itself, in place, instead of leaving a silent gap.
        self.queue.put_nowait((task, sentence, lang))

    async def _tts_pcm(self, sentence: str, lang: str, chunks: asyncio.Queue) -> bool:
        try:
            async with self.voice.limit:
                if self.cancelled or "voice" in self.session.faults:
                    return False
                async for chunk in pcm_chunks(self.voice.sarvam, sentence, lang):
                    if self.cancelled:
                        return False
                    chunks.put_nowait(chunk)
            return not self.cancelled
        except (httpx.HTTPError, ValueError):
            LOG.info("tts_failed")
        except Exception as exc:  # A broken sentence must never stall the reply or the socket.
            LOG.error("tts_crashed %s", type(exc).__name__)
        return False

    async def _tts(self, sentence: str, lang: str) -> bytes | None:
        async with self.voice.limit:
            if self.cancelled or "voice" in self.session.faults:  # Switched off: the phone's own voice reads it.
                return None
            try:
                return await self.voice.sarvam.tts(sentence, lang, self.session.audio)
            except (httpx.HTTPError, ValueError):
                LOG.info("tts_failed")
            except Exception as exc:  # A broken sentence must never stall the reply or the socket.
                LOG.error("tts_crashed %s", type(exc).__name__)
            return None

    async def _send_pcm(self) -> None:
        try:
            while (item := await self.queue.get()) is not None:
                sentence, chunks, task = item
                before = self.audio_ms
                sent_all = True
                while (chunk := await chunks.get()) is not None:
                    if self.cancelled:
                        sent_all = False
                        continue
                    if self.chunks == 0:
                        self.voice.mark("first_audio")
                        self.play_start = time.monotonic()
                        self.session.last_spoken = self
                        self.session.spoken[self.id] = self
                        for old in list(self.session.spoken)[:-6]:
                            del self.session.spoken[old]
                    await self.voice.send({
                        "type": "live_out_audio", "id": self.id, "seq": self.chunks, "rate": PCM_RATE,
                        "b64": base64.b64encode(chunk).decode("ascii"),
                    })
                    self.chunks += 1
                    self.audio_ms += len(chunk) * 1000 // (PCM_RATE * 2)
                sent_ms = self.audio_ms - before
                synthesized = task.done() and not task.cancelled() and task.exception() is None and task.result() is True
                if sent_ms > 0:
                    text = sentence if (sent_all and not self.cancelled and synthesized) else ""
                    self.spoken.append((text, sent_ms))
        finally:
            await self.voice.send({"type": "live_out_done", "id": self.id})

    async def _send_audio(self) -> None:
        if self.duplex:
            await self._send_pcm()
            return
        seq = 0  # One slot per sentence, in order: a skipped slot is visible to the browser, never renumbered away.
        try:
            while (item := await self.queue.get()) is not None:
                task, sentence, lang = item
                await asyncio.wait({task})
                audio = None if task.cancelled() else task.result()
                if not self.cancelled:
                    if audio:
                        if self.chunks == 0:
                            self.voice.mark("first_audio")
                        await self.voice.send({
                            "type": "audio_chunk", "id": self.id, "seq": seq, "text": sentence, "lang": lang,
                            "b64": base64.b64encode(audio).decode("ascii"), "mime": TTS_MIME[self.session.audio],
                        })
                        self.chunks += 1
                    elif not task.cancelled():
                        # TTS failed for this sentence only. Say so in its place, with its exact text, so the
                        # browser speaks just that sentence (or shows a notice) between its neighbours: no
                        # silent gap, and no whole-reply repeat. A cancelled reply emits nothing here.
                        await self.voice.send({
                            "type": "audio_fallback", "id": self.id, "seq": seq, "text": sentence, "lang": lang,
                        })
                seq += 1
        finally:
            await self.voice.send({"type": "audio_end", "id": self.id})

    async def finish(self) -> tuple[str, str]:
        """Release the rest, send the final `assistant` event, and return (text, lang)."""
        await self.start()
        if not self.finished:
            self.finished = True
            # An interrupted stream can end inside a secure number. Keep only what was safe to show;
            # never flush its unresolved suffix into the bubble or the next turn's history.
            if not self.cancelled:
                await self._release(final=True)
            text = self.shown.strip()
            self.lang = self.lang or reply_lang(text, self.session.lang)
            event = assistant_event(text, self.lang, reply_id=self.id)
            if self.queue is not None:
                event["audio"] = "live" if self.duplex else "stream"
                self.queue.put_nowait(None)
            await self.voice.send(event)
            self.voice.mark("final_text")
        return self.shown.strip(), self.lang

    @property
    def cancelled(self) -> bool:
        return self.interrupted.is_set()

    def track_job(self, job) -> None:
        self.jobs.append(job)

    def cancel(self) -> None:
        """The owner spoke or pressed the mic: stop the text stream and any audio not yet sent."""
        if self.cancelled:
            return
        self.interrupted.set()
        for job in self.jobs:
            if job.queued and not job.started:
                job.skip()
        for task in self.tasks:
            task.cancel()

    async def drain(self) -> None:
        if self.sender is not None:
            await self.sender
            self.voice.mark("audio_end")
        if self.session.reply is self:
            self.session.reply = None

    async def abort(self) -> None:
        """Cancel the speech and the audio sender; the sender still tells the browser audio_end."""
        self.cancel()
        if self.sender is not None and not self.sender.done():
            self.sender.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await self.sender
        await asyncio.gather(*self.tasks, return_exceptions=True)
        if self.session.reply is self:
            self.session.reply = None


# ------------------------------------------------------------------------------------------------------------
# Hands-free mode: the browser streams 16 kHz PCM, this relays it to Sarvam realtime speech-to-text. Sarvam's
# VAD finds where the owner starts and stops. Partial transcripts show live in the owner's bubble, and the first
# one cuts off a reply that is still talking (barge-in). Each final transcript becomes an ordinary owner turn.
# Audio is never forwarded while the secure box is open, and neither audio nor transcripts are logged or kept.

REALTIME = "wss://api.sarvam.ai/speech-to-text-realtime/ws"
SAMPLE_RATE = 16000
# Sarvam caps one frame at 500 ms (16,000 bytes); the browser sends about 100 ms at a time.
MAX_FRAME_B64 = 16000 * 4 // 3 + 4
PING_EVERY = 20.0  # Sarvam closes a socket that hears nothing for 60 s.
REPEAT_WINDOW = 6.0  # Seconds within which a repeated final during the same turn is a duplicate.
SAME_SPEECH_WINDOW = 15.0  # Seconds within which a repeated final with no new vad.speech_start is a duplicate.
# vad.speech_start can reach us well after the owner began talking, and it says nothing about which audio it
# was. So the possible starts are found in the audio itself: every loud frame after at least QUIET_GAP of quiet,
# since the utterance the last final transcript was for stopped. Loudness can place a sound but not say which sound the transcript is, so a
# "yes" goes with a card only if every possible start began under that same card, shown for MIN_REACTION before.
# Otherwise (starts under different cards, speech with no quiet before it, or audio too quiet to tell) the
# utterance carries no card: a spoken yes confirms nothing, and the card is read back again for a tap or a fresh
# yes. Only each frame's loudness is kept, for ONSET_HISTORY seconds and ONSET_FRAMES frames, never the audio.
QUIET_GAP = 0.4
MIN_REACTION = 0.3
ONSET_HISTORY = 20.0
ONSET_FRAMES = 1000  # About 100 s of the browser's 100 ms frames: a cap however small the frames are.
LOUD_MIN = 300.0  # RMS of 16-bit PCM below which a frame is never speech.
LOUD_OVER_FLOOR = 4.0  # And speech is this many times louder than the quiet floor of the recent audio.
FINAL_WORD = re.compile(r"[\w\u0900-\u0DFF]+")


def _final_key(text: str) -> str:
    return " ".join(FINAL_WORD.findall(text.casefold()))


def live_enabled() -> bool:
    return os.getenv("LIVE_MODE", "1").strip() != "0"


def live_silence_ms() -> int:
    """The silence that ends a hands-free utterance (Sarvam's VAD silence_duration_ms)."""
    return int(os.getenv("LIVE_SILENCE_MS", "").strip() or 1200)


def realtime_params(lang_lock: str | None, keyterms: list[str]) -> dict:
    params = {
        "language_code": sarvam_lang(lang_lock) if lang_lock else "auto",
        "model": "saaras:v4",
        "mode": "codemix",
        "stream_type": "fast",
        "encoding": "linear16",
        "sample_rate": SAMPLE_RATE,
        "silence_duration_ms": live_silence_ms(),
    }
    if keyterms:
        params["keyterms"] = json.dumps(keyterms, ensure_ascii=False)
    return params


class SarvamRealtime:
    """One realtime STT socket: send(event dict), async-iterate events, close()."""

    def __init__(self, socket):
        self.socket = socket

    @classmethod
    async def open(cls, headers: dict, params: dict) -> "SarvamRealtime":
        from websockets.asyncio.client import connect

        socket = await connect(
            f"{REALTIME}?{urlencode(params)}", additional_headers=headers, open_timeout=10, max_size=2**20,
        )
        return cls(socket)

    async def send(self, event: dict) -> None:
        await self.socket.send(json.dumps(event))

    async def events(self):
        async for raw in self.socket:
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            if isinstance(event, dict):
                yield event

    async def close(self) -> None:
        await self.socket.close()


async def close_connection(conn) -> None:
    """Ends the stream, then closes it, a bounded wait for each. The close is tried even if the end fails."""
    for step in (lambda: conn.send({"event": "end"}), conn.close):
        try:
            await asyncio.wait_for(step(), 2)
        except Exception:
            pass


class Listener:
    """Per-socket hands-free listening. `submit` queues a finished utterance as an owner turn."""

    def __init__(self, session: Session, send: Send, submit, sarvam):
        self.session = session
        self.send = send
        self.submit = submit
        self.sarvam = sarvam
        self.conn = None
        self.reader: asyncio.Task | None = None
        self.restart: asyncio.Task | None = None
        self.utterance: str | None = None
        self.last_sent = 0.0
        # The read-back card the browser showed with the latest audio, and the one showing when this
        # utterance began: a spoken yes confirms only that card.
        self.frame_card: str | None = None
        self.heard = 0.0  # Seconds of audio the browser has sent, a clock that runs at the speaker's pace.
        self.frames: deque[tuple[float, float, str | None, float]] = deque(maxlen=ONSET_FRAMES)  # (start, s, card, RMS)
        # Where the utterance the last final transcript ended stopped, on the audio clock: later sounds may be the
        # next utterance's, even ones from before that final arrived.
        self.since = 0.0
        self.vad_silence_ms = live_silence_ms()  # The VAD silence the open connection uses (duplex is shorter).
        self.card: str | None = None
        self.heard_from = False  # The card above was taken when this utterance began (it may be None).
        self.starting = False
        self.opened_lang: str | None = None  # Recognition language the open connection was started with.
        self.saw_speech = False  # True once vad.speech_start fires after the previous final transcript.
        self.last_final: tuple[str, float, str | None, int] = ("", 0.0, None, -1)  # (key, time, card, history_len)
        self.floor: Floor | None = None  # Set while hands-free runs in duplex mode (app/duplex.py).

    @property
    def on(self) -> bool:
        return self.conn is not None

    def _recognition_lang(self) -> str:
        """The language_code the next connection would use: the owner's requested language, else auto-detect."""
        return sarvam_lang(self.session.lang_lock) if self.session.lang_lock else "auto"

    async def start(self) -> None:
        if self.on:
            await self.send({"type": "live_state", "on": True})
            return
        if self.starting:
            return
        connect = getattr(self.sarvam, "realtime", None)
        self.starting = True
        try:
            while True:
                reason = "demo" if self.session.demo else "off" if connect is None or not live_enabled() else ""
                if not reason and "voice" in self.session.faults:
                    reason = "unavailable"  # The voice test switch: press-to-talk uses the browser's own speech.
                if reason:
                    await self.send({"type": "live_state", "on": False, "reason": reason})
                    return
                params = realtime_params(self.session.lang_lock, self.session.keyterms())
                duplex = duplex_enabled() and capable(self.sarvam)
                if duplex:
                    params["silence_duration_ms"] = silence_ms()
                self.vad_silence_ms = params["silence_duration_ms"]
                try:
                    conn = await asyncio.wait_for(connect(params), 12)
                except Exception as exc:  # Any failure falls back to press-to-talk; log the type only.
                    LOG.info("live_failed %s", type(exc).__name__)
                    await self.send({"type": "live_state", "on": False, "reason": "unavailable"})
                    return
                if params["language_code"] == self._recognition_lang():
                    break
                # The requested language changed while connecting: close this connection unused and retry
                # with the new one, so no speech is ever recognised in the old language.
                await asyncio.shield(close_connection(conn))
        finally:
            self.starting = False
        self.conn = conn
        self.session.duplex = duplex
        self.floor = Floor(self) if duplex else None
        self.opened_lang = params["language_code"]
        self.session.on_language_change = self.language_changed
        self.last_sent = time.monotonic()
        self.reader = asyncio.create_task(self._read(self.conn))
        await self.send({"type": "live_state", "on": True})

    async def audio(self, b64, card=None) -> float:
        """One frame of the owner's microphone. Returns the seconds of speech-to-text it used."""
        if not self.on:
            return 0.0
        if self.opened_lang != self._recognition_lang():
            self.language_changed()  # Never forward speech to a connection in the old language.
            return 0.0
        self.frame_card = card if isinstance(card, str) and card else None
        seconds = self._note(b64)
        now = time.monotonic()
        if self.session.secure_open:  # Never send speech to STT while a secure number is being typed.
            if now - self.last_sent > PING_EVERY:
                await self._forward({"event": "ping"})
                self.last_sent = now
            return 0.0
        if not isinstance(b64, str) or not b64 or len(b64) > MAX_FRAME_B64:
            return 0.0
        if not seconds:
            return 0.0  # Not audio this server can read, so not audio it can count either.
        await self._forward({"event": "audio_input", "audio": b64})
        self.last_sent = now
        return seconds

    def _note(self, b64) -> float:
        """Keep this frame's place on the audio clock, its card and its loudness; drop the frames too old to
        matter. Decoded only to measure it. Returns its length in seconds."""
        if not isinstance(b64, str) or not b64 or len(b64) > MAX_FRAME_B64:
            return 0.0
        try:
            pcm = base64.b64decode(b64, validate=True)
        except ValueError:
            return 0.0
        samples = array("h", pcm[: len(pcm) // 2 * 2])
        if not samples:
            return 0.0  # Not even one sample: no audio to place.
        if sys.byteorder == "big":
            samples.byteswap()  # The browser sends little-endian PCM.
        seconds = len(samples) / SAMPLE_RATE
        rms = math.sqrt(sum(v * v for v in samples) / len(samples))
        self.frames.append((self.heard, seconds, self.frame_card, rms))
        self.heard += seconds
        while self.frames and self.frames[0][0] < self.heard - ONSET_HISTORY:
            self.frames.popleft()
        return seconds

    def start_card(self) -> str | None:
        """The card this utterance answers: the one every possible start since the last final began under, if
        it had been showing for MIN_REACTION then. None when that can't be told."""
        frames = list(self.frames)
        if not frames:
            return None
        loud = self._loud(frames)
        quiet, heard_speech, starts = 0.0, False, []
        for index, (begun, seconds, _, rms) in enumerate(frames):
            if begun < self.since:
                continue
            if rms < loud:
                quiet += seconds
                continue
            if quiet >= QUIET_GAP:
                starts.append(index)
            elif not heard_speech:
                return None  # Speech from the start of the recent audio, no quiet before it: can't be placed.
            heard_speech, quiet = True, 0.0
        cards = {self._card_at(frames, index) for index in starts}
        return cards.pop() if len(cards) == 1 else None

    @staticmethod
    def _loud(frames: list) -> float:
        levels = sorted(rms for *_, rms in frames)
        return max(LOUD_MIN, LOUD_OVER_FLOOR * levels[len(levels) // 10])

    def _ended(self) -> float:
        """Where the utterance a final transcript is for stopped: the start of the first quiet run nearly as long
        as the VAD's own silence, after its first loud frame since the last boundary. The final can arrive after
        the next utterance began, so that boundary, not the final's arrival, is where the next one may start. If
        it can't be found, the old boundary stays: more possible starts, so fewer cards tied."""
        frames = [frame for frame in self.frames if frame[0] >= self.since]
        if not frames:
            return self.since
        loud, needed = self._loud(list(self.frames)), 0.8 * self.vad_silence_ms / 1000
        heard_speech, quiet, quiet_from = False, 0.0, None
        for begun, seconds, _, rms in frames:
            if rms >= loud:
                heard_speech, quiet, quiet_from = True, 0.0, None
            elif heard_speech:
                quiet_from = begun if quiet_from is None else quiet_from
                quiet += seconds
                if quiet >= needed:
                    return quiet_from
        return self.since

    @staticmethod
    def _card_at(frames: list, index: int) -> str | None:
        """The card on screen at frames[index], if it had been showing for MIN_REACTION before it."""
        start, _, card, _ = frames[index]
        if card is None:
            return None
        shown = start
        for begun, _, other, _ in reversed(frames[:index]):
            if other != card:
                break
            shown = begun
        return card if start - shown >= MIN_REACTION else None

    async def _forward(self, event: dict) -> None:
        conn = self.conn
        try:
            await conn.send(event)
        except Exception as exc:
            LOG.info("live_send_failed %s", type(exc).__name__)
            if self.conn is conn:  # A late failure of the old stream must not stop its replacement.
                await self.stop(reason="ended")

    def _schedule_restart(self) -> None:
        if self.restart is None or self.restart.done():
            self.restart = asyncio.create_task(self._restart())

    def destination_changed(self) -> None:
        """The portal destination changed. Sarvam may still hold speech meant for the old form (even audio it
        has not reported yet), so a fresh connection replaces the one that heard it."""
        if self.conn is not None:
            self._schedule_restart()

    def language_changed(self) -> None:
        """The requested recognition language may have changed (the picker clears it, an explicit request
        sets it). Sarvam fixes language_code at connect time, so an active connection in the old language is
        replaced; an idle or stopped listener starts nothing, and its next start() uses the new language."""
        if self.starting or self.conn is None or self.opened_lang == self._recognition_lang():
            return
        self._schedule_restart()

    async def _restart(self) -> None:
        await self.stop(notify=False)
        await self.start()
        if self.restart is asyncio.current_task():
            self.restart = None
            self.language_changed()  # A change that landed while start() was sending is not lost.

    async def stop(self, *, reason: str = "stopped", notify: bool = True) -> None:
        if self.restart is not None and self.restart is not asyncio.current_task():
            self.restart.cancel()  # A Reset or a closed socket: no reconnect after it.
        conn, self.conn = self.conn, None
        self.opened_lang = None
        self.session.on_language_change = None
        self.frame_card = self.card = None
        self.heard_from = False
        reader, self.reader = self.reader, None
        if reader is not None and reader is not asyncio.current_task():
            reader.cancel()  # Before the close below: nothing the old connection sends meanwhile is read.
        if conn is not None:  # Shielded: a Reset that cancels a reconnect mid-close still lets this one finish.
            await asyncio.shield(close_connection(conn))
        if self.utterance is not None:
            await self._drop()
        if self.floor is not None:
            await self.floor.stop()
        self.floor, self.session.duplex = None, False
        self.saw_speech = False
        self.last_final = ("", 0.0, None, -1)
        if conn is not None and notify:
            await self.send({"type": "live_state", "on": False, "reason": reason})

    async def _drop(self) -> None:
        utterance, self.utterance = self.utterance, None
        if utterance is not None:
            await self.send({"type": "live_partial", "id": utterance, "text": "", "done": True})

    async def _read(self, conn) -> None:
        try:
            async for event in conn.events():
                if self.conn is not conn:
                    return
                await self._event(event)
                if event.get("event") == "error" and event.get("is_fatal"):
                    LOG.info("live_error %s", str(event.get("code", ""))[:40])
                    break
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOG.info("live_closed %s", type(exc).__name__)
        if self.conn is conn:
            await self.stop(reason="ended")

    async def _event(self, event: dict) -> None:
        if self.opened_lang is not None and self.opened_lang != self._recognition_lang():
            return  # Heard in the old language: a fresh connection replaces this one, so drop it.
        kind = event.get("event")
        if kind == "vad.speech_start":
            self.card, self.heard_from = self.start_card(), True
            self.saw_speech = True
            if self.floor is not None:
                await self.floor.speech_start()
            if timing_on():
                LOG.info("timing live_vad event=speech_start")
            await self.send({"type": "live_speech", "on": True})
        elif kind == "vad.speech_end":
            if self.floor is not None:
                await self.floor.speech_end()
            if timing_on():
                LOG.info("timing live_vad event=speech_end")
            await self.send({"type": "live_speech", "on": False})
        elif kind == "transcript.partial":
            text = mask_ids(self.session.mask_vault(str(event.get("text") or ""))).strip()
            if not text:
                return
            if self.utterance is None:
                self.utterance = f"live-{secrets.token_hex(4)}"
                if not self.heard_from:
                    self.card, self.heard_from = self.start_card(), True
            # The owner is talking: stop the reply still being spoken (barge-in). In duplex mode a
            # backchannel only lowers the volume (app/duplex.py).
            if self.floor is not None:
                await self.floor.partial(text)
            elif self.session.reply is not None:
                self.session.reply.cancel()
            await self.send({"type": "live_partial", "id": self.utterance, "text": text})
        elif kind == "transcript.final":
            text = str(event.get("text") or "").strip()
            utterance = self.utterance or f"live-{secrets.token_hex(4)}"
            # A card that showed up after the owner began talking was not what their "yes" answered.
            card = self.card if self.heard_from else self.start_card()
            had_speech = self.saw_speech
            self.card, self.heard_from, self.saw_speech = None, False, False
            self.utterance = None
            if not text:
                if self.floor is not None:
                    await self.floor.dismiss(utterance, "")
                await self.send({"type": "live_partial", "id": utterance, "text": "", "done": True})
                return
            # Drop a duplicate final from the same utterance: either no new vad.speech_start arrived,
            # or the assistant has not finished replying to the previous final yet (phantom VAD bounce).
            # A new utterance after an assistant reply (or on a new card) always passes through.
            key, now, turns = _final_key(text), time.monotonic(), len(self.session.history)
            prev_key, prev_at, prev_card, prev_turns = self.last_final
            gap = now - prev_at
            same_turn = turns == prev_turns
            repeat = bool(key) and key == prev_key and card == prev_card and (
                (not had_speech and gap < SAME_SPEECH_WINDOW) or (same_turn and gap < REPEAT_WINDOW)
            )
            if timing_on():  # Length, gap and flags only, never the words.
                LOG.info(
                    "timing live_final chars=%d gap_s=%.1f had_speech=%s same_turn=%s repeat=%s",
                    len(text), gap, had_speech, same_turn, repeat,
                )
            self.last_final = (key, now, card, turns)
            if repeat:
                if self.floor is not None:
                    await self.floor.dismiss(utterance, "")
                await self.send({"type": "live_partial", "id": utterance, "text": "", "done": True})
                return
            # Only a final that is used ends an utterance: an empty or dropped one is no proof that the sound
            # after the last used one is over, and moving on could hide the start of the next utterance.
            self.since = self._ended()
            language = event.get("language")
            language = language if isinstance(language, str) else ""
            if self.floor is not None:
                if not await self.floor.final(text, card, language, utterance):
                    if self.floor.hold is None:  # A backchannel: no turn, drop its bubble.
                        await self.send({"type": "live_partial", "id": utterance, "text": "", "done": True})
                    return
                text, card = self.floor.text_out, self.floor.card_out
            elif self.session.reply is not None:
                self.session.reply.cancel()
            await self.submit_live(utterance, text, card, language)

    async def submit_live(self, utterance: str, text: str, card: str | None, language: str) -> None:
        if self.floor is not None:
            await self.floor.wait_played()
        if self.floor is not None:
            self.floor.submitted(text)
        await self.submit({"type": "live_text", "id": utterance, "text": text, "card": card, "language_code": language})

    def played(self, reply_id, ms) -> None:
        """The browser cut a reply after `ms` of audio: history keeps only the words heard."""
        reply = self.session.spoken.get(reply_id) if isinstance(reply_id, str) else None
        if reply is None or not isinstance(ms, (int, float)) or ms < 0:
            return
        reply.heard_ms = int(ms)
        reply.unconfirmed = False
        reply.played_event.set()
        trim_history(reply)
