"""The server: the WebSocket protocol, the model provider (OpenAI or Sarvam Token Factory), and the practice
portal's endpoints and messages."""

import asyncio
import base64
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from openai import APIConnectionError, AsyncOpenAI

from app import main
from app.agent import SARVAM_BASE_URL, Agent, llm_config
from app.fields import FIELDS, OPTIONAL_FIELDS
from app.session import Session
from app.speech import Voice
from app.demo import run_demo
from app.tools import TOOLS, ToolRunner
from tests.conftest import (
    FakeStream,
    ScriptedSpeech,
    ack_portal_fill,
    calls,
    function_call,
    has_fill,
    make_agent,
    say,
    send_turn,
)

# ------------------------------------------------------------------------------------------------------------
# Keyless Demo, including live read-back taps, and WebSocket message IDs.

def test_opening_a_socket_makes_no_synthetic_model_request(ws_client, monkeypatch):
    requests = []
    sdk = AsyncOpenAI(api_key="test")
    agent = Agent(sdk, stream=False)

    async def create(**request):
        requests.append(request)
        return say("Hello. What work do you do?")

    monkeypatch.setattr(sdk.responses, "create", create)

    async def fake_demo(session, send, **kwargs):
        await send({"type": "demo_state", "state": "running"})

    monkeypatch.setattr(main, "run_demo", fake_demo)
    try:
        # A real AsyncOpenAI, so the removed warmup's isinstance guard would not have hidden a synthetic request.
        with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
            assert socket.receive_json()["type"] == "hello"
            assert requests == []
            events = send_turn(socket, "user_text", text="Good morning")
            assert any(event["type"] == "assistant" for event in events)
        assert len(requests) == 1
        assert requests[0]["input"][-1] == {"role": "user", "content": "Good morning"}
        assert requests[0]["input"] != [{"role": "user", "content": "hi"}]

        # A Demo-only visitor makes no model request either.
        with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
            assert socket.receive_json()["type"] == "hello"
            socket.send_json({"type": "demo"})
            assert socket.receive_json() == {"type": "demo_state", "state": "running"}
        assert len(requests) == 1

        # No-key replies still work (and point at Demo).
        with ws_client(Agent(None)) as client, client.websocket_connect("/ws") as socket:
            assert socket.receive_json()["type"] == "hello"
            events = send_turn(socket, "user_text", text="Hello")
            reply = next(event for event in events if event["type"] == "assistant")
            assert "Demo" in reply["text"]
    finally:
        asyncio.run(sdk.close())


def test_keyless_demo_fills_required_fields_after_approval_and_waits_for_owner(ws_client, monkeypatch):
    tap_returned = Event()
    planned_delays = []

    async def fast_demo(session, send, **kwargs):
        waiting_for_tap = False

        async def capture(event):
            nonlocal waiting_for_tap
            if event["type"] == "demo_tap_readback":
                waiting_for_tap = True
                tap_returned.clear()
            await send(event)

        async def skip_sleep(seconds):
            nonlocal waiting_for_tap
            planned_delays.append(seconds)
            if waiting_for_tap:
                if not await asyncio.to_thread(tap_returned.wait, 5):
                    raise TimeoutError("Demo did not confirm the tap from its WebSocket")
                waiting_for_tap = False

        await run_demo(session, capture, sleep=skip_sleep, **kwargs)

    monkeypatch.setattr(main, "run_demo", fast_demo)
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        config = client.get("/api/config").json()
        assert config["llm"] is False and config["sarvam"] is False
        hello = socket.receive_json()
        assert hello == {"type": "hello", "config": config, "resume": hello["resume"]}
        socket.send_json({"type": "demo"})
        events = []
        tapped = None
        while True:
            event = socket.receive_json()
            events.append(event)
            assert event["type"] != "error"
            # This socket stands in for the portal: take every fill it is sent (by attempt id alone), so the
            # Demo's closing check can see the form actually took them — except the check itself is what we
            # are proving, so a fill the server never settles must fail fast below, not hang this loop.
            ack_portal_fill(socket, event)
            if event == {"type": "demo_state", "state": "done"}:
                raise AssertionError(
                    "Demo finished without the ready line and portal tab: a dispatched fill was never "
                    "acknowledged (or another closing check failed). Last events: "
                    + repr([e.get("type") for e in events[-8:]]))
            if event["type"] == "demo_tap_readback":
                tapped = event["id"]
                socket.send_json({"type": "readback_yes", "card": tapped})
            if event["type"] == "readback_confirmed" and event["id"] == tapped:
                tap_returned.set()
            if event.get("action") == "validate_pan":  # The mock portal approves, as in the browser.
                socket.send_json({"type": "portal_event", "event": "pan_validated", "ok": True,
                                  "attempt": event["attempt"]})  # The form echoes the ask's id.
            if event == {"type": "show_tab", "tab": "portal"} and any(
                e["type"] == "portal_fill" and e["name"] == "workers_female" for e in events
            ):
                break

        socket.send_json({"type": "portal_event", "event": "pan_validated", "ok": True})
        socket.send_json({"type": "portal_event", "event": "submitted"})
        socket.send_json({"type": "user_text", "text": "Hello", "id": "demo-message"})
        tail = []
        while (after := socket.receive_json())["type"] != "transcript":
            tail.append(after)
        assert after == {"type": "transcript", "text": "Hello", "id": "demo-message"}
        assert all(e["state"] == "done" for e in tail if e["type"] == "demo_state")  # The script has finished.
        # Submit brings the privacy receipt: the Demo's IDs stayed in the vault, and no key means no AI.
        assert [e for e in tail if e["type"] != "demo_state"] == [{
            "type": "privacy_receipt", "model_messages": 0, "ids_hidden": 0,
            "vault": ["aadhaar", "pan", "bank_account"], "photos": 0,
        }]
        assert socket.receive_json()["type"] == "assistant"

    confirmed, filled, taps, cards = set(), set(), set(), set()
    for event in events:
        if event["type"] == "field" and event["status"] == "confirmed":
            confirmed.add(event["name"])
        elif event["type"] == "portal_fill":
            assert event["name"] in confirmed and event["name"] != "otp"
            filled.add(event["name"])
        elif event["type"] == "demo_tap_readback":
            taps.add(event["id"])
        elif event["type"] == "readback_confirmed":
            cards.add(event["id"])
    assert set(FIELDS) - OPTIONAL_FIELDS <= filled
    first_cards = [event["id"] for event in events if event["type"] == "readback"][:2]
    assert [event["id"] for event in events if event["type"] == "demo_tap_readback"] == first_cards
    assert len(taps) == 2 and taps <= cards
    # Cards only for names, address and numbers: name, PAN details, business and address, the numbers.
    assert len([event for event in events if event["type"] == "readback"]) == 4
    assert planned_delays and max(planned_delays) <= 20  # Every wait is bounded, even with no browser ack.
    assert any(e["type"] == "transcript" and "शादियों और पार्टियों के लिए खाना" in e["text"] for e in events)
    assert has_fill(events, "nic_code", "56210 Event catering")
    actions = [e for e in events if e["type"] == "portal_action"]
    assert [{k: v for k, v in e.items() if k != "attempt"} for e in actions] == [
        {"type": "portal_action", "action": action, "demo": True} for action in ("generate_otp", "validate_pan", "add_plant")
    ]
    assert isinstance(actions[1]["attempt"], str)  # The validation ask carries the id its answer echoes.


def test_message_id_is_preserved_on_success_and_error(ws_client):
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        for message_type, message_id in [("audio", "a-1"), ("document", "d-1")]:
            socket.send_json({"type": message_type, "id": message_id})
            error = socket.receive_json()
            assert error["type"] == "error" and error["id"] == message_id and "Sarvam" in error["message"]

        send_turn(socket, "user_text", text="", id="m-bad")
        error = socket.receive_json()
        assert error["type"] == "error" and error["id"] == "m-bad"

        events = send_turn(socket, "user_text", text="Hello", id="m-ok")
        assert {"type": "transcript", "text": "Hello", "id": "m-ok"} in events
        reply = next(event for event in events if event["type"] == "assistant")
        assert reply["lang"] == "en" and reply["audio_b64"] is None and "Demo" in reply["text"]


def test_provider_error_echoes_message_id_without_logging_text(ws_client, caplog):
    class FailingResponses:
        async def create(self, **kwargs):
            raise APIConnectionError(request=None, message="Private business details")

    agent = Agent(SimpleNamespace(responses=FailingResponses()))
    with caplog.at_level("INFO"), ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        events = send_turn(socket, "user_text", text="Private business details", id="turn-1")
        error = socket.receive_json()
    assert {"type": "transcript", "text": "Private business details", "id": "turn-1"} in events
    assert error["type"] == "error" and error["id"] == "turn-1"
    assert "ai_failed" in caplog.text
    assert "Private business details" not in caplog.text and "Private business details" not in error["message"]


# ------------------------------------------------------------------------------------------------------------
# The conversation can run on Sarvam Token Factory (GLM, DeepSeek) as well as OpenAI: provider choice, the
# request it sends, and GLM's nested stream items.

KEYS = ("OPENAI_API_KEY", "SARVAM_API_KEY", "OPENAI_MODEL", "OPENAI_REASONING", "LLM_PROVIDER", "LLM_MODEL",
        "LLM_REASONING", "LLM_BASE_URL", "LLM_MAX_OUTPUT_TOKENS")


@pytest.fixture
def clean_env(monkeypatch):
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(("env", "provider", "model", "base"), [
    ({}, "", "gpt-6-luna", None),
    ({"OPENAI_API_KEY": "o"}, "openai", "gpt-6-luna", None),
    ({"SARVAM_API_KEY": "s"}, "sarvam", "glm5.3-flash", SARVAM_BASE_URL),
    ({"OPENAI_API_KEY": "o", "SARVAM_API_KEY": "s"}, "openai", "gpt-6-luna", None),
    ({"OPENAI_API_KEY": "o", "SARVAM_API_KEY": "s", "LLM_PROVIDER": "sarvam"}, "sarvam", "glm5.3-flash", SARVAM_BASE_URL),
    ({"SARVAM_API_KEY": "s", "LLM_MODEL": "deepseekv4.1-flash-1017"}, "sarvam", "deepseekv4.1-flash-1017", SARVAM_BASE_URL),
    ({"SARVAM_API_KEY": "s", "LLM_PROVIDER": "openai"}, "", "gpt-6-luna", None),
    ({"SARVAM_API_KEY": "s", "OPENAI_MODEL": "gpt-6-luna-mini"}, "sarvam", "glm5.3-flash", SARVAM_BASE_URL),
])
def test_provider_follows_the_keys(clean_env, monkeypatch, env, provider, model, base):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    config = llm_config()
    assert (config.provider, config.model, config.base_url) == (provider, model, base)
    assert config.ready == bool(provider)
    if provider == "sarvam":
        assert config.api_key == "s" and config.max_output_tokens == 4096
    elif provider == "openai":
        assert config.api_key == "o" and config.max_output_tokens is None


@pytest.mark.parametrize(("model", "asked", "sent"), [
    ("glm5.3-flash", "low", "low"), ("glm5.3", "max", "high"), ("glm5.3", "none", "low"),
    ("deepseekv4.1-flash-1017", "none", "none"), ("deepseekv4.1-flash-1017", "medium", "high"),
    ("deepseekv4.1-flash-1017", "minimal", "low"),
])
def test_reasoning_effort_is_one_token_factory_accepts(clean_env, monkeypatch, model, asked, sent):
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    monkeypatch.setenv("LLM_MODEL", model)
    monkeypatch.setenv("LLM_REASONING", asked)
    assert llm_config().reasoning == sent


def test_one_sarvam_key_runs_the_whole_app(clean_env, ws_client, monkeypatch):
    made = {}

    class FakeClient:
        def __init__(self, **kwargs):
            made.update(kwargs)
            self.responses = SimpleNamespace()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setenv("SARVAM_API_KEY", "sk-test")
    monkeypatch.setattr(main, "AsyncOpenAI", FakeClient)
    with ws_client() as client:
        config = client.get("/api/config").json()
        agent = main.app.state.assistant
    assert made["base_url"] == SARVAM_BASE_URL and made["api_key"] == "sk-test"
    assert config["llm"] is True and config["provider"] == "sarvam" and config["model"] == "glm5.3-flash"
    assert agent.model == "glm5.3-flash" and agent.max_output_tokens == 4096


def test_token_factory_request_caps_output_and_keeps_the_tools(clean_env, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    monkeypatch.setenv("LLM_MODEL", "deepseekv4.1-flash-1017")
    calls = []

    class Responses:
        async def create(self, **kwargs):
            calls.append(kwargs)
            return say("ठीक है।")

    agent = Agent(SimpleNamespace(responses=Responses()), stream=False)
    session = Session()

    async def send(event):
        pass

    asyncio.run(agent.turn(session, send, "namaste", owner_text=True))
    request = calls[0]
    assert request["model"] == "deepseekv4.1-flash-1017" and request["max_output_tokens"] == 4096
    assert request["store"] is False and request["reasoning"] == {"effort": "low"}
    assert all("name" in tool and "function" not in tool for tool in request["tools"])  # Flat tools only.


def test_nested_stream_items_speak_only_the_message(clean_env, monkeypatch):
    """GLM can open a tool call inside a message; the message's later deltas are still spoken."""
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    text = "आपका business क्या है? बताइए, मैं form में भर दूँगा।"
    message = SimpleNamespace(type="message", id="msg_1", content=[SimpleNamespace(type="output_text", text=text)])
    final = SimpleNamespace(output=[message], output_text=text)
    events = [
        SimpleNamespace(type="response.output_item.added", item=SimpleNamespace(type="reasoning", id="rs_1")),
        SimpleNamespace(type="response.reasoning_text.delta", item_id="rs_1", delta="thinking..."),
        SimpleNamespace(type="response.output_item.added", item=message),
        SimpleNamespace(type="response.output_text.delta", item_id="msg_1", delta=text[:10]),
        SimpleNamespace(type="response.output_item.added", item=SimpleNamespace(type="function_call", id="fc_1")),
        SimpleNamespace(type="response.output_text.delta", item_id="msg_1", delta=text[10:]),
        SimpleNamespace(type="response.completed", response=final),
    ]

    class Responses:
        async def create(self, **kwargs):
            return FakeStream(events)

    sent = []

    async def send(event):
        sent.append(event)

    async def go():
        session = Session()
        voice = Voice(send, session, None, live=True)
        return await Agent(SimpleNamespace(responses=Responses())).turn(session, send, "hi", owner_text=True, voice=voice)

    said, _ = asyncio.run(go())
    deltas = "".join(event["text"] for event in sent if event["type"] == "assistant_delta")
    assert said == text and deltas.strip() == text and "thinking" not in deltas


# ------------------------------------------------------------------------------------------------------------
# Portal actions honour the owner's confirmation and submission boundaries.

PAN = "DEMOX0042Z"


def portal_actions(events):
    return [event["action"] for event in events if event["type"] == "portal_action"]


def test_only_owner_can_complete_submission(ws_client):
    agent, responses = make_agent(
        calls(
            function_call("submit"),
            function_call("portal_action", action="submit"),
            function_call("portal_action", action="verify_otp"),
            function_call("save_field", name="otp", value="000001"),
            function_call("fill_portal", names=["otp"]),
            function_call("portal_action", action="generate_otp"),
            function_call("save_field", name="name", value="Sunita Devi"),
            function_call("read_back", names=["name"]),
        ),
        say("Please check the name."),

        say("I can still answer questions."),
    )

    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        actions = send_turn(socket, "user_text", text="Send the OTP")
        assert not portal_actions(actions)
        assert not any(event["type"] == "portal_fill" for event in actions)
        refused = [item["output"] for item in responses.calls[-1]["input"] if item.get("type") == "function_call_output"]
        assert all(output.startswith("refused:") for output in refused[:6])

        socket.send_json({"type": "portal_event", "event": "otp_sent"})
        verified = send_turn(socket, "portal_event", event="otp_verified", otp="654321")
        assert len(responses.calls) == 2  # An unbound OTP cannot start a verified turn.
        assert all(event["type"] == "thinking" for event in verified)
        card = next(event for event in actions if event["type"] == "readback")

        socket.send_json({"type": "portal_event", "event": "otp_sent"})
        socket.send_json({"type": "portal_event", "event": "submitted", "urn": "UDYAM-MH-00-0000042"})
        assert socket.receive_json() == {"type": "readback_cancelled", "id": card["id"]}
        stale = send_turn(socket, "readback_yes", card=card["id"])
        assert not any(event["type"] in ("portal_action", "portal_fill", "assistant") for event in stale)
        assert len(responses.calls) == 2
        send_turn(socket, "user_text", text="My PIN is 421301")

    assert responses.calls[-1]["input"][-1]["content"] == "My PIN is 421301"
    for request in responses.calls:
        assert all("654321" not in str(item) for item in request["input"])
        assert all("submit" not in tool["name"] for tool in request["tools"])
        action_tool = next(tool for tool in request["tools"] if tool["name"] == "portal_action")
        actions = action_tool["parameters"]["properties"]["action"]["enum"]
        assert {"submit", "final_submit", "verify_otp"}.isdisjoint(actions)


def test_pan_validation_requires_confirmed_filled_fields(ws_client):
    regular = {"organisation_type": "Proprietary", "pan_name": "SUNITA DEVI", "pan_dob": "12/08/1986"}

    def validate_pan():
        return function_call("portal_action", action="validate_pan")

    def ask_itr():
        return function_call("ask_input", name="itr_filed", prompt="Did you file ITR for 2024–25?", options=[])

    agent, responses = make_agent(
        calls(validate_pan()),
        say("Please enter PAN details."),
        calls(
            *(function_call("save_field", name=name, value=value) for name, value in regular.items()),
            function_call("read_back", names=["organisation_type", "pan_name", "pan_dob"]),  # Not named by the owner.
        ),
        say("Check the PAN details."),
        calls(function_call("confirm_fields", names=["organisation_type", "pan_name", "pan_dob"]),
              validate_pan()),
        say("The photo PAN still needs checking."),
        calls(function_call("read_back", names=["pan"])),
        say("Check the PAN."),
        calls(function_call("confirm_fields", names=["pan"]), ask_itr(), validate_pan(), ask_itr()),
        say("Waiting for the portal."),
        calls(function_call("save_field", name="pan_name", value="SUNITA K DEVI"), validate_pan()),
        say("Check the updated name."),
        calls(ask_itr()),
        say("Did you file ITR for 2024–25?"),
        say("Please tick PAN consent."),
    )
    # A name is saved only from what the owner said or a photo showed this turn: this PAN photo shows it.
    speech = ScriptedSpeech(fields={"pan": PAN, "name": "SUNITA DEVI"})
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        empty = send_turn(socket, "user_text", text="Validate PAN")
        photo = base64.b64encode(b"fake photo").decode()
        details = send_turn(socket, "document", kind="pan", b64=photo, mime="image/png")
        details_card = next(event["id"] for event in details if event["type"] == "readback")
        pending = send_turn(socket, "user_text", text="Yes", card=details_card)
        photo_pan = send_turn(socket, "user_text", text="Show the photo PAN")
        pan_card = next(event["id"] for event in photo_pan if event["type"] == "readback")
        complete = send_turn(socket, "user_text", text="Yes, no changes", card=pan_card)
        edited = send_turn(socket, "user_text", text="Name is Sunita K Devi")

        assert not portal_actions(empty + pending + edited)
        assert portal_actions(complete) == ["validate_pan"]
        assert not any(event["type"] == "input_box" for event in complete)
        assert {event["name"]: event["value"] for event in details + pending if event["type"] == "portal_fill"} == regular
        assert has_fill(complete, "pan", PAN)

        validated = send_turn(socket, "portal_event", event="pan_validated", ok=True)
        assert [event["name"] for event in validated if event["type"] == "input_box"] == ["itr_filed"]
        send_turn(socket, "portal_event", event="pan_validated", ok=False, code="no_consent")
        assert "validated" in responses.calls[-3]["input"][-1]["content"]
        assert "The owner needs to give PAN consent on the portal." in responses.calls[-1]["input"][-1]["content"]

        before = len(responses.calls)
        send_turn(socket, "portal_event", event="pan_validated", id="malformed")
        error = socket.receive_json()
        assert error["type"] == "error" and error["id"] == "malformed"
        assert len(responses.calls) == before


# ------------------------------------------------------------------------------------------------------------
# Document photos: only Aadhaar, PAN and a passbook or cheque, offered where they are needed.

def test_the_model_can_ask_for_a_photo_and_the_photo_answers_it(ws_client):
    agent, responses = make_agent(
        calls(function_call("ask_photo", document="aadhaar", prompt="Aadhaar ki photo bhej dijiye.")),
        say("Aadhaar ki photo bhej dijiye."),
        say("Check the masked Aadhaar."),
    )
    with ws_client(agent, ScriptedSpeech(fields={"aadhaar": "234567890124", "name": "Sunita Devi"})) as client, \
            client.websocket_connect("/ws") as socket:
        socket.receive_json()
        asked = send_turn(socket, "user_text", text="Mere paas card hai")
        box = next(event for event in asked if event["type"] == "input_box")
        assert (box["kind"], box["name"]) == ("photo", "aadhaar")
        assert [event["type"] for event in asked].index("assistant") < [event["type"] for event in asked].index("input_box")
        photo = base64.b64encode(b"fake photo").decode()
        read = send_turn(socket, "document", kind="aadhaar", b64=photo, mime="image/png", id="doc-1")
    assert {"type": "input_closed", "id": box["id"]} in read
    order = [event["type"] for event in read]
    assert {"type": "document_read", "id": "doc-1"} in read and order.index("document_read") < order.index("assistant")
    note = responses.calls[-1]["input"][-1]["content"]
    assert "Sunita Devi" in note and "234567890124" not in note


@pytest.mark.parametrize(("photos", "document", "refusal"), [
    (False, "aadhaar", "Photo reading is off"),
    (True, "voter_id", "aadhaar, pan or passbook"),
])
def test_ask_photo_is_refused_without_photo_reading_or_for_other_documents(photos, document, refusal):
    async def go():
        events = []

        async def send(event):
            events.append(event)

        result = await ToolRunner(Session(photos=photos), send).run("ask_photo", {"document": document, "prompt": "Photo?"})
        assert result.startswith("refused:") and refusal in result and not events

    asyncio.run(go())


def test_photos_are_offered_in_the_flow_not_from_a_menu():
    web = Path(__file__).resolve().parents[1] / "web"
    page = (web / "index.html").read_text()
    assert "btn-upload-doc" not in page and "doc-sheet" not in page
    assert 'id="secure-photo"' in page
    sheets = (web / "sheets.js").read_text() + (web / "choices.js").read_text()
    assert "el.securePhoto.hidden = !photo;" in sheets and "state.config.sarvam && PHOTO_OF[kind]" in sheets
    assert "U.docs.captureCard(box.name)" in sheets
    assert 'box.kind === "photo"' in sheets and 'bank_account: "passbook"' in sheets
    tool = next(tool for tool in TOOLS if tool["name"] == "ask_photo")
    assert tool["parameters"]["properties"]["document"]["enum"] == ["aadhaar", "pan", "passbook"]


def test_an_access_code_gates_the_socket_and_limits_cap_use(ws_client, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    monkeypatch.setenv("ACCESS_CODE", "tiffin-42")
    monkeypatch.setenv("MAX_TURNS", "2")
    agent, _ = make_agent(say("Namaste."), say("Ji."))
    with ws_client(agent) as client:
        for path in ("/ws", "/ws?code=wrong"):
            with client.websocket_connect(path) as socket:
                assert socket.receive_json()["message"] == "This link needs a valid access code."
                with pytest.raises(WebSocketDisconnect) as closed:
                    socket.receive_json()
                assert closed.value.code == 4401
        with client.websocket_connect("/ws?code=tiffin-42") as socket:
            assert socket.receive_json()["type"] == "hello"
            send_turn(socket, "user_text", text="namaste")
            send_turn(socket, "user_text", text="haan")
            socket.send_json({"type": "user_text", "text": "aur", "id": "m3"})
            assert socket.receive_json() == {
                "type": "error", "message": "This conversation has reached its limit. Reload to start again.", "id": "m3",
            }
        monkeypatch.setenv("MAX_CONNECTIONS", "1")
        with client.websocket_connect("/ws?code=tiffin-42") as first, client.websocket_connect("/ws?code=tiffin-42") as second:
            assert first.receive_json()["type"] == "hello"
            assert "Too many people" in second.receive_json()["message"]
