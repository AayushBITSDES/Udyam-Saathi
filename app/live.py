"""Hands-free mode: the browser streams 16 kHz PCM, this relays it to Sarvam realtime speech-to-text.

Sarvam's VAD finds where the owner starts and stops. Partial transcripts show live in the owner's
bubble, and the first one cuts off a reply that is still talking (barge-in). Each final transcript
becomes an ordinary owner turn. Audio is never forwarded while the secure box is open, and neither
audio nor transcripts are logged or kept.
"""

import asyncio
import json
import logging
import os
import secrets
import time
from urllib.parse import urlencode

from .sarvam import sarvam_lang
from .session import Send, Session

LOG = logging.getLogger(__name__)
REALTIME = "wss://api.sarvam.ai/speech-to-text-realtime/ws"
SAMPLE_RATE = 16000
# Sarvam caps one frame at 500 ms (16,000 bytes); the browser sends about 100 ms at a time.
MAX_FRAME_B64 = 16000 * 4 // 3 + 4
PING_EVERY = 20.0  # Sarvam closes a socket that hears nothing for 60 s.


def live_enabled() -> bool:
    return os.getenv("LIVE_MODE", "1").strip() != "0"


def realtime_params(lang_lock: str | None, keyterms: list[str]) -> dict:
    params = {
        "language_code": sarvam_lang(lang_lock) if lang_lock else "auto",
        "model": "saaras:v4",
        "mode": "codemix",
        "stream_type": "fast",
        "encoding": "linear16",
        "sample_rate": SAMPLE_RATE,
        "silence_duration_ms": int(os.getenv("LIVE_SILENCE_MS", "").strip() or 800),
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


class Listener:
    """Per-socket hands-free listening. `submit` queues a finished utterance as an owner turn."""

    def __init__(self, session: Session, send: Send, submit, sarvam):
        self.session = session
        self.send = send
        self.submit = submit
        self.sarvam = sarvam
        self.conn = None
        self.reader: asyncio.Task | None = None
        self.utterance: str | None = None
        self.last_sent = 0.0

    @property
    def on(self) -> bool:
        return self.conn is not None

    async def start(self) -> None:
        if self.on:
            await self.send({"type": "live_state", "on": True})
            return
        connect = getattr(self.sarvam, "realtime", None)
        reason = "demo" if self.session.demo else "off" if connect is None or not live_enabled() else ""
        if reason:
            await self.send({"type": "live_state", "on": False, "reason": reason})
            return
        try:
            params = realtime_params(self.session.lang_lock, self.session.keyterms())
            self.conn = await asyncio.wait_for(connect(params), 12)
        except Exception as exc:  # Any failure falls back to press-to-talk; log the type only.
            LOG.info("live_failed %s", type(exc).__name__)
            await self.send({"type": "live_state", "on": False, "reason": "unavailable"})
            return
        self.last_sent = time.monotonic()
        self.reader = asyncio.create_task(self._read(self.conn))
        await self.send({"type": "live_state", "on": True})

    async def audio(self, b64) -> None:
        if not self.on:
            return
        now = time.monotonic()
        if self.session.secure_open:  # Never send speech to STT while a secure number is being typed.
            if now - self.last_sent > PING_EVERY:
                await self._forward({"event": "ping"})
                self.last_sent = now
            return
        if not isinstance(b64, str) or not b64 or len(b64) > MAX_FRAME_B64:
            return
        await self._forward({"event": "audio_input", "audio": b64})
        self.last_sent = now

    async def _forward(self, event: dict) -> None:
        try:
            await self.conn.send(event)
        except Exception as exc:
            LOG.info("live_send_failed %s", type(exc).__name__)
            await self.stop(reason="ended")

    async def stop(self, *, reason: str = "stopped", notify: bool = True) -> None:
        conn, self.conn = self.conn, None
        reader, self.reader = self.reader, None
        if conn is not None:
            try:
                await asyncio.wait_for(conn.send({"event": "end"}), 2)
                await asyncio.wait_for(conn.close(), 2)
            except Exception:
                pass
        if reader is not None and reader is not asyncio.current_task():
            reader.cancel()
        if self.utterance is not None:
            await self._drop()
        if conn is not None and notify:
            await self.send({"type": "live_state", "on": False, "reason": reason})

    async def _drop(self) -> None:
        utterance, self.utterance = self.utterance, None
        if utterance is not None:
            await self.send({"type": "live_partial", "id": utterance, "text": "", "done": True})

    async def _read(self, conn) -> None:
        try:
            async for event in conn.events():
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
        kind = event.get("event")
        if kind == "vad.speech_start":
            await self.send({"type": "live_speech", "on": True})
        elif kind == "vad.speech_end":
            await self.send({"type": "live_speech", "on": False})
        elif kind == "transcript.partial":
            text = self.session.mask_vault(str(event.get("text") or "")).strip()
            if not text:
                return
            if self.utterance is None:
                self.utterance = f"live-{secrets.token_hex(4)}"
            # The owner is talking: stop the reply still being spoken (barge-in).
            if self.session.reply is not None:
                self.session.reply.cancel()
            await self.send({"type": "live_partial", "id": self.utterance, "text": text})
        elif kind == "transcript.final":
            text = str(event.get("text") or "").strip()
            utterance = self.utterance or f"live-{secrets.token_hex(4)}"
            self.utterance = None
            if not text:
                await self.send({"type": "live_partial", "id": utterance, "text": "", "done": True})
                return
            if self.session.reply is not None:
                self.session.reply.cancel()
            language = event.get("language")
            await self.submit({
                "type": "live_text", "id": utterance, "text": text,
                "language_code": language if isinstance(language, str) else "",
            })
