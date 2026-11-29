import asyncio
from types import SimpleNamespace

from app.agent import Agent
from app.main import document_note, handle, run_messages
from app.session import Session
from app.tools import ToolRunner
from tests.test_backend import FakeResponses, function_call


async def collect(events, event):
    events.append(event)


def test_refused_read_back_stages_nothing():
    async def go():
        session, events = Session(), []
        runner = ToolRunner(session, lambda e: collect(events, e))
        await runner.run("save_field", {"name": "name", "value": "Sunita Devi"})
        result = await runner.run("read_back", {"names": ["name", "pan"]})
        return result, session.readback_card, events

    result, card, events = asyncio.run(go())
    assert result.startswith("refused:") and card is None
    assert not any(e["type"] == "readback" for e in events)


def test_failed_turn_drops_its_read_back():
    responses = FakeResponses(
        SimpleNamespace(output=[function_call("save_field", name="name", value="Sunita Devi")], output_text=""),
        *[SimpleNamespace(output=[function_call("read_back", names=["name"])], output_text="")] * 12,
    )
    agent = Agent(SimpleNamespace(responses=responses))

    async def go():
        session, events = Session(), []
        session.history.append({"role": "assistant", "content": "Hi"})
        await agent.turn(session, lambda e: collect(events, e), "Sunita Devi", owner_text=True)
        return session.readback_card, events

    card, events = asyncio.run(go())
    assert card is None
    assert not any(e["type"] == "readback" for e in events)


def test_failed_replacement_photo_drops_the_old_pending_secret():
    async def go():
        session, events = Session(), []
        session.store_vault("pan", "ABCDP1234F", confirmed=False)
        note = await document_note(session, lambda e: collect(events, e), "pan", {"name": "Sunita Devi"})
        return note, session

    note, session = asyncio.run(go())
    assert "No PAN found" in note and "pan" not in session.vault


def test_portal_otp_sent_is_accepted_without_a_turn():
    async def go():
        session, events = Session(), []
        await handle(session, lambda e: collect(events, e), Agent(None), None,
                     {"type": "portal_event", "event": "otp_sent"})
        return events

    events = asyncio.run(go())
    assert not any(e["type"] == "assistant" for e in events)


def test_read_back_shows_the_owner_what_they_approve():
    async def go():
        session, events = Session(), []
        session.store_vault("pan", "ABCDP1234F", confirmed=False)
        runner = ToolRunner(session, lambda e: collect(events, e))
        await runner.run("save_field", {"name": "business_name", "value": "Sunita Tiffin"})
        await runner.run("read_back", {"names": ["business_name", "pan"]})
        return events

    cards = [e for e in asyncio.run(go()) if e["type"] == "readback"]
    assert len(cards) == 1
    assert isinstance(cards[0]["id"], str) and cards[0]["id"]
    assert cards[0]["lang"] == "hi"
    assert cards[0]["items"] == [
        {"name": "business_name", "display": "Sunita Tiffin"},
        {"name": "pan", "display": "XXXX XXXX 234F"},
    ]


def test_live_secure_value_emits_secret_marker_transcript():
    responses = FakeResponses(SimpleNamespace(output=[], output_text="Got Aadhaar."))
    agent = Agent(SimpleNamespace(responses=responses))

    async def go():
        session, events = Session(), []
        await handle(session, lambda e: collect(events, e), agent, None,
                     {"type": "secure_value", "kind": "aadhaar", "value": "234567890124"})
        return events

    events = asyncio.run(go())
    transcripts = [e for e in events if e["type"] == "transcript"]
    assert transcripts == [{"type": "transcript", "text": "[AADHAAR ✓]"}]


def test_demo_tap_path_confirms_via_readback_yes_while_demo_runs(monkeypatch):
    import app.demo as demo_mod
    import app.main as main_mod

    async def fast_demo(session, send):
        async def fast_sleep(secs):
            await asyncio.sleep(0.01 if secs else 0)

        await demo_mod.run_demo(session, send, sleep=fast_sleep)

    monkeypatch.setattr(main_mod, "run_demo", fast_demo)

    async def go():
        session, events = Session(), []
        queue: asyncio.Queue = asyncio.Queue()

        async def send(event):
            events.append(event)
            if event["type"] == "demo_tap_readback":
                await queue.put({"type": "readback_yes", "card": event["id"]})

        await queue.put({"type": "demo"})
        task = asyncio.create_task(run_messages(queue, session, send, Agent(None), None))
        for _ in range(100):
            if len([e for e in events if e["type"] == "readback_confirmed"]) >= 2:
                break
            await asyncio.sleep(0.02)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return events

    events = asyncio.run(go())
    taps = [e for e in events if e["type"] == "demo_tap_readback"]
    confirmed = [e["id"] for e in events if e["type"] == "readback_confirmed"]
    assert len(taps) >= 2 and all(t["id"] in confirmed for t in taps)
