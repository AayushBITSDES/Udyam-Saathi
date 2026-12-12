"""The per-socket turn queue also bounds queued document/audio bytes (F017), not just message count."""

import asyncio
import base64
from threading import Event

import pytest

from app import main
from app.main import QUEUE_MAX_MEDIA_BYTES, TurnQueue, UploadTooLarge, media_message_bytes
from tests.conftest import ScriptedSpeech, make_agent, say, send_turn


def upload(size, *, message_type="document", message_id=None):
    message = {
        "type": message_type,
        "b64": base64.b64encode(b"x" * size).decode(),
        "mime": "image/png" if message_type == "document" else "audio/webm",
    }
    if message_id is not None:
        message["id"] = message_id
    return message


def read_until(socket, done):
    events = []
    for _ in range(100):
        event = socket.receive_json()
        events.append(event)
        if done(events):
            return events
    raise AssertionError(f"events never arrived: {events!r}")


class BlockingSpeech(ScriptedSpeech):
    """OCR blocks on the first photo only, so the rest genuinely sit in the turn queue.

    The block is an asyncio event, not a thread wait, so cancelling the worker (Reset) frees it at once.
    """

    def __init__(self):
        super().__init__(fields={})
        self.entered = Event()
        self._loop = None
        self._released = None
        self.calls = 0

    async def ocr(self, image, mime, kind):
        self.calls += 1
        if self.calls == 1:
            self._loop = asyncio.get_running_loop()
            self._released = asyncio.Event()
            self.entered.set()
            await self._released.wait()
        return {}

    def release(self):
        if self._released is not None:
            try:
                self._loop.call_soon_threadsafe(self._released.set)
            except RuntimeError:  # The test socket has already closed.
                pass


def test_byte_budget_binds_before_the_message_count_and_releases_on_dequeue():
    async def go():
        queue = TurnQueue(max_messages=8, max_media_bytes=24)
        queue.put_nowait(upload(12, message_id="one"))
        queue.put_nowait(upload(12, message_id="two"))
        assert queue.qsize() == 2 and queue.media_bytes == 24

        with pytest.raises(asyncio.QueueFull):  # Bytes full, though only 2 of 8 message slots are used.
            queue.put_nowait(upload(12, message_id="three"))
        assert queue.qsize() == 2 and queue.media_bytes == 24  # A refused upload charges nothing.

        assert (await queue.get())["id"] == "one"
        assert queue.media_bytes == 12  # Dequeue released the first upload's bytes.

        queue.put_nowait(upload(12, message_id="three"))  # Recovery: it fits now.
        assert queue.media_bytes == 24

    asyncio.run(go())


def test_a_single_upload_that_fits_the_budget_is_never_turned_away_for_size():
    # The browser sends photos up to 1.4 MB as they are, so one allowed photo always fits an empty queue.
    assert QUEUE_MAX_MEDIA_BYTES >= 1_400_000
    queue = TurnQueue(max_media_bytes=24)
    queue.put_nowait(upload(24, message_type="audio"))  # Exactly the budget, audio counted like a document.
    assert queue.media_bytes == 24

    empty = TurnQueue(max_media_bytes=24)
    with pytest.raises(UploadTooLarge):
        empty.put_nowait(upload(27))  # Bigger than the whole budget: waiting can never make it fit.
    assert empty.qsize() == 0 and empty.media_bytes == 0
    assert issubclass(UploadTooLarge, asyncio.QueueFull)  # Existing queue-full handling still catches it.


def test_non_media_messages_are_not_charged_and_malformed_b64_is_counted_without_decoding():
    assert media_message_bytes({"type": "document", "b64": "!!!"}) == 3  # Length only; decoding would fail.
    assert media_message_bytes({"type": "user_text", "b64": "AAAA"}) == 0
    assert media_message_bytes({"type": "portal_reopen"}) == 0
    assert media_message_bytes({"type": "document"}) == 0
    assert media_message_bytes({"type": "document", "b64": None}) == 0
    assert media_message_bytes({"type": "audio", "b64": 12345}) == 0
    assert media_message_bytes({"type": "audio", "b64": ""}) == 0

    async def go():
        queue = TurnQueue(max_media_bytes=6)
        with pytest.raises(UploadTooLarge):  # Oversize by length alone: refused before enqueue, never decoded.
            queue.put_nowait({"type": "document", "b64": "!" * 12})
        queue.put_nowait({"type": "document", "b64": "!!!!!!", "id": "bad"})  # Malformed, but sized and charged.
        with pytest.raises(asyncio.QueueFull):
            queue.put_nowait(upload(3))
        queue.put_nowait({"type": "portal_reopen"})  # Controls still queue behind a full media budget.
        await queue.get()
        assert queue.media_bytes == 0  # Released on dequeue, malformed or not.

    asyncio.run(go())


def test_a_fresh_queue_after_reset_starts_with_an_empty_budget():
    # serve() discards the old queue on Reset and builds a new one via worker(); the charge dies with it.
    queue = TurnQueue(max_media_bytes=12)
    queue.put_nowait(upload(12))
    with pytest.raises(asyncio.QueueFull):
        queue.put_nowait(upload(12))

    fresh = TurnQueue(max_media_bytes=12)
    assert fresh.media_bytes == 0
    fresh.put_nowait(upload(12))


def test_socket_refuses_uploads_over_the_byte_budget_with_the_message_id_then_recovers(ws_client, monkeypatch):
    monkeypatch.setattr(main, "QUEUE_MAX_MEDIA_BYTES", 24)
    speech = BlockingSpeech()
    agent, _ = make_agent(*(say("Photo read.") for _ in range(4)))
    try:
        with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
            assert socket.receive_json()["type"] == "hello"
            socket.send_json({"type": "document", "kind": "aadhaar", "mime": "image/png", "id": "d1",
                              **upload(12)})
            assert speech.entered.wait(5)  # Worker is busy with d1; everything else queues behind it.
            for message_id in ("d2", "d3"):
                socket.send_json({"type": "document", "kind": "aadhaar", "mime": "image/png", "id": message_id,
                                  **upload(12)})
            # d2 + d3 fill the 24-byte budget while the queue holds only 2 messages: bytes bind first.
            socket.send_json({"type": "document", "kind": "aadhaar", "mime": "image/png", "id": "d4",
                              **upload(12)})
            refused = read_until(socket, lambda events: any(
                event.get("id") == "d4" and event["type"] == "error" for event in events))
            error = next(event for event in refused if event.get("id") == "d4")
            assert error["message"] == "Wait for the current reply and try again."

            socket.send_json({"type": "document", "kind": "aadhaar", "mime": "image/png", "id": "big",
                              **upload(27)})
            refused = read_until(socket, lambda events: any(
                event.get("id") == "big" and event["type"] == "error" for event in events))
            error = next(event for event in refused if event.get("id") == "big")
            assert "too large" in error["message"]

            speech.release()  # d1..d3 drain; each dequeue frees its bytes for the next upload.
            drained = read_until(socket, lambda events: sum(
                event == {"type": "thinking", "on": False} for event in events) >= 3)
            assert {event.get("id") for event in drained if event["type"] == "document_read"} == {"d1", "d2", "d3"}

            events = send_turn(socket, "document", kind="pan", id="d5", **upload(12))
            assert {"type": "document_read", "id": "d5"} in events
    finally:
        speech.release()


def test_socket_reset_frees_the_byte_budget(ws_client, monkeypatch):
    monkeypatch.setattr(main, "QUEUE_MAX_MEDIA_BYTES", 12)
    speech = BlockingSpeech()
    agent, _ = make_agent(say("Photo read."), say("Photo read."))
    try:
        with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
            assert socket.receive_json()["type"] == "hello"
            socket.send_json({"type": "document", "kind": "aadhaar", "mime": "image/png", "id": "d1",
                              **upload(12)})
            assert speech.entered.wait(5)
            socket.send_json({"type": "document", "kind": "aadhaar", "mime": "image/png", "id": "d2",
                              **upload(12)})  # Fills the whole budget in the queue.
            socket.send_json({"type": "document", "kind": "aadhaar", "mime": "image/png", "id": "d3",
                              **upload(12)})
            read_until(socket, lambda events: any(
                event.get("id") == "d3" and event["type"] == "error" for event in events))

            socket.send_json({"type": "reset"})  # A control: handled as it arrives, never queued.
            # The receive loop handles reset before this next message, on a fresh queue with a fresh budget.
            socket.send_json({"type": "document", "kind": "aadhaar", "mime": "image/png", "id": "after-reset",
                              **upload(12)})
            events = read_until(socket, lambda events: any(
                event.get("id") == "after-reset" and event["type"] == "document_read" for event in events))
            assert not any(event.get("id") == "after-reset" and event["type"] == "error" for event in events)
    finally:
        speech.release()


def test_socket_malformed_upload_is_refused_by_the_turn_and_the_next_upload_still_works(ws_client):
    agent, _ = make_agent(say("Photo read."))
    with ws_client(agent, ScriptedSpeech(fields={})) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        socket.send_json({"type": "document", "kind": "aadhaar", "mime": "image/png", "id": "bad",
                          "b64": "!!not base64!!"})
        events = read_until(socket, lambda events: any(
            event.get("id") == "bad" and event["type"] == "error" for event in events))
        error = next(event for event in events if event.get("id") == "bad" and event["type"] == "error")
        assert "could not be read" in error["message"]

        events = send_turn(socket, "document", kind="pan", id="good", **upload(9))
        assert {"type": "document_read", "id": "good"} in events
