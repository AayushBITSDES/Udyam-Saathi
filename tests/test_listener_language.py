"""Language requests replace only the active recognition stream, not the hands-free session."""

import asyncio

import pytest

from app.session import Session
from app.speech import Listener
from tests.conftest import make_agent, say
from tests.test_speech import FRAME, LiveSpeech, final, partial, speech_start, turn_done, until


class Streams(LiveSpeech):
    def __init__(self, script=None):
        super().__init__(script or {})
        self.languages = []

    async def realtime(self, params):
        self.languages.append(params["language_code"])
        return await super().realtime(params)


def make_listener():
    session, speech = Session(), Streams()
    sent, submitted = asyncio.Queue(), asyncio.Queue()
    listener = Listener(session, sent.put, submitted.put, speech)
    return listener, session, speech, sent, submitted


def test_language_change_when_idle_or_stopped_starts_nothing():
    async def run():
        listener, session, speech, sent, _ = make_listener()
        session.hear_owner("English please")
        assert speech.conns == [] and listener.restart is None
        await listener.start()
        session.hear_owner("English please")
        assert listener.restart is None and speech.languages == ["en-IN"]
        await listener.stop()
        session.hear_owner("Can you speak to me in Hindi?")
        assert listener.restart is None and len(speech.conns) == 1
        await listener.start()
        assert speech.languages == ["en-IN", "hi-IN"]
        await listener.stop()

    asyncio.run(run())


def test_language_change_while_connecting_discards_unused_stream():
    async def run():
        listener, session, speech, sent, _ = make_listener()
        connect = speech.realtime

        async def switch_during_connect(params):
            session.set_language_lock("hi")
            return await connect(params)

        speech.realtime = switch_during_connect
        await listener.start()
        assert speech.languages == ["auto", "hi-IN"]
        assert speech.conns[0].closed and speech.conns[0].sent == [{"event": "end"}]
        assert sent.get_nowait() == {"type": "live_state", "on": True} and sent.empty()
        await listener.audio(FRAME)
        assert [conn.frames for conn in speech.conns] == [0, 1]
        await listener.stop()

    asyncio.run(run())


def test_mid_utterance_switch_discards_partial_old_card_and_late_final():
    async def run():
        listener, session, speech, sent, submitted = make_listener()
        await listener.start()
        old = speech.conns[0]
        await listener.audio(FRAME, "old-card")
        await listener._event(speech_start())
        await listener._event(partial("मेरा नाम"))
        assert sent.get_nowait()["type"] == "live_state"
        assert sent.get_nowait()["type"] == "live_speech"
        event = sent.get_nowait()
        assert event["type"] == "live_partial"
        session.set_language_lock("hi")
        await listener._event(final("पुराना जवाब"))  # Before the scheduled restart gets CPU.
        await listener.restart
        assert old.closed and submitted.empty()
        assert sent.get_nowait() == {"type": "live_partial", "id": event["id"], "text": "", "done": True}
        assert sent.get_nowait() == {"type": "live_state", "on": True} and sent.empty()
        await listener.audio(FRAME, "new-card")
        # A final may arrive without VAD. It must not inherit the previous utterance's card. (With one short
        # frame its start can't be placed after the new card showed, so it is tied to no card at all.)
        await listener._event(final("हाँ"))
        await listener._event(final("हाँ"))
        assert submitted.get_nowait()["card"] != "old-card" and submitted.empty()
        await listener.stop()

    asyncio.run(run())


def test_late_audio_failure_does_not_close_the_replacement():
    async def run():
        listener, session, speech, _, _ = make_listener()
        await listener.start()
        old = speech.conns[0]
        send = old.send

        async def delayed_failure(event):
            if event["event"] == "audio_input":
                session.set_language_lock("hi")
                await listener.restart
                raise ConnectionError()
            await send(event)

        old.send = delayed_failure
        await listener.audio(FRAME)
        assert old.closed and listener.on and not speech.conns[1].closed
        await listener.stop()

    asyncio.run(run())


@pytest.mark.parametrize("spoken", [False, True])
def test_requested_language_then_picker_reset_while_listening(ws_client, spoken):
    speech = Streams({1: [speech_start(), final("English please", "en-IN")]})
    agent, responses = make_agent(say("Of course."), say("Hello again."))
    listening = {"type": "live_state", "on": True}
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "live_start"})
        assert socket.receive_json() == listening
        if spoken:
            socket.send_json({"type": "live_audio", "b64": FRAME})
        else:
            socket.send_json({"type": "user_text", "text": "English please"})
        # Reconnection can finish before or after the reply.
        events = until(socket, turn_done)
        if listening not in events:
            events += until(socket, lambda e: e == listening)
        assert [e for e in events if e["type"] == "live_state"] == [listening]
        assert speech.languages == ["auto", "en-IN"] and speech.conns[0].closed
        speech.conns[1].script = {1: [speech_start(), final("Hello again", "en-IN")]}
        socket.send_json({"type": "live_audio", "b64": FRAME})
        until(socket, turn_done)
        socket.send_json({"type": "set_lang", "lang": "kn"})
        until(socket, lambda e: e == listening)
        assert speech.languages == ["auto", "en-IN", "auto"] and speech.conns[1].closed
    assert [call["input"][-1]["content"] for call in responses.calls] == ["English please", "Hello again"]
