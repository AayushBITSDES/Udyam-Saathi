"""Streamed replies: text deltas to the bubble, each sentence to Sarvam TTS, audio chunks in order.

Events for one reply (SPEC.md): assistant_start, assistant_delta*, audio_chunk*, assistant (final,
always sent), audio_end. Without the AI key the reply is a single `assistant` event, as before.
"""

import asyncio
import base64
import logging
import os
import re
import secrets
import time

import httpx

from .language import reply_lang, script_lang
from .session import Send, Session, assistant_event

LOG = logging.getLogger(__name__)
MIN_SENTENCE = 20
# Held back while a secure value is in the vault, so a value split across deltas is masked whole.
MASK_WINDOW = 64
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
    return sentences, rest


class Voice:
    """Per-turn speech output. Creates the turn's Reply and keeps timings (never content)."""

    def __init__(self, send: Send, session: Session, sarvam, *, live: bool):
        self.send = send
        self.session = session
        self.sarvam = sarvam
        self.live = live
        self.speak = live and sarvam is not None
        self.limit = asyncio.Semaphore(TTS_PARALLEL)
        self.started_at = time.monotonic()
        self.replies: list["Reply"] = []
        self.on_start = None  # Set by the agent: cancels a stale card before the first word.

    @property
    def used(self) -> bool:
        return bool(self.replies)

    def reply(self) -> "Reply":
        reply = Reply(self)
        self.replies.append(reply)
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

    def mark(self, name: str) -> None:
        if timing_on():
            LOG.info("timing %s_ms=%d", name, (time.monotonic() - self.started_at) * 1000)


class Reply:
    def __init__(self, voice: Voice):
        self.voice = voice
        self.id = secrets.token_hex(4)
        self.raw = ""
        self.shown = ""
        self.pending = ""
        self.lang: str | None = None
        self.started = self.finished = self.cancelled = False
        self.queue: asyncio.Queue | None = None
        self.sender: asyncio.Task | None = None
        self.tasks: list[asyncio.Task] = []
        self.chunks = 0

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
        text = self.session.mask_prefix(self.raw, None if final else MASK_WINDOW)
        new = text[len(self.shown):]
        if new:
            self.shown = text
            await self.voice.send({"type": "assistant_delta", "id": self.id, "text": new})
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
        task = asyncio.create_task(self._tts(sentence, lang))
        self.tasks.append(task)
        self.queue.put_nowait(task)

    async def _tts(self, sentence: str, lang: str) -> bytes | None:
        async with self.voice.limit:
            if self.cancelled:
                return None
            try:
                return await self.voice.sarvam.tts(sentence, lang)
            except (httpx.HTTPError, ValueError):
                LOG.info("tts_failed")
            except Exception as exc:  # A broken sentence must never stall the reply or the socket.
                LOG.error("tts_crashed %s", type(exc).__name__)
            return None

    async def _send_audio(self) -> None:
        try:
            while (task := await self.queue.get()) is not None:
                await asyncio.wait({task})
                audio = None if task.cancelled() else task.result()
                if audio and not self.cancelled:
                    if self.chunks == 0:
                        self.voice.mark("first_audio")
                    await self.voice.send({
                        "type": "audio_chunk", "id": self.id, "seq": self.chunks,
                        "b64": base64.b64encode(audio).decode("ascii"), "mime": "audio/mpeg",
                    })
                    self.chunks += 1
        finally:
            await self.voice.send({"type": "audio_end", "id": self.id})

    async def finish(self) -> tuple[str, str]:
        """Release the rest, send the final `assistant` event, and return (text, lang)."""
        await self.start()
        if not self.finished:
            self.finished = True
            await self._release(final=True)
            text = self.shown.strip()
            self.lang = self.lang or reply_lang(text, self.session.lang)
            event = assistant_event(text, self.lang, reply_id=self.id)
            if self.queue is not None:
                event["audio"] = "stream"
                self.queue.put_nowait(None)
            await self.voice.send(event)
            self.voice.mark("final_text")
        return self.shown.strip(), self.lang

    def cancel(self) -> None:
        """The owner spoke or pressed the mic: stop the text stream and any audio not yet sent."""
        if self.cancelled:
            return
        self.cancelled = True
        for task in self.tasks:
            task.cancel()

    async def drain(self) -> None:
        if self.sender is not None:
            await self.sender
            self.voice.mark("audio_end")
        if self.session.reply is self:
            self.session.reply = None
