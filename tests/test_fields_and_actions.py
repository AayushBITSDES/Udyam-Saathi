import asyncio

import pytest

from app.agent import plain_yes
from app.demo import run_demo
from app.fields import OPTIONAL_FIELDS
from app.readback import confirm_card
from app.session import Session
from app.tools import FIELDS, ToolRunner


def run_tool(coro):
    return asyncio.run(coro)


def test_removed_fields_and_choices_are_rejected():
    async def go():
        events = []

        async def send(event):
            events.append(event)

        runner = ToolRunner(Session(), send, {})
        assert "address" not in FIELDS
        assert (await runner.run("save_field", {"name": "address", "value": "12 MG Road"})).startswith("refused:")
        assert (await runner.run("save_field", {"name": "activity", "value": "Trading"})).startswith("refused:")
        assert (await runner.run("save_field", {"name": "activity", "value": "Services"})).startswith("activity is pending")

    run_tool(go())


@pytest.mark.parametrize(("name", "valid", "invalid"), [
    ("pan_dob", "12/08/1986", ("31/02/1986", "1986-08-12", "12-08-1986", "12/08/86")),
    ("incorporation_date", "15/03/2024", ("00/03/2024", "15/13/2024", "2024/03/15")),
    ("email", "sunita.tiffin@example.com", ("bad", "a@b", "@example.com", "a b@c.com", "a@b..com", "a@b.c")),
    ("itr_filed", "No", ("Maybe", "no", "N")),
    ("social_category", "OBC", ("general", "EWS")),
    ("gender", "Female", ("Woman", "female")),
    ("divyang", "Yes", ("y", "No ")),
    ("workers_other", "0", ("-1", "1.5", "two")),
    ("bank_name", "State Bank of India", ("", "   ")),
    ("address_flat", "12", ("", " 12")),
    ("address_village", "Kalyan", ("", "Kalyan ")),
    ("address_city", "Kalyan", ("", " ")),
    ("pan_name", "SUNITA DEVI", ("", "SUNITA DEVI ")),
])
def test_new_field_validators(name, valid, invalid):
    async def go():
        async def send(_):
            pass

        runner = ToolRunner(Session(), send, {})
        assert (await runner.run("save_field", {"name": name, "value": valid})).startswith(f"{name} is pending")
        for bad in invalid:
            assert (await runner.run("save_field", {"name": name, "value": bad})).startswith("refused:")

    run_tool(go())


def test_optional_fields_follow_confirm_flow_when_provided():
    async def go():
        events = []

        async def send(event):
            events.append(event)

        session = Session()
        runner = ToolRunner(session, send, {})
        for name, value in (
            ("address_premises", "Sai Krupa"),
            ("address_block", "B"),
            ("address_road", "Station Road"),
            ("workers_other", "1"),
        ):
            assert name in OPTIONAL_FIELDS
            assert "pending" in await runner.run("save_field", {"name": name, "value": value})
        await runner.run("read_back", {"names": list(OPTIONAL_FIELDS)})
        confirmed = await confirm_card(session, send, require_last=True)
        assert set(confirmed or ()) == OPTIONAL_FIELDS
        await runner.run("confirm_fields", {"names": list(OPTIONAL_FIELDS)})
        result = await runner.run("fill_portal", {"names": list(OPTIONAL_FIELDS)})
        assert result.startswith("Sent to the portal:")
        assert session.filled >= OPTIONAL_FIELDS

    run_tool(go())


def test_validate_pan_refuses_until_all_four_fields_confirmed_and_filled():
    async def go():
        events = []

        async def send(event):
            events.append(event)

        session = Session()
        runner = ToolRunner(session, send, {})
        assert (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")

        # Photo PAN still pending confirmation must be refused even if other fields are filled.
        session.store_vault("pan", "DEMOX0042Z", confirmed=False)
        for name, value in (("organisation_type", "Proprietary"), ("pan_name", "SUNITA DEVI"), ("pan_dob", "12/08/1986")):
            await runner.run("save_field", {"name": name, "value": value})
        await runner.run("read_back", {"names": ["organisation_type", "pan_name", "pan_dob"]})
        assert await confirm_card(session, send, require_last=True) == ["organisation_type", "pan_name", "pan_dob"]
        await runner.run("confirm_fields", {"names": ["organisation_type", "pan_name", "pan_dob"]})
        await runner.run("fill_portal", {"names": ["organisation_type", "pan_name", "pan_dob"]})
        assert (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")

        # Confirming PAN via read_back still requires fill_portal(["pan"]).
        await runner.run("read_back", {"names": ["pan"]})
        assert await confirm_card(session, send, require_last=True) == ["pan"]
        await runner.run("confirm_fields", {"names": ["pan"]})
        assert (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")

        await runner.run("fill_portal", {"names": ["pan"]})
        pan_result = await runner.run("portal_action", {"action": "validate_pan"})
        assert pan_result.startswith("PAN validation requested")
        assert {"type": "portal_action", "action": "validate_pan"} in events

        # Editing a filled field drops it from filled until re-confirmed and re-filled.
        await runner.run("save_field", {"name": "pan_name", "value": "SUNITA K DEVI"})
        assert (await runner.run("portal_action", {"action": "validate_pan"})).startswith("refused:")

    run_tool(go())


def test_demo_readback_replies_are_plain_yes_and_copy_is_casual():
    events = []

    async def go():
        async def send(event):
            events.append(event)

        async def no_sleep(_):
            pass

        await run_demo(Session(), send, sleep=no_sleep)

    asyncio.run(go())
    forbidden = ("पंजीकरण", "एकल स्वामित्व", "साझेदार", "उपकरण", "घोषणा", "agent", "on your behalf")
    tapped = 0
    for idx, event in enumerate(events):
        if event["type"] == "assistant":
            lower = event["text"].lower()
            assert not any(word in lower for word in forbidden), event["text"]
        if event["type"] == "readback":
            confirmed_idx = next(
                i for i in range(idx + 1, len(events))
                if events[i]["type"] == "readback_confirmed" and events[i]["id"] == event["id"]
            )
            between = events[idx + 1:confirmed_idx]
            if any(e["type"] == "demo_tap_readback" and e["id"] == event["id"] for e in between):
                tapped += 1
            else:
                reply = next(e["text"] for e in between if e["type"] == "transcript")
                assert plain_yes(reply), reply
    assert tapped >= 2
