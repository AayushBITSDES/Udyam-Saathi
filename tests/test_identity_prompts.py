"""Replay conflicting and omitted PAN tools without a live model or any real ID."""

import asyncio

import pytest

from app.session import Session
from app.turns import handle
from tests.conftest import ack_fill, calls, function_call, make_agent, say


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
        ack_fill(session, event)  # A stand-in portal that takes every fill.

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


def test_pan_button_waits_behind_another_picker():
    """The model asks gender and PAN together: the picker wins, and PAN follows once it is answered."""
    session = Session()
    session.otp_verified = True
    org = function_call("ask_input", name="organisation_type", options=[], prompt="Type?")
    gender = function_call("ask_input", name="gender", options=[], prompt="Gender?")
    secure = function_call("ask_secure", kind="pan", prompt="Enter PAN securely")
    agent, _ = make_agent(
        calls(org), say("Type?"),
        calls(gender, secure), say("Gender?"),
        say("Use the PAN button."), say("Your PAN card."),
    )
    events = []

    async def send(event):
        events.append(event)

    async def tap(name, value):
        box, = [e for e in events if e["type"] == "input_box" and e["name"] == name]
        events.clear()
        await handle(session, send, agent, None, {"type": "input_value", "box": box["id"], "value": value})

    async def run():
        await handle(session, send, agent, None, {"type": "user_text", "text": "Next"})
        await tap("organisation_type", "Proprietary")
        assert not any(e["type"] == "secure_box" for e in events)
        await tap("gender", "Female")
        assert [e["kind"] for e in events if e["type"] == "secure_box"] == ["pan"]
        events.clear()
        await handle(session, send, agent, None, {"type": "user_text", "text": "Which card?"})
        assert not any(e["type"] == "secure_box" for e in events)

    asyncio.run(run())


def test_pan_button_when_organisation_came_before_otp():
    session = Session()
    agent, _ = make_agent(
        calls(function_call("save_field", name="organisation_type", value="Proprietary")), say("Next."),
        say("Verified."),
    )
    events = []

    async def send(event):
        events.append(event)

    async def run():
        await agent.turn(session, send, "I run it alone", owner_text=True)
        assert not any(e["type"] == "secure_box" for e in events)
        session.otp_verified = True
        await agent.turn(session, send, "[The owner entered the OTP and it was verified.]")
        assert [e["kind"] for e in events if e["type"] == "secure_box"] == ["pan"]

    asyncio.run(run())


def test_name_is_not_guessed_on_a_turn_the_owner_did_not_speak():
    """After the Aadhaar box, the model saved a business name (or its own question) as the Aadhaar name."""
    session = Session()
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Tata Service"),
              function_call("read_back", names=["name"])),
        say("Full name as on Aadhaar?"),
    )
    events = []

    async def send(event):
        events.append(event)

    asyncio.run(agent.turn(session, send, "[Owner typed Aadhaar number in the secure box ✓]"))
    assert "name" not in session.facts
    assert not any(e["type"] == "readback" for e in events)


@pytest.mark.parametrize("text,owner", [
    ("Mera naam Aayush Khare hai", True),
    ("[Owner uploaded a aadhaar photo. Read back the extracted details.]\nname: Aayush Khare", False),
])
def test_name_is_saved_from_the_owner_or_a_photo(text, owner):
    session = Session()
    if not owner:
        session.photo_names = {"name": "Aayush Khare"}  # What document_note records from the photo reader.
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Aayush Khare"),
              function_call("read_back", names=["name"])),
        say("Right?"),
    )
    events = []

    async def send(event):
        events.append(event)

    asyncio.run(agent.turn(session, send, text, owner_text=owner))
    assert session.facts["name"].value == "Aayush Khare"
    assert any(e["type"] == "readback" for e in events)


def test_pan_name_matching_aadhaar_saves_without_owner_speech():
    from app.session import Fact
    session = Session()
    session.facts["name"] = Fact("Aayush Khare", "confirmed")
    agent, _ = make_agent(calls(function_call("save_field", name="pan_name", value="Aayush Khare")), say("Done."))

    async def send(event):
        pass

    asyncio.run(agent.turn(session, send, "[The owner entered the OTP and it was verified.]"))
    assert session.facts["pan_name"].status == "confirmed"


def test_no_picker_while_the_aadhaar_name_is_missing():
    """After the Aadhaar box the model asked for the name but showed the organisation picker under it."""
    session = Session()
    session.vault["aadhaar"] = "234567890124"
    agent, _ = make_agent(
        calls(function_call("ask_input", name="organisation_type", options=[], prompt="Type?")),
        say("Full name as on Aadhaar?"),
    )
    events = []

    async def send(event):
        events.append(event)

    asyncio.run(agent.turn(session, send, "[Owner typed Aadhaar number in the secure box ✓]"))
    assert not any(e["type"] == "input_box" for e in events)


@pytest.mark.parametrize("text,photo,value", [
    ("[Owner typed Aadhaar number in the secure box ✓]", {}, "Owner"),  # A word from the notification.
    ("[Owner uploaded a aadhaar photo.]\naddress: Station Road, Kalyan", {}, "Kalyan"),  # A place on the card.
    ("[Owner uploaded a aadhaar photo.]\nname: Sunita Devi", {"name": "Sunita Devi"}, "Sunita"),  # Cut short.
    ("[Owner uploaded a pan photo.]\nname: Sunita Devi", {"pan_name": "Sunita Devi"}, "Sunita Devi"),  # PAN's field.
])
def test_a_silent_turn_saves_only_the_exact_name_a_photo_read(text, photo, value):
    session = Session()
    session.photo_names = photo
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value=value), function_call("read_back", names=["name"])),
        say("Name?"),
    )
    events = []

    async def send(event):
        events.append(event)

    asyncio.run(agent.turn(session, send, text))
    assert "name" not in session.facts
    assert not any(e["type"] == "readback" for e in events)


def test_a_dropped_pan_can_be_offered_again():
    from app.agent import pan_due
    from app.session import Fact
    session = Session()
    session.otp_verified = True
    session.facts["organisation_type"] = Fact("Proprietary", "confirmed")
    session.pan_offered = True
    assert not pan_due(session)
    session.store_vault("pan", "ABCDP1234F", confirmed=False)
    session.retire("pan")  # A later photo found no PAN, so the staged one is dropped.
    assert pan_due(session)


def test_a_confirmed_choice_picker_never_comes_back():
    """Live: the confirmed organisation picker showed again under the PAN date-of-birth question."""
    from app.session import Fact
    session = Session()
    session.facts["organisation_type"] = Fact("Proprietary", "confirmed")
    agent, _ = make_agent(
        calls(function_call("ask_input", name="organisation_type", options=[], prompt="Date of birth on PAN?")),
        say("PAN par janmatithi batayiye."),
    )
    events = []

    async def send(event):
        events.append(event)

    asyncio.run(agent.turn(session, send, "Haan PAN par bhi Aayush Khare hai", owner_text=True))
    assert not any(e["type"] == "input_box" for e in events)
    assert session.facts["organisation_type"] == Fact("Proprietary", "confirmed")


def test_a_spoken_change_of_a_confirmed_choice_still_saves():
    from app.session import Fact
    session = Session()
    session.facts["organisation_type"] = Fact("Proprietary", "confirmed")
    agent, _ = make_agent(calls(function_call("save_field", name="organisation_type", value="Partnership")), say("Done."))

    async def send(event):
        pass

    asyncio.run(agent.turn(session, send, "Partnership kar do", owner_text=True))
    assert session.facts["organisation_type"] == Fact("Partnership", "confirmed")
