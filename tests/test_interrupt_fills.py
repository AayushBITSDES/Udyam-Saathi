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


def test_skipped_queued_pan_fill_keeps_confirmation_allows_retry_and_stale_skip_cannot_clear_newer_fill():
    """Voice-confirming a pending PAN correction from a photo, cutting in before its queued browser job
    starts, then retrying: owner confirmation stays intact, the dropped job does not block the retry, the
    retry writes the PAN to the browser, and draining the older skipped job cannot clear the newer fill."""

    class BlockedPanPage(FakePage):
        def __init__(self):
            super().__init__()
            self.started = asyncio.Event()
            self.release = asyncio.Event()
            self.posts = []
            self.typed = {}

        async def type(self, selector, text, **kwargs):
            if selector == "#f-name":
                self.started.set()
                await self.release.wait()
            self.log.append(("type_done", selector, text))
            self.typed[selector] = text

        async def evaluate(self, script, arg=None):
            if isinstance(arg, dict) and arg.get("type") == "fill":
                self.posts.append(arg)
            if "kept(el, el.value)" in script:  # The driver reads back what the box kept before acknowledging.
                return self.typed.get(arg)
            return await super().evaluate(script, arg)

    async def go():
        page = BlockedPanPage()
        driver = driver_for(page)
        session = Session()
        driver.fill_done = session.apply_fill_ack  # The page's answers settle fill attempts, as in main.py.
        session.mark_filled("pan", "OLDPA1111A")  # Previously applied PAN before correction.
        session.store_vault("pan", "NEWPA2222B", confirmed=False)  # Pending PAN from photo.
        events = []

        async def send(event):
            events.append(event)
            if event.get("type") in ("portal_fill", "portal_action"):
                driver.enqueue(event)

        # Hold the driver worker busy on an unrelated fill so the PAN fill stays queued.
        driver.enqueue({"type": "portal_fill", "name": "name", "value": "Sunita Devi"})
        await asyncio.wait_for(page.started.wait(), timeout=2.0)

        # Round 1: read_back opens the card for the pending PAN.
        agent = Agent(SimpleNamespace(responses=FakeResponses(
            calls(function_call("read_back", names=["pan"])),
            say("Kya yeh PAN sahi hai?"),
        )), stream=True)
        await agent.turn(session, send, "photo bhej diya", owner_text=True, voice=Voice(send, session, None, live=True))
        card_id = session.readback_card.id

        # Round 2: owner voice-confirms the card; confirm_fields confirms PAN and queues the fill.
        # Cut in right after the tool finishes (while the PAN job is still queued behind #f-name).
        class CutAfterConfirm:
            def __init__(self):
                self.step = 0

            async def create(self, **kwargs):
                self.step += 1
                if self.step == 1:
                    return FakeStream(stream_events(calls(function_call("confirm_fields", names=["pan"]))))
                session.reply.cancel()  # Cut in before the queued browser job starts.
                return FakeStream(stream_events(say("PAN bhar diya.")))

        agent.client = SimpleNamespace(responses=CutAfterConfirm())
        await agent.turn(
            session, send, "haan sahi hai", owner_text=True, card_id=card_id,
            voice=Voice(send, session, None, live=True),
        )
        # Confirmation stays, but the skipped queued job must not count as applied.
        confirmed_after_cut = ("pan" in session.vault and "pan" not in session.vault_pending)
        filled_after_cut = "pan" in session.filled
        pan_sent_after_cut = session.pan_sent.get("pan")

        # Round 3: retry fill_portal(["pan"]) WHILE the old skipped job is still sitting in driver.jobs!
        agent.client = SimpleNamespace(responses=FakeResponses(
            calls(function_call("fill_portal", names=["pan"])),
            say("PAN bhar diya."),
        ))
        await agent.turn(session, send, "PAN bhar do", owner_text=True, voice=Voice(send, session, None, live=True))

        # Now release #f-name so the driver drains BOTH the older skipped job and the newer retry job.
        page.release.set()
        await asyncio.wait_for(driver.jobs.join(), timeout=2.0)

        # Also prove directly that an older skipped job whose on_skip runs AFTER a newer fill cannot clear it.
        stale_flag = asyncio.Event()
        stale_job = PortalJob(
            {"type": "portal_fill", "name": "pan", "value": "NEWPA2222B", "fill": "stale-attempt"},
            stale_flag,
            on_skip=lambda: session.apply_fill_ack("stale-attempt", False),
        )
        stale_flag.set()
        driver.enqueue(stale_job)
        await asyncio.wait_for(driver.jobs.join(), timeout=2.0)
        await driver.close()
        typed_pans = [entry[2] for entry in page.log if entry[0] == "type_done" and entry[1] == "#f-pan"]
        return (confirmed_after_cut, filled_after_cut, pan_sent_after_cut,
                "pan" in session.filled, session.pan_sent.get("pan"), typed_pans)

    confirmed_after_cut, filled_after_cut, pan_sent_after_cut, filled_final, pan_sent_final, typed_pans = asyncio.run(go())
    assert confirmed_after_cut is True
    assert filled_after_cut is False
    assert pan_sent_after_cut != "NEWPA2222B"
    assert filled_final is True
    assert pan_sent_final == "NEWPA2222B"
    assert typed_pans == ["NEWPA2222B"]  # Written once, by the retry only (the skipped job never ran).
