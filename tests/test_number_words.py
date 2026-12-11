"""Reading a mobile or PIN that the owner said in words, in Kannada, Tamil, Hindi, Hinglish or English, and when
the model is told those digits. Speech-to-text and the model are scripted; the reading and the note are real."""

import base64

import pytest

from app.agent import digits_note
from app.numbers import spoken_numbers
from app.session import Fact, Session
from tests.conftest import ScriptedSpeech, make_agent, say, send_turn


@pytest.mark.parametrize(("text", "expected"), [
    # Kannada
    ("ನನ್ನ ಮೊಬೈಲ್ ನಂಬರ್ ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ", "9876543210"),
    ("ಒಂಭತ್ತು ಎಂಟು ಡಬಲ್ ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು", "9877654321"),
    ("ಪಿನ್ ಕೋಡ್ ಐದು ಆರು ಸೊನ್ನೆ ಸೊನ್ನೆ ಸೊನ್ನೆ ಒಂದು", "560001"),
    ("ಪಿನ್ ಐದು ಆರು ಟ್ರಿಪಲ್ ಸೊನ್ನೆ ಒಂದು", "560001"),
    ("nanna number ombattu entu elu aaru aidu naalku mooru eradu ondu sonne", "9876543210"),
    ("ನನ್ನ ನಂಬರ್ ೯೮೭೬೫ ೪೩೨೧೦", "9876543210"),
    # Tamil, spoken and formal
    ("என் நம்பர் ஒம்போது எட்டு ஏழு ஆறு அஞ்சு நாலு மூணு ரெண்டு ஒண்ணு ஜீரோ", "9876543210"),
    ("ஒன்பது எட்டு ஏழு ஆறு ஐந்து நான்கு மூன்று இரண்டு ஒன்று பூஜ்யம்", "9876543210"),
    ("பின் கோட் ஆறு பூஜ்யம் பூஜ்யம் பூஜ்யம் பூஜ்யம் ஒன்று", "600001"),
    ("ஆறு டபுள் பூஜ்யம் டபுள் பூஜ்யம் ஒன்று", "600001"),
    ("en number ombodhu ettu ezhu aaru anju naalu moonu rendu onnu zero", "9876543210"),
    ("என் நம்பர் ௯௮௭௬௫ ௪௩௨௧௦", "9876543210"),
    # Hindi and Hinglish
    ("मेरा नंबर नौ आठ सात छह पांच चार तीन दो एक शून्य है", "9876543210"),
    ("पिन कोड चार दो एक तीन शून्य एक", "421301"),
    ("mera number nau aath saat chhe paanch chaar teen do ek zero hai", "9876543210"),
    ("मेरा नंबर ९८७६५ ४३२१० है", "9876543210"),
    # English, and languages mixed in one number
    ("nine eight double seven six five four three two one", "9877654321"),
    ("five six triple zero one", "560001"),
    ("plus nine one nine eight seven six five four three two one zero", "9876543210"),
    ("+91 ೯೮೭೬೫ ೪೩೨೧೦", "9876543210"),
    ("zero nine eight seven six five four three two one zero", "9876543210"),
    ("ಒಂಬತ್ತು ಎಂಟು seven six five ನಾಲ್ಕು ಮೂರು two one zero", "9876543210"),
    ("nine eight seven 6 5 4 3 2 1 0", "9876543210"),
    ("9 8 7 6 5 double 4 3 2 1", "9876544321"),
])
def test_a_number_said_digit_by_digit_is_read(text, expected):
    assert spoken_numbers(text) == [expected]


@pytest.mark.parametrize("text", [
    "98765 43210",                                      # Already digits: nothing to work out.
    "ಒಂದು ಅಂಗಡಿ ಇದೆ, ಎರಡು ಜನ ಕೆಲಸ ಮಾಡ್ತಾರೆ",               # "one shop, two people work"
    "ஒரு கடை, ரெண்டு பேர் வேலை செய்றாங்க",
    "do din pehle ek dukaan kholi",
    "I have two shops and three workers",
    "ek do teen char paanch chhe saat aath nau shunya ek do",   # 12 digits: an Aadhaar is never read.
    "nine eight seven six five four three two one",     # 9 digits
    "one two three four five six seven eight nine zero",  # starts with 1: not a mobile
    "zero five six zero zero one",                      # a PIN never starts with 0
    "plus four four nine eight seven six five four three two one zero",  # not +91
    "double",
])
def test_anything_else_is_not_read(text):
    assert spoken_numbers(text) == []


def test_the_note_reads_a_pin_only_while_the_form_needs_one_and_no_otp_is_awaited():
    session = Session()
    said = "ಐದು ಆರು ಸೊನ್ನೆ ಸೊನ್ನೆ ಸೊನ್ನೆ ಒಂದು"
    assert "560001" in digits_note(session, said)
    assert digits_note(session, "OTP " + said) == ""
    assert digits_note(session, "ಓಟಿಪಿ " + said) == ""
    session.otp_requested = True
    assert digits_note(session, said) == ""
    session.otp_requested = False
    session.facts["pin"] = Fact("560001", "confirmed")
    assert digits_note(session, said) == ""
    # A six-digit number that is no PIN in India Post's list is not offered as one.
    assert digits_note(Session(), "nine nine nine nine nine nine") == ""
    # Words that only contain the letters o, t, p are not the word OTP.
    assert "560001" in digits_note(Session(), "footpath ke paas, pin " + said)


def test_the_note_never_repeats_a_value_in_the_secure_box():
    session = Session()
    session.store_vault("bank_account", "9876543210")
    assert digits_note(session, "nine eight seven six five four three two one zero") == ""


@pytest.mark.parametrize(("kind", "secret", "said"), [
    ("aadhaar", "919876543210", "plus nine one nine eight seven six five four three two one zero"),
    ("bank_account", "09876543211", "zero nine eight seven six five four three two one one"),
])
def test_the_note_never_repeats_what_is_left_of_a_secure_value_once_91_or_0_comes_off(kind, secret, said):
    session = Session()
    session.store_vault(kind, secret)
    assert digits_note(session, said) == ""


class Speech(ScriptedSpeech):
    async def stt(self, audio, mime, lang=None, *, keyterms=()):
        return self.text, "kn-IN"


def test_a_number_already_in_digits_gets_no_note(ws_client):
    agent, responses = make_agent(say("ಸರಿ."))
    with ws_client(agent, Speech("ನನ್ನ ನಂಬರ್ 98765 43210")) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(), mime="audio/webm", card=None)
    state, user = responses.calls[0]["input"][-2:]
    assert "as digits" not in state["content"] and user["content"] == "ನನ್ನ ನಂಬರ್ 98765 43210"


def test_a_six_digit_number_said_after_the_portal_sent_an_otp_is_not_read_as_a_pin(ws_client):
    # The owner pressed the portal's own Validate & Generate OTP; the model never asked for one.
    agent, responses = make_agent(say("ಸರಿ."), say("ಸರಿ."))
    otp = "ಐದು ಆರು ಸೊನ್ನೆ ಸೊನ್ನೆ ಸೊನ್ನೆ ಒಂದು"
    with ws_client(agent, Speech(otp)) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "portal_event", "event": "otp_sent"})
        send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(), mime="audio/webm", card=None)
        socket.send_json({"type": "portal_event", "event": "submitted", "urn": "UDYAM-KR-00-0000042"})
        send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(), mime="audio/webm", card=None)
    assert "as digits" not in responses.calls[0]["input"][-2]["content"]
    assert "as digits: 560001." in responses.calls[1]["input"][-2]["content"]
