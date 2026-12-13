"""Replay conflicting and omitted PAN tools without a live model or any real ID."""

import asyncio

import pytest

from app.session import Session
from app.turns import handle
from tests.conftest import calls, function_call, make_agent, say


@pytest.mark.parametrize("spoken", [True, False])
@pytest.mark.parametrize("explicit", [True, False])
def test_pan_button_after_organisation_answer(spoken, explicit):
    session = Session()
    session.otp_verified = True
    picker = function_call("ask_input", name="organisation_type", options=[], prompt="Type?")
    secure = function_call("ask_secure", kind="pan", prompt="Enter PAN securely")
    replies = [calls(picker, secure), say("Type?")]
    if spoken:
        replies.append(calls(function_call("save_field", name="organisation_type", value="Proprietary")))
    if explicit:
        replies.append(calls(secure))
    agent, _ = make_agent(*replies, say("Use the PAN button."), say("Your PAN card."))
    events = []

    async def send(event):
        events.append(event)

    async def run():
        await handle(session, send, agent, None, {"type": "user_text", "text": "Next"})
        box, = [e for e in events if e["type"] == "input_box"]
        assert box["name"] == "organisation_type"
        assert not any(e["type"] == "secure_box" for e in events)
        events.clear()
        answer = ({"type": "user_text", "text": "I run it alone"} if spoken else
                  {"type": "input_value", "box": box["id"], "value": "Proprietary"})
        await handle(session, send, agent, None, answer)
        assert [e["kind"] for e in events if e["type"] == "secure_box"] == ["pan"]
        assert not any(e["type"] == "input_box" for e in events)
        assert "pan" not in session.vault
        events.clear()
        await handle(session, send, agent, None, {"type": "user_text", "text": "Which card?"})
        assert not any(e["type"] == "secure_box" for e in events)

    asyncio.run(run())


def test_pan_button_after_tapping_correct_on_organisation_card():
    session = Session()
    session.otp_verified = True
    agent, _ = make_agent(
        calls(function_call("save_field", name="organisation_type", value="Proprietary"),
              function_call("read_back", names=["organisation_type"])),
        say("Is that right?"), say("Use the PAN button."),
    )
    events = []

    async def send(event):
        events.append(event)

    async def run():
        await agent.turn(session, send, "[Aadhaar OTP verified]")
        card, = [e for e in events if e["type"] == "readback"]
        assert not any(e["type"] == "secure_box" for e in events)
        events.clear()
        await handle(session, send, agent, None, {"type": "readback_yes", "card": card["id"]})
        assert "organisation_type" in session.filled
        assert [e["kind"] for e in events if e["type"] == "secure_box"] == ["pan"]

    asyncio.run(run())


@pytest.mark.parametrize("verified,has_pan", [(False, False), (True, True)])
def test_no_fallback_before_verification_or_after_pan_entry(verified, has_pan):
    session = Session()
    session.otp_verified = verified
    if has_pan:
        session.vault["pan"] = "ABCDP1234F"
    agent, _ = make_agent(
        calls(function_call("save_field", name="organisation_type", value="Partnership")), say("Next.")
    )
    events = []

    async def send(event):
        events.append(event)

    asyncio.run(agent.turn(session, send, "Partnership", owner_text=True))
    assert not any(e["type"] == "secure_box" for e in events)
