"""F010: once the owner cuts a reply off, that reply runs no more tools and dispatches no more fills.

All model and speech providers here are fakes: no keys, no live portal, no submissions. The recorded
(barge-in by message) and live (partial transcript) paths both cancel the session's current reply;
these tests cancel through that same object, plus one end-to-end socket interrupt.
"""

import asyncio
from types import SimpleNamespace

from app.agent import Agent
from app.browser_portal import PortalJob
from app.session import Fact, Session
from app.speech import Listener, Voice
from tests.conftest import FakeResponses, FakeStream, calls, function_call, say, send_turn, stream_events
from tests.test_browser_portal import FakePage, driver_for


def kinds(events):
    return [event["type"] for event in events]


def test_interrupt_after_first_fill_stops_the_rest_of_the_batch():
    """A barge-in landing while the first fill is dispatching: the second tool in the batch never runs,
    and there is no follow-up model round for the cancelled reply."""

    async def go():
        session = Session()
        events = []

        async def send(event):
            events.append(event)
            if event["type"] == "portal_fill" and session.reply is not None:
                session.reply.cancel()  # The owner cuts in as this fill goes out.

        responses = FakeResponses(
            calls(
                function_call("save_field", name="gender", value="Female"),
                function_call("save_field", name="divyang", value="No"),
            ),
            say("done"),
        )
        agent = Agent(SimpleNamespace(responses=responses), stream=True)
        voice = Voice(send, session, None, live=True)
        text, _ = await agent.turn(session, send, "mahila hoon", owner_text=True, voice=voice)
        return session, events, responses, text

    session, events, responses, text = asyncio.run(go())
    assert [e["name"] for e in events if e["type"] == "portal_fill"] == ["gender"]
    assert session.facts["gender"] == Fact("Female", "confirmed")
    job = next(e for e in events if e["type"] == "portal_fill")
    assert isinstance(job, PortalJob) and job.interrupted.is_set()
    assert "divyang" not in session.facts  # Its tool never ran.
    assert len(responses.calls) == 1  # No follow-up round.
    assert text == ""  # Nothing was heard, so nothing claims the batch finished.


def test_interrupt_partway_through_fill_portal_batch_sends_no_more():
    """fill_portal dispatches one by one; a cancellation during the first dispatch stops the rest.
    Confirmed facts stay valid — only the dispatches stop."""

    async def go():
        session = Session()
        session.facts = {"gender": Fact("Female", "confirmed"), "divyang": Fact("No", "confirmed")}
        events = []

        async def send(event):
            events.append(event)
            if event["type"] == "portal_fill" and session.reply is not None:
                session.reply.cancel()

        responses = FakeResponses(
            calls(function_call("fill_portal", names=["gender", "divyang"])),
            say("done"),
        )
        agent = Agent(SimpleNamespace(responses=responses), stream=True)
        voice = Voice(send, session, None, live=True)
        await agent.turn(session, send, "bhar do", owner_text=True, voice=voice)
        return session, events, responses

    session, events, responses = asyncio.run(go())
    assert [e["name"] for e in events if e["type"] == "portal_fill"] == ["gender"]
    assert session.facts["gender"].status == session.facts["divyang"].status == "confirmed"
    assert "divyang" not in session.filled
    assert len(responses.calls) == 1


def test_late_nonstream_response_after_interrupt_runs_no_tools_and_next_turn_works():
    """OPENAI_STREAM=0: the owner cuts in while the request is in flight. Its late result runs no
    tools at all, and the next turn on the same session fills normally."""

    async def go():
        session = Session()
        events = []

        async def send(event):
            events.append(event)

        class LateResponses:
            def __init__(self):
                self.calls = []

            async def create(self, **kwargs):
                self.calls.append(kwargs)
                session.reply.cancel()  # Cut in during the await, before this result exists.
                return calls(function_call("save_field", name="gender", value="Female"))

        late = LateResponses()
        agent = Agent(SimpleNamespace(responses=late), stream=False)
        text, _ = await agent.turn(
            session, send, "mahila", owner_text=True, voice=Voice(send, session, None, live=True),
        )
        assert text == "" and late.calls and "gender" not in session.facts
        assert not [e for e in events if e["type"] == "portal_fill"]

        # The next turn is a fresh reply: unaffected by the cancelled one.
        agent.client = SimpleNamespace(responses=FakeResponses(
            calls(function_call("save_field", name="divyang", value="No")),
            say("ठीक है।"),
        ))
        text, _ = await agent.turn(
            session, send, "nahi", owner_text=True, voice=Voice(send, session, None, live=True),
        )
        return session, events, text

    session, events, text = asyncio.run(go())
    assert text == "ठीक है।"
    assert [e["name"] for e in events if e["type"] == "portal_fill"] == ["divyang"]
    assert session.facts["divyang"] == Fact("No", "confirmed")
    assert not next(e for e in events if e["type"] == "portal_fill").interrupted.is_set()


def test_live_partial_cancels_a_reply_that_has_not_spoken_yet():
    """Hands-free barge-in: the first partial transcript cancels the registered reply even though
    no word of it has been sent yet (the reply is created before the model call)."""

    async def go():
        session = Session()
        sent = []

        async def send(event):
            sent.append(event)

        async def submit(_message):
            return None

        reply = Voice(send, session, None, live=True).reply()
        await Listener(session, send, submit, None)._event(
            {"event": "transcript.partial", "text": "ruko ek minute"},
        )
        return reply, sent

    reply, sent = asyncio.run(go())
    assert reply.cancelled and not reply.started
    assert sent[-1]["type"] == "live_partial"


class DelayedResponses:
    """A model that answers slowly, so the test can interrupt while the request is in flight."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        await asyncio.sleep(0.5)
        return FakeStream(stream_events(reply)) if kwargs.get("stream") else reply


def test_recorded_interrupt_during_a_delayed_reply_dispatches_no_fills(ws_client):
    """End to end over the socket: `interrupt` while the model is still thinking. The belated
    tool round fills nothing, and the following turn answers as usual."""
    responses = DelayedResponses(
        calls(
            function_call("save_field", name="gender", value="Female"),
            function_call("save_field", name="divyang", value="No"),
        ),
        say("ठीक है।"),
    )
    agent = Agent(SimpleNamespace(responses=responses))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "user_text", "text": "mahila hoon"})
        # ai_view is sent after this turn's reply is registered, so the interrupt lands on it.
        first = []
        while (event := socket.receive_json())["type"] != "ai_view":
            first.append(event)
        socket.send_json({"type": "interrupt"})
        while (event := socket.receive_json()) != {"type": "thinking", "on": False}:
            first.append(event)
        assert len(responses.calls) == 1  # Still only the interrupted round.
        second = send_turn(socket, "user_text", text="namaste")
    assert "portal_fill" not in kinds(first) and "assistant" not in kinds(first)
    assert len(responses.calls) == 2  # The interruption added no follow-up round of its own.
    assert next(e for e in second if e["type"] == "assistant")["text"] == "ठीक है।"
    assert "portal_fill" not in kinds(second)  # The say-only reply filled nothing either.


def test_browser_driver_skips_queued_jobs_of_a_cancelled_reply_but_finishes_the_running_one():
    """Browser boundary: a job already running finishes its field (never cancelled half-typed);
    jobs still queued for the cancelled reply are skipped; untagged jobs (owner/Demo) still run."""
    assert PortalJob({"type": "portal_fill", "name": "x", "value": "y"}, asyncio.Event()) == {
        "type": "portal_fill", "name": "x", "value": "y",
    }  # The reply tag is an attribute only, never a sent field.

    class BlockedPage(FakePage):
        def __init__(self):
            super().__init__()
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def type(self, selector, text, **kwargs):
            self.log.append(("type_start", selector, text))
            if selector == "#f-name":
                self.started.set()
                await self.release.wait()
            self.log.append(("type_done", selector, text))

    async def go():
        page = BlockedPage()
        driver = driver_for(page)
        reply = asyncio.Event()
        driver.enqueue(PortalJob({"type": "portal_fill", "name": "name", "value": "Sunita Devi"}, reply))
        await asyncio.wait_for(page.started.wait(), timeout=2.0)
        driver.enqueue(PortalJob({"type": "portal_fill", "name": "business_name", "value": "Sunita Catering"}, reply))
        driver.enqueue({"type": "portal_fill", "name": "address_city", "value": "Pune"})  # No reply: runs.
        reply.set()  # Cut in while the first field is being typed.
        page.release.set()
        await asyncio.wait_for(driver.jobs.join(), timeout=2.0)
        await driver.close()
        return page.log

    log = asyncio.run(go())
    assert ("type_done", "#f-name", "Sunita Devi") in log  # The running field finished whole.
    assert not any("Sunita Catering" in str(entry) for entry in log)  # The queued one was skipped.
    assert ("type_done", "#f-address_city", "Pune") in log  # Unrelated jobs are untouched.
