"""Phase G: nothing the owner does is dropped silently, no OTP path in the chat, and panel copy is translated."""

import re
from pathlib import Path

from app import main

WEB = Path(__file__).resolve().parent.parent / "web"
LANGS = ("en", "hi", "kn", "gu", "bn", "mr", "te", "ta", "pa", "ml")


def test_audio_during_demo_gets_an_answer_not_silence(ws_client, monkeypatch):
    async def quiet_demo(session, send):
        await send({"type": "assistant", "text": "डेमो", "lang": "hi", "audio_b64": None})

    monkeypatch.setattr(main, "run_demo", quiet_demo)
    with ws_client() as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "demo"})
        assert socket.receive_json()["type"] == "assistant"
        socket.send_json({"type": "audio", "b64": "AAAA", "mime": "audio/webm", "id": "a1"})
        reply = socket.receive_json()
    assert reply["type"] == "error" and reply["id"] == "a1"
    assert "does not listen" in reply["message"] and "New conversation" in reply["message"]


def test_the_mic_tells_the_owner_about_demo_and_short_recordings():
    recorder = (WEB / "recorder.js").read_text()
    start = recorder[recorder.index("async function startRecording"):]
    assert start.index("state.demo") < start.index("interruptReply()")
    assert '"micDemo"' in start
    short = recorder[recorder.index("blob.size < 256"):][:200]
    assert '"micShort"' in short and "showToast" in short


def test_the_chat_has_no_otp_entry_path():
    """Both OTPs are typed by the owner on the portal; the chat's secure box takes only vault kinds."""
    for name in ("secure-sheet.js", "chat-bubbles.js", "state.js", "input-sheet.js", "index.html"):
        text = (WEB / name).read_text()
        assert "secure-otp" not in text and "secureOtp" not in text and "[OTP ✓]" not in text, name
    sheet = (WEB / "secure-sheet.js").read_text()
    kinds = re.findall(r"^    (\w+): \{$", sheet, flags=re.M)
    assert kinds == ["aadhaar", "pan", "bank_account"]
    for name in ("i18n-north.js", "i18n-south.js"):
        assert not re.search(r"\b(secureOtp\w*|secureResend|markerOtp|otpTitle|otpHint|otpErr):", (WEB / name).read_text())


def test_ai_view_copy_is_translated_and_loaded_first():
    panel = (WEB / "i18n-panel.js").read_text()
    for lang in LANGS:
        block = panel[panel.index(f"    {lang}: {{"):]
        block = block[:block.index("\n    }")]
        for key in ("aiViewEmpty", "aiViewBlank", "closePanel", "micDemo", "micShort"):
            assert f"{key}:" in block, (lang, key)
    page = (WEB / "index.html").read_text()
    assert page.index('src="i18n-panel.js"') < page.index('src="ai-view.js"') < page.index('src="ui.js"')
    view = (WEB / "ai-view.js").read_text()
    assert "No message sent" not in view and "(empty)" not in view
    assert 'data-i18n-aria="closePanel"' in page
