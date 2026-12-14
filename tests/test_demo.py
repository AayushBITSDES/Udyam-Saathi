"""The interruptible Demo: the adaptive script, pausing and resuming, the AI cutting in, and script audio."""

import asyncio
import base64
from pathlib import Path
from types import SimpleNamespace

import pytest

import app.main as main
from app import demo, demo_script
from app.demo import MOVE_ON, NOT_READY, DemoControl, run_demo, script_lines
from app.fields import apply_input, build_box, confirm, confirm_card
from app.session import Fact, ReadbackCard, Session, form_year
from app.tools import ToolRunner
from app.turns import demo_message
from tests.conftest import ack_fill, calls, function_call, make_agent, say

WEB = Path(__file__).resolve().parent.parent / "web"
REAL_PORTAL = demo_script.ScriptSteps.portal


def lines(events):
    return [event["text"] for event in events if event["type"] == "assistant"]


async def instant(_seconds):
    return None


def run_script(**kwargs):
    session, events = Session(), []

    async def send(event):
        events.append(event); ack_fill(session, event)

    asyncio.run(run_demo(session, send, sleep=kwargs.pop("sleep", instant), **kwargs))
    return session, events


async def start(sleep_for=0.01):
    """A demo running in the background with short real waits, so a test can cut in."""
    session, events = Session(), []

    async def send(event):
        events.append(event); ack_fill(session, event)

    async def short(_seconds):
        await asyncio.sleep(sleep_for)

    task = asyncio.create_task(run_demo(session, send, sleep=short))
    return session, events, task


async def until_line(events, words, timeout=5.0):
    async def look():
        while not any(words in text for text in lines(events)):
            await asyncio.sleep(0)
    await asyncio.wait_for(look(), timeout)


def portal_answers(monkeypatch, *answers):
    """The mock portal's pan_validated replies, one per validate_pan request; an answer is True/False or a
    (ok, code) pair, and None or none left means no reply."""
    original, left = REAL_PORTAL, list(answers)

    async def portal(self, name):
        await original(self, name)
        if name == "validate_pan" and left and (answer := left.pop(0)) is not None:
            ok, code = answer if isinstance(answer, tuple) else (answer, None)
            asyncio.get_running_loop().call_soon(self.pan_result, ok, code)

    monkeypatch.setattr(demo_script.ScriptSteps, "portal", portal)


@pytest.fixture(autouse=True)
def approving_portal(monkeypatch):
    portal_answers(monkeypatch, *[True] * 5)
    monkeypatch.setattr(demo_script, "PAN_WAIT", 0.2)


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(demo, "AUTO_RESUME", 0.05)
    monkeypatch.setattr(demo, "POLL", 0.01)


def changed_workers(on_waiting):
    """A run where someone said "three women work there" mid-script and the AI saved it, pending."""
    session, events = Session(), []
    changed = False

    async def send(event):
        events.append(event); ack_fill(session, event)
        if event == {"type": "demo_state", "state": "waiting"} and session.readback_card is not None:
            assert session.facts["workers_female"] == Fact("3", "pending")  # The script did not approve it.
            asyncio.ensure_future(on_waiting(session, send))

    async def sleep(_seconds):
        nonlocal changed
        if not changed and lines(events) and "ITR" in lines(events)[-1]:
            changed = True
            session.facts["workers_female"] = Fact("3", "pending")

    asyncio.run(run_demo(session, send, sleep=sleep))
    fills = [(event["name"], event["value"]) for event in events if event["type"] == "portal_fill"]
    return session, events, fills


def test_demo_keeps_a_value_the_viewer_confirms(quick):
    async def tap_yes(session, send):
        await confirm_card(session, send, card_id=session.readback_card.id, fill=True)

    session, events, fills = changed_workers(tap_yes)
    assert ("workers_female", "3") in fills and ("workers_female", "2") not in fills
    assert "Who works here: men and others?" in lines(events)
    assert session.facts["workers_female"] == Fact("3", "confirmed")
    assert events[-1] == {"type": "demo_state", "state": "done"}


def test_continue_never_approves_a_value_the_viewer_gave(quick):
    async def press_continue(session, _send):
        await session.demo_ctl.resume()

    session, events, fills = changed_workers(press_continue)
    assert "workers_female" not in dict(fills)
    assert session.facts["workers_female"] == Fact("3", "pending")
    assert events[-1] == {"type": "demo_state", "state": "done"}


def test_starting_the_demo_drops_the_previous_conversation_and_form():
    """The Demo is a fresh walkthrough: nothing from an earlier chat or form may carry into it (or onto its page)."""
    session = Session()
    session.history.append({"role": "user", "content": "an old message"})
    session.facts["stale_marker"] = Fact("an old answer", "confirmed")
    session.vault["bank_account"] = "000011112222"
    session.retired.append(("pan", "ZZZZZ9999Z"))
    session.readback_card = ReadbackCard.create("hi", [], [])
    session.input_box = build_box(session, "gender", "Gender?", [])
    session.secure_open = True
    session.fill_counts["stale_marker"] = 2
    session.on_screen.add("stale_marker")
    session.lang_lock = "ta"
    session.reverify_otp = session.reverify_pan = True
    events = []

    async def send(event):
        events.append(event)

    asyncio.run(run_demo(session, send, sleep=instant))
    assert session.history == [] and "stale_marker" not in session.facts
    assert "000011112222" not in session.vault.values()
    assert session.readback_card is None and session.input_box is None and not session.secure_open
    assert "stale_marker" not in session.fill_counts and not session.on_screen
    assert session.lang_lock != "ta"
    assert not session.reverify_otp and not session.reverify_pan
    assert session.demo and events[0] == {"type": "show_tab", "tab": "chat"}


def test_scripted_tap_leaves_the_viewers_tap(quick):
    session, events, tapped = Session(), [], []

    async def send(event):
        events.append(event); ack_fill(session, event)

    async def sleep(_seconds):
        box = session.input_box
        if box is not None and box.name == "itr_filed" and "itr_filed" not in session.facts:
            tapped.append(box.id)
            await apply_input(session, send, box, "Yes")  # Someone watching tapped Yes first.

    asyncio.run(run_demo(session, send, sleep=sleep))
    assert session.facts["itr_filed"] == Fact("Yes", "confirmed")
    assert ("itr_filed", "No") not in [(e["name"], e["value"]) for e in events if e["type"] == "portal_fill"]
    assert tapped and not any(e["type"] == "demo_tap_input" and e["id"] == tapped[0] for e in events)


def test_a_dismissed_name_never_reaches_the_pan_or_a_ready_form(quick):
    session, events = Session(), []
    changed = False

    async def send(event):
        events.append(event); ack_fill(session, event)
        if event == {"type": "demo_state", "state": "waiting"} and session.readback_card is not None:
            asyncio.ensure_future(session.demo_ctl.resume())  # ▶ instead of Correct: the card is dismissed.

    async def sleep(_seconds):
        nonlocal changed
        if not changed and lines(events) and "आपका नाम" in lines(events)[-1]:
            changed = True
            session.facts["name"] = Fact("Sunita Sharma", "pending")  # The AI saved a correction.

    asyncio.run(run_demo(session, send, sleep=sleep))
    fills = dict((e["name"], e["value"]) for e in events if e["type"] == "portal_fill")
    said = lines(events)
    assert session.facts["name"] == Fact("Sunita Sharma", "pending") and "name" not in fills
    assert session.facts["pan_name"].value == "SUNITA DEVI" and fills.get("pan_name") != "SUNITA SHARMA"
    assert "generate_otp" not in [e["action"] for e in events if e["type"] == "portal_action"]
    assert not any("ओटीपी" in text for text in said)
    assert NOT_READY["en"] in said and not any(text.startswith("The form is ready") for text in said)


def test_scripted_secure_value_leaves_the_viewers_entry():
    session, events = Session(), []

    async def send(event):
        events.append(event); ack_fill(session, event)

    async def sleep(_seconds):
        if events[-1].get("type") == "secure_box" and events[-1]["kind"] == "aadhaar" and not session.vault:
            await send(session.store_vault("aadhaar", "111122223333"))  # Typed in the box by someone watching.

    asyncio.run(run_demo(session, send, sleep=sleep))
    assert session.vault["aadhaar"] == "111122223333"
    assert not any(e.get("type") == "field" and e["name"] == "aadhaar" and e["display"].endswith("0042")
                   for e in events)


def test_cutting_into_a_card_summary_still_shows_the_card(quick):
    async def scenario():
        session, events = Session(), []
        cut = False

        async def send(event):
            nonlocal cut
            events.append(event); ack_fill(session, event)
            control = session.demo_ctl
            if event.get("type") == "assistant" and "महिलाएँ 3" in event["text"] and not cut:
                cut = True  # Someone cuts in while the summary is spoken, before the card is out.
                await control.pause()
                asyncio.get_running_loop().call_later(0.05, lambda: asyncio.ensure_future(control.resume()))
            elif event == {"type": "demo_state", "state": "waiting"} and session.readback_card is not None:
                card = session.readback_card
                asyncio.ensure_future(confirm_card(session, send, card_id=card.id, fill=True))

        async def sleep(_seconds):
            if lines(events) and "ITR" in lines(events)[-1] and "workers_female" not in session.facts:
                session.facts["workers_female"] = Fact("3", "pending")

        await run_demo(session, send, sleep=sleep)
        return session, events

    session, events = asyncio.run(scenario())
    assert MOVE_ON["hi"] in lines(events)  # It was cut off, and came back.
    assert any(e["type"] == "readback" and "workers_female" in [i["name"] for i in e["items"]] for e in events)
    assert session.facts["workers_female"] == Fact("3", "confirmed")


def run_with_portal(message, when):
    """A run where the browser sends `message` through the normal handler once `when(events)` holds."""
    session, events = Session(), []
    sent = False
    no_ai = SimpleNamespace(client=None)

    async def send(event):
        events.append(event); ack_fill(session, event)

    async def sleep(_seconds):
        nonlocal sent
        if not sent and when(events):
            sent = True
            await demo_message(session, send, no_ai, None, dict(message))

    asyncio.run(run_demo(session, send, sleep=sleep))
    return session, events


def test_a_late_secure_correction_reaches_the_portal():
    session, events = run_with_portal(
        {"type": "secure_value", "kind": "bank_account", "value": "111122223333"},
        lambda events: any("IFSC" in text for text in lines(events)),
    )
    fills = [e["value"] for e in events if e["type"] == "portal_fill" and e["name"] == "bank_account"]
    assert len(fills) == 2 and fills[-1] == "111122223333"
    assert lines(events)[-1].startswith("The form is ready")


def test_a_rejected_pan_is_not_announced_as_ready():
    session, events = run_with_portal(
        {"type": "portal_event", "event": "pan_validated", "ok": False, "code": "pan_format"},
        lambda events: any(e.get("action") == "validate_pan" for e in events),
    )
    said = lines(events)
    assert NOT_READY["en"] in said and not any(text.startswith("The form is ready") for text in said)
    note = session.demo_ctl.note()  # A follow-up question gets the same verdict.
    assert "NOT ready" in note and "rejected the PAN" in note and "is ready for her" not in note


def test_no_ready_line_while_the_pan_answer_is_pending(monkeypatch):
    portal_answers(monkeypatch)  # The portal never answers.
    session, events = run_script()
    assert lines(events)[-1] == NOT_READY["en"]
    assert "has not approved the current PAN details" in session.demo_ctl.note()


def pan_run(monkeypatch, *answers, values=("13/08/1986",), in_flight=False):
    """Someone corrects pan_dob, confirmed and refilled on the portal, once for each of `values`: after PAN
    was approved, or (in_flight) while the first validation is still out, its approval arriving after."""
    portal_answers(monkeypatch, None if in_flight else True, *answers)
    session, events = Session(), []
    done = False

    async def send(event):
        events.append(event); ack_fill(session, event)

    async def sleep(_seconds):
        nonlocal done
        asked = any(e.get("action") == "validate_pan" for e in events)
        if not done and (asked if in_flight else "gender" in session.facts):
            done = True
            for value in values:
                await confirm(session, send, "pan_dob", value)
            if in_flight:
                session.demo_ctl.pan_result(True)  # The first request's approval lands late.

    asyncio.run(run_demo(session, send, sleep=sleep))
    asks = [e for e in events if e.get("action") == "validate_pan"]
    return lines(events), asks


def test_a_changed_pan_is_validated_again_before_ready(monkeypatch):
    said, asks = pan_run(monkeypatch, True)
    assert len(asks) == 2 and said[-1].startswith("The form is ready")


def test_a_changed_pan_without_new_approval_is_not_ready(monkeypatch):
    said, asks = pan_run(monkeypatch)  # The second request gets no answer.
    assert len(asks) == 2 and said[-1] == NOT_READY["en"]


def test_a_pan_changed_and_changed_back_is_validated_again(monkeypatch):
    said, asks = pan_run(monkeypatch, values=("13/08/1986", "12/08/1986"))  # Same values, cleared approval.
    assert len(asks) == 2 and said[-1] == NOT_READY["en"]


def test_a_late_approval_counts_only_for_the_details_it_was_asked_for(monkeypatch):
    said, asks = pan_run(monkeypatch, in_flight=True)
    assert len(asks) == 2 and said[-1] == NOT_READY["en"]
    said, asks = pan_run(monkeypatch, True, in_flight=True)
    assert len(asks) == 2 and said[-1].startswith("The form is ready")


def test_demo_reads_the_pan_name_after_a_real_name_mismatch(monkeypatch):
    portal_answers(monkeypatch, (False, "name_mismatch"), True)
    session, events = run_script()
    said = lines(events)
    assert any("पैन कार्ड पर आपका पूरा नाम" in text for text in said)
    assert session.facts["pan_name"] == Fact("SUNITA KUMARI DEVI", "confirmed")
    fills = [e["value"] for e in events if e["type"] == "portal_fill" and e["name"] == "pan_name"]
    assert fills[-1] == "SUNITA KUMARI DEVI"
    assert len([e for e in events if e.get("action") == "validate_pan"]) == 2
    assert said[-1].startswith("The form is ready")


def test_demo_does_not_guess_a_pan_name_when_the_viewer_changed_it(monkeypatch):
    session, events = Session(), []

    async def send(event):
        events.append(event)

    async def portal(self, name):
        await REAL_PORTAL(self, name)
        if name == "validate_pan":
            session.facts["pan_name"] = Fact("SUNITA SHARMA", "confirmed")  # Someone watching corrected it.
            asyncio.get_running_loop().call_soon(self.pan_result, False, "name_mismatch")

    monkeypatch.setattr(demo_script.ScriptSteps, "portal", portal)
    asyncio.run(run_demo(session, send, sleep=instant))
    said = lines(events)
    assert session.facts["pan_name"] == Fact("SUNITA SHARMA", "confirmed")
    assert not any(e["type"] == "portal_fill" and e["value"] == demo_script.DEMO_PAN_NAME for e in events)
    assert not any("पैन कार्ड पर आपका पूरा नाम" in text for text in said)
    assert len([e for e in events if e.get("action") == "validate_pan"]) == 1
    assert NOT_READY["en"] in said


def test_demo_does_not_read_the_pan_name_for_a_date_mismatch(monkeypatch):
    portal_answers(monkeypatch, (False, "dob_mismatch"), True)
    session, events = run_script()
    said = lines(events)
    assert not any("पैन कार्ड पर आपका पूरा नाम" in text for text in said)
    assert not any(e["type"] == "portal_fill" and e["value"] == demo_script.DEMO_PAN_NAME for e in events)
    assert len([e for e in events if e.get("action") == "validate_pan"]) == 1
    assert NOT_READY["en"] in said


def test_follow_up_after_a_clean_run_says_ready():
    session, _ = run_script()
    assert "her form is ready for her to submit" in session.demo_ctl.note()


def test_continue_during_the_answer_is_honoured_when_it_ends(quick):
    async def scenario():
        session, events = Session(), []

        async def send(event):
            events.append(event); ack_fill(session, event)

        control = DemoControl(session, send, sleep=asyncio.sleep)
        await control.pause()
        control.turn_running = True
        await control.resume()  # ▶ while the AI is still answering.
        session.readback_card = card = ReadbackCard.create("hi", [], [])  # The answer opened a card.
        control.turn_running, control.auto = False, True
        await asyncio.wait_for(control.until_resumed(), 1)
        return control, events, card

    control, events, card = asyncio.run(scenario())
    assert not control.paused and {"type": "readback_cancelled", "id": card.id} in events


def test_script_follows_a_changed_name_and_category():
    session, events = Session(), []
    changed = False

    async def send(event):
        events.append(event); ack_fill(session, event)

    async def sleep(_seconds):
        nonlocal changed
        if not changed and session.facts.get("name") == Fact("Sunita Devi", "confirmed"):
            changed = True
            session.facts["name"] = Fact("Sunita Sharma", "confirmed")
            session.facts["turnover"] = Fact("150000000", "confirmed")  # Confirmed on the AI's card.

    asyncio.run(run_demo(session, send, sleep=sleep))
    assert any("SUNITA SHARMA" in text for text in lines(events))
    assert session.facts["pan_name"] == Fact("SUNITA SHARMA", "confirmed")
    assert "That makes it a Small enterprise." in lines(events)


def test_interrupted_step_runs_again():
    async def scenario():
        session, events, task = await start()
        await until_line(events, "आपका नाम")
        control = session.demo_ctl
        await control.pause()
        await asyncio.wait_for(control.parked.wait(), 2)
        assert "name" not in session.facts
        assert {"type": "demo_state", "state": "paused"} in events
        await control.resume()
        await asyncio.wait_for(task, 20)
        return session, events

    session, events = asyncio.run(scenario())
    said = lines(events)
    assert said.count("आधार पर आपका नाम क्या लिखा है?") == 2
    assert said.index(MOVE_ON["hi"]) == said.index("आधार पर आपका नाम क्या लिखा है?", 4) - 1
    assert session.facts["name"] == Fact("Sunita Devi", "confirmed")
    assert events[-1] == {"type": "demo_state", "state": "done"}


def test_auto_resume_waits_for_an_open_card(quick):
    async def scenario():
        session, states = Session(), []

        async def send(event):
            if event["type"] == "demo_state":
                states.append(event["state"])

        control = DemoControl(session, send, sleep=asyncio.sleep)
        await control.pause()
        control.auto = True
        session.readback_card = ReadbackCard.create("hi", [], [])
        waiting = asyncio.create_task(control.until_resumed())
        await asyncio.sleep(0.2)
        assert not waiting.done() and states[-1] == "waiting"
        session.readback_card = None
        await asyncio.wait_for(waiting, 1)
        return states

    assert asyncio.run(scenario())[-1] == "running"


def test_resume_button_closes_open_widgets():
    async def scenario():
        session, events = Session(), []

        async def send(event):
            events.append(event); ack_fill(session, event)

        control = DemoControl(session, send, sleep=asyncio.sleep)
        await control.pause()
        session.readback_card = card = ReadbackCard.create("hi", [], [])
        session.input_box = box = build_box(session, "gender", "Gender?", [])
        control.wait_secure = True
        await control.resume()
        return control, session, events, card, box

    control, session, events, card, box = asyncio.run(scenario())
    assert not control.paused and not control.open_widget()
    assert {"type": "readback_cancelled", "id": card.id} in events
    assert {"type": "input_closed", "id": box.id} in events


def test_line_waits_for_the_browser_ack():
    """A line waits for the browser to say it was spoken, and a vault value in it is masked before it is spoken,
    shown or kept for the model (also when the model input is built from a raw note)."""
    agent, responses = make_agent(say("Ok."))
    spoken = []

    class Speech:
        async def tts(self, text, lang):
            spoken.append(text)

    async def scenario():
        session, events = Session(), []
        session.vault["pan"] = "ABCDE1234F"

        async def send(event):
            events.append(event); ack_fill(session, event)

        async def never(_seconds):
            await asyncio.Event().wait()

        control = DemoControl(session, send, sleep=never, speech=Speech(), gender="female")
        saying = asyncio.create_task(control.say("PAN ABCDE1234F"))
        while not events:
            await asyncio.sleep(0)
        await asyncio.sleep(0.05)
        assert not saying.done()
        control.ack(events[0]["id"])
        await asyncio.wait_for(saying, 1)
        await agent.turn(session, send, "hello", note=" [It was saying: PAN ABCDE1234F]")
        return events[0], control

    line, control = asyncio.run(scenario())
    assert line["ack"] is True and line["audio_b64"] is None
    assert "ABCDE1234F" not in str([line["text"], spoken, control.last_line, control.note(), responses.calls])
    assert spoken == [line["text"]]


def test_script_switches_to_english():
    _, events = run_script()
    switch = events.index({"type": "transcript", "text": "English please."})
    before = [event["lang"] for event in events[:switch] if event["type"] == "assistant"]
    after = [event["lang"] for event in events[switch:] if event["type"] == "assistant"]
    assert set(before) == {"hi"} and set(after) == {"en"} and after


def test_hindi_verbs_follow_voice_gender():
    assert "काम अकेले चलाती हैं या पार्टनर के साथ? पैन बॉक्स खोलता हूँ।" in lines(run_script(gender="male")[1])
    assert "काम अकेले चलाती हैं या पार्टनर के साथ? पैन बॉक्स खोलती हूँ।" in lines(run_script(gender="female")[1])


def test_portal_action_is_refused_in_a_demo_turn():
    async def send(_event):
        return None

    runner = ToolRunner(Session(), send, allow_portal=False)
    assert asyncio.run(runner.run("portal_action", {"action": "add_plant"})).startswith("refused: The demo")


def test_ai_answers_an_interruption_and_the_script_resumes(quick):
    agent, responses = make_agent(
        calls(function_call("portal_action", action="add_plant")),
        say("A proprietor uses their own PAN. Without one, apply for it first."),
    )

    async def scenario():
        session, events, task = await start()
        await until_line(events, "ITR")
        await session.demo_ctl.interrupt(agent, None, "What if she has no PAN?")
        await asyncio.wait_for(task, 20)
        return session, events

    session, events = asyncio.run(scenario())
    note = next(item["content"] for item in responses.calls[0]["input"] if item.get("role") == "developer")
    assert "Demo walkthrough" in note and f"{form_year()['py']} का ITR भरा था?" in note
    outputs = [item for item in responses.calls[1]["input"] if item.get("type") == "function_call_output"]
    assert outputs[0]["output"].startswith("refused: The demo walkthrough")
    said = lines(events)
    assert "A proprietor uses their own PAN. Without one, apply for it first." in said
    assert said.count(f"{form_year()['py']} का ITR भरा था?") == 2 and MOVE_ON["hi"] in said
    assert {"type": "transcript", "text": "What if she has no PAN?"} in events
    assert [e["action"] for e in events if e["type"] == "portal_action"] == ["generate_otp", "validate_pan", "add_plant"]
    assert events[-1] == {"type": "demo_state", "state": "done"}


def test_slow_ai_moves_on(quick, monkeypatch):
    monkeypatch.setattr(demo, "FIRST_WORDS", 0.05)

    async def slow(**_kwargs):
        await asyncio.sleep(10)

    agent = main.Agent(SimpleNamespace(responses=SimpleNamespace(create=slow)))

    async def scenario():
        session, events, task = await start()
        await until_line(events, "GST")
        await session.demo_ctl.interrupt(agent, None, "Hello?")
        await asyncio.wait_for(task, 20)
        return events

    said = lines(asyncio.run(scenario()))
    assert said.count("GST नंबर है?") == 2 and MOVE_ON["hi"] in said


def test_keyless_typing_pauses_and_resume_carries_on(ws_client, monkeypatch):
    async def slow_demo(session, send, **kwargs):
        async def short(_seconds):
            await asyncio.sleep(0.05)

        await run_demo(session, send, sleep=short, **kwargs)

    monkeypatch.setattr(main, "run_demo", slow_demo)
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "demo"})
        while socket.receive_json()["type"] != "assistant":
            pass
        socket.send_json({"type": "user_text", "text": "Ek minute", "id": "t1"})
        seen = []
        while {"type": "transcript", "text": "Ek minute", "id": "t1"} not in seen:
            seen.append(socket.receive_json())
        assert {"type": "demo_state", "state": "paused"} in seen
        assert not any(event["type"] == "assistant" and "रीसेट" in event["text"] for event in seen)
        socket.send_json({"type": "demo_spoken", "id": "nothing"})
        socket.send_json({"type": "demo_audio", "playing": False})
        socket.send_json({"type": "demo_resume"})
        while (event := socket.receive_json()) != {"type": "demo_state", "state": "running"}:
            assert event["type"] != "error"
        socket.send_json({"type": "reset"})


def test_script_lines_carry_sarvam_audio_and_ack(monkeypatch):
    monkeypatch.setattr(demo_script, "_AUDIO", {})

    class Speech:
        async def tts(self, text, lang):
            return b"mp3" if "ITR" not in text else b""

    _, events = run_script(speech=Speech(), gender="male")
    said = [event for event in events if event["type"] == "assistant"]
    assert said and all(event["ack"] is True and event["id"] for event in said)
    for event in said:
        expected = None if "ITR" in event["text"] else base64.b64encode(b"mp3").decode()
        assert event["audio_b64"] == expected


def test_prewarm_covers_every_line_of_the_script():
    found = asyncio.run(script_lines())
    texts = [text for text, _ in found]
    assert len(texts) > 25 and len(texts) == len(set(found))
    assert MOVE_ON["hi"] in texts and MOVE_ON["en"] in texts and "Sure, English it is." in texts


def test_only_prewarmed_lines_are_shared(monkeypatch):
    monkeypatch.setattr(demo_script, "_AUDIO", {})
    monkeypatch.setattr(demo_script, "SHARED_LINES", set())
    monkeypatch.setattr(demo, "SHARED_LINES", demo_script.SHARED_LINES)

    class Speech:
        async def tts(self, text, lang):
            return b"mp3"

    asyncio.run(demo.prewarm(Speech()))
    shared = len(demo_script._AUDIO)
    assert shared and demo_script.SHARED_LINES == set(asyncio.run(script_lines()))
    assert asyncio.run(demo_script.line_audio(Speech(), "नाम Ravi Kumar, सही है?", "hi")) == b"mp3"
    assert len(demo_script._AUDIO) == shared  # A line with someone's own details is not kept.


def test_browser_acks_lines_and_offers_continue():
    speech = (WEB / "speech.js").read_text()
    drain = speech[speech.index("function drain()"):speech.index("function playOne")]
    assert drain.index("token !== state.token") < drain.index("item.onDone")  # Only a natural end acks.
    app = (WEB / "app.js").read_text() + (WEB / "page.js").read_text()
    assert '"demo_spoken"' in app and '"demo_resume"' in app and '"demo_audio"' in app
    assert 'id="btn-demo-continue"' in (WEB / "index.html").read_text()
    recorder = (WEB / "recorder.js").read_text()
    start = recorder[recorder.index("async function startRecording"):]
    assert start.index("state.demo && !state.config.llm") < start.index("interruptReply()")


def test_demo_can_be_switched_off_for_other_products(ws_client, monkeypatch):
    monkeypatch.setenv("DEMO", "0")
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["config"]["demo"] is False
        socket.send_json({"type": "demo"})
        reply = socket.receive_json()
    assert reply == {"type": "error", "message": "Demo is off on this server."}
    assert "cfg.demo === false" in (WEB / "app.js").read_text()
