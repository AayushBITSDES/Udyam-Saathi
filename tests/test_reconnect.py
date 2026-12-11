"""A dropped connection: the phone comes back to the same conversation, gets once what it missed, and can still
confirm a card it was shown before the drop. A phone that comes back too late, or with a count that was never
sent, starts a new conversation as before."""

import time

import pytest
from starlette.websockets import WebSocketDisconnect

from app.link import LINKS
from tests.conftest import calls, function_call, make_agent, say, send_turn

CHECK = "Please check the business name."


def scripted():
    return make_agent(
        calls(
            function_call("save_field", name="organisation_type", value="Proprietary"),
            function_call("save_field", name="business_name", value="Sunita Catering"),
            function_call("read_back", names=["business_name"]),
        ),
        say(CHECK),
        say("Saved."),
        say("Next, your mobile number."),
    )


def back(hello, seen):
    return f"/ws?resume={hello['resume']}&seen={seen}"


def until_quiet(socket):
    """The events of the turn under way, through its thinking-off."""
    events = []
    while (event := socket.receive_json()) != {"type": "thinking", "on": False}:
        events.append(event)
    return events + [event]


def fills(events):
    return {(e["name"], e["value"]) for e in events if e["type"] == "portal_fill"}


def test_the_phone_comes_back_to_the_same_conversation_and_its_card_still_confirms(ws_client):
    agent, _ = scripted()
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        turn = send_turn(first, "user_text", text="proprietary, Sunita Catering")
        card = next(e for e in turn if e["type"] == "readback")
        assert ("organisation_type", "Proprietary") in fills(turn)
        first.close(1001)  # The network goes; the phone had everything so far.
        with client.websocket_connect(back(hello, 1 + len(turn))) as second:
            again = second.receive_json()
            assert again == {**hello, "resumed": True}
            tapped = send_turn(second, "readback_yes", card=card["id"])
    assert {"type": "readback_confirmed", "id": card["id"]} in tapped
    assert ("business_name", "Sunita Catering") in fills(tapped)
    assert not [e for e in tapped if e["type"] == "readback"]  # Nothing from before the drop came again.


def test_what_the_phone_missed_comes_again_once_and_in_order(ws_client):
    agent, _ = scripted()
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        turn = send_turn(first, "user_text", text="proprietary, Sunita Catering")
        card = next(e for e in turn if e["type"] == "readback")
        first.close(1001)
        with client.websocket_connect(back(hello, 3)) as second:  # It got the hello and two events only.
            assert second.receive_json()["resumed"] is True
            assert [second.receive_json() for _ in turn[2:]] == turn[2:]
            tapped = send_turn(second, "readback_yes", card=card["id"])
            seen = 1 + len(turn) + len(tapped)
            second.close(1001)
            with client.websocket_connect(back(hello, seen)) as third:  # It had everything: nothing comes again.
                assert third.receive_json()["resumed"] is True
                last = send_turn(third, "user_text", text="aage")
    assert tapped[0]["type"] != "readback" and ("business_name", "Sunita Catering") in fills(tapped)
    assert [e["type"] for e in last if e["type"] in ("readback", "portal_fill", "readback_confirmed")] == []
    assert any(e.get("text") == "Next, your mobile number." for e in last if e["type"] == "assistant")


def test_a_reply_that_lands_while_the_phone_is_away_is_sent_when_it_comes_back(ws_client):
    agent, _ = scripted()
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        first.send_json({"type": "user_text", "text": "proprietary, Sunita Catering", "id": "m1"})
        first.close(1001)  # Gone before any of the answer arrived.
        time.sleep(0.3)
        with client.websocket_connect(back(hello, 1)) as second:
            assert second.receive_json()["resumed"] is True
            missed = until_quiet(second)
            card = next(e for e in missed if e["type"] == "readback")
            tapped = send_turn(second, "readback_yes", card=card["id"])
    assert any(e["type"] == "assistant" and e["text"] == CHECK for e in missed)
    assert ("organisation_type", "Proprietary") in fills(missed)
    assert ("business_name", "Sunita Catering") in fills(tapped)


def test_a_phone_whose_old_socket_still_looks_open_takes_over_from_it(ws_client):
    """Hall wifi drops: the phone notices first and comes back while the server still holds the old socket."""
    agent, _ = scripted()
    with ws_client(agent) as client, client.websocket_connect("/ws") as first:
        hello = first.receive_json()
        turn = send_turn(first, "user_text", text="proprietary, Sunita Catering")
        card = next(e for e in turn if e["type"] == "readback")
        with client.websocket_connect(back(hello, 1 + len(turn))) as second:
            assert second.receive_json()["resumed"] is True
            with pytest.raises(WebSocketDisconnect):
                first.receive_json()  # The server let the old socket go.
            tapped = send_turn(second, "readback_yes", card=card["id"])
    assert ("business_name", "Sunita Catering") in fills(tapped)


def test_too_late_a_goodbye_or_a_count_never_sent_starts_a_new_conversation(ws_client, monkeypatch):
    monkeypatch.setenv("RESUME_SECONDS", "0.3")
    agent, _ = scripted()
    with ws_client(agent) as client:
        with client.websocket_connect("/ws") as first:
            late = first.receive_json()
            first.close(1001)
            time.sleep(0.8)  # Longer than RESUME_SECONDS: the conversation has ended.
            assert late["resume"] not in LINKS
            with client.websocket_connect(back(late, 1)) as second:
                fresh = second.receive_json()
        assert "resumed" not in fresh and fresh["resume"] != late["resume"]

        with client.websocket_connect("/ws") as first:
            hello = first.receive_json()
            for path in (back(hello, 99), back(hello, -1), f"/ws?resume={hello['resume']}&seen=x", back({"resume": "nope"}, 1)):
                with client.websocket_connect(path) as other:
                    assert "resumed" not in other.receive_json()
            turn = send_turn(first, "user_text", text="proprietary, Sunita Catering")  # The first one carries on.
            assert any(e["type"] == "readback" for e in turn)
            first.close(1000)  # Said goodbye: nobody comes back to it.
            for _ in range(50):
                if hello["resume"] not in LINKS:
                    break
                time.sleep(0.02)
            assert hello["resume"] not in LINKS


def test_resume_can_be_turned_off_and_still_needs_the_access_code(ws_client, monkeypatch):
    agent, _ = make_agent()
    with ws_client(agent) as client:
        monkeypatch.setenv("RESUME_SECONDS", "0")
        with client.websocket_connect("/ws") as socket:
            assert "resume" not in socket.receive_json()
        monkeypatch.setenv("RESUME_SECONDS", "60")
        monkeypatch.setenv("ACCESS_CODE", "tiffin-42")
        with client.websocket_connect("/ws?code=tiffin-42") as first:
            hello = first.receive_json()
            with client.websocket_connect(back(hello, 1)) as stranger:  # The token alone is not enough.
                assert stranger.receive_json()["message"] == "This link needs a valid access code."
                with pytest.raises(WebSocketDisconnect):
                    stranger.receive_json()
            first.close(1001)
            with client.websocket_connect(back(hello, 1) + "&code=tiffin-42") as second:
                assert second.receive_json()["resumed"] is True
