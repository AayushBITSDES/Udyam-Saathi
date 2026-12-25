"""Partners: a secret stays on the partner's server, a token opens one conversation, and limits hold per partner."""

import json
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from app import main, partners
from scripts import partner as partner_script

SITE = "https://app.acme.example"


@pytest.fixture
def acme(tmp_path, monkeypatch, capsys):
    """A partners file with one partner; returns a function that adds more, or changes this one."""
    path = tmp_path / "partners.json"

    def add(name="acme", *options, site=SITE):
        assert partner_script.main([str(path), name, site, *options]) == 0
        return capsys.readouterr().out.strip().splitlines()[-1]

    add.path, add.secret = path, add()
    monkeypatch.setenv("PARTNERS_FILE", str(path))
    for counts in (partners.OPEN, partners.STARTED, partners.USED):
        counts.clear()
    yield add


def token_for(client, secret):
    answer = client.post("/api/partner/token", headers={"Authorization": f"Bearer {secret}"})
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    return answer.json()["token"]


def offer(token, resume=None):
    offers = ["udyam1"] + ([f"udyam-partner.{token}"] if token else []) + ([f"udyam-resume.{resume}"] if resume else [])
    return {"subprotocols": offers}


def answered(client, path="/ws", **kwargs):
    """The first message, and the close code when the server turned the phone away."""
    with client.websocket_connect(path, **kwargs) as socket:
        first = socket.receive_json()
        if first["type"] != "error":
            return first, None
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    return first, closed.value.code


def test_the_file_keeps_a_hash_and_not_the_secret(acme):
    text = acme.path.read_text()
    assert acme.secret.startswith("us_") and acme.secret not in text
    assert acme.path.stat().st_mode & 0o077 == 0


def test_a_token_opens_one_conversation(ws_client, acme):
    with ws_client() as client:
        token = token_for(client, acme.secret)
        with client.websocket_connect("/ws", **offer(token)) as socket:
            assert socket.receive_json()["type"] == "hello"
            assert socket.accepted_subprotocol == "udyam1"  # The token is never sent back.
            assert partners.OPEN["acme"] == 1
            assert answered(client, **offer(token))[1] == 4401  # Used.
        assert partners.OPEN["acme"] == 0


@pytest.mark.parametrize("header", [None, "", "Bearer ", "Bearer us_wrong", "Basic abc", "Bearer ₹"])
def test_a_wrong_secret_gets_no_token(ws_client, acme, header):
    with ws_client() as client:
        headers = {"Authorization": header.encode()} if header is not None else {}
        assert client.post("/api/partner/token", headers=headers).status_code == 401


def test_a_forged_or_late_token_is_refused(ws_client, acme, monkeypatch):
    with ws_client() as client:
        token = token_for(client, acme.secret)
        body, signature = token.split(".")
        other = token_for(client, acme("other"))
        for bad in ("x", "x.y", body, f"{body}.{signature[:-2]}AA", f"{body}.{other.split('.')[1]}"):
            assert answered(client, **offer(bad))[1] == 4401
        late = time.time() + partners.TOKEN_SECONDS + 1
        monkeypatch.setattr(partners.time, "time", lambda: late)
        assert answered(client, **offer(token))[1] == 4401


def test_with_partners_nobody_gets_in_without_a_token_or_the_code(ws_client, acme, monkeypatch):
    monkeypatch.delenv("ACCESS_CODE", raising=False)
    with ws_client() as client:
        assert answered(client)[1] == 4401
        monkeypatch.setenv("ACCESS_CODE", "tiffin-42")
        assert answered(client)[1] == 4401
        assert answered(client, "/ws?code=tiffin-42")[0]["type"] == "hello"
        assert answered(client, "/ws?code=tiffin-42", **offer("x.y"))[1] == 4401  # A bad token is not overlooked.
        assert answered(client, **offer(token_for(client, acme.secret)))[0]["type"] == "hello"


def test_the_phone_comes_back_without_a_new_token(ws_client, acme):
    with ws_client() as client:
        with client.websocket_connect("/ws", **offer(token_for(client, acme.secret))) as first:
            resume = first.receive_json()["resume"]
            first.close(1001)
            with client.websocket_connect("/ws?seen=1", **offer(None, resume)) as back:
                assert back.receive_json()["resumed"] is True
                assert partners.OPEN["acme"] == 1 and sum(partners.STARTED.values()) == 1


def test_starting_afresh_after_a_drop_keeps_the_partner_once(ws_client, acme):
    """New conversation pressed while offline: the old one ends, and its place goes to one new one."""
    with ws_client() as client:
        with client.websocket_connect("/ws", **offer(token_for(client, acme.secret))) as first:
            resume = first.receive_json()["resume"]
            first.close(1001)
            with client.websocket_connect("/ws?seen=1&fresh=1", **offer(None, resume)) as back:
                hello = back.receive_json()
                assert hello["type"] == "hello" and "resumed" not in hello and hello["resume"] != resume
                assert answered(client, "/ws?seen=1&fresh=1", **offer(None, resume))[1] == 4401
                assert sum(partners.STARTED.values()) == 2


def test_each_partner_has_its_own_limits(ws_client, acme):
    secret, other = acme("acme", "--conversations", "1", "--per-day", "2"), acme("other")
    with ws_client() as client:
        with client.websocket_connect("/ws", **offer(token_for(client, secret))) as socket:
            assert socket.receive_json()["type"] == "hello"
            assert answered(client, **offer(token_for(client, secret)))[1] == 4429  # One at a time.
            assert answered(client, **offer(token_for(client, other)))[0]["type"] == "hello"
        assert answered(client, **offer(token_for(client, secret)))[0]["type"] == "hello"
        assert answered(client, **offer(token_for(client, secret)))[1] == 4429  # Two today.
        assert answered(client, **offer(token_for(client, other)))[0]["type"] == "hello"


def test_a_change_to_the_file_takes_effect_at_once(ws_client, acme):
    with ws_client() as client:
        token = token_for(client, acme.secret)
        new = acme()  # A new secret for the same partner ends the old one.
        assert client.post("/api/partner/token", headers={"Authorization": f"Bearer {acme.secret}"}).status_code == 401
        token_for(client, new)
        assert partner_script.main([str(acme.path), "acme", "--remove"]) == 0
        assert answered(client, **offer(token))[1] == 4401
        acme.path.write_text("{ not json")  # A broken file lets nobody in, rather than everybody.
        assert answered(client)[1] == 4401


@pytest.mark.parametrize("change", [
    {"origins": ["*"]}, {"origins": ["https://a.example; script-src *"]}, {"origins": SITE}, {"secret_sha256": "abc"},
    {"per_day": 0}, {"conversations": "9"},
])
def test_the_server_will_not_start_with_a_bad_file(ws_client, acme, change):
    data = json.loads(acme.path.read_text())
    data["partners"]["acme"].update(change)
    acme.path.write_text(json.dumps(data))
    with pytest.raises(RuntimeError, match="PARTNERS_FILE"):
        with ws_client():
            pass


def test_the_script_refuses_a_site_with_a_path(acme, capsys):
    before = acme.path.read_text()
    assert partner_script.main([str(acme.path), "shop", "https://shop.example/page"]) == 1
    assert "Not saved" in capsys.readouterr().out and acme.path.read_text() == before


def test_only_that_partners_sites_may_show_its_widget(ws_client, acme):
    acme("other", site="https://other.example")
    with ws_client() as client:
        for path in ("/", "/portal/"):
            policy = client.get(path, params={"partner": "acme"}).headers["content-security-policy"]
            assert f"frame-ancestors 'self' {SITE};" in policy
            # And nobody can read the list of partners off the answers.
            assert "frame-ancestors 'self';" in client.get(path).headers["content-security-policy"]
            assert "frame-ancestors 'self';" in client.get(path, params={"partner": "nobody"}).headers[
                "content-security-policy"]


def test_hands_free_listening_has_a_budget(ws_client, monkeypatch):
    """The microphone can stay on for hours. Listening stops at MAX_LIVE_MINUTES; the conversation goes on."""
    monkeypatch.setenv("MAX_LIVE_MINUTES", "1")
    heard = []

    async def audio(self, b64, card=None):
        heard.append(b64)
        return 25.0

    monkeypatch.setattr(main.Listener, "audio", audio)
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        for _ in range(5):
            socket.send_json({"type": "live_audio", "b64": "AAAA"})
        socket.send_json({"type": "live_start"})
        assert socket.receive_json() == {"type": "live_state", "on": False, "reason": "limit"}
        assert len(heard) == 3
        socket.send_json({"type": "reset"})
        assert socket.receive_json()["type"] == "reset_done"
        socket.send_json({"type": "live_start"})  # A Reset does not give the minutes back.
        assert socket.receive_json()["reason"] == "limit"
