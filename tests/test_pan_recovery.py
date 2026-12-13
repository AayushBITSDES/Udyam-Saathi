"""Live PAN rejection recovery: allowlisted reasons only, owner confirmation before a correction is refilled,
no retry of unchanged mismatched details, one safe retry for a temporary failure, bounded retries overall."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from app.fields import cancel_card
from app.session import Fact, Session
from app.tools import ToolRunner
from app.turns import handle
from tests.conftest import make_agent, say, send_turn


def pan_session(name="SUNITA K DEVI", dob="12/08/1986"):
    """PAN details confirmed and on the portal, ready for validate_pan."""
    session = Session()
    session.vault["pan"] = "ABCDP1234F"
    values = {"organisation_type": "Proprietary", "pan_name": name, "pan_dob": dob}
    for field, value in values.items():
        session.facts[field] = Fact(value, "confirmed")
    session.filled.update([*values, "pan"])
    return session


def runner_for(session, **kwargs):
    events = []

    async def send(event):
        events.append(event)

    return ToolRunner(session, send, **kwargs), events


def run(coro):
    return asyncio.run(coro)


def test_temporary_failure_allows_one_safe_retry_and_no_more():
    async def go():
        session = pan_session()
        session.pan_validation_failed("temporary")
        runner, events = runner_for(session)

        first = await runner.run("portal_action", {"action": "validate_pan"})
        second = await runner.run("portal_action", {"action": "validate_pan"})

        assert not first.startswith("refused:")
        assert second.startswith("refused:") and "try again shortly" in second
        sent = [e for e in events if e.get("action") == "validate_pan"]
        assert len(sent) == 1  # Same details, no change, exactly one retry.

    run(go())


def test_name_mismatch_requires_a_changed_owner_confirmed_and_refilled_value():
    async def go():
        session = pan_session(name="SUNITA K DEVI")
        session.pan_validation_failed("name_mismatch")
        runner, events = runner_for(session)

        assert (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")
        assert (await runner.run("save_field", {"name": "pan_name", "value": "SUNITA K DEVI"})).startswith(
            "refused:"
        )  # The unchanged value is refused outright.

        saved = await runner.run("save_field", {"name": "pan_name", "value": "SUNITA DEVI"})
        assert session.facts["pan_name"].status == "pending"
        assert "confirm" in saved.lower()
        assert not [e for e in events if e["type"] == "portal_fill" and e["name"] == "pan_name"]
        assert (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")

        # The owner checks the corrected name on a card; only then is it filled and may PAN be revalidated.
        card_runner, _ = runner_for(session, defer_readback=True)
        await card_runner.run("read_back", {"names": ["pan_name"]})
        card = card_runner.pending_card
        assert card is not None and card.unchanged(session)
        session.readback_card = card
        session.note_sent(f"readback:{card.id}")
        confirm_runner, confirm_events = runner_for(session)
        confirm_runner.answering_card = card.id
        confirm_runner.heard = "haan sahi hai"
        confirmed = await confirm_runner.run("confirm_fields", {"names": ["pan_name"]})
        assert not confirmed.startswith("refused:")
        assert session.facts["pan_name"] == Fact("SUNITA DEVI", "confirmed")
        assert [e for e in confirm_events if e["type"] == "portal_fill" and e["value"] == "SUNITA DEVI"]

        assert not (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")

    run(go())


def test_same_as_aadhaar_shortcut_needs_the_owner_check_during_recovery():
    async def go():
        session = pan_session(name="SUNITA K DEVI")
        session.facts["name"] = Fact("Sunita Devi", "confirmed")  # The shortcut would normally auto-confirm.
        session.pan_validation_failed("name_mismatch")
        runner, events = runner_for(session)

        result = await runner.run("save_field", {"name": "pan_name", "value": "SUNITA DEVI"})

        assert session.facts["pan_name"].status == "pending"
        assert not [e for e in events if e["type"] == "portal_fill"]
        assert "read_back card" in result

    run(go())


def test_dob_mismatch_is_corrected_through_a_card():
    async def go():
        session = pan_session()
        session.pan_validation_failed("dob_mismatch")
        runner, events = runner_for(session)

        assert (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")
        saved = await runner.run("save_field", {"name": "pan_dob", "value": "13/08/1986"})
        assert session.facts["pan_dob"].status == "pending"
        assert not [e for e in events if e["type"] == "portal_fill" and e["name"] == "pan_dob"]
        assert (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")

    run(go())


def test_unknown_failure_is_a_clarification_and_success_clears_recovery():
    async def go():
        session = pan_session()
        session.pan_validation_failed("other")
        runner, _ = runner_for(session)

        refused = await runner.run("portal_action", {"action": "validate_pan"})
        assert refused.startswith("refused:") and "unknown reason" in refused

        session.pan_validation_succeeded()
        assert session.pan_recovery == {}
        assert not (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")

    run(go())


@pytest.mark.parametrize("code", ["name_mismatch", "temporary"])
@pytest.mark.parametrize("later", ["other", "no_consent", None])
def test_generic_failure_cannot_clear_recovery(code, later):
    async def go():
        session = pan_session()
        agent = AsyncMock()
        agent.turn.return_value = ("Please check the form.", "en")
        send = AsyncMock()
        event = {"type": "portal_event", "event": "pan_validated", "ok": False}
        await handle(session, send, agent, None, {**event, "code": code})
        if code == "temporary":
            session.pan_retry_sent()
        budget = dict(session.pan_recovery)
        await handle(session, send, agent, None, {**event, "code": later})
        assert session.pan_recovery == budget
        runner, events = runner_for(session)
        assert (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")
        assert not events
    run(go())


@pytest.mark.parametrize("event", [
    {"event": "pan_validated", "ok": False, "code": "name_mismatch"},
    {"event": "form_issue", "code": "pan_name"},
])
def test_old_official_pan_notice_does_not_reject_the_current_details(event):
    async def go():
        session = pan_session()
        session.official = True
        runner, _ = runner_for(session)
        assert not (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")
        session.facts["pan_name"] = Fact("SUNITA DEVI", "confirmed")
        session.mark_filled("pan_name", "SUNITA DEVI")
        agent = AsyncMock()
        agent.turn.return_value = ("Please check the form.", "en")
        await handle(session, AsyncMock(), agent, None, {"type": "portal_event", **event})
        assert not session.pan_recovery
        assert agent.turn.await_args.kwargs["clarify_only"]
        assert "retry portal_action" not in agent.turn.await_args.args[2]
    run(go())


def test_retries_after_a_rejection_are_bounded():
    async def go():
        session = pan_session()
        session.pan_validation_failed("name_mismatch")
        runner, events = runner_for(session)

        session.pan_retry_sent()
        session.pan_retry_sent()
        refuse = await runner.run("portal_action", {"action": "validate_pan"})
        assert refuse.startswith("refused:") and "already retried" in refuse
        assert not [e for e in events if e.get("action") == "validate_pan"]

    run(go())


@pytest.mark.parametrize(("code", "guide"), [
    ("name_mismatch", ("read_back card", "Aadhaar")),
    ("dob_mismatch", ("PAN card", "read_back card")),
    ("temporary", ("same details", "try again shortly")),
])
def test_live_rejections_reach_the_model_as_fixed_guidance_without_raw_errors(ws_client, code, guide):
    raw = "OTP 654321 raw server error: bad input"
    agent, responses = make_agent(say("Let me check the PAN card."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(
            socket, "portal_event", event="pan_validated", ok=False, code=code, reason=raw, detail=raw,
        )

    note = responses.calls[0]["input"][-1]["content"]
    for phrase in guide:
        assert phrase in note, note
    assert "654321" not in note and "bad input" not in note and "raw server error" not in note
    assert "654321" not in json.dumps(events)


def test_recovery_state_is_in_the_model_state_on_the_next_turn(ws_client):
    agent, responses = make_agent(say("Let us check."), say("Okay."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "portal_event", event="pan_validated", ok=False, code="name_mismatch")
        send_turn(socket, "user_text", text="The PAN shows the same name")

    state = json.dumps(responses.calls[1]["input"], ensure_ascii=False)
    assert "PAN validation rejected the pan_name" in state
    assert "confirm" in state and "Never retry unchanged details" in state


def test_reopening_or_rechecking_the_form_drops_a_pending_recovery():
    session = pan_session()
    session.pan_validation_failed("name_mismatch")
    session.clear_portal_approvals(reopened=True)
    assert session.pan_recovery == {}
    session.pan_validation_failed("dob_mismatch")

    async def noop(event):
        return None

    run(cancel_card(session, noop))
    session.recheck_all()
    assert session.pan_recovery == {}
