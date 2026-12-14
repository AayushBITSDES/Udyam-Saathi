"""Property tests for message isolation (P11), repeat rules (P12), and filled state (P14)."""

import asyncio
import base64
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from hypothesis import HealthCheck, example, given, settings, strategies as st
from openai import APIError

from app import main, speech
from app.fields import apply_input
from app.session import AadhaarLocked, Fact, Session
from app.speech import Listener
from app.tools import BRACKETED_NOTE, ToolRunner
from tests.conftest import ScriptedSpeech, calls, function_call, has_fill, make_agent, say, send_turn
from tests.test_speech import LOUD_TENTH, QUIET_HALF

B64 = base64.b64encode(b"fake").decode()


def _of(events, kind):
    return [e for e in events if e.get("type") == kind]


def _drain_turn(socket):
    events = []
    while True:
        event = socket.receive_json()
        events.append(event)
        if event == {"type": "thinking", "on": False}:
            return events


# ------------------------------------------------------------------------------------------------------------
# P11. A late reply or stale widget only updates its own message, card, or box.


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    ops=st.lists(
        st.tuples(
            st.sampled_from(["ok_text", "err_text", "doc_ok", "doc_err", "audio_ok", "audio_err", "no_id"]),
            st.text("abcdef0123456789", min_size=4, max_size=8),
        ),
        min_size=2,
        max_size=8,
    )
)
def test_message_and_upload_ids_stay_isolated(ws_client, monkeypatch, ops):
    agent, responses = make_agent()
    speech_stub = ScriptedSpeech(text="Sunita Devi", fields={"pan": "ABCDE1234F"})
    monkeypatch.setattr(main, "SarvamClient", object)

    with ws_client(agent, speech_stub) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        for seq, (kind, raw_id) in enumerate(ops):
            msg_id = None if kind == "no_id" else f"m-{seq}-{raw_id}"
            responses.replies.clear()

            async def ok_ocr(image, mime, doc_kind):
                return {"pan": "ABCDE1234F"}

            async def fail_ocr(image, mime, doc_kind):
                raise main.SarvamError("OCR failed")

            async def ok_stt(audio, mime, lang=None, *, keyterms=()):
                return "Sunita Devi", "hi-IN"

            async def fail_stt(audio, mime, lang=None, *, keyterms=()):
                raise main.SarvamError("STT failed")

            async def fail_llm(**kwargs):
                raise APIError("model down", request=SimpleNamespace(), body=None)

            monkeypatch.setattr(speech_stub, "ocr", fail_ocr if kind == "doc_err" else ok_ocr)
            monkeypatch.setattr(speech_stub, "stt", fail_stt if kind == "audio_err" else ok_stt)
            if kind == "err_text":
                monkeypatch.setattr(responses, "create", fail_llm)
            else:
                responses.replies.append(say("Okay."))
                monkeypatch.setattr(responses, "create", type(responses).create.__get__(responses))

            payload = (
                {"type": "document", "kind": "pan", "mime": "image/png", "b64": B64}
                if kind in ("doc_ok", "doc_err")
                else {"type": "audio", "mime": "audio/webm", "b64": B64}
                if kind in ("audio_ok", "audio_err")
                else {"type": "user_text", "text": f"hello {seq}"}
            )
            if msg_id is not None:
                payload["id"] = msg_id
            socket.send_json(payload)
            events = _drain_turn(socket)
            if kind in ("err_text", "doc_err", "audio_err"):
                # handle()'s finally sends thinking=False before run_messages sends the error event.
                events.append(socket.receive_json())
            tagged = [e for e in events if e["type"] in ("transcript", "document_read", "error")]
            assert tagged, f"expected tagged event for {kind}"
            for event in tagged:
                if msg_id is None:
                    assert "id" not in event
                else:
                    assert event.get("id") == msg_id


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    actions=st.lists(
        st.sampled_from([
            "ask_pin", "ask_mobile", "reply",
            "answer_current", "answer_old", "answer_wrong",
            "save_and_card", "tap_current", "tap_old", "tap_wrong",
        ]),
        min_size=3,
        max_size=10,
    )
)
def test_stale_box_or_card_never_confirms_or_replaces_newer_one(ws_client, actions):
    agent, responses = make_agent()
    sessions, real_session = [], main.Session
    with ExitStack() as stack:
        stack.enter_context(patch.object(main, "Session", lambda **kw: sessions.append(s := real_session(**kw)) or s))
        client = stack.enter_context(ws_client(agent))
        socket = stack.enter_context(client.websocket_connect("/ws"))
        socket.receive_json()
        old_box_id = old_card_id = None
        box_values = {"pin": "421301", "mobile": "9876543210"}

        for step in actions:
            responses.replies.clear()
            cur_session = sessions[-1]
            cur_box = cur_session.input_box
            cur_card = cur_session.readback_card

            if step in ("ask_pin", "ask_mobile"):
                field = "pin" if step == "ask_pin" else "mobile"
                if cur_session.facts.get(field) and cur_session.facts[field].status == "confirmed":
                    continue
                responses.replies.extend([calls(function_call("ask_input", name=field, prompt=f"{field}?", options=[])), say("Ask.")])
                if cur_box is not None:
                    old_box_id = cur_box.id
                events = send_turn(socket, "user_text", text=f"ask {field}")
                assert _of(events, "input_box")
            elif step == "reply":
                if cur_box is not None:
                    old_box_id = cur_box.id
                if cur_card is not None:
                    old_card_id = cur_card.id
                responses.replies.append(say("Moving on."))
                send_turn(socket, "user_text", text="next")
                assert cur_session.input_box is None and cur_session.readback_card is None
            elif step in ("answer_current", "answer_old", "answer_wrong"):
                target_id = (
                    cur_box.id if (step == "answer_current" and cur_box is not None)
                    else (old_box_id or "old-box") if step == "answer_old"
                    else "wrong-box"
                )
                val = box_values[cur_box.name] if cur_box is not None else "421301"
                before_box = cur_session.input_box
                before_filled = set(cur_session.filled)
                responses.replies.append(say("Noted."))
                events = send_turn(socket, "input_value", box=target_id, value=val)
                if step == "answer_current" and before_box is not None:
                    assert any(e["name"] == before_box.name for e in _of(events, "portal_fill"))
                    assert cur_session.input_box is None
                else:
                    assert not _of(events, "portal_fill")
                    assert cur_session.filled == before_filled
                    assert cur_session.input_box is before_box  # Current box stays intact if a stale id failed.
                    assert any(e["type"] == "input_closed" and e["id"] == target_id for e in events)
            elif step == "save_and_card":
                if cur_card is not None:
                    old_card_id = cur_card.id
                val = "Sunita Mehta" if cur_session.facts.get("name") == Fact("Sunita Devi", "confirmed") else "Sunita Devi"
                responses.replies.extend([
                    calls(function_call("save_field", name="name", value=val),
                          function_call("read_back", names=["name"])),
                    say("Check?"),
                ])
                events = send_turn(socket, "user_text", text=val)
                assert _of(events, "readback")
            elif step in ("tap_current", "tap_old", "tap_wrong"):
                target_id = (
                    cur_card.id if (step == "tap_current" and cur_card is not None)
                    else (old_card_id or "old-card") if step == "tap_old"
                    else "wrong-card"
                )
                before_card = cur_session.readback_card
                responses.replies.append(say("OK."))
                events = send_turn(socket, "readback_yes", card=target_id)
                if step == "tap_current" and before_card is not None:
                    assert _of(events, "readback_confirmed")
                    assert _of(events, "portal_fill")
                else:
                    assert not _of(events, "portal_fill")
                    assert any(e["type"] == "readback_cancelled" and e["id"] == target_id for e in events)
                    if before_card is not None and target_id != before_card.id:
                        assert cur_session.readback_card is before_card


# ------------------------------------------------------------------------------------------------------------
# P12. Repeats are ignored, but real repeats still count.


class _FakeConn:
    def __init__(self):
        self.sent = []

    async def send(self, event):
        self.sent.append(event)

    async def close(self):
        pass


_REPEAT_KEYS = {
    "Services": "services",
    "Services!": "services",
    "Yes": "yes",
    "Manufacturing": "manufacturing",
    "हाँ": "हाँ",
}


@settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@example([("vad_start",), ("final", "Services", 0.5), ("reply",), ("vad_start",), ("final", "Services", 0.5)])
@example([("vad_start",), ("final", "Services", 0.5), ("final", "Services!", 1.0)])
@example([("vad_start",), ("final", "Services", 0.5), ("reply",), ("final", "Services", 8.0)])
@example([("vad_start",), ("final", "Services", 0.5), ("reply",), ("final", "Services", 16.0)])
@example([("card", "c1"), ("vad_start",), ("final", "Yes", 0.5), ("final", "Yes", 1.0), ("card", "c2"), ("vad_start",), ("final", "Yes", 0.5)])
@given(
    steps=st.lists(
        st.one_of(
            st.tuples(st.just("card"), st.sampled_from([None, "c1", "c2"])),
            st.tuples(st.just("vad_start")),
            st.tuples(st.just("vad_end")),
            st.tuples(st.just("reply")),
            st.tuples(st.just("secure"), st.booleans()),
            st.tuples(
                st.just("final"),
                st.sampled_from(list(_REPEAT_KEYS)),
                st.sampled_from([0.5, 2.0, 8.0, 16.0]),
            ),
        ),
        min_size=2,
        max_size=14,
    )
)
def test_live_listener_drops_phantom_repeats_but_keeps_real_repeats(monkeypatch, steps):
    now = [100.0]
    monkeypatch.setattr(speech.time, "monotonic", lambda: now[0])

    async def go():
        session = Session()
        sent, queued = [], []

        async def send(event):
            sent.append(event)

        async def submit(msg):
            queued.append(msg)

        listener = Listener(session, send, submit, SimpleNamespace())
        listener.conn = _FakeConn()

        had_speech = False
        speech_card = None
        prev_key, prev_at, prev_card, prev_turns = "", 0.0, None, -1
        expected_texts = []

        for step in steps:
            kind = step[0]
            if kind == "card":  # A second of quiet audio with the card showing.
                for _ in range(2):
                    await listener.audio(QUIET_HALF, card=step[1])
            elif kind == "vad_start":  # The owner starts talking: a loud frame, then the provider's start.
                await listener.audio(LOUD_TENTH, card=listener.frame_card)
                speech_card = listener.start_card()
                await listener._event({"event": "vad.speech_start"})
                had_speech = True
            elif kind == "vad_end":
                await listener._event({"event": "vad.speech_end"})
            elif kind == "reply":
                session.history.append({"role": "assistant", "content": "ok"})
            elif kind == "secure":
                session.secure_open = step[1]
                before = len(listener.conn.sent)
                await listener.audio("AAAA", card=listener.frame_card)
                if session.secure_open:
                    assert not any(e.get("event") == "audio_input" for e in listener.conn.sent[before:])
            elif kind == "final":
                _, text, dt = step
                now[0] += dt
                card = speech_card if had_speech else listener.start_card()
                await listener._event({"event": "transcript.final", "text": text})
                key, turns = _REPEAT_KEYS[text], len(session.history)
                gap = now[0] - prev_at
                # Spec windows: drop a bounce <15s without new speech, or <6s before the assistant replied.
                repeat = key == prev_key and card == prev_card and (
                    (not had_speech and gap < 15.0) or (turns == prev_turns and gap < 6.0)
                )
                prev_key, prev_at, prev_card, prev_turns = key, now[0], card, turns
                had_speech = False
                if not repeat:
                    expected_texts.append((text, card))

        assert [(m["text"], m["card"]) for m in queued] == expected_texts

    asyncio.run(go())


@settings(max_examples=80, deadline=None)
@example([
    ("secure_store", "aadhaar", "234567890124"),
    ("set_otp_verified",),
    ("portal_action_otp", "Yeah, that's correct."),
    ("ask_secure", "aadhaar", "Yeah, that's correct."),
    ("ask_secure", "aadhaar", "[Owner typed AADHAAR in the secure box ✓]"),
    ("ask_secure", "aadhaar", "I typed the wrong Aadhaar number"),
])
@example([
    ("confirm_box", "mobile"),
    ("ask_input", "mobile", "My mobile number has a typo", False),
    ("ask_input", "mobile", "My mobile number has a typo", True),
])
@given(
    steps=st.lists(
        st.one_of(
            st.tuples(st.just("save_confirmed"), st.sampled_from(["gender", "name"])),
            st.tuples(st.just("confirm_box"), st.sampled_from(["pin", "mobile"])),
            st.tuples(
                st.just("ask_input"),
                st.sampled_from(["pin", "mobile"]),
                st.sampled_from([
                    "Next question",
                    "My mobile number has a typo",
                    "change it",
                    "[Owner typed change my PIN] Station Road",
                    "I need to change my PIN.",
                ]),
                st.booleans(),
            ),
            st.tuples(st.just("secure_store"), st.sampled_from(["aadhaar", "pan"]), st.just("234567890124")),
            st.tuples(
                st.just("ask_secure"),
                st.sampled_from(["aadhaar", "pan"]),
                st.sampled_from([
                    "Yeah, that's correct.",
                    "[Owner typed AADHAAR in the secure box ✓]",
                    "My PAN has a typo",
                    "I typed the wrong Aadhaar number",
                ]),
            ),
            st.tuples(st.just("set_otp_verified")),
            st.tuples(st.just("portal_action_otp"), st.sampled_from(["Yeah, that's correct.", "generate otp"])),
        ),
        min_size=2,
        max_size=10,
    )
)
def test_confirmed_fields_and_verified_otp_ignore_repeats(steps):
    async def go():
        session = Session()
        events = []

        async def send(event):
            events.append(event)

        for step in steps:
            kind = step[0]
            events.clear()
            if kind == "save_confirmed":
                _, name = step
                val = "Male" if name == "gender" else "Sunita Devi"
                session.facts[name] = Fact(val, "confirmed")
                session.filled.add(name)
                reply = await ToolRunner(session, send, heard="ok").run("save_field", {"name": name, "value": val})
                assert "already confirmed" in reply
                assert session.facts[name] == Fact(val, "confirmed")  # Never demoted back to pending.
            elif kind == "confirm_box":
                _, name = step
                val = "421301" if name == "pin" else "9876543210"
                session.facts[name] = Fact(val, "confirmed")
                session.filled.add(name)
            elif kind == "ask_input":
                _, name, heard, submit_new = step
                already = session.facts.get(name)
                reply = await ToolRunner(session, send, heard=heard).run("ask_input", {"name": name, "prompt": f"{name}?", "options": []})
                aadhaar_name = session.facts.get("name")
                if "aadhaar" in session.vault and (aadhaar_name is None or aadhaar_name.status != "confirmed"):
                    assert reply.startswith("refused: Step 1")  # The Aadhaar name comes before any other box.
                    continue
                assert not reply.startswith("refused:")
                assert _of(events, "input_box")
                if already is not None and already.status == "confirmed":
                    assert "already confirmed" in reply
                    assert session.facts[name] == already  # Reopening does not clear the confirmed value.
                    if submit_new:
                        new_val = "421103" if name == "pin" else "9123456789"
                        await apply_input(session, send, session.input_box, new_val)
                        assert has_fill(events, name, new_val)
            elif kind == "secure_store":
                _, sk, raw = step
                sv = "ABCDP1234F" if sk == "pan" else raw
                if sk == "aadhaar" and session.otp_verified and session.vault.get(sk) != sv:  # A verified Aadhaar is never swapped.
                    with pytest.raises(AadhaarLocked):
                        session.store_vault(sk, sv)
                    assert session.vault.get(sk) != sv
                else:
                    session.store_vault(sk, sv)
            elif kind == "ask_secure":
                _, sk, heard = step
                entered = sk in session.vault and sk not in session.vault_pending
                owner_spoke = bool(BRACKETED_NOTE.sub(" ", heard).strip())
                reply = await ToolRunner(session, send, heard=heard).run("ask_secure", {"kind": sk, "prompt": f"{sk}?"})
                if sk == "aadhaar" and session.otp_verified:  # A verified Aadhaar changes only in a New conversation.
                    assert "New conversation" in reply and not events
                elif entered and not owner_spoke:  # Non-owner bracketed notifications must not reopen entered fields.
                    assert reply.startswith("refused:") and "already entered" in reply and not events
                else:
                    assert not reply.startswith("refused:")
                    assert [e["type"] for e in events] == ["secure_box"]
                    if entered:
                        assert "already entered" in reply
            elif kind == "set_otp_verified":
                session.otp_verified = True
            elif kind == "portal_action_otp":
                _, heard = step
                if session.otp_verified:
                    reply = await ToolRunner(session, send, heard=heard).run("portal_action", {"action": "generate_otp"})
                    assert "already verified" in reply
                    assert not _of(events, "portal_action")

    asyncio.run(go())


# ------------------------------------------------------------------------------------------------------------
# P14. Confirmed regular fields are always on the form at the end of every turn.


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@example([
    ("save_card", "name", "Sunita Devi"),
    ("save_card", "investment", "20000"),
    ("read_back", ["name", "investment"]),
    ("tap",),
])
@example([
    ("save_card", "name", "Sunita Devi"),
    ("read_back", ["name"]),
    ("confirm_fields", ["name"]),
])
@given(
    steps=st.lists(
        st.one_of(
            st.tuples(st.just("save_nocard"), st.sampled_from(["gender", "gstin", "state"])),
            st.tuples(
                st.just("save_card"),
                st.sampled_from(["name", "business_name", "investment", "pan_name"]),
                st.sampled_from(["Sunita Devi", "Sunita Catering", "20000", "SUNITA DEVI", "Sunita Mehta"]),
            ),
            st.tuples(st.just("read_back")),
            st.tuples(st.just("confirm_fields")),
            st.tuples(st.just("tap"),),
            st.tuples(st.just("input_round"), st.sampled_from(["pin", "ifsc", "mobile"])),
        ),
        min_size=2,
        max_size=8,
    )
)
def test_confirmed_regular_fields_are_always_filled_on_practice_portal(ws_client, steps):
    # ack_fills=True on every turn below: this socket stands in for the practice portal, which takes
    # each fill it is sent and acknowledges it — only then may a confirmed field count as on the form.
    agent, responses = make_agent()
    sessions, real_session = [], main.Session
    nocard_vals = {"gender": "Female", "gstin": "No", "state": "Maharashtra"}
    card_vals = {"name": "Sunita Devi", "business_name": "Sunita Catering", "investment": "20000"}
    box_vals = {"pin": "421301", "ifsc": "HDFC0001234", "mobile": "9876543210"}

    with ExitStack() as stack:
        stack.enter_context(patch.object(main, "Session", lambda **kw: sessions.append(s := real_session(**kw)) or s))
        client = stack.enter_context(ws_client(agent))
        socket = stack.enter_context(client.websocket_connect("/ws"))
        socket.receive_json()
        latest_filled = {}

        for step in steps:
            responses.replies.clear()
            session = sessions[-1]
            kind = step[0]
            events = []

            if kind == "save_nocard":
                _, field = step
                responses.replies.extend([
                    calls(function_call("save_field", name=field, value=nocard_vals[field])),
                    say("Saved."),
                ])
                events = send_turn(socket, "user_text", text=nocard_vals[field], ack_fills=True)
            elif kind == "save_card":
                _, field, raw_val = step
                val = raw_val if field == "pan_name" and not raw_val.isdigit() else card_vals.get(field, "Sunita Devi")
                if field == "pan_name" and raw_val.isdigit():
                    val = "SUNITA DEVI"
                responses.replies.extend([
                    calls(function_call("save_field", name=field, value=val)),
                    say("Saved."),
                ])
                events = send_turn(socket, "user_text", text=val, ack_fills=True)
            elif kind == "read_back":
                pending = [n for n, f in session.facts.items() if f.status == "pending"]
                if not pending:
                    continue
                responses.replies.extend([calls(function_call("read_back", names=pending)), say("Check.")])
                events = send_turn(socket, "user_text", text="check", ack_fills=True)
            elif kind == "confirm_fields":
                card = session.readback_card
                if card is None:
                    continue
                names = [n for n, _ in card.snapshot]
                responses.replies.extend([calls(function_call("confirm_fields", names=names)), say("Confirmed.")])
                events = send_turn(socket, "user_text", text="Yes", card=card.id, ack_fills=True)
            elif kind == "tap":
                card = session.readback_card
                if card is None:
                    continue
                responses.replies.append(say("OK."))
                events = send_turn(socket, "readback_yes", card=card.id, ack_fills=True)
            elif kind == "input_round":
                _, field = step
                fact = session.facts.get(field)
                if fact is not None and fact.status == "confirmed":
                    continue
                responses.replies.extend([
                    calls(function_call("ask_input", name=field, prompt=f"{field}?", options=[])),
                    say("Enter it."),
                ])
                asked = send_turn(socket, "user_text", text=f"ask {field}", ack_fills=True)
                box, = _of(asked, "input_box")
                responses.replies.append(say("Got it."))
                ans = send_turn(socket, "input_value", box=box["id"], value=box_vals[field], ack_fills=True)
                events = asked + ans

            for e in _of(events, "portal_fill"):
                latest_filled[e["name"]] = e["value"]

            for name, fact in session.facts.items():
                if fact.status == "confirmed":
                    assert name in session.filled
                    assert latest_filled.get(name) == fact.value
                else:
                    assert name not in session.filled
