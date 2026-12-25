"""Results: a partner's server hears of a submission in a signed message, marked as verified only when this server saw
it happen."""

import hashlib
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import main, partners, results
from scripts import partner as partner_script
from tests.test_browser_portal import FakeDriver
from tests.test_partners import SITE, offer

SUBMITTED = {"type": "portal_relay", "data": {"type": "submitted", "urn": "UDYAM-MH-26-0000001", "owner": "Sunita Devi"}}


@pytest.fixture
def receiver(tmp_path, monkeypatch, capsys):
    """A partner's server that keeps the results it is sent, answering each with the next of `answers` (then 200)."""
    class Receive(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 (http.server's name)
            body = self.rfile.read(int(self.headers["Content-Length"]))
            server.got.append((self.path, self.headers["Udyam-Signature"], body))
            self.send_response(server.answers.pop(0) if server.answers else 200)
            self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Receive)
    server.got, server.answers = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    path = tmp_path / "partners.json"
    url = f"http://127.0.0.1:{server.server_port}/saathi"
    assert partner_script.main([str(path), "acme", SITE, "--result-url", url]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    server.signing, server.secret = lines[1], lines[-1]
    monkeypatch.setenv("PARTNERS_FILE", str(path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(results, "WAITS", (0, 0.05, 0.05))
    for counts in (partners.OPEN, partners.STARTED, partners.USED):
        counts.clear()

    def wait(count=1, seconds=5):
        deadline = time.monotonic() + seconds
        while len(server.got) < count and time.monotonic() < deadline:
            time.sleep(0.02)
        time.sleep(0.2)  # Long enough for one too many to show up.
        return [json.loads(body) for _, _, body in server.got]

    server.wait = wait
    yield server
    server.shutdown()
    server.server_close()


def ask(client, receiver, **body):
    return client.post("/api/partner/token", headers={"Authorization": f"Bearer {receiver.secret}"},
                       **({"json": body} if body else {}))


def test_the_form_in_the_iframe_is_only_the_phones_word(ws_client, receiver, monkeypatch):
    monkeypatch.setenv("PORTAL_MODE", "iframe")
    with ws_client() as client:
        token = ask(client, receiver, reference="user-77").json()["token"]
        with client.websocket_connect("/ws", **offer(token)) as socket:
            socket.receive_json()
            for _ in range(2):
                socket.send_json({"type": "portal_event", "event": "submitted"})
            [result] = receiver.wait()
            socket.send_json({"type": "reset"})  # Another registration in the same widget is another result.
            socket.send_json({"type": "portal_event", "event": "submitted"})
            assert len(receiver.wait(2)) == 2
    assert result.pop("id").startswith("res_") and abs(result.pop("at") - time.time()) < 60
    assert result == {"event": "submitted", "partner": "acme", "reference": "user-77", "form": "practice",
                      "verified": False}
    path, signature, body = receiver.got[0]
    at, signed = (part.split("=")[1] for part in signature.split(","))  # Checked as the README tells a partner to.
    expected = hmac.new(receiver.signing.encode(), f"{at}.".encode() + body, hashlib.sha256).hexdigest()
    assert path == "/saathi" and hmac.compare_digest(signed, expected)


@pytest.mark.parametrize("official, form, verified", [(False, "practice", True), (True, "official", False)])
def test_the_servers_own_page_is_what_counts_in_browser_mode(ws_client, receiver, monkeypatch, official, form, verified):
    sends = []

    async def opened(host, base, send, send_bytes, kind=None):
        sends.append(send)
        return FakeDriver()

    monkeypatch.setenv("PORTAL_MODE", "browser")
    monkeypatch.setattr(main, "open_driver", opened)
    with ws_client() as client:
        with client.websocket_connect("/ws", **offer(ask(client, receiver).json()["token"])) as socket:
            assert [socket.receive_json()["type"] for _ in range(2)] == ["hello", "portal_mode"]
            socket.send_json({"type": "portal_event", "event": "submitted"})  # The phone alone cannot claim it.
            socket.send_json({"type": "privacy_receipt"})
            while socket.receive_json()["type"] != "privacy_receipt":
                pass
            assert receiver.wait(1, seconds=0.3) == []
            data = {**SUBMITTED["data"], **({"official": True} if official else {})}
            client.portal.call(sends[0], {"type": "portal_relay", "data": data})
            [result] = receiver.wait()
    assert (result["form"], result["verified"], result["reference"]) == (form, verified, "")
    assert "Sunita" not in str(receiver.got) and "UDYAM-MH" not in str(receiver.got)  # Nothing from the form itself.


def test_the_demo_is_never_a_result(ws_client, receiver, monkeypatch):
    monkeypatch.setenv("PORTAL_MODE", "iframe")

    async def no_demo(session, send, speech=None):
        await send({"type": "demo_state"})

    monkeypatch.setattr(main, "run_demo", no_demo)
    with ws_client() as client:
        with client.websocket_connect("/ws", **offer(ask(client, receiver).json()["token"])) as socket:
            socket.receive_json()
            socket.send_json({"type": "demo"})
            assert socket.receive_json()["type"] == "demo_state"
            socket.send_json({"type": "portal_event", "event": "submitted"})
            assert receiver.wait(1, seconds=0.3) == []


@pytest.mark.parametrize("answers, tries", [([500, 302], 3), ([500, 500, 500, 500], 3), ([], 1)])
def test_a_result_is_tried_again_and_then_given_up(ws_client, receiver, monkeypatch, caplog, answers, tries):
    monkeypatch.setenv("PORTAL_MODE", "iframe")
    receiver.answers = list(answers)
    with ws_client() as client:
        with client.websocket_connect("/ws", **offer(ask(client, receiver).json()["token"])) as socket:
            socket.receive_json()
            socket.send_json({"type": "portal_event", "event": "submitted"})
            got = receiver.wait(tries)
    assert len(got) == tries and len({result["id"] for result in got}) == 1  # The same id, so repeats can be told.
    assert {path for path, _, _ in receiver.got} == {"/saathi"}  # A redirect is not followed.
    assert ("result_undelivered partner=acme" in caplog.text) is (len(answers) > tries)


@pytest.mark.parametrize("body", [b"[]", b"{", b'{"reference": 7}', b'{"reference": "a b"}', b'{"reference": "\xe2\x82\xb9"}',
                                  b'{"reference": "' + b"a" * 101 + b'"}', b" " * 3000])
def test_a_strange_reference_is_refused(ws_client, receiver, body):
    with ws_client() as client:
        headers = {"Authorization": f"Bearer {receiver.secret}"}
        assert client.post("/api/partner/token", headers=headers, content=body).status_code == 422
        assert client.post("/api/partner/token", content=body).status_code == 401


@pytest.mark.parametrize("url", ["http://api.acme.example/x", "https://user@api.acme.example/x", "https://api.acme.example",
                                 "ftp://api.acme.example/x", "http://localhost.evil.example/x"])
def test_results_only_go_to_https(receiver, tmp_path, capsys, url):
    path = tmp_path / "other.json"
    assert partner_script.main([str(path), "acme", SITE, "--result-url", url]) == 1
    assert "Not saved" in capsys.readouterr().out and not path.exists()
