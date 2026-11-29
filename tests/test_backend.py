import asyncio
import base64
import json
from io import BytesIO
from types import SimpleNamespace
from zipfile import ZipFile

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent import Agent, plain_yes
from app.demo import run_demo
from app.fields import OPTIONAL_FIELDS
from app.main import app, document_note
from app.redact import redact
from app.sarvam import SarvamClient
from app.session import Session
from app.tools import FIELDS, TOOLS, ToolRunner, classify, find_nic


@pytest.mark.parametrize(("source", "secret", "kind"), [
    ("Aadhaar is 234567890124", "234567890124", "aadhaar"),
    ("आधार २३४५ ६७८९ ०१२४", "२३४५ ६७८९ ०१२४", "aadhaar"),
    ("Aadhaar 2345-6789-0124", "2345-6789-0124", "aadhaar"),
    ("Aadhaar 2345.6789\n0124", "2345.6789\n0124", "aadhaar"),
    ("Number 234567890125", "234567890125", "bank_account"),
    ("VID 1234 5678 9012 3456", "1234 5678 9012 3456", "vid"),
    ("PAN abcdp1234f", "abcdp1234f", "pan"),
    ("Acc 90000000000", "90000000000", "bank_account"),
    ("OTP: 734112", "734112", "otp"),
    ("८३१०६४ मेरा ओटीपी है", "८३१०६४", "otp"),
])
def test_redact(source, secret, kind):
    masked, found = redact(source)
    assert secret not in masked
    assert "HIDDEN" in masked
    assert found == {kind}


def test_redact_leaves_pin_date_and_amount():
    text = "PIN 421301, date 15/03/2024, investment ₹50,000"
    assert redact(text) == (text, set())
    assert redact("421301", otp_expected=True)[1] == {"otp"}


def function_call(name, /, **args):
    return SimpleNamespace(type="function_call", name=name, call_id=f"call_{name}",
                           arguments=json.dumps(args))


class FakeResponses:
    def __init__(self, *replies):
        self.calls = []
        self.replies = iter(replies)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return next(self.replies)


def test_model_inputs_never_include_vault_across_tool_rounds_or_turns():
    aadhaar, pan, bank, otp = "234567890124", "ABCDP1234F", "90000000000", "734112"
    reason = SimpleNamespace(type="reasoning", id="rs_1", encrypted_content="opaque",
                             summary=[{"text": "omitted summary"}])
    responses = FakeResponses(
        SimpleNamespace(output=[reason, function_call("fill_portal", names=["aadhaar", "pan", "bank_account"])],
                        output_text=""),
        SimpleNamespace(output=[function_call("save_field", name="name", value=bank)], output_text=""),
        SimpleNamespace(output=[], output_text="Please tell me your business name."),
        SimpleNamespace(output=[], output_text="आपने दुकान का नाम बताया।"),
    )
    agent = Agent(SimpleNamespace(responses=responses))

    async def run():
        session = Session()
        for kind, value in (("aadhaar", aadhaar), ("pan", pan), ("bank_account", bank)):
            session.store_vault(kind, value)
        events = []

        async def send(event):
            events.append(event)

        await agent.turn(session, send, f"My Aadhaar is {aadhaar}, PAN {pan}, bank {bank}, OTP {otp}.",
                         owner_text=True)
        reply, lang = await agent.turn(session, send, "मेरी दुकान शुभ स्टोर है।", owner_text=True)
        assert lang == "hi" and reply.startswith("आपने")
        assert [event["value"] for event in events if event["type"] == "portal_fill"] == [aadhaar, pan, bank]
        assert all(secret not in event["text"] for event in events if event["type"] in ("transcript", "ai_view")
                   for secret in (aadhaar, pan, bank, otp))

    asyncio.run(run())
    for request in responses.calls:
        serialized = json.dumps(request, ensure_ascii=False)
        assert all(secret not in serialized for secret in (aadhaar, pan, bank, otp))
        assert request["store"] is False
        assert request["instructions"] == responses.calls[0]["instructions"]
    initial = responses.calls[0]["input"]
    assert initial[-2]["role"] == "developer"
    assert "[AADHAAR ✓]" in initial[-2]["content"]
    assert initial[-1]["role"] == "user"
    replay = responses.calls[1]["input"]
    assert {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "opaque"} in replay
    assert any(item.get("output", "").startswith("refused:") for item in responses.calls[2]["input"])


def test_fill_is_atomic_and_requires_a_readback_and_yes():
    responses = FakeResponses(
        SimpleNamespace(output=[function_call("save_field", name="name", value="Sunita Devi")], output_text=""),
        SimpleNamespace(output=[function_call("confirm_fields", names=["name"])], output_text=""),
        SimpleNamespace(output=[function_call("read_back", names=["name"])], output_text=""),
        SimpleNamespace(output=[], output_text="Is Sunita Devi right?"),
        SimpleNamespace(output=[function_call("confirm_fields", names=["name"])], output_text=""),
        SimpleNamespace(output=[function_call("read_back", names=["name"])], output_text=""),
        SimpleNamespace(output=[], output_text="Please check the name again."),
        SimpleNamespace(output=[function_call("confirm_fields", names=["name"])], output_text=""),
        SimpleNamespace(output=[function_call("fill_portal", names=["name"])], output_text=""),
        SimpleNamespace(output=[], output_text="The name is filled."),
    )
    agent = Agent(SimpleNamespace(responses=responses))

    async def run():
        session = Session()
        events = []

        async def send(event):
            events.append(event)

        await agent.turn(session, send, "My name is Sunita Devi.", owner_text=True)
        assert session.facts["name"].status == "pending"
        session.store_vault("pan", "ABCDP1234F")
        runner = ToolRunner(session, send, {})
        result = await runner.run("fill_portal", {"names": ["pan", "name"]})
        assert result.startswith("refused:")
        await agent.turn(session, send, "No", owner_text=True)
        assert session.facts["name"].status == "pending"
        assert not any(event["type"] == "portal_fill" for event in events)
        await agent.turn(session, send, "हाँ, सही है।", owner_text=True)
        assert session.facts["name"].status == "confirmed"
        assert {"type": "portal_fill", "name": "name", "value": "Sunita Devi"} in events

    asyncio.run(run())


def test_tool_list_and_actions_leave_submit_and_otp_to_owner():
    assert {tool["name"] for tool in TOOLS} == {
        "ask_secure", "save_field", "read_back", "confirm_fields", "fill_portal", "portal_action", "find_nic", "classify"
    }
    assert "otp" not in FIELDS
    actions = next(tool for tool in TOOLS if tool["name"] == "portal_action")
    assert actions["parameters"]["properties"]["action"]["enum"] == [
        "generate_otp", "validate_pan", "show_portal", "show_chat"
    ]


def test_full_nic_search_and_exclusions():
    async def run():
        async def send(_):
            pass

        runner = ToolRunner(Session(), send, {})
        assert json.loads(await find_nic("मेरी टिफिन सर्विस"))[0] == {
            "code": "56210", "title": "Event catering", "activity_hint": "Services",
        }
        assert json.loads(await find_nic("knives manufacturing"))[0]["code"] == "25931"
        assert json.loads(await find_nic("01111"))[0]["note"] == "excluded: not covered by Udyam"
        assert "note" not in json.loads(await find_nic("01462"))[0]
        trade = json.loads(await find_nic("47110"))[0]
        assert trade["activity_hint"] == "Services"
        assert trade["note"] == "trade: Udyam benefits limited to priority sector lending"
        for code in ("01111", "99999", "562100", "56210 Manufacture of bread"):
            assert (await runner.run("save_field", {"name": "nic_code", "value": code})).startswith("refused:")
        assert "pending" in await runner.run("save_field", {"name": "nic_code", "value": "56210 Event catering"})
        for name, value in (("pin", "021301"), ("start_date", "31/02/2024"), ("mobile", "12345"),
                            ("investment", "-50,000"), ("workers_male", "1.2")):
            assert (await runner.run("save_field", {"name": name, "value": value})).startswith("refused:")
        await runner.run("save_field", {"name": "investment", "value": "50,000"})
        assert runner.session.facts["investment"].value == "50,000"
        assert await classify(25_000_000, 100_000_000) == "Micro"
        assert await classify(25_000_000, 100_000_001) == "Small"

    asyncio.run(run())


def test_keyless_config_and_websocket(monkeypatch):
    for name in ("OPENAI_API_KEY", "SARVAM_API_KEY", "OPENAI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    expected = {"llm": False, "sarvam": False, "model": "gpt-6.2-sol"}
    with TestClient(app) as client:
        assert client.get("/api/config").json() == expected
        with client.websocket_connect("/ws") as socket:
            assert socket.receive_json() == {"type": "hello", "config": expected}
            for event in ("audio", "document"):
                socket.send_json({"type": event})
                assert socket.receive_json() == {"type": "error", "message": "Sarvam key not set"}
            socket.send_json({"type": "user_text", "text": "I run a tiffin business"})
            assert socket.receive_json() == {"type": "thinking", "on": True}
            assert socket.receive_json()["type"] == "transcript"
            message = socket.receive_json()
            assert message["lang"] == "en" and "AI key not set" in message["text"]
            assert message["audio_b64"] is None
            assert socket.receive_json() == {"type": "thinking", "on": False}


def test_sarvam_speech_and_digitise_zip():
    archive = BytesIO()
    with ZipFile(archive, "w") as zip_file:
        zip_file.writestr("pages/001.md", "NAME: Sunita Devi\n| Account Number | 90000000000 |\nIFSC: DEMO0000042")
    paths = []

    def handle(request):
        assert request.headers["api-subscription-key"] == "fixture-key"
        paths.append(request.url.path)
        match request.url.path:
            case "/speech-to-text":
                assert b"saaras:v3" in request.content and b"transcribe" in request.content
                return httpx.Response(200, json={"transcript": "haan", "language_code": "hi-IN"})
            case "/text-to-speech":
                payload = json.loads(request.content)
                assert len(payload["text"]) == 1500
                assert payload["language_code"] == "hi-IN" and payload["output_audio_codec"] == "mp3"
                return httpx.Response(200, json={"audios": [base64.b64encode(part).decode() for part in (b"a", b"b")]})
            case "/doc-ai/v1/job/parse":
                assert b"image/png" in request.content
                return httpx.Response(200, json={"job_id": "mock"})
            case "/doc-ai/v1/job/mock/status":
                return httpx.Response(200, json={"status": "completed"})
            case "/doc-ai/v1/job/mock/results":
                assert request.url.params["format"] == "md"
                return httpx.Response(200, content=archive.getvalue())
        raise AssertionError(request.url.path)

    async def run():
        events = []

        async def send(event):
            events.append(event)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            sarvam = SarvamClient("fixture-key", http)
            assert await sarvam.stt(b"voice", "audio/webm;codecs=opus") == ("haan", "hi-IN")
            assert await sarvam.tts("a" * 1600, "hi") == b"ab"
            fields = await sarvam.ocr(b"photo", "image/png", "passbook")
        session = Session()
        note = await document_note(session, send, "passbook", fields)
        assert "90000000000" not in note
        assert "Sunita Devi" in note and "DEMO0000042" in note and "[BANK ACCOUNT ✓" in note
        assert events == [{"type": "field", "name": "bank_account", "status": "pending", "display": "XXXX XXXX 0000"}]
        runner = ToolRunner(session, send, {})
        assert (await runner.run("fill_portal", {"names": ["bank_account"]})).startswith("refused:")

    asyncio.run(run())
    assert paths[-3:] == ["/doc-ai/v1/job/parse", "/doc-ai/v1/job/mock/status", "/doc-ai/v1/job/mock/results"]


def test_demo_fills_confirmed_fixture_fields_and_waits_for_owner():
    events = []

    async def run():
        async def send(event):
            events.append(event)

        async def no_sleep(_):
            pass

        session = Session()
        await run_demo(session, send, sleep=no_sleep)
        assert session.demo_ready

    asyncio.run(run())
    confirmed = set()
    filled = {}
    for event in events:
        if event["type"] == "field" and event["status"] == "confirmed":
            confirmed.add(event["name"])
        if event["type"] == "portal_fill":
            assert event["name"] in confirmed
            filled[event["name"]] = event["value"]
        if event["type"] == "assistant":
            assert event["lang"] == "hi" and event["audio_b64"] is None
    expected_fields = (set(FIELDS) - OPTIONAL_FIELDS) | {"address_road", "workers_other"}
    assert set(filled) == expected_fields
    assert filled["name"] == "Sunita Devi"
    assert filled["pan_name"] == "SUNITA DEVI" and filled["pan_dob"] == "12/08/1986"
    assert filled["itr_filed"] == "No"
    assert filled["email"] == "sunita.tiffin@example.com"
    assert filled["social_category"] == "OBC" and filled["gender"] == "Female" and filled["divyang"] == "No"
    assert filled["address_flat"] == "12" and filled["address_road"] == "Station Road"
    assert filled["address_village"] == "Kalyan" and filled["address_city"] == "Kalyan"
    assert filled["incorporation_date"] == "15/03/2024" and filled["start_date"] == "15/03/2024"
    assert filled["bank_name"] == "State Bank of India" and filled["ifsc"] == "DEMO0504020"
    assert filled["nic_code"] == "56210 Event catering" and filled["activity"] == "Services"
    assert filled["workers_male"] == "0" and filled["workers_female"] == "2" and filled["workers_other"] == "0"
    assert filled["investment"] == "50000" and filled["turnover"] == "300000"
    assert [event["action"] for event in events if event["type"] == "portal_action"] == [
        "generate_otp", "validate_pan"
    ]
    assert events[-1] == {"type": "show_tab", "tab": "portal"}


@pytest.mark.parametrize(
    "text, kind",
    [
        ("acct 1234.5678.9012", "bank_account"),
        ("acct 1234/5678/9012", "bank_account"),
        ("pan ABCDE 1234 F", "pan"),
        ("pan abcde-1234-f", "pan"),
    ],
)
def test_redact_catches_ids_with_other_separators(text, kind):
    masked, found = redact(text)
    assert kind in found
    assert not any(ch.isdigit() for ch in masked)


@pytest.mark.parametrize("text", ["invest 50000, 300000", "turnover 1,50,000", "date 15/03/2024"])
def test_redact_leaves_amounts_and_dates(text):
    assert redact(text) == (text, set())


@pytest.mark.parametrize(
    "text",
    ["OTP is 482913. Valid for 10 minutes", "otp 482913 10 min", "OTP: 482913, use it now"],
)
def test_redact_hides_otp_next_to_other_numbers(text):
    masked, found = redact(text)
    assert "otp" in found and "482913" not in masked


def test_redact_joins_long_space_gaps():
    masked, found = redact("acct 1234      5678      9012")
    assert "bank_account" in found and not any(ch.isdigit() for ch in masked)


@pytest.mark.parametrize("text", ["acct 1234 / 5678 / 9012", "acct 1234 . 5678 . 9012 . 3456"])
def test_redact_joins_spaced_punctuation(text):
    masked, found = redact(text)
    assert found & {"bank_account", "vid"} and not any(ch.isdigit() for ch in masked)


@pytest.mark.parametrize(
    "text",
    ["account nine eight seven six five four three two one zero", "khata nau aath saat chhe paanch char teen do ek",
     "खाता नौ आठ सात छह पांच चार तीन दो एक"],
)
def test_redact_hides_spoken_digits(text):
    assert "bank_account" in redact(text)[1]


def test_redact_hides_spoken_otp_and_keeps_large_amounts():
    assert "otp" in redact("otp is four eight two nine one three")[1]
    assert redact("turnover 10,00,00,000") == ("turnover 10,00,00,000", set())


def run_turns(replies, setup, *texts):
    responses = FakeResponses(*replies)
    agent = Agent(SimpleNamespace(responses=responses))
    session, events = Session(), []

    async def send(event):
        events.append(event)

    async def go():
        await setup(session, send)
        for text in texts:
            await agent.turn(session, send, text, owner_text=True)

    asyncio.run(go())
    return session, events


def test_unrelated_yes_does_not_confirm_a_value_that_was_not_read_back():
    replies = [
        SimpleNamespace(output=[function_call("save_field", name="business_name", value="Sunita Tiffin")],
                        output_text=""),
        SimpleNamespace(output=[], output_text="Do you work alone?"),
        SimpleNamespace(output=[function_call("confirm_fields", names=["business_name"])], output_text=""),
        SimpleNamespace(output=[], output_text="Noted."),
    ]

    async def setup(session, send):
        pass

    session, events = run_turns(replies, setup, "Sunita Tiffin", "Yes, I work alone.")
    assert session.facts["business_name"].status == "pending"


@pytest.mark.parametrize("yes", ["हाँजी", "haanji", "That's correct", "Yes, no changes"])
def test_common_yeses_confirm_after_read_back(yes):
    replies = [
        SimpleNamespace(output=[function_call("save_field", name="name", value="Sunita Devi")], output_text=""),
        SimpleNamespace(output=[function_call("read_back", names=["name"])], output_text=""),
        SimpleNamespace(output=[], output_text="Is Sunita Devi right?"),
        SimpleNamespace(output=[function_call("confirm_fields", names=["name"])], output_text=""),
        SimpleNamespace(output=[], output_text="Done."),
    ]

    async def setup(session, send):
        pass

    session, _ = run_turns(replies, setup, "Sunita Devi", yes)
    assert session.facts["name"].status == "confirmed"


def test_yes_with_a_correction_does_not_confirm():
    replies = [
        SimpleNamespace(output=[function_call("save_field", name="address_road", value="12 MG Road")], output_text=""),
        SimpleNamespace(output=[function_call("read_back", names=["address_road"])], output_text=""),
        SimpleNamespace(output=[], output_text="Is 12 MG Road right?"),
        SimpleNamespace(output=[function_call("confirm_fields", names=["address_road"])], output_text=""),
        SimpleNamespace(output=[], output_text="Tell me the new one."),
    ]

    async def setup(session, send):
        pass

    session, _ = run_turns(replies, setup, "12 MG Road", "Yes, the address is different")
    assert session.facts["address_road"].status == "pending"


def test_photo_secret_needs_read_back_and_yes_before_fill():
    replies = [
        SimpleNamespace(output=[function_call("read_back", names=["pan"])], output_text=""),
        SimpleNamespace(output=[], output_text="Please check the PAN on your screen. Is it right?"),
        SimpleNamespace(output=[function_call("confirm_fields", names=["pan"]),
                                function_call("fill_portal", names=["pan"])], output_text=""),
        SimpleNamespace(output=[], output_text="Filled."),
    ]

    async def setup(session, send):
        session.store_vault("pan", "ABCDP1234F", confirmed=False)
        session.history.append({"role": "assistant", "content": "Photo read."})

    session, events = run_turns(replies, setup, "ok show me", "haan sahi hai")
    assert "pan" not in session.vault_pending
    assert {"type": "portal_fill", "name": "pan", "value": "ABCDP1234F"} in events


def test_state_must_match_portal_list():
    async def go():
        async def send(event):
            pass
        runner = ToolRunner(Session(), send, {})
        assert (await runner.run("save_field", {"name": "state", "value": "महाराष्ट्र"})).startswith("refused:")
        assert (await runner.run("save_field", {"name": "investment", "value": "50,000.75"})).startswith("refused:")
        assert not (await runner.run("save_field", {"name": "state", "value": "maharashtra"})).startswith("refused:")
        return runner.session.facts["state"].value

    assert asyncio.run(go()) == "Maharashtra"


@pytest.mark.parametrize("text", ["12,34,56,78,901", "account 1,234,567,890,123", "turnover 12,34,56,78,90,123"])
def test_redact_masks_comma_typed_ids(text):
    masked, found = redact(text)
    assert found and not any(ch.isdigit() for ch in masked)


def test_new_otp_request_after_verification_is_expected_again():
    session = Session(otp_verified=True)
    session.store_vault("aadhaar", "234567890124")
    assert not session.otp_expected
    session.awaiting_otp = True
    assert session.otp_expected
