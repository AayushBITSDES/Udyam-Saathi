"""F008: a fill counts as on the portal only when the portal positively acknowledges that attempt.
Dispatched is not applied: tool results, the per-turn state and portal-action prerequisites all keep
the two apart, and stale, duplicate, failed or absent acknowledgements never mark a field filled."""

import asyncio

import pytest

from app.demo import DemoControl
from app.demo_script import Interrupted
from app.fields import Refused, confirm
from app.session import Fact, Session
from app.tools import ToolRunner
from tests.conftest import calls, function_call, make_agent, say, send_turn


def capturing(session):
    sent = []

    async def send(event):
        # No portal here: nothing acknowledges a fill unless a test settles the attempt itself.
        sent.append(dict(event))

    return sent, send


def fills(sent):
    return [event for event in sent if event.get("type") == "portal_fill"]


def test_a_dispatched_fill_is_sent_not_filled_until_the_portal_acknowledges_it():
    async def go():
        session, sent = Session(), []
        sent, send = capturing(session)
        runner = ToolRunner(session, send, heard="Female")
        result = await runner.save_field("gender", "Female")  # A choice: confirmed and dispatched at once.
        attempt = fills(sent)[0]
        assert "sent to the portal" in result and "filled on the portal" not in result
        assert "gender" not in session.filled and session.awaiting_fill("gender")
        state = session.turn_state()
        assert "confirmed taking (only these are on the form): none" in state
        assert "not yet confirmed taken: gender" in state
        assert session.apply_fill_ack(attempt["fill"], True)
        assert "gender" in session.filled and not session.awaiting_fill("gender")
        assert "on the form): gender" in session.turn_state()
        return session

    session = asyncio.run(go())
    assert session.fill_counts["gender"] == 1


def test_a_failed_acknowledgement_never_counts_as_filled_and_blocks_the_dependent_action():
    async def go():
        session, sent = Session(), []
        sent, send = capturing(session)
        session.store_vault("aadhaar", "234567890124")
        session.facts["name"] = Fact("Sunita Devi", "confirmed")
        runner = ToolRunner(session, send)
        await runner.fill_portal(["aadhaar", "name"])
        for event in fills(sent):
            assert not session.apply_fill_ack(event["fill"], False)
        assert not session.filled and session.fill_failed == {"aadhaar", "name"}
        assert "did not take aadhaar, name" in session.turn_state()
        with pytest.raises(Refused, match="did not take"):
            await runner.portal_action("generate_otp")
        return sent

    sent = asyncio.run(go())
    assert not any(event.get("action") == "generate_otp" for event in sent)


def test_a_stale_acknowledgement_for_a_superseded_value_is_ignored():
    async def go():
        session, sent = Session(), []
        sent, send = capturing(session)
        await confirm(session, send, "business_name", "Asha Catering")
        first = fills(sent)[-1]
        await confirm(session, send, "business_name", "Asha Foods")  # A correction supersedes the first try.
        second = fills(sent)[-1]
        assert not session.apply_fill_ack(first["fill"], True)  # Stale: the current value is the correction.
        assert "business_name" not in session.filled
        assert session.apply_fill_ack(second["fill"], True)
        assert "business_name" in session.filled
        return session

    session = asyncio.run(go())
    assert session.fill_counts["business_name"] == 2  # Both dispatches advance the revision, neither ack does.


def test_a_duplicate_or_unknown_acknowledgement_changes_nothing():
    async def go():
        session, sent = Session(), []
        sent, send = capturing(session)
        await confirm(session, send, "gender", "Female")
        attempt = fills(sent)[0]
        assert session.apply_fill_ack(attempt["fill"], True)
        assert not session.apply_fill_ack(attempt["fill"], True)  # Duplicate.
        assert not session.apply_fill_ack("no-such-attempt", True)
        assert not session.apply_fill_ack(None, True)
        assert not session.apply_fill_ack(1234, True)
        return session

    session = asyncio.run(go())
    assert session.filled == {"gender"} and session.fill_counts["gender"] == 1


def test_an_acknowledgement_for_a_value_no_longer_confirmed_does_not_fill_it():
    async def go():
        session, sent = Session(), []
        sent, send = capturing(session)
        await confirm(session, send, "business_name", "Asha Catering")
        attempt = fills(sent)[0]
        session.facts["business_name"] = Fact("Asha Foods", "pending")  # Corrected, not yet confirmed.
        assert not session.apply_fill_ack(attempt["fill"], True)
        assert "business_name" not in session.filled
        return session

    asyncio.run(go())


def test_an_absent_acknowledgement_leaves_the_field_merely_sent():
    async def go():
        session, sent = Session(), []
        sent, send = capturing(session)
        session.store_vault("aadhaar", "234567890124")
        session.facts["name"] = Fact("Sunita Devi", "confirmed")
        runner = ToolRunner(session, send)
        await runner.fill_portal(["aadhaar", "name"])  # The portal never answers.
        reply = await runner.portal_action("generate_otp")
        return session, sent, reply

    session, sent, reply = asyncio.run(go())
    # Dispatch order on the portal still runs the action after the fills, so it may be sent; but
    # nothing may be described as on the form, and no acknowledgement was invented.
    assert any(event.get("action") == "generate_otp" for event in sent)
    assert not session.filled and set(session.pending_fills.values()) == {
        ("aadhaar", "234567890124"), ("name", "Sunita Devi"),
    }


def test_a_correction_acknowledged_on_the_form_still_drops_the_otp():
    async def go():
        session, sent = Session(), []
        sent, send = capturing(session)
        session.store_vault("aadhaar", "234567890124")
        session.facts["name"] = Fact("Sunita Devi", "confirmed")
        runner = ToolRunner(session, send)
        await runner.fill_portal(["aadhaar", "name"])
        for event in fills(sent):
            session.apply_fill_ack(event["fill"], True)
        assert session.verify_otp(session.otp_revisions.copy())
        await confirm(session, send, "name", "Sunita Devi Patil")  # The correction is dispatched...
        assert not session.otp_verified and session.otp_cleared  # ...and the server OTP drops on dispatch.
        attempt = fills(sent)[-1]
        assert session.apply_fill_ack(attempt["fill"], True)  # Landing it keeps the OTP dropped.
        assert not session.otp_verified and session.otp_cleared
        assert "no longer counts" in session.turn_state()
        return session

    asyncio.run(go())


def test_pending_attempts_die_with_the_destination_change():
    async def go():
        session, sent = Session(), []
        sent, send = capturing(session)
        await confirm(session, send, "gender", "Female")
        attempt = fills(sent)[0]
        session.recheck_all()  # The form changed kind: in-flight attempts belong to the old form.
        assert not session.pending_fills
        assert not session.apply_fill_ack(attempt["fill"], True)
        assert "gender" not in session.filled
        return session

    asyncio.run(go())


def test_the_acknowledgement_carries_no_value_back(ws_client):
    # The chat-level ack is keyed by fill id alone: a spoofed name or an extra value in the message
    # cannot change which server-side value is settled, and the id is the only thing echoed.
    agent, responses = make_agent(
        calls(function_call("save_field", name="gender", value="Female")), say("Noted."),
        say("Done."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()  # hello
        events = send_turn(socket, "user_text", text="mahila")
        attempt = next(e for e in events if e["type"] == "portal_fill")
        assert set(attempt) == {"type", "name", "value", "fill"}
        socket.send_json({"type": "portal_fill_ack", "fill": attempt["fill"], "name": "pan",
                          "value": "SPOOFED0000", "ok": True})  # A name/value the server must ignore.
        send_turn(socket, "user_text", text="thanks")
    state = str(responses.calls[-1]["input"])
    assert "confirmed taking (only these are on the form): gender" in state
    assert "SPOOFED" not in state


def test_phone_cannot_acknowledge_a_server_browser_job(ws_client, monkeypatch):
    from app import main
    from tests.test_browser_portal import FakeDriver

    async def opened(*args):
        return FakeDriver()

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", opened)
    agent, responses = make_agent(
        calls(function_call("save_field", name="gender", value="Female")), say("Noted."), say("OK."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        assert socket.receive_json()["mode"] == "browser"
        attempt = fills(send_turn(socket, "user_text", text="Female"))[0]
        socket.send_json({"type": "portal_fill_ack", "fill": attempt["fill"], "ok": True})
        send_turn(socket, "user_text", text="Thanks")
    assert "not yet confirmed taken: gender" in str(responses.calls[-1]["input"])


def test_phone_relays_real_iframe_receipts_without_values(live_server, monkeypatch):
    import json
    from tests.test_browser_ui import phone

    monkeypatch.setenv("PORTAL_MODE", "iframe")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def go():
        async with phone(live_server) as page:
            await page.evaluate("""() => {
                Udyam.ws.emit({type:'portal_fill', name:'aadhaar', value:'234567890124', fill:'good'});
                Udyam.ws.emit({type:'portal_fill', name:'unknown', value:'x', fill:'bad'});
            }""")
            async with asyncio.timeout(10):
                while True:
                    sent = [json.loads(s) for s in page.sent if isinstance(s, str) and 'portal_fill_ack' in s]
                    if len(sent) >= 2:
                        break
                    await asyncio.sleep(0.05)
            assert not page.errors
            assert sent == [
                {"type": "portal_fill_ack", "fill": "good", "name": "aadhaar", "ok": True},
                {"type": "portal_fill_ack", "fill": "bad", "name": "unknown", "ok": False},
            ]

    asyncio.run(go())


def test_missing_readback_is_not_success():
    from tests.test_browser_portal import FakePage, driver_for

    async def go():
        driver = driver_for(FakePage())  # No readback from any of the controls.
        try:
            for name, value in (("name", "Sunita"), ("gender", "Female"), ("state", "Maharashtra")):
                assert await driver.fill(name, value) is False
        finally:
            await driver.close()

    asyncio.run(go())


def test_superseding_a_pending_pan_attempt_invalidates_approval():
    async def go():
        session = Session()
        _, send = capturing(session)
        control = DemoControl(session, send, sleep=_instant)
        first = session.begin_fill("pan_name", "Sunita")
        approved = control.pan_revision()
        session.facts["pan_name"] = Fact("Sunita Devi", "confirmed")
        second = session.begin_fill("pan_name", "Sunita Devi")
        assert not session.apply_fill_ack(first, True)
        assert session.apply_fill_ack(second, True)
        assert control.pan_revision() > approved

    asyncio.run(go())


def test_rejected_dispatch_cannot_leave_a_pending_fill():
    async def reject(event):
        if event["type"] == "portal_fill":
            raise Refused("Interrupted")

    session = Session()
    with pytest.raises(Refused):
        asyncio.run(confirm(session, reject, "gender", "Female"))
    assert session.facts["gender"].status == "confirmed"
    assert not session.pending_fills and not session.filled


async def _instant(_seconds):
    return None


def test_the_demo_closing_wait_ends_on_the_last_acknowledgement_not_on_pacing_sleeps():
    """check_fills must not burn its bound on fake pacing sleeps while real acknowledgements are still
    travelling: with an instant injected sleep it still waits (in real time) for the event the last
    acknowledgement sets, and a cut-in interrupts that wait so the step can re-run on resume."""
    async def go():
        session, sent = Session(), []

        async def send(event):
            sent.append(dict(event))  # No portal here: fills stay outstanding until settled below.

        control = DemoControl(session, send, sleep=_instant)
        await confirm(session, send, "gender", "Female")
        attempt = next(iter(session.pending_fills))
        waiting = asyncio.ensure_future(control.check_fills())
        await asyncio.sleep(0.05)  # Real time passes; the instant pacing sleep cannot settle anything.
        assert not waiting.done() and session.pending_fills
        await control.pause()  # Someone cuts in: the wait stops at once, never half-applied.
        with pytest.raises(Interrupted):
            await asyncio.wait_for(waiting, 2)
        await control.resume()
        asyncio.get_running_loop().call_later(0.05, session.apply_fill_ack, attempt, True)
        await asyncio.wait_for(control.check_fills(), 2)  # Ends on the acknowledgement, well before FILL_WAIT.
        assert not session.pending_fills and "gender" in session.filled
        return control

    asyncio.run(go())


def test_the_demo_closing_wait_is_bounded_when_the_portal_never_acknowledges(monkeypatch):
    import app.demo_script as demo_script

    monkeypatch.setattr(demo_script, "FILL_WAIT", 0.2)

    async def go():
        session, sent = Session(), []

        async def send(event):
            sent.append(dict(event))

        control = DemoControl(session, send, sleep=_instant)
        await confirm(session, send, "gender", "Female")
        await asyncio.wait_for(control.check_fills(), 2)  # Gives up: the fill is still merely sent.
        assert session.pending_fills and "gender" not in session.filled
        assert "not yet confirmed taken: gender" in session.turn_state()

    asyncio.run(go())
