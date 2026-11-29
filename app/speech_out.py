"""Send the reply text at once, then its audio when Sarvam has it ready."""

import base64
import logging
import secrets

import httpx

from .session import Send, assistant_event

LOG = logging.getLogger(__name__)


class ReplyVoice:
    """Text first: the bubble shows immediately and the audio follows as `assistant_audio`.

    Without Sarvam (or without the AI key) the browser speaks the text itself, so the event carries
    no audio promise and nothing follows.
    """

    def __init__(self, send: Send, sarvam, speak: bool):
        self.send = send
        self.sarvam = sarvam
        self.speak = speak and sarvam is not None
        self.queued: list[tuple[str, str, str]] = []
        self.sent = False

    async def text(self, reply: str, lang: str) -> None:
        self.sent = True
        reply_id = secrets.token_hex(4)
        event = assistant_event(reply, lang, None, reply_id=reply_id)
        if self.speak:
            event["audio"] = "pending"
            self.queued.append((reply_id, reply, lang))
        await self.send(event)

    async def audio(self) -> None:
        """Synthesize every queued reply. Always answers a pending promise, with null on failure."""
        while self.queued:
            reply_id, reply, lang = self.queued.pop(0)
            b64 = None
            try:
                if audio := await self.sarvam.tts(reply, lang):
                    b64 = base64.b64encode(audio).decode("ascii")
            except (httpx.HTTPError, ValueError):
                LOG.info("tts_failed")
            await self.send({"type": "assistant_audio", "id": reply_id, "b64": b64, "mime": "audio/mpeg"})
