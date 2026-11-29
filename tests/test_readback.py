"""Confirmation applies to the exact values shown to the owner."""

import asyncio
import base64

import pytest
from fastapi import WebSocket

from app import main
from app.session import Fact, Session
from tests.conftest import ScriptedSpeech, calls, function_call, make_agent, say, send_turn

PAN = "ABCDP1234F"
PHOTO = {"kind": "pan", "b64": base64.b64encode(b"fake photo").decode(), "mime": "image/png"}


def effects(events, event_type):
    return [event for event in events if event["type"] == event_type]


def test_tap_approves_only_the_shown_batch(ws_client):
    optional = {
        "address_road": "Station Road", "address_block": "B",
        "address_premises": "Sai Krupa", "workers_other": "1",
    }
    shown = {"name": "Sunita Devi", "pin": "421301", **optional}
    agent, _ = make_agent(
        say("PAN ready for review."),
        calls(
            *(function_call("save_field", name=name, value=value) for name, value in shown.items()),
            function_call("save_field", name="email", value="sunita@example.com"),
            function_call("read_back", names=[*shown, "pan"]),
        ),
        say("Please check."),
        say("Filled."),
    )
    with ws_client(agent, ScriptedSpeech(fields={"pan": PAN})) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "document", **PHOTO)
        events = send_turn(socket, "user_text", text="These are my details.")
        card, = effects(events, "readback")
        assert card["items"] == [
            *({"name": name, "display": value} for name, value in shown.items()),
            {"name": "pan", "display": "XXXX XXXX 234F"},
        ]
        assert {"type": "field", "name": "email", "status": "pending", "display": "sunita@example.com"} in events
        wrong = send_turn(socket, "readback_yes", card="wrong-id")
        assert not effects(events + wrong, "portal_fill") and not effects(wrong, "readback_confirmed")
        approved = send_turn(socket, "readback_yes", card=card["id"])
        replay = send_turn(socket, "readback_yes", card=card["id"])
    assert {"type": "readback_confirmed", "id": card["id"]} in approved
    assert {event["name"]: event["value"] for event in effects(approved, "portal_fill")} == {**shown, "pan": PAN}
    assert not effects(replay, "portal_fill")


@pytest.mark.parametrize("reply", ["typed", "spoken", "late", "tap-after-error", "no", "missing", "null", "wrong"])
def test_free_form_yes_requires_the_card_to_be_last(ws_client, reply):
    fill = calls(function_call("confirm_fields", names=["name"]), function_call("fill_portal", names=["name"]))
    agent, responses = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])),
        say("Please check."),
        *([] if reply == "tap-after-error" else [fill]),
        say("Understood."),
    )
    # Use keyless audio for the intervening error. Spoken approval uses a fake STT provider.
    speech = ScriptedSpeech("haan sahi hai") if reply == "spoken" else None
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        initial = send_turn(socket, "user_text", text="Sunita Devi")
        card, = effects(initial, "readback")
        assert not effects(initial, "portal_fill")
        if reply in ("late", "tap-after-error"):
            socket.send_json({"type": "audio", "id": "intervening"})
            assert socket.receive_json()["type"] == "error"

        if reply == "tap-after-error":
            result = send_turn(socket, "readback_yes", card=card["id"])
        elif reply == "spoken":
            result = send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(),
                               mime="audio/webm", card=card["id"])
        else:
            card_field = {} if reply == "missing" else {"card": {"null": None, "wrong": "stale"}.get(reply, card["id"])}
            result = send_turn(socket, "user_text", text="नहीं" if reply == "no" else "हाँ, सही है।", **card_field)

    if reply in ("typed", "spoken", "tap-after-error"):
        assert effects(result, "readback_confirmed") == [{"type": "readback_confirmed", "id": card["id"]}]
        assert effects(result, "portal_fill") == [{"type": "portal_fill", "name": "name", "value": "Sunita Devi"}]
    else:
        assert not effects(result, "readback_confirmed") and not effects(result, "portal_fill")
        assert results_from(responses)[-1].startswith("refused:")
        assert responses.calls[2]["input"][-1]["content"] == ("नहीं" if reply == "no" else "हाँ, सही है।")


def results_from(responses):
    return [item["output"] for item in responses.calls[-1]["input"] if item.get("type") == "function_call_output"]


def test_queued_yes_cannot_approve_a_card_published_by_the_current_turn(ws_client, monkeypatch):
    agent, responses = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])),
        say("Please check."),
        calls(function_call("fill_portal", names=["name"])),
        say("Please confirm the current card."),
    )
    early_reply_received = asyncio.Event()
    receive_json = WebSocket.receive_json
    create = responses.create

    async def observe_receive(socket):
        message = await receive_json(socket)
        if message.get("id") == "early-yes":
            early_reply_received.set()
        return message

    async def pause_before_reply(**kwargs):
        if len(responses.calls) == 1:
            await asyncio.wait_for(early_reply_received.wait(), timeout=5)
        return await create(**kwargs)

    monkeypatch.setattr(WebSocket, "receive_json", observe_receive)
    monkeypatch.setattr(responses, "create", pause_before_reply)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "user_text", "text": "Sunita Devi"})
        for event_type in ("thinking", "transcript", "ai_view", "field"):
            assert socket.receive_json()["type"] == event_type
        socket.send_json({"type": "user_text", "text": "Yes", "card": None, "id": "early-yes"})
        while (event := socket.receive_json())["type"] in ("assistant_start", "assistant_delta"):
            pass
        assert event["type"] == "assistant"
        assert socket.receive_json()["type"] == "readback"
        assert socket.receive_json() == {"type": "thinking", "on": False}
        events = []
        while (event := socket.receive_json()) != {"type": "thinking", "on": False}:
            events.append(event)

    assert not effects(events, "readback_confirmed") and not effects(events, "portal_fill")
    request = responses.calls[2]["input"]
    assert request[-1] == {"role": "user", "content": "Yes"}
    assert "name=pending" in request[-2]["content"]
    assert results_from(responses)[-1].startswith("refused:")


def test_correction_reaches_model_and_neither_old_tap_nor_late_yes_fills(ws_client):
    agent, responses = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])),
        say("Please check."),
        calls(function_call("save_field", name="name", value="Sunita Mehta"),
              function_call("fill_portal", names=["name"])),
        say("I corrected the draft."),
        calls(function_call("confirm_fields", names=["name"]), function_call("fill_portal", names=["name"])),
        say("Please check the draft."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        initial = send_turn(socket, "user_text", text="Sunita Devi")
        card, = effects(initial, "readback")
        correction = "Yes, Sunita Mehta"
        corrected = send_turn(socket, "user_text", text=correction, card=card["id"])
        stale = send_turn(socket, "readback_yes", card=card["id"])
        late = send_turn(socket, "user_text", text="Yes")
    assert responses.calls[2]["input"][-1]["content"] == correction
    assert {"type": "field", "name": "name", "status": "pending", "display": "Sunita Mehta"} in corrected
    assert {"type": "readback_cancelled", "id": card["id"]} in corrected
    assert not effects(corrected + stale + late, "readback_confirmed")
    assert not effects(initial + corrected + stale + late, "portal_fill")


def test_snapshot_change_blocks_the_entire_card(ws_client, monkeypatch):
    session = Session()
    monkeypatch.setattr(main, "Session", lambda: session)
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("save_field", name="pin", value="421301"),
              function_call("read_back", names=["name", "pin"])),
        say("Please check."),
        calls(function_call("fill_portal", names=["pin"])),
        say("The PIN is still a draft."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        card, = effects(send_turn(socket, "user_text", text="Sunita Devi, 421301"), "readback")
        # Simulate a changed draft with the previous card still active.
        session.facts["name"] = Fact("Sunita Mehta", "pending")
        tap = send_turn(socket, "readback_yes", card=card["id"])
        later = send_turn(socket, "user_text", text="Fill the PIN")
    assert {"type": "readback_cancelled", "id": card["id"]} in tap
    assert not effects(tap + later, "readback_confirmed") and not effects(tap + later, "portal_fill")


def test_refused_readback_and_mixed_fill_have_no_partial_effects(ws_client):
    agent, responses = make_agent(
        say("PAN received."),
        calls(function_call("save_field", name="district", value="Thane"),
              function_call("read_back", names=["district", "bank_account"]),
              function_call("confirm_fields", names=["district"]),
              function_call("fill_portal", names=["pan", "district"])),
        say("Please share your email."),
        calls(function_call("confirm_fields", names=["district"]),
              function_call("fill_portal", names=["pan", "district"])),
        say("The district still needs checking."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="pan", value=PAN)
        refused = send_turn(socket, "user_text", text="Thane")
        assert sum(item.startswith("refused:") for item in results_from(responses)) == 3
        unrelated = send_turn(socket, "user_text", text="Yes, I work alone.")
    assert not effects(refused + unrelated, "readback")
    assert not effects(refused + unrelated, "portal_fill")


def test_failed_turn_cannot_publish_a_readback(ws_client):
    agent, _ = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"])),
        *[calls(function_call("read_back", names=["name"]))] * 11,
        calls(function_call("fill_portal", names=["name"])),
        say("Please try again."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        failed = send_turn(socket, "user_text", text="Sunita Devi")
        after = send_turn(socket, "user_text", text="Yes")
    assert not effects(failed + after, "readback")
    assert not effects(failed + after, "portal_fill")


def test_replacement_photo_cannot_reuse_old_pending_pan(ws_client):
    speech = ScriptedSpeech(fields={"pan": PAN})
    agent, responses = make_agent(
        calls(function_call("read_back", names=["pan"])),
        say("Check the PAN."),
        calls(function_call("read_back", names=["pan"]), function_call("fill_portal", names=["pan"])),
        say("Enter the PAN in the secure box."),
    )
    with ws_client(agent, speech) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        old, = effects(send_turn(socket, "document", **PHOTO), "readback")
        speech.fields = {"name": "Sunita Devi"}
        replacement = send_turn(socket, "document", **PHOTO)
        stale = send_turn(socket, "readback_yes", card=old["id"])
    assert {"type": "readback_cancelled", "id": old["id"]} in replacement
    assert [output.startswith("refused:") for output in results_from(responses)] == [True, True]
    assert not effects(replacement + stale, "readback") and not effects(replacement + stale, "portal_fill")
