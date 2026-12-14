"""Owner input: the smart input boxes and tap options, and read-back cards with their confirmation."""

import base64
from contextlib import ExitStack
from unittest.mock import patch

import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from app import main
from app.agent import instructions
from app.fields import Refused, clean_field
from app.lookup import book, find_pin
from app.session import VAULT_KINDS, Fact, normalize_secret
from app.tools import NO_CARD, OWNER_NAMES, same_name
from tests.conftest import (
    ScriptedSpeech,
    calls,
    function_call,
    make_agent,
    say,
    send_turn,
)

# ------------------------------------------------------------------------------------------------------------
# Phase C: input boxes and tap options, the card policy, grouped cards, PIN lookup and IFSC.

def kinds(events):
    return [event["type"] for event in events]


def of(events, kind):
    return [event for event in events if event["type"] == kind]


def open_box(socket, name, options=(), prompt="Bataiye"):
    events = send_turn(socket, "user_text", text="aage chalo")
    boxes = of(events, "input_box")
    assert len(boxes) == 1 and boxes[0]["name"] == name
    order = kinds(events)
    assert order.index("assistant") < order.index("input_box")  # The box sits under the spoken question.
    return boxes[0], events


def ask(name, *options, prompt="Bataiye"):
    return calls(function_call("ask_input", name=name, prompt=prompt, options=list(options)))


def last_note(responses):
    return responses.calls[-1]["input"][-1]["content"]


@pytest.mark.parametrize("bad", ["987654321", "98765432101", "5876543210", "98765abcde"])
def test_mobile_box_accepts_only_ten_digits_starting_6_to_9(ws_client, bad):
    agent, responses = make_agent(ask("mobile"), say("Mobile number neeche box mein daaliye."),
                                  say("Mil gaya. Ab email?"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "mobile")
        assert box["kind"] == "mobile" and box["options"] == []
        rejected = send_turn(socket, "input_value", box=box["id"], value=bad)
        assert [e["code"] for e in of(rejected, "input_error")] == ["format"]
        assert not of(rejected, "field") and len(responses.calls) == 2
        events = send_turn(socket, "input_value", box=box["id"], value="+91 98765 43210")
    assert {"type": "field", "name": "mobile", "status": "confirmed", "display": "9876543210"} in events
    assert {"type": "portal_fill", "name": "mobile", "value": "9876543210"} in events
    assert not of(events, "readback")
    assert "mobile = 9876543210" in last_note(responses)


def test_tap_on_male_saves_gender_with_no_card(ws_client):
    agent, responses = make_agent(ask("gender"), say("Gender बता दीजिए।"), say("ठीक है। अब mobile number?"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "gender")
        assert box["kind"] == "choice"
        assert [option["value"] for option in box["options"]] == ["Male", "Female", "Others"]
        events = send_turn(socket, "input_value", box=box["id"], value="Male")
    assert {"type": "transcript", "text": "Male", "input": "gender"} in events
    assert {"type": "field", "name": "gender", "status": "confirmed", "display": "Male"} in events
    assert {"type": "portal_fill", "name": "gender", "value": "Male"} in events
    assert not of(events, "readback")
    assert "gender = Male" in last_note(responses)


def test_a_spoken_no_on_a_yes_no_field_is_saved(ws_client):
    # A clear no saves the answer. Saving it again must leave that confirmation intact.
    agent, responses = make_agent(
        calls(function_call("save_field", name="divyang", value="No")),
        say("ठीक है।"),
        calls(function_call("save_field", name="divyang", value="No"),
              function_call("fill_portal", names=["divyang"])),
        say("That's already filled."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        spoken = send_turn(socket, "user_text", text="nahi, divyang nahi hoon")
        asked = send_turn(socket, "user_text", text="Should I say no?")
    assert {"type": "portal_fill", "name": "divyang", "value": "No"} in spoken
    assert not of(spoken, "readback")
    assert not of(asked, "field")
    assert of(asked, "portal_fill") == [{"type": "portal_fill", "name": "divyang", "value": "No"}]
    assert "already confirmed and filled" in results_from(responses)[0]


def test_confirmed_input_and_secure_boxes_reopen_for_natural_phrasing(ws_client):
    agent, responses = make_agent(
        ask("mobile"), say("Mobile number?"),
        say("Got it."),
        ask("mobile"), say("Enter the right mobile number."),
        say("Updated."),
        calls(function_call("ask_secure", kind="pan", prompt="Enter PAN")), say("Enter PAN."),
        say("PAN saved."),
        calls(function_call("ask_secure", kind="pan", prompt="Enter PAN")), say("Enter the updated PAN."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "mobile")
        send_turn(socket, "input_value", box=box["id"], value="9876543210")
        reopened = send_turn(socket, "user_text", text="My mobile number has a typo")
        changed, = of(reopened, "input_box")
        updated = send_turn(socket, "input_value", box=changed["id"], value="9123456789")
        pan_open = send_turn(socket, "user_text", text="Here is my PAN")
        send_turn(socket, "secure_value", kind="pan", value="ABCDP1234F")
        pan_reopen = send_turn(socket, "user_text", text="There is a typo in that")
    assert changed["name"] == "mobile"
    assert {"type": "portal_fill", "name": "mobile", "value": "9123456789"} in updated
    assert "already confirmed" in responses.calls[4]["input"][-1]["output"]
    assert of(pan_open, "secure_box") and of(pan_reopen, "secure_box")
    assert "already entered" in responses.calls[-1]["input"][-1]["output"]


def test_secure_box_refuses_immediate_repeat_after_entry_without_owner_request(ws_client):
    """Right after the owner enters Aadhaar in the secure box (`owner_text=False`), calling `ask_secure` for
    Aadhaar again (e.g. mistakenly trying to ask for the name) is refused and emits no secure button."""
    agent, responses = make_agent(
        calls(function_call("ask_secure", kind="aadhaar", prompt="Enter your Aadhaar")), say("Enter your Aadhaar."),
        calls(function_call("ask_secure", kind="aadhaar", prompt="Enter your full name as on Aadhaar")),
        say("What is your full name as printed on Aadhaar?"),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        first = send_turn(socket, "user_text", text="I run a tailoring shop")
        after = send_turn(socket, "secure_value", kind="aadhaar", value="234567890124")
    assert of(first, "secure_box")
    assert not of(after, "secure_box")
    assert responses.calls[-1]["input"][-1]["output"].startswith("refused: AADHAAR is already entered")
    assert next(e for e in after if e["type"] == "assistant")["text"] == "What is your full name as printed on Aadhaar?"


def test_the_secure_box_and_readback_are_offered_on_separate_turns(ws_client):
    check_name = function_call("read_back", names=["name"])
    generate = function_call("portal_action", action="generate_otp")
    agent, responses = make_agent(
        calls(function_call("ask_secure", kind="aadhaar", prompt="Enter Aadhaar"),
              function_call("save_field", name="name", value="Sunita Devi"), check_name, generate),
        say("Enter Aadhaar in the secure box."),
        calls(check_name),
        say("Does the name look right?"),
        calls(function_call("confirm_fields", names=["name"]),
              function_call("fill_portal", names=["aadhaar"]), generate),
        say("Enter the OTP."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        opened = send_turn(socket, "user_text", text="My name is Sunita Devi.")
        received = send_turn(socket, "secure_value", kind="aadhaar", value="234567890124")
        card, = of(received, "readback")
        ready = send_turn(socket, "user_text", text="Yes, that's right.", card=card["id"])
    assert of(opened, "secure_box") and not of(opened, "readback")
    assert not of(opened, "portal_action") and not of(opened, "show_tab")
    assert all(item["output"].startswith("refused:") for item in responses.calls[1]["input"][-2:])
    assert of(received, "readback") and not of(received, "secure_box")
    assert [event["name"] for event in of(ready, "portal_fill")] == ["name", "aadhaar"]
    assert of(ready, "portal_action") == [{"type": "portal_action", "action": "generate_otp"}]


def test_spoken_business_name_and_address_make_one_grouped_card(ws_client):
    fields = {"business_name": "Sunita Catering", "address_flat": "12", "address_road": "Station Road",
              "address_city": "Kalyan"}
    agent, _ = make_agent(
        calls(*(function_call("save_field", name=name, value=value) for name, value in fields.items())),
        calls(function_call("read_back", names=list(fields))),
        say("Business ka naam aur pata, ek baar check kar lijiye."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="Sunita Catering, 12 Station Road, Kalyan")
    cards = of(events, "readback")
    assert len(cards) == 1 and [item["name"] for item in cards[0]["items"]] == list(fields)
    assert cards[0]["sections"] == ["business", "address"]


def test_find_pin_offers_shahad_and_kalyan():
    result = find_pin("Shahad", "Kalyan")
    assert "421103 · Shahad" in result and "421301 · Kalyan" in result
    assert result.index("421103") < result.index("421301")
    assert "110092" in find_pin("Laxmi Nagar", "Delhi").split(";")[0]
    assert find_pin("", "").startswith("refused")
    assert book().place("421301")["district"] == "Thane"


def test_chosen_pin_fills_state_and_district(ws_client):
    agent, responses = make_agent(
        calls(function_call("find_pin", locality="Shahad", city="Kalyan", district="", state="")),
        ask("pin", "421103 · Shahad", "421301 · Kalyan"),
        say("Inmein se aapka PIN kaunsa hai?"),
        say("Badhiya."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "pin")
        assert [option["label"] for option in box["options"]] == ["421103 · Shahad", "421301 · Kalyan"]
        events = send_turn(socket, "input_value", box=box["id"], value="421301")
    filled = {event["name"]: event["value"] for event in of(events, "portal_fill")}
    assert filled == {"pin": "421301", "state": "Maharashtra", "district": "Thane"}
    assert {"type": "transcript", "text": "421301 · Kalyan", "input": "pin"} in events
    assert "Shahad" in responses.calls[1]["input"][-1]["output"]  # find_pin's result reached the model.


def test_pin_in_another_state_asks_instead_of_overwriting(ws_client):
    agent, responses = make_agent(
        calls(function_call("save_field", name="state", value="Gujarat")),  # Confirmed and filled as said.
        ask("pin"), say("PIN code?"), say("Ek baar check karte hain."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        said = send_turn(socket, "user_text", text="Gujarat")
        assert not of(said, "readback") and {"type": "portal_fill", "name": "state", "value": "Gujarat"} in said
        box = of(said, "input_box")[0]
        events = send_turn(socket, "input_value", box=box["id"], value="421301")
    assert {event["name"] for event in of(events, "portal_fill")} == {"pin"}
    assert "Ask which is right" in last_note(responses)


def test_ifsc_offers_the_passbook_and_typed_ifsc_names_the_bank(ws_client):
    agent, responses = make_agent(ask("ifsc"), say("पासबुक की photo भेज देंगे? या IFSC type कर दीजिए।"),
                                  say("State Bank of India, मिल गया।"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "ifsc")
        assert box["kind"] == "ifsc"
        bad = send_turn(socket, "input_value", box=box["id"], value="SBIN1001624")
        assert of(bad, "input_error")
        events = send_turn(socket, "input_value", box=box["id"], value="sbin0001624")
    filled = {event["name"]: event["value"] for event in of(events, "portal_fill")}
    assert filled == {"ifsc": "SBIN0001624", "bank_name": "State Bank of India"}
    assert "passbook" in instructions().lower()


def test_secure_values_never_go_into_boxes_or_options(ws_client):
    aadhaar = "234123412346"
    agent, responses = make_agent(
        say("Mil gaya."),
        ask("pin", f"{aadhaar[:6]} · {aadhaar}"),
        calls(function_call("ask_input", name="mobile", prompt="Is 2341 2341 2346 aapka?", options=[])),
        say("Theek hai."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="aadhaar", value=aadhaar)
        events = send_turn(socket, "user_text", text="aage")
    assert not of(events, "input_box")
    outputs = [item["output"] for item in responses.calls[-1]["input"] if item.get("type") == "function_call_output"]
    assert len(outputs) == 2 and all(output.startswith("refused") for output in outputs)
    assert all(aadhaar not in str(call["input"]) for call in responses.calls)


def test_new_reply_closes_the_box_and_a_stale_answer_is_refused(ws_client):
    agent, responses = make_agent(ask("email"), say("Email?"), say("Koi baat nahi, baad mein."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        box, _ = open_box(socket, "email")
        events = send_turn(socket, "user_text", text="email nahi hai")
        assert {"type": "input_closed", "id": box["id"]} in events
        assert kinds(events).index("input_closed") < kinds(events).index("assistant")
        late = send_turn(socket, "input_value", box=box["id"], value="a@example.com")
        assert {"type": "input_closed", "id": box["id"]} in late
        assert socket.receive_json()["type"] == "error"
    assert len(responses.calls) == 3


def test_one_prompt_widget_per_turn(ws_client):
    agent, responses = make_agent(
        calls(function_call("save_field", name="name", value="Sunita Devi"),
              function_call("read_back", names=["name"]),
              function_call("ask_input", name="gender", prompt="Gender?", options=[])),
        say("Naam check kar lijiye."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text="Sunita Devi")
    assert len(of(events, "readback")) == 1 and not of(events, "input_box")
    assert responses.calls[1]["input"][-1]["output"].startswith("refused")


def test_a_secure_number_typed_into_an_input_box_is_refused(ws_client):
    bank = "9876543210"
    agent, responses = make_agent(say("Mil gaya."), ask("mobile"), say("Mobile?"))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="bank_account", value=bank)
        box, _ = open_box(socket, "mobile")
        events = send_turn(socket, "input_value", box=box["id"], value=bank)
    assert [e["code"] for e in of(events, "input_error")] == ["secure_value"]
    assert bank not in str(events)
    assert not of(events, "portal_fill") and not of(events, "transcript")
    assert all(bank not in str(call["input"]) for call in responses.calls)


# ------------------------------------------------------------------------------------------------------------
# Confirmation applies to the exact values shown to the owner.

PAN = "ABCDP1234F"
PHOTO = {"kind": "pan", "b64": base64.b64encode(b"fake photo").decode(), "mime": "image/png"}


def results_from(responses):
    return [item["output"] for item in responses.calls[-1]["input"] if item.get("type") == "function_call_output"]


def _turn(kind, payload, *rounds, card="current"):
    return (kind, payload, rounds, card)


FIELD_SAMPLES = {
    "name": ("Sunita Devi", "Sunita Mehta"), "business_name": ("Sunita Catering", "Mehta Tiffins"),
    "address_city": ("Kalyan", "Pune"), "address_road": ("Station Road", "MG Road"),
    "address_block": ("B", "C"), "address_premises": ("Sai Krupa", "Laxmi Niwas"),
    "email": ("sunita@example.com", "mehta@example.com"), "pin": ("421301", "122009"),
    "pan_dob": ("05/03/1995", "12/08/1986"), "investment": ("20000", "50000"),
    "workers_other": ("0", "1"), "gstin": ("Yes", "No", "Exempted"),
    "gender": ("Male", "Female"), "state": ("Maharashtra", "Haryana", "Gujarat"),
}
VAULT_SAMPLES = {"pan": PAN, "aadhaar": "234567890124", "bank_account": "12345678901"}
DOC_VAULT = {"aadhaar": "aadhaar", "pan": "pan", "passbook": "bank_account"}
B64 = base64.b64encode(b"fake").decode()

PENDING_FIELDS = [f for f in FIELD_SAMPLES if f not in NO_CARD]
NO_CARD_FIELDS = [f for f in FIELD_SAMPLES if f in NO_CARD]
_names_st = st.lists(st.sampled_from([*FIELD_SAMPLES, *VAULT_SAMPLES]), min_size=1, max_size=4, unique=True)
_card_ref_st = st.sampled_from(["current", "current", "old", "wrong", "none", "omit"])
_text_st = st.sampled_from(["Sunita Devi", "हाँ, सही है।", "Yes", "नहीं", "Yes, Sunita Mehta"])
_payload_st = {  # What each kind of turn carries: owner words, a portal event, a photo, or a secure entry.
    "owner": _text_st, "audio": _text_st,
    "portal": st.sampled_from([{"event": "pan_validated", "ok": True}, {"event": "otp_verified"}]),
    "doc": st.tuples(st.sampled_from(list(DOC_VAULT)), st.booleans()),
    "secure": st.sampled_from(list(VAULT_SAMPLES.items())),
}


@st.composite
def _steps_st(draw):
    steps, pending, card, state = [], {}, [], "clean"
    for _ in range(draw(st.integers(2, 7))):
        modes = (
            ["tap", "tap", "confirm"] if card and state == "mutated"
            else ["confirm", "confirm", "confirm", "tap"] if card and state == "after_error"
            else ["confirm", "confirm", "portal_confirm", "tap", "error", "mutate"] if card
            else ["save_rb", "save_rb", "save_rb", "save_rb", "non_owner"]
        )
        mode = draw(st.sampled_from(modes))
        if mode == "save_rb":
            kind = draw(st.sampled_from(["owner", "owner", "audio", "portal"]))
            pool = PENDING_FIELDS if kind in ("owner", "audio") else list(FIELD_SAMPLES)
            count = draw(st.sampled_from([2, 2, 3, 1]))
            picked = draw(st.lists(st.sampled_from(pool), min_size=count, max_size=count, unique=True))
            rnd = [("save_field", f, draw(st.sampled_from(FIELD_SAMPLES[f]))) for f in picked]
            pending.update({c[1]: c[2] for c in rnd})
            card, state = [], "clean"
            if draw(st.sampled_from([False] * 7 + [True])):
                rounds = ((("read_back", [picked[0]]),),) * 12
            else:
                if draw(st.sampled_from([True, True, True, True, False])):
                    rb = picked if draw(st.sampled_from([True, True, True, False])) else draw(_names_st)
                    rnd.append(("read_back", rb))
                    card = list(rb) if all(n in pending for n in rb) else []
                rounds = (rnd,)
            steps.append((kind, draw(_payload_st[kind]), rounds, draw(_card_ref_st) if kind in ("owner", "audio") else "omit"))
        elif mode == "non_owner":  # A photo, secure entry or portal event: nothing it saves may fill a choice.
            kind = draw(st.sampled_from(["portal", "doc", "secure"]))
            f = draw(st.sampled_from(NO_CARD_FIELDS + list(FIELD_SAMPLES)))
            steps.append((kind, draw(_payload_st[kind]), ([("save_field", f, draw(st.sampled_from(FIELD_SAMPLES[f])))],), "omit"))
            card, state = [], "clean"
        elif mode in ("confirm", "portal_confirm"):
            kind = "portal" if mode == "portal_confirm" else draw(st.sampled_from(["owner", "owner", "audio"]))
            ref = "current" if mode == "portal_confirm" or (state == "after_error" and draw(st.sampled_from([True, True, False]))) else draw(_card_ref_st)
            sub = card[:draw(st.integers(1, len(card) - 1))] if len(card) > 1 else list(card)
            names = draw(st.sampled_from([list(card), list(card), sub] if state == "after_error" else [list(card), sub, sub, draw(_names_st)]))
            rnd = [("confirm_fields", names)] + ([("fill_portal", names)] if draw(st.booleans()) else [])
            steps.append((kind, draw(_payload_st[kind]), (rnd,), ref))
            card, state = [], "clean"
        elif mode == "tap":
            ref = "current" if state == "mutated" else draw(st.sampled_from(["current", "old", "wrong"]))
            steps.append(("tap", ref))
            if ref == "current":
                card, state = [], "clean"
        elif mode == "error":
            steps.append(("error",))
            state = "after_error" if card else state
        elif mode == "mutate":
            f = draw(st.sampled_from([x for x in card if x in FIELD_SAMPLES] or list(FIELD_SAMPLES)))
            v = draw(st.sampled_from([x for x in FIELD_SAMPLES[f] if x != pending.get(f)] or FIELD_SAMPLES[f]))
            pending[f] = v
            steps.append(("mutate", f, v))
            state = "mutated" if f in card else state
    return steps


class _ConfirmedOracle:
    """Reference state tracking only owner-confirmed values and expected portal fills."""

    def __init__(self):
        self.confirmed, self.pending = {}, {}
        self.card_id = self.old_card_id = None
        self.card_snapshot, self.card_is_last = {}, False

    def resolve(self, ref: str):
        return self.card_id if ref == "current" else (self.old_card_id or "old-id") if ref == "old" else "wrong-id" if ref == "wrong" else None

    def drop_card(self):
        if self.card_id is not None:
            self.old_card_id, self.card_id, self.card_snapshot, self.card_is_last = self.card_id, None, {}, False

    def unchanged(self) -> bool:
        return all(self.pending.get(k) == v for k, v in self.card_snapshot.items())

    def _confirm(self, name: str, val: str, fills: list[tuple[str, str]]) -> None:
        self.pending.pop(name, None)
        self.confirmed[name] = val
        fills.append((name, val))

    def _pin_place(self, pin: str, fills: list[tuple[str, str]]) -> None:
        place = book().place(pin)
        if not place or any(loc in self.confirmed and self.confirmed[loc].casefold() != place[loc].casefold() for loc in ("state", "district")):
            return
        for loc in ("state", "district"):
            if loc not in self.confirmed:
                self._confirm(loc, place[loc], fills)

    def _confirm_card(self) -> list[tuple[str, str]]:
        fills: list[tuple[str, str]] = []
        for k, v in self.card_snapshot.items():
            self._confirm(k, v, fills)
        if "pin" in self.card_snapshot:
            self._pin_place(self.card_snapshot["pin"], fills)
        self.drop_card()
        return fills

    def run_turn(self, owner_turn: bool, card_ref: str, rounds: tuple) -> tuple[list[tuple[str, str]], dict | None]:
        can_answer = owner_turn and self.card_id is not None and self.resolve(card_ref) == self.card_id and self.card_is_last and self.unchanged()
        answering = self.card_id if can_answer else None
        if not can_answer:
            self.drop_card()
        pending_card: dict[str, str] | None = None
        fills = []
        for rnd in rounds[:12]:
            for call in rnd:
                tool = call[0]
                if tool == "save_field":
                    name, raw = call[1], call[2]
                    try:
                        val = clean_field(name, raw) if name not in VAULT_KINDS else None
                    except Refused:
                        val = None
                    if val is None or self.confirmed.get(name) == val:
                        continue
                    aadhaar = Fact(self.confirmed["name"], "confirmed") if "name" in self.confirmed else None
                    # No photo here shows a name, so only the owner's own words can supply one.
                    if name in OWNER_NAMES and not owner_turn and not (name == "pan_name" and same_name(val, aadhaar)):
                        continue
                    pending_card = answering = None
                    self.drop_card()
                    if name == "nic_code" or (name in NO_CARD and owner_turn) or (name == "pan_name" and same_name(val, aadhaar)):
                        self._confirm(name, val, fills)
                    else:
                        self.confirmed.pop(name, None)
                        self.pending[name] = val
                elif tool == "read_back":
                    names = list(dict.fromkeys(call[1]))
                    if names and all(n in self.pending for n in names):
                        pending_card = {n: self.pending[n] for n in names}
                elif tool == "confirm_fields":
                    names = list(dict.fromkeys(call[1]))
                    if names and answering is not None and self.card_id == answering:
                        cset = set(self.card_snapshot)
                        if all(n in self.confirmed for n in names if n not in cset) and cset <= set(names) and self.unchanged():
                            fills.extend(self._confirm_card())
                            answering = None
                elif tool == "fill_portal":
                    names = list(dict.fromkeys(call[1]))
                    if names and all(n in self.confirmed for n in names):
                        fills.extend((n, self.confirmed[n]) for n in names)
        if len(rounds) >= 12 or answering is not None:
            self.drop_card()
        self.card_is_last = False
        new_snap = pending_card if len(rounds) < 12 and pending_card and all(self.pending.get(k) == v for k, v in pending_card.items()) else None
        return fills, new_snap

    def tap(self, card_ref: str) -> list[tuple[str, str]]:
        if self.card_id is None or not self.unchanged():
            self.drop_card()
            return []
        if (self.resolve(card_ref) or "no-card") != self.card_id:
            return []
        return self._confirm_card()


def _queue_rounds(responses, rounds: tuple) -> None:
    for rnd in rounds[:12]:
        responses.replies.append(calls(*(
            function_call(c[0], **({"name": c[1], "value": c[2]} if c[0] == "save_field" else {"names": c[1]}))
            for c in rnd)))
    if len(rounds) < 12:
        responses.replies.append(say("OK."))


@example([_turn("doc", ("pan", True)), _turn("owner", "details", [("save_field", "name", "Sunita Devi"), ("save_field", "pin", "421301"), ("save_field", "pan_dob", "05/03/1995"), ("save_field", "address_road", "Station Road"), ("save_field", "address_block", "B"), ("save_field", "address_premises", "Sai Krupa"), ("save_field", "workers_other", "1"), ("save_field", "email", "sunita@example.com"), ("read_back", ["name", "pin", "pan_dob", "address_road", "address_block", "address_premises", "workers_other", "pan"])]), ("tap", "wrong"), ("tap", "current"), ("tap", "current")])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("save_field", "pin", "421301"), ("save_field", "email", "sunita@example.com"), ("read_back", ["name", "pin"])]), _turn("owner", "Yeah, okay, cool. Then it's fine.", [("confirm_fields", ["name"]), ("confirm_fields", ["name", "pin", "email"])])])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("save_field", "pin", "421301"), ("save_field", "email", "sunita@example.com"), ("read_back", ["name", "pin"])]), _turn("owner", "Yeah, okay, cool. Then it's fine.", [("confirm_fields", ["name", "pin"])])])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("save_field", "business_name", "Sunita Catering"), ("save_field", "investment", "20000"), ("read_back", ["name", "business_name", "investment"])]), _turn("owner", "हाँ, सही है।", [("confirm_fields", ["name", "business_name", "investment"])])])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("save_field", "business_name", "Sunita Catering"), ("save_field", "investment", "20000"), ("read_back", ["name", "business_name", "investment"])]), _turn("audio", "Yes boss, it's correct", [("confirm_fields", ["name", "business_name", "investment"])])])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("read_back", ["name"])]), ("error",), _turn("owner", "हाँ, सही है।", [("confirm_fields", ["name"]), ("fill_portal", ["name"])])])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("read_back", ["name"])]), ("error",), ("tap", "current")])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("read_back", ["name"])]), _turn("owner", "नहीं", [("fill_portal", ["name"])])])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("read_back", ["name"])]), _turn("owner", "हाँ, सही है।", [("confirm_fields", ["name"]), ("fill_portal", ["name"])], card="omit")])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("read_back", ["name"])]), _turn("owner", "हाँ, सही है।", [("confirm_fields", ["name"]), ("fill_portal", ["name"])], card="none")])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("read_back", ["name"])]), _turn("owner", "हाँ, सही है।", [("confirm_fields", ["name"]), ("fill_portal", ["name"])], card="wrong")])
@example([_turn("owner", "Sunita Devi", [("save_field", "name", "Sunita Devi"), ("read_back", ["name"])]), _turn("owner", "Yes", [("confirm_fields", ["name"]), ("fill_portal", ["name"])], card="none")])
@example([_turn("owner", "Sunita Devi", [("save_field", "name", "Sunita Devi"), ("read_back", ["name"])]), _turn("owner", "Yes, Sunita Mehta", [("save_field", "name", "Sunita Mehta"), ("fill_portal", ["name"])]), ("tap", "old"), _turn("owner", "Yes", [("confirm_fields", ["name"]), ("fill_portal", ["name"])], card="omit")])
@example([_turn("owner", "Sunita Devi, 421301", [("save_field", "name", "Sunita Devi"), ("save_field", "pin", "421301"), ("read_back", ["name", "pin"])]), ("mutate", "name", "Sunita Mehta"), ("tap", "current"), _turn("owner", "Fill the PIN", [("fill_portal", ["pin"])])])
@example([_turn("secure", ("pan", PAN)), _turn("owner", "Kalyan", [("save_field", "address_city", "Kalyan"), ("read_back", ["address_city", "bank_account"]), ("confirm_fields", ["address_city"]), ("fill_portal", ["pan", "address_city"])]), _turn("owner", "Yes, I work alone.", [("confirm_fields", ["address_city"]), ("fill_portal", ["pan", "address_city"])])])
@example([_turn("owner", "Sunita Devi", [("save_field", "name", "Sunita Devi"), ("read_back", ["name"])], *([ [("read_back", ["name"])] ] * 11)), _turn("owner", "Yes", [("fill_portal", ["name"])], card="omit")])
@example([_turn("portal", {"event": "pan_validated", "ok": True}, [("save_field", "gstin", "Exempted"), ("save_field", "state", "Haryana")], card="omit")])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("read_back", ["name"])]), _turn("portal", {"event": "pan_validated", "ok": True}, [("confirm_fields", ["name"])], card="current")])
@example([_turn("owner", "d", [("save_field", "name", "Sunita Devi"), ("read_back", ["name"])]), _turn("portal", {"event": "otp_verified"}, [("confirm_fields", ["name"])], card="current")])
# A photo of the PAN the owner typed leaves it confirmed, so it still fills.
@example([_turn("secure", ("pan", PAN)), _turn("doc", ("pan", True)), _turn("owner", "Fill it", [("fill_portal", ["pan"])])])
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(steps=_steps_st())
def test_only_confirmed_values_reach_the_portal(ws_client, steps):
    agent, responses = make_agent()
    speech, oracle, sessions, real_session = ScriptedSpeech(), _ConfirmedOracle(), [], main.Session

    with ExitStack() as stack:
        stack.enter_context(patch.object(main, "Session", lambda **kw: sessions.append(s := real_session(**kw)) or s))
        client = stack.enter_context(ws_client(agent, speech))
        socket = stack.enter_context(client.websocket_connect("/ws"))
        socket.receive_json()

        last_pan = {}
        for step in steps:
            kind, events, expected_fills, new_snap = step[0], [], [], None
            responses.replies.clear()

            if kind in ("owner", "audio", "portal", "doc", "secure"):
                _, payload, rounds, card_ref = step
                _queue_rounds(responses, rounds)
                if kind in ("owner", "audio"):
                    speech.text = payload if kind == "audio" else speech.text
                    msg = {"text": payload} if kind == "owner" else {"b64": B64, "mime": "audio/webm"}
                elif kind == "portal":
                    msg = dict(payload)
                elif kind == "doc":
                    doc_kind, has_id = payload
                    vk = DOC_VAULT[doc_kind]
                    speech.fields = {vk: VAULT_SAMPLES[vk]} if has_id else {}
                    oracle.drop_card()
                    value = normalize_secret(vk, VAULT_SAMPLES[vk])
                    if has_id and oracle.confirmed.get(vk) != value:  # A photo of a confirmed value leaves it be.
                        oracle.confirmed.pop(vk, None)
                        oracle.pending[vk] = value
                    elif not has_id:
                        oracle.pending.pop(vk, None)
                    msg = {"kind": doc_kind, "b64": B64, "mime": "image/png"}
                else:
                    vk, val = payload
                    oracle.drop_card()
                    oracle.pending.pop(vk, None)
                    oracle.confirmed[vk] = normalize_secret(vk, val)
                    if vk == "bank_account":
                        expected_fills.append((vk, oracle.confirmed[vk]))
                    msg = {"kind": vk, "value": val}
                if card_ref != "omit":
                    msg["card"] = oracle.resolve(card_ref)
                ws_type = {"owner": "user_text", "portal": "portal_event", "doc": "document", "secure": "secure_value"}.get(kind, kind)
                events = send_turn(socket, ws_type, **msg)
                if kind == "portal" and msg["event"] == "otp_verified":
                    # This generator sends an unbound result. It cannot start a turn or change an open card.
                    assert all(event["type"] == "thinking" for event in events)
                else:
                    tool_fills, new_snap = oracle.run_turn(kind in ("owner", "audio"), card_ref, rounds)
                    expected_fills.extend(tool_fills)
                assert len(rounds) < 12 or not of(events, "readback")
            elif kind == "tap":
                responses.replies.append(say("OK."))
                events = send_turn(socket, "readback_yes", card=oracle.resolve(step[1]) or "no-card")
                expected_fills = oracle.tap(step[1])
            elif kind == "error":
                socket.send_json({"type": "bogus"})
                assert socket.receive_json()["type"] == "error"
                oracle.card_is_last = False
            elif kind == "mutate":
                sessions[-1].facts[step[1]] = Fact(step[2], "pending")
                oracle.confirmed.pop(step[1], None)
                oracle.pending[step[1]] = step[2]

            actual_fills = [(e["name"], e["value"]) for e in of(events, "portal_fill")]
            # Replaying a PAN fill would revoke approval. Only changed PAN details are sent.
            sent = []
            for name, value in expected_fills:
                if name in ("organisation_type", "pan", "pan_name", "pan_dob"):
                    if last_pan.get(name) == value:
                        continue
                    last_pan[name] = value
                sent.append((name, value))
            assert actual_fills == sent
            if new_snap is not None:
                card, = of(events, "readback")
                oracle.card_id, oracle.card_snapshot, oracle.card_is_last = card["id"], new_snap, True


@pytest.mark.xfail(strict=True, reason="Code trusts the model's judgment of a spoken yes or choice; see SPEC rule 2")
@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    text=st.sampled_from(["No, that's wrong", "What does proprietary mean?", "Is it proprietary", "नहीं, गलत है"]),
    mode=st.sampled_from(["confirm_card", "save_choice"]),
)
def test_refusal_or_question_never_fills_even_when_model_confirms(ws_client, text, mode):
    replies = (
        [calls(function_call("save_field", name="name", value="Sunita Devi"), function_call("read_back", names=["name"])),
         say("Check?"), calls(function_call("confirm_fields", names=["name"])), say("OK.")]
        if mode == "confirm_card"
        else [calls(function_call("save_field", name="organisation_type", value="Proprietary")), say("OK.")]
    )
    agent, _ = make_agent(*replies)
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        if mode == "confirm_card":
            card, = of(send_turn(socket, "user_text", text="Sunita Devi"), "readback")
            events = send_turn(socket, "user_text", text=text, card=card["id"])
        else:
            events = send_turn(socket, "user_text", text=text)
    assert not of(events, "portal_fill")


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
        old, = of(send_turn(socket, "document", **PHOTO), "readback")
        speech.fields = {"name": "Sunita Devi"}
        replacement = send_turn(socket, "document", **PHOTO)
        stale = send_turn(socket, "readback_yes", card=old["id"])
    assert {"type": "readback_cancelled", "id": old["id"]} in replacement
    assert [output.startswith("refused:") for output in results_from(responses)] == [True, True]
    assert not of(replacement + stale, "readback") and not of(replacement + stale, "portal_fill")


def test_choice_ask_input_shows_all_official_options_and_refuses_non_owner_reopen():
    import asyncio
    from app.fields import ORGANISATIONS
    from app.session import Fact, Session
    from app.tools import ToolRunner

    async def go():
        events = []

        async def send(event):
            events.append(event)

        session = Session()
        runner = ToolRunner(session, send, heard="what type of business?")
        reply = await runner.run("ask_input", {
            "name": "organisation_type", "prompt": "Organisation type?",
            "options": ["Proprietary", "Partnership", "Others"],
        })
        assert not reply.startswith("refused:")
        assert [o["value"] for o in events[0]["options"]] == list(ORGANISATIONS)
        assert "Proprietary" not in reply  # Do not feed the English menu back as a spoken answer.
        # Confirmed choice cannot be reopened on a non-owner notification (like after entering PAN).
        events.clear()
        session.facts["organisation_type"] = Fact("Proprietary", "confirmed")
        reopen = await ToolRunner(
            session, send, heard="[Owner typed PAN in the secure box ✓]",
        ).run("ask_input", {"name": "organisation_type", "prompt": "Type?", "options": []})
        assert reopen.startswith("refused:") and "already confirmed" in reopen and not events

    asyncio.run(go())
