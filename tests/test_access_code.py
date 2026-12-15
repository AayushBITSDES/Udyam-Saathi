"""ACCESS_CODE gate (F052): the browser transport is a base64url subprotocol token, never a URL query.

The legacy ?code= socket transport and the no-code local mode stay working; the code itself must never be
selected back as the subprotocol, echoed in the refusal, or needed in the URL.
"""

import base64

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.conftest import make_agent, say


def credential_token(code):
    encoded = base64.urlsafe_b64encode(code.encode()).decode().rstrip("=")
    return [f"udyam-auth.{encoded}", "udyam1"]


def refuses(client, path="/ws", subprotocols=None):
    with client.websocket_connect(path, subprotocols=subprotocols) as socket:
        refusal = socket.receive_json()
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    return refusal, closed.value.code, socket.accepted_subprotocol


def test_access_code_by_subprotocol_gates_without_echoing_it(ws_client, monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "tiffin-42")
    agent, _ = make_agent(say("Namaste."))
    with ws_client(agent) as client:
        # Correct code offered as a subprotocol: connects, and only the benign token is selected back.
        with client.websocket_connect("/ws", subprotocols=credential_token("tiffin-42")) as socket:
            assert socket.receive_json()["type"] == "hello"
            assert socket.accepted_subprotocol == "udyam1"
            assert "tiffin-42" not in socket.accepted_subprotocol
        # Missing and wrong codes refuse with 4401 and a message that carries neither code.
        for subprotocols in (None, ["udyam1"], credential_token("wrong-code")):
            refusal, code, selected = refuses(client, subprotocols=subprotocols)
            assert refusal == {"type": "error", "message": "This link needs a valid access code."}
            assert code == 4401
            assert selected in (None, "udyam1")  # Never the credential token.
            assert "tiffin-42" not in str(refusal) and "wrong-code" not in str(refusal)
        # Neither a malformed nor an ambiguous offer can fall back to a valid legacy code.
        for tokens in (["udyam-auth.not*valid", "udyam1"],
                       [*credential_token("tiffin-42"), "udyam-auth.d3Jvbmc"]):
            refusal, code, _ = refuses(client, "/ws?code=tiffin-42", subprotocols=tokens)
            assert refusal["type"] == "error" and code == 4401


def test_access_code_subprotocol_round_trips_any_utf8_text(ws_client, monkeypatch):
    # Spaces, symbols and non-ASCII are why the token is encoded: the header value stays a valid token.
    code = "täb special ₹/+=42"
    tokens = credential_token(code)
    assert all(token.isascii() and "=" not in token and " " not in token for token in tokens)
    monkeypatch.setenv("ACCESS_CODE", code)
    with ws_client() as client:
        with client.websocket_connect("/ws?audio=opus", subprotocols=tokens) as socket:
            assert socket.receive_json()["type"] == "hello"
            assert socket.accepted_subprotocol == "udyam1"


def test_legacy_query_code_still_works_and_opus_survives(ws_client, monkeypatch):
    # Deprecated direct-socket/page transport, kept for this demo: /ws?code=... (see SPEC/README).
    monkeypatch.setenv("ACCESS_CODE", "tiffin-42")
    with ws_client() as client:
        with client.websocket_connect("/ws?code=tiffin-42&audio=opus") as socket:
            assert socket.receive_json()["type"] == "hello"
            assert socket.accepted_subprotocol is None
        refusal, code, _ = refuses(client, "/ws?code=wrong")
        assert refusal["type"] == "error" and code == 4401


def test_no_access_code_set_stays_open_for_local_use(ws_client, monkeypatch):
    monkeypatch.delenv("ACCESS_CODE", raising=False)
    with ws_client() as client:
        with client.websocket_connect("/ws", subprotocols=credential_token("anything")) as socket:
            assert socket.receive_json()["type"] == "hello"
            assert socket.accepted_subprotocol == "udyam1"
