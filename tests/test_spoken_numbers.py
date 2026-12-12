"""Numbers as Kannada, Tamil and Hindi speakers say and type them reach the form as the form's own digits: a
mobile read out in words or with +91, a PIN or date in Kannada, Tamil or Devanagari digits, a PAN typed with
spaces. Speech-to-text and the model are scripted; everything from the transcript to the form is the real code."""

import asyncio
import base64

import pytest

from app.fields import DEMO_MOBILE, Refused, apply_input, build_box, clean_field
from app.session import Session, normalize_secret
from app.tools import ToolRunner
from tests.conftest import ScriptedSpeech, calls, function_call, make_agent, say, send_turn

MOBILE = "9876543210"

# How an owner reads out 98765 43210: digit by digit in their own language, as Sarvam may write it.
SPOKEN_MOBILE = {
    "kn": ("ನನ್ನ ಮೊಬೈಲ್ ನಂಬರ್ ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ", "kn-IN"),
    "kn-digits": ("ನನ್ನ ಮೊಬೈಲ್ ನಂಬರ್ ೯೮೭೬೫ ೪೩೨೧೦", "kn-IN"),
    "ta": ("என் மொபைல் நம்பர் ஒம்போது எட்டு ஏழு ஆறு அஞ்சு நாலு மூணு ரெண்டு ஒண்ணு ஜீரோ", "ta-IN"),
    "ta-formal": ("என் எண் ஒன்பது எட்டு ஏழு ஆறு ஐந்து நான்கு மூன்று இரண்டு ஒன்று பூஜ்யம்", "ta-IN"),
    "hi": ("मेरा मोबाइल नंबर नौ आठ सात छह पांच चार तीन दो एक शून्य है", "hi-IN"),
    "hi-digits": ("मेरा मोबाइल नंबर ९८७६५ ४३२१० है", "hi-IN"),
    "hinglish": ("mera mobile number nau aath saat chhe paanch chaar teen do ek zero hai", "hi-IN"),
    "kannada-english": ("ನನ್ನ ನಂಬರ್ plus nine one nine eight seven six five four three two one zero", "kn-IN"),
}


class Speech(ScriptedSpeech):
    def __init__(self, text, language_code):
        super().__init__(text)
        self.language_code = language_code

    async def stt(self, audio, mime, lang=None, *, keyterms=()):
        return self.text, self.language_code


def speak(socket, **message):
    return send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(), mime="audio/webm", **message)


def of(events, kind):
    return [event for event in events if event["type"] == kind]


@pytest.mark.parametrize("said", list(SPOKEN_MOBILE))
def test_a_mobile_read_out_in_the_owners_language_reaches_the_form_as_ten_digits(ws_client, said):
    text, language_code = SPOKEN_MOBILE[said]
    # The model gets the digits from the server, and writes the number the way people often do.
    agent, responses = make_agent(
        calls(function_call("save_field", name="mobile", value="+91 98765 43210"),
              function_call("read_back", names=["mobile"])),
        say("ಸರಿ ಇದೆಯಾ?"),
        say("ಸರಿ."),
    )
    with ws_client(agent, Speech(text, language_code)) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        heard = speak(socket, card=None)
        card = of(heard, "readback")[0]
        tapped = send_turn(socket, "readback_yes", card=card["id"])

    state = responses.calls[0]["input"][-2]["content"]
    assert f"as digits: {MOBILE}." in state
    assert {"type": "field", "name": "mobile", "status": "pending", "display": MOBILE} in heard
    assert {"type": "portal_fill", "name": "mobile", "value": MOBILE} in tapped


@pytest.mark.parametrize(("value", "expected"), [
    ("+91 98765 43210", MOBILE),
    ("+91-98765-43210", MOBILE),
    ("(+91) 98765 43210", MOBILE),
    ("98765 43210", MOBILE),
    ("0 98765 43210", MOBILE),
    ("098765 43210", MOBILE),
    ("098765-43210", MOBILE),
    ("91 98765 43210", MOBILE),
    ("91-98765-43210", MOBILE),
    ("೯೮೭೬೫೪೩೨೧೦", MOBILE),      # Kannada digits
    ("௯௮௭௬௫௪௩௨௧௦", MOBILE),      # Tamil digits
    ("९८७६५ ४३२१०", MOBILE),      # Devanagari digits
])
def test_a_saved_mobile_is_the_ten_digits_the_form_box_takes(value, expected):
    assert clean_field("mobile", value) == expected


@pytest.mark.parametrize("value", ["1234567890", "+9876543210", "98765 4321", "9876543210 9", "98765abcde43210",
                                   "+1 415 555 0100", "00919876543210", "+0 98765 43210", "+09876543210",
                                   # 91 or 0 run into the number: it could be an Aadhaar or a bank account.
                                   "919876543210", "09876543210", "09876 543210", "9198 7654 3210",
                                   "0987654321 0", "0987654-3210"])
def test_a_saved_mobile_that_is_not_an_indian_mobile_is_refused(value):
    with pytest.raises(Refused):
        clean_field("mobile", value)


def test_a_number_given_to_save_field_gets_the_format_hint():
    async def send(event):
        pass

    result = asyncio.run(ToolRunner(Session(), send).run("save_field", {"name": "pin", "value": 560001}))
    assert result == "refused: Provide a nonempty string without surrounding whitespace."


def test_the_demos_made_up_mobile_is_only_taken_from_the_demo():
    with pytest.raises(Refused):
        clean_field("mobile", DEMO_MOBILE)
    assert clean_field("mobile", DEMO_MOBILE, demo=True) == DEMO_MOBILE


# A secure value written the way a mobile can be (an Aadhaar starting 91, a bank account starting 0) loses its
# 91 or 0 when cleaned as a mobile. What is left must not reach the form as a new number.
@pytest.mark.parametrize(("kind", "secret", "given"), [
    ("aadhaar", "919876543210", "919876543210"),
    ("aadhaar", "919876543210", "+91 98765 43210"),
    ("aadhaar", "919876543210", "+91 ௯௮௭௬௫ ௪௩௨௧௦"),
    ("bank_account", "09876543211", "09876543211"),
    ("bank_account", "09876543211", "0 98765 43211"),
])
def test_a_secure_value_given_as_a_mobile_never_reaches_the_form(kind, secret, given):
    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        session = Session()
        session.store_vault(kind, secret)
        saved = await ToolRunner(session, send).run("save_field", {"name": "mobile", "value": given})
        box = session.input_box = build_box(session, "mobile", "Mobile?", [])
        with pytest.raises(Refused):
            await apply_input(session, send, box, given)
        return saved, session, sent

    saved, session, sent = asyncio.run(run())
    assert saved.startswith("refused:")
    assert "mobile" not in session.facts
    assert not [event for event in sent if event["type"] in ("portal_fill", "field")]


@pytest.mark.parametrize(("name", "value", "expected"), [
    ("pin", "೫೬೦೦೦೧", "560001"),
    ("pin", "௬௦௦௦௦௧", "600001"),
    ("pin", "५६० ००१", "560001"),
    ("pin", "560 001", "560001"),
    ("pan_dob", "೧೫/೦೩/೧೯೯೦", "15/03/1990"),
    ("pan_dob", "௧௫/௦௩/௧௯௯௦", "15/03/1990"),
    ("pan_dob", "१५/०३/१९९०", "15/03/1990"),
    ("pan_dob", "5/3/1990", "05/03/1990"),
    ("pan_dob", "15-03-1990", "15/03/1990"),
    ("pan_dob", "15.3.1990", "15/03/1990"),
    ("start_date", "1/12/2024", "01/12/2024"),
    ("investment", "೫೦೦೦೦", "50000"),
    ("turnover", "௨,௫௦,௦௦௦", "2,50,000"),
    ("workers_male", "೨", "2"),
    ("workers_female", "१", "1"),
])
def test_numbers_in_any_script_are_saved_as_the_forms_digits(name, value, expected):
    assert clean_field(name, value) == expected


@pytest.mark.parametrize(("name", "value"), [
    ("pan_dob", "1990-03-15"),     # Year first: not the form's order, so the model is asked again.
    ("pan_dob", "15/03/90"),       # A two-digit year could be 1990 or 2090.
    ("pan_dob", "15/03-1990"),     # Mixed separators.
    ("pan_dob", "31/02/1990"),
    ("pin", "56 0001 2"),
    ("pin", "056001"),
])
def test_dates_and_pins_that_are_not_clear_are_still_refused(name, value):
    with pytest.raises(Refused):
        clean_field(name, value)


@pytest.mark.parametrize("value", ["abcde 1234 f", "ABCDE-1234-F", "ABCDE೧೨೩೪F", "ABCDE௧௨௩௪F", "abcde१२३४f"])
def test_a_pan_typed_with_spaces_or_indian_digits_is_stored_as_the_pan(value):
    assert normalize_secret("pan", value) == "ABCDE1234F"
    session = Session()
    event = session.store_vault("pan", value)
    assert session.vault["pan"] == "ABCDE1234F" and event["status"] == "confirmed"


@pytest.mark.parametrize(("box", "typed", "expected"), [
    ("mobile", "೯೮೭೬೫೪೩೨೧೦", MOBILE),
    ("mobile", "+91 ௯௮௭௬௫ ௪௩௨௧௦", MOBILE),
    ("mobile", "91 98765 43210", MOBILE),
    ("pin", "೫೬೦೦೦೧", "560001"),
    ("pin", "560 001", "560001"),
    ("pin", "६००००१", "600001"),
])
def test_an_input_box_answer_in_indian_digits_fills_the_form(ws_client, box, typed, expected):
    agent, responses = make_agent(
        calls(function_call("ask_input", name=box, prompt="ಬರೆಯಿರಿ", options=[])),
        say("ಕೆಳಗಿನ ಬಾಕ್ಸ್‌ನಲ್ಲಿ ಬರೆಯಿರಿ."),
        say("ಸರಿ."),
    )
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        opened = send_turn(socket, "user_text", text="ಮುಂದೆ")
        box_id = of(opened, "input_box")[0]["id"]
        events = send_turn(socket, "input_value", box=box_id, value=typed)
    assert not of(events, "input_error")
    assert {"type": "portal_fill", "name": box, "value": expected} in events
