"""One visitor cannot hold every place, a phone that is gone gives its place up, and a long message is read fast."""

import contextlib
import time
from types import SimpleNamespace

import pytest
from starlette.websockets import WebSocketDisconnect

from app import main
from app.idmask import mask_ids
from app.link import LINKS
from app.main import client_key
from tests.conftest import make_agent, say, send_turn

BUSY = "Too many people are using this right now. Try again soon."


@pytest.fixture
def from_address(monkeypatch):
    """Sets whose address the next socket comes from."""
    here = {"client": None}
    monkeypatch.setattr(main, "client_key", lambda socket: here["client"])
    return lambda client: here.update(client=client)


def busy(client):
    with client.websocket_connect("/ws") as socket:
        first = socket.receive_json()
        if first["type"] == "hello":
            return False
        assert first["message"] == BUSY
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 4429
        return True


def settled(check):
    for _ in range(100):
        if check():
            return True
        time.sleep(0.02)
    return False


def waiting(hello):
    link = LINKS.get(hello["resume"])
    return link is not None and link.waiting


def test_one_client_fills_its_own_share_and_no_more(ws_client, monkeypatch, from_address):
    monkeypatch.setenv("MAX_CONNECTIONS", "5")
    monkeypatch.setenv("MAX_CONNECTIONS_PER_CLIENT", "2")
    agent, _ = make_agent()
    with ws_client(agent) as client:
        from_address("8.8.8.8")
        with client.websocket_connect("/ws") as one, client.websocket_connect("/ws") as two:
            assert one.receive_json()["type"] == two.receive_json()["type"] == "hello"
            assert busy(client)
            from_address("9.9.9.9")
            assert not busy(client)
            from_address(None)  # An address that tells nothing is only held to the server's own limit.
            assert not busy(client)
        assert settled(lambda: main.app.state.connections == 0) and not main.CLIENTS


def test_a_full_server_gives_a_new_visitor_the_place_of_the_phone_gone_longest(ws_client, monkeypatch):
    monkeypatch.setenv("MAX_CONNECTIONS", "3")
    agent, _ = make_agent(say("Still here."))
    with ws_client(agent) as client, contextlib.ExitStack() as sockets:
        here, first, second = (sockets.enter_context(client.websocket_connect("/ws")) for _ in range(3))
        here.receive_json()
        gone = []
        for socket in (first, second):
            gone.append(socket.receive_json())
            socket.close(1001)
            assert settled(lambda: waiting(gone[-1]))
        with client.websocket_connect("/ws") as new:
            assert new.receive_json()["type"] == "hello"
            assert settled(lambda: gone[0]["resume"] not in LINKS)
            assert waiting(gone[1])  # Only one place was needed: this phone can still come back.
            assert any(e.get("text") == "Still here." for e in send_turn(here, "user_text", text="hello"))
            assert settled(lambda: main.app.state.connections == 3)


def test_with_every_phone_here_a_full_server_still_says_so(ws_client, monkeypatch):
    monkeypatch.setenv("MAX_CONNECTIONS", "1")
    agent, _ = make_agent()
    with ws_client(agent) as client, client.websocket_connect("/ws") as here:
        here.receive_json()
        assert busy(client)


@pytest.mark.parametrize(("host", "key"), [
    ("8.8.8.8", "8.8.8.8"), ("::ffff:8.8.8.8", "8.8.8.8"), ("2400:cb00:1:2:3:4:5:6", "2400:cb00:1:2::/64"),
    ("127.0.0.1", None), ("10.0.0.4", None), ("192.168.1.5", None), ("::1", None), ("testclient", None), ("", None),
])
def test_only_a_public_address_tells_visitors_apart(host, key):
    assert client_key(SimpleNamespace(client=SimpleNamespace(host=host))) == key
    assert client_key(SimpleNamespace(client=None)) is None


@pytest.mark.parametrize("part", [
    "2 3 4 5 ", "1 - ", "one - ", "one two, three four. x ", "234567 ", "ek do teen char, ", "pan a b c d e 1 2 3 4 ",
    "one two three four - five six seven eight, nine zero one two. a ", "aadhaar 2 ", "\u200b1", "1\n",
])
def test_the_longest_message_is_read_quickly(part):
    text = (part * 4000)[:4000]
    start = time.process_time()
    mask_ids(text)
    assert time.process_time() - start < 1  # It took over 2 s, with the whole server waiting. Now about 0.1 s.
