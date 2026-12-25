"""Which websites may open /ws from a browser: the app's own pages and the ones in ALLOWED_ORIGINS."""

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.conftest import make_agent


def opens(client, **headers):
    headers = {name.replace("_", "-"): value for name, value in headers.items()}
    try:
        with client.websocket_connect("/ws", headers=headers) as socket:
            return socket.receive_json()["type"] == "hello"
    except WebSocketDisconnect as refused:
        assert refused.code == 4403
        return False


@pytest.mark.parametrize("headers", [
    {},  # Not a browser: ACCESS_CODE decides.
    {"host": "saathi.example", "origin": "https://saathi.example"},
    {"host": "Saathi.example:443", "origin": "https://saathi.example"},
    {"host": "localhost:3000", "origin": "http://localhost:3000"},
    {"host": "192.168.1.5:3000", "origin": "http://192.168.1.5:3000"},
    {"host": "127.0.0.1:3000", "x_forwarded_host": "saathi.example", "origin": "https://saathi.example"},
])
def test_the_apps_own_pages_connect(ws_client, monkeypatch, headers):
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    agent, _ = make_agent()
    with ws_client(agent) as client:
        assert opens(client, **headers)


@pytest.mark.parametrize("origin", [
    "https://evil.example", "https://saathi.example.evil.example", "https://evil.example/saathi.example",
    "http://localhost:3000", "https://saathi.example:8443", "null", "", "file://", "chrome-extension://saathi.example",
])
def test_every_other_site_is_refused_before_the_socket_opens(ws_client, monkeypatch, origin):
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    agent, _ = make_agent()
    with ws_client(agent) as client:
        assert not opens(client, host="saathi.example", origin=origin)


def test_listed_sites_connect_and_only_those(ws_client, monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://app.partner.example/, capacitor://localhost")
    agent, _ = make_agent()
    with ws_client(agent) as client:
        for origin in ("https://app.partner.example", "https://APP.partner.example", "capacitor://localhost"):
            assert opens(client, host="saathi.example", origin=origin)
        for origin in ("https://partner.example", "http://app.partner.example", "https://x.app.partner.example"):
            assert not opens(client, host="saathi.example", origin=origin)
        assert opens(client, host="saathi.example", origin="https://saathi.example")  # Its own pages still do.


def test_a_listed_site_still_needs_the_access_code(ws_client, monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://app.partner.example")
    monkeypatch.setenv("ACCESS_CODE", "tiffin-42")
    agent, _ = make_agent()
    with ws_client(agent) as client:
        with client.websocket_connect("/ws", headers={"origin": "https://app.partner.example"}) as socket:
            assert socket.receive_json()["message"] == "This link needs a valid access code."
