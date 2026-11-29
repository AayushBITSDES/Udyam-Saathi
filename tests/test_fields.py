"""Form field validation, NIC eligibility and classification limits."""

import asyncio
import json

import pytest

from app.nic import find_nic
from app.session import Session
from app.tools import NO_CARD, ToolRunner, classify


@pytest.mark.parametrize(("name", "value", "display", "invalid"), [
    ("pin", "421301", "421301", ("021301",)),
    ("mobile", "9876543210", "9876543210", ("12345",)),
    ("email", "sunita.tiffin@example.com", "sunita.tiffin@example.com", ("a@b", "a@b..com")),
    ("pan_dob", "12/08/1986", "12/08/1986", ("31/02/1986", "1986-08-12")),
    ("start_date", "15/03/2024", "15/03/2024", ("31/02/2024",)),
    ("incorporation_date", "15/03/2024", "15/03/2024", ("15/13/2024",)),
    ("investment", "50,000", "50,000", ("-50000", "50,000.75")),
    ("workers_male", "2", "2", ("1.2",)),
    ("workers_other", "0", "0", ("-1", "two")),
    ("state", "maharashtra", "Maharashtra", ("महाराष्ट्र",)),
    ("activity", "Services", "Services", ("Trading",)),
    ("gender", "Female", "Female", ("Woman",)),
    ("itr_filed", "No", "No", ("Maybe",)),
    ("social_category", "OBC", "OBC", ("EWS",)),
    ("divyang", "Yes", "Yes", ("y",)),
    ("bank_name", "State Bank of India", "State Bank of India", ("",)),
    ("address_flat", "12", "12", ("",)),
    ("address_village", "Kalyan", "Kalyan", ("",)),
    ("address_city", "Kalyan", "Kalyan", ("",)),
    ("pan_name", "SUNITA DEVI", "SUNITA DEVI", ("",)),
])
def test_save_field_enforces_the_form_contract(name, value, display, invalid):
    async def go():
        events = []

        async def send(event):
            events.append(event)

        runner = ToolRunner(Session(), send)
        for bad in invalid:
            assert (await runner.run("save_field", {"name": name, "value": bad})).startswith("refused:")
        assert not events
        await runner.run("save_field", {"name": name, "value": value})
        if name in NO_CARD:  # Yes/no and short choices need no card: confirmed and filled at once.
            assert events == [{"type": "field", "name": name, "status": "confirmed", "display": display},
                              {"type": "portal_fill", "name": name, "value": display}]
        else:
            assert events == [{"type": "field", "name": name, "status": "pending", "display": display}]

    asyncio.run(go())


def test_save_field_refuses_non_fields_and_secure_fields():
    async def go():
        events = []

        async def send(event):
            events.append(event)

        runner = ToolRunner(Session(), send)
        rejected = {
            "address": "12 MG Road", "aadhaar": "234567890124", "pan": "ABCDP1234F",
            "bank_account": "90000000000",
        }
        for name, value in rejected.items():
            assert (await runner.run("save_field", {"name": name, "value": value})).startswith("refused:")
        assert not events

    asyncio.run(go())


def test_nic_eligibility_and_trade_hint():
    async def go():
        runner = ToolRunner(Session(), lambda _event: asyncio.sleep(0))
        excluded = json.loads(await find_nic("01111"))[0]
        assert excluded["note"] == "excluded: not covered by Udyam"
        assert "note" not in json.loads(await find_nic("01462"))[0]
        trade = json.loads(await find_nic("47110"))[0]
        assert trade["code"] == "47110"
        assert trade["activity_hint"] == "Services"
        assert trade["note"] == "trade: Udyam benefits limited to priority sector lending"
        assert "pending" in await runner.run("save_field", {"name": "nic_code", "value": "56210 Event catering"})
        for code in ("01111", "99999", "562100", "56210 Manufacture of bread"):
            assert (await runner.run("save_field", {"name": "nic_code", "value": code})).startswith("refused:")

    asyncio.run(go())


@pytest.mark.parametrize(("investment", "turnover", "label"), [
    (25_000_000, 100_000_000, "Micro"),
    (25_000_000, 100_000_001, "Small"),
    (250_000_000, 1_000_000_000, "Small"),
    (250_000_001, 1, "Medium"),
    (1_250_000_000, 5_000_000_000, "Medium"),
    (1_250_000_000, 5_000_000_001, "Above the Medium limits."),
])
def test_classification_at_thresholds(investment, turnover, label):
    assert asyncio.run(classify(investment, turnover)) == label
