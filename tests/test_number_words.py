"""Reading a mobile or PIN that the owner said in words, in Kannada, Tamil, Hindi, Hinglish or English, and when
the model is told those digits. Speech-to-text and the model are scripted; the reading and the note are real."""

import asyncio
import base64

import pytest

from app.agent import digits_note
from app.numbers import number_digits, spoken_numbers
from app.session import Fact, Session
from app.tools import ToolRunner
from tests.conftest import ScriptedSpeech, calls, function_call, make_agent, say, send_turn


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
    ("मेरा नंबर नौ आठ सात छह पांच चार तीन दो एक शून्य।", "9876543210"),     # Hindi full stop
    ("पिन चार दो एक तीन शून्य एक॥", "421301"),
    ("नंबर लिख दो नौ आठ सात छह पांच चार तीन दो एक शून्य", "9876543210"),   # "लिख दो": write it down
    ("number likh do nau aath saat chhe paanch chaar teen do ek shunya", "9876543210"),
    ("मेरा नंबर ९८७६५ ४३२१० है", "9876543210"),
    # English, and languages mixed in one number
    ("nine eight double seven six five four three two one", "9877654321"),
    ("five six triple zero one", "560001"),
    ("plus nine one nine eight seven six five four three two one zero", "9876543210"),
    ("+91 ೯೮೭೬೫ ೪೩೨೧೦", "9876543210"),
    ("number nau aath saat chhe paanch chaar teen do ek shunya de do", "9876543210"),  # "de do": give
    ("ಒಂಬತ್ತು ಎಂಟು seven six five ನಾಲ್ಕು ಮೂರು two one zero", "9876543210"),
    ("nine eight seven 6 5 4 3 2 1 0", "9876543210"),
    ("9 8 7 6 5 double 4 3 2 1", "9876544321"),
    ("nine double 88 seven six five four three two", "9888765432"),  # "double eight eight", written "double 88"
    ("nine eight seven six five… four three two one zero", "9876543210"),    # "…" as one character
    # A last digit after a comma, then a word that is no unit of time: still the number's own digit.
    ("nau aath saat chhe paanch chaar teen do ek, shunya hai", "9876543210"),
    ("pin five six zero zero zero, one hai", "560001"),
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
    "zero nine eight seven six five four three two one zero",  # 11 digits: could be a bank account.
    # A digit word that is also an everyday word counts only before another number: Gujarati "chhe" is "is".
    "maro number nine eight seven six five four three two one chhe",
])
def test_anything_else_is_not_read(text):
    assert spoken_numbers(text) == []


def test_two_numbers_with_a_word_between_are_both_read():
    said = "ಪಿನ್ ಐದು ಆರು ಸೊನ್ನೆ ಸೊನ್ನೆ ಸೊನ್ನೆ ಒಂದು, ಮೊಬೈಲ್ ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ"
    assert spoken_numbers(said) == ["560001", "9876543210"]
    assert spoken_numbers("pin five six zero zero zero one and nine eight seven six five four three two one zero") \
        == ["560001", "9876543210"]
    # A comma inside a number does not split it.
    assert spoken_numbers("nine eight seven six five, four three two one zero") == ["9876543210"]
    # Nor do full stops at the pauses of a mobile read in groups of three, three and four.
    assert spoken_numbers("seven zero zero. zero zero one. two three four five") == ["7000012345"]
    assert spoken_numbers("ಏಳು ಸೊನ್ನೆ ಸೊನ್ನೆ. ಸೊನ್ನೆ ಸೊನ್ನೆ ಒಂದು. ಎರಡು ಮೂರು ನಾಲ್ಕು ಐದು") == ["7000012345"]


@pytest.mark.parametrize("said", [
    # A 16-digit bank account read out with a pause, before any word says what it is: no mobile and PIN in it.
    "nine eight seven six five four three two one zero. one two three four five six",
    "five six zero zero zero one. nine eight seven six five four three two one zero",
    "plus nine one nine eight seven six five four three two one zero. five six zero zero zero one",
])
def test_digits_run_past_twelve_with_only_a_full_stop_between_are_not_read(said):
    assert spoken_numbers(said) == []


@pytest.mark.parametrize("said", [
    # An Aadhaar with a pause after its tenth digit is no mobile and its last two digits.
    "nine eight seven six five four three two one zero uh one two",
    "nine eight seven six five four three two one zero, umm, one two",
    "ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ umm ಒಂದು ಎರಡು",
    "नौ आठ सात छह पांच चार तीन दो एक शून्य अ एक तीन",
    "nau aath saat chhe paanch chaar teen do ek shunya uh ek uh do",
    "five six zero zero zero one uh two three four five",
    # The last two digits are words that are also everyday words; the pause sound is drawn out, or Kannada or Tamil.
    "nine eight seven six five four three two one zero uh ek do",
    "nau aath saat chhe paanch chaar teen do ek shunya, uh, saat chhe",
    "nine eight seven six five four three two one zero uhhh one two",
    "nine eight seven six five four three two one zero hmmm one two",
    "ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ ಅ ಒಂದು ಎರಡು",
    "ஒன்பது எட்டு ஏழு ஆறு ஐந்து நான்கு மூன்று இரண்டு ஒன்று பூஜ்யம் ம் ஒன்று இரண்டு",
    "nine eight seven six five four three two one zero, uhm, one two",
    "nine eight seven six five four three two one zero mhm one two",
    # A "do" said as a digit at either end of the first part still counts toward the twelve.
    "nau aath saat chhe paanch chaar teen do ek shunya do, uh, teen",
    "do nau aath saat chhe paanch chaar teen do ek shunya, uh, ek",
    # Nor are its two halves of six two PIN codes.
    "nine eight seven six five four, uh, three two one zero nine eight",
])
def test_a_number_with_more_digits_after_a_pause_sound_is_not_read(said):
    assert spoken_numbers(said) == []


def test_everyday_words_that_sound_like_a_pause_keep_numbers_apart():
    # Hindi "हम" (we) and Kannada "ಆ" (that) are words, not pause sounds.
    assert spoken_numbers("नौ आठ सात छह पांच चार तीन दो एक शून्य, हम चार पांच लोग आएंगे") == ["9876543210"]
    assert spoken_numbers("ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ ಆ ಎರಡು ಮೂರು ಅಂಗಡಿ") == ["9876543210"]
    # A mobile with "do" (give) after it is still read.
    assert spoken_numbers("mera number nau aath saat chhe paanch chaar teen do ek shunya do") == ["9876543210"]


def test_a_lone_digit_a_word_after_a_number_does_not_stop_it_being_read():
    # Nor does a house or street number written in 0-9 beside it.
    assert spoken_numbers("house 12, pin five six zero zero zero one") == ["560001"]
    assert spoken_numbers("pin paanch chhe shunya shunya shunya ek, gali number 14") == ["560001"]
    assert spoken_numbers("nau aath saat chhe paanch chaar teen do ek shunya, flat 12") == ["9876543210"]
    # Any other word keeps an everyday phrase with digits in it apart from the number.
    assert spoken_numbers("mera number nau aath saat chhe paanch chaar teen do ek shunya hai, teen chaar din mein "
                          "call karna") == ["9876543210"]
    assert spoken_numbers("pin five six zero zero zero one and one or two more questions") == ["560001"]
    # A unit of time counted in 0-9 is no last digit either.
    assert spoken_numbers("pin five six zero zero zero one, 2 minutes") == ["560001"]
    assert spoken_numbers("nine eight seven six five four three two one zero and one more thing") == ["9876543210"]
    assert spoken_numbers("pin five six zero zero zero one, mobile nine eight seven six five four three two one "
                          "zero") == ["560001", "9876543210"]


@pytest.mark.parametrize("said", [
    "nine eight seven six five four three two one, one moment",
    "nau aath saat chhe paanch chaar teen do ek, ek minute",
    "ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು, ಒಂದು ನಿಮಿಷ",
    "pin five six zero zero zero, one second",
])
def test_a_counting_word_after_a_number_is_not_its_last_digit(said):
    # "one moment", "ek minute": the "one" counts the moment, so the nine or five digits before it are no number.
    assert spoken_numbers(said) == []


def test_a_number_followed_by_a_counting_word_is_still_read():
    assert spoken_numbers("nine eight seven six five four three two one zero, one moment please") == ["9876543210"]
    assert spoken_numbers("nine eight seven six five four three two one, one") == ["9876543211"]


def test_the_note_reads_a_pin_only_while_the_form_needs_one_and_no_otp_is_awaited():
    session = Session()
    said = "ಐದು ಆರು ಸೊನ್ನೆ ಸೊನ್ನೆ ಸೊನ್ನೆ ಒಂದು"
    assert "560001" in digits_note(session, said)
    assert digits_note(session, "OTP " + said) == ""
    assert digits_note(session, "ಓಟಿಪಿ " + said) == ""
    assert digits_note(session, "ओ टी पी पांच छह शून्य शून्य शून्य एक") == ""
    assert digits_note(session, "ஓ டி பி ஐந்து ஆறு பூஜ்யம் பூஜ்யம் பூஜ்யம் ஒன்று") == ""
    session.otp_requested = True
    assert digits_note(session, said) == ""
    session.otp_requested = False
    session.facts["pin"] = Fact("560001", "confirmed")
    assert digits_note(session, said) == ""
    # A six-digit number that is no PIN in India Post's list is not offered as one.
    assert digits_note(Session(), "nine nine nine nine nine nine") == ""
    # Words that only contain the letters o, t, p are not the word OTP.
    assert "560001" in digits_note(Session(), "footpath ke paas, pin " + said)
    # An OTP the portal sent stops PIN readings until it is verified, dropped or the form is submitted.
    session = Session()
    session.otp_awaited = True
    assert digits_note(session, said) == ""
    session.clear_otp()
    assert "560001" in digits_note(session, said)
    session.otp_awaited = True
    session.clear_portal_approvals(reopened=True)
    assert "560001" in digits_note(session, said)
    # A changed name or Aadhaar number drops an OTP the portal sent for the old one.
    session.otp_awaited = True
    session.mark_filled("name", "Sunita Devi")
    assert session.otp_awaited
    session.mark_filled("name", "Sunita Devi Rao")
    assert "560001" in digits_note(session, said)
    # A new Aadhaar in the secure box drops that OTP only once it reaches the portal.
    session.otp_awaited = True
    session.store_vault("aadhaar", "234567890123")
    assert digits_note(session, said) == ""
    session.mark_filled("aadhaar", "234567890123")
    session.mark_filled("aadhaar", "234567890124")
    assert "560001" in digits_note(session, said)


def test_a_number_said_right_after_a_request_for_a_bank_account_gets_no_note(ws_client):
    # The model asked for the bank account; the owner closed the secure box and read the number out instead.
    agent, responses = make_agent(
        calls(function_call("ask_secure", kind="bank_account", prompt="Enter your bank account number")),
        say("Please enter your bank account number in the secure box."),
        say("ಸರಿ."), say("ಸರಿ."),
    )
    said = "ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ"
    with ws_client(agent, Speech(said)) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        asked = send_turn(socket, "user_text", text="Next?")
        socket.send_json({"type": "secure_cancel"})
        send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(), mime="audio/webm", card=None)
        send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(), mime="audio/webm", card=None)
    assert any(event["type"] == "secure_box" for event in asked)
    assert "as digits" not in responses.calls[2]["input"][-2]["content"]
    # The next message, after a reply that asked for nothing secure, is read again.
    assert "as digits: 9876543210." in responses.calls[3]["input"][-2]["content"]


@pytest.mark.parametrize("otp", ["ఓటీపీ", "ও টি পি", "ઓટીપી", "ਓਟੀਪੀ", "ഒടിപി", "ओटीपी"])
def test_an_otp_named_in_any_of_the_ten_languages_is_not_read_as_a_pin(otp):
    assert digits_note(Session(), f"{otp} five six zero zero zero one") == ""


def test_a_number_written_in_digits_gets_no_note_even_after_do():
    # "लिख दो" ("write it down"): the "do" is no digit, and 560001 is already digits.
    assert digits_note(Session(), "pin likh do 560001") == ""


def test_the_note_never_repeats_a_value_in_the_secure_box():
    session = Session()
    session.store_vault("bank_account", "9876543210")
    assert digits_note(session, "nine eight seven six five four three two one zero") == ""


@pytest.mark.parametrize("said", [
    "account number nine eight seven six five four three two one zero",
    "mera khata nau aath saat chhe paanch chaar teen do ek shunya",
    "ಖಾತೆ ಸಂಖ್ಯೆ ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ",
    "வங்கி கணக்கு ஒன்பது எட்டு ஏழு ஆறு ஐந்து நான்கு மூன்று இரண்டு ஒன்று பூஜ்யம்",
    "बैंक खाता नौ आठ सात छह पांच चार तीन दो एक शून्य",
    "मेरा अकाउंट नंबर नौ आठ सात छह पांच चार तीन दो एक शून्य",
    "मेरे खाते का नंबर नौ आठ सात छह पांच चार तीन दो एक शून्य",
    "mere khate ka number nau aath saat chhe paanch chaar teen do ek shunya",
    "ನನ್ನ ಅಕೌಂಟ್ ನಂಬರ್ ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ",
    "என் அக்கவுண்ட் நம்பர் ஒன்பது எட்டு ஏழு ஆறு ஐந்து நான்கு மூன்று இரண்டு ஒன்று பூஜ்யம்",
    # The other languages, with the number in English words as code-mixed speech-to-text writes it
    "నా ఖాతా నంబర్ nine eight seven six five four three two one zero",            # Telugu
    "আমার ব্যাংক অ্যাকাউন্ট nine eight seven six five four three two one zero",    # Bengali
    "મારું ખાતું nine eight seven six five four three two one zero",                # Gujarati
    "ਮੇਰਾ ਬੈਂਕ ਖਾਤਾ nine eight seven six five four three two one zero",            # Punjabi
    "എന്റെ അക്കൗണ്ട് nine eight seven six five four three two one zero",            # Malayalam
    "എന്റെ ആധാർ nine eight seven six five four three two one zero nine eight",
    # Short forms of account
    "my acc no nine eight seven six five four three two one zero",
    "acct nine eight seven six five four three two one zero",
    "ac no nine eight seven six five four three two one zero",
    "my acno nine eight seven six five four three two one zero",
    "a.c. number nine eight seven six five four three two one zero",
    "which acc to use: nine eight seven six five four three two one zero",
])
def test_a_number_said_with_account_or_bank_gets_no_note(said):
    # A bank account can be 10 digits starting 6 to 9; the model must not be handed it as a mobile.
    assert digits_note(Session(), said) == ""
    session = Session()
    session.secure_open = True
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


def test_the_portal_clearing_its_otp_box_lets_a_pin_be_read_again(ws_client):
    # otp_cleared means the portal's OTP box is empty again, whichever revision it names.
    agent, responses = make_agent(say("ಸರಿ."), say("ಸರಿ."))
    pin = "ಐದು ಆರು ಸೊನ್ನೆ ಸೊನ್ನೆ ಸೊನ್ನೆ ಒಂದು"
    with ws_client(agent, Speech(pin)) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"type": "portal_event", "event": "otp_sent"})
        send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(), mime="audio/webm", card=None)
        socket.send_json({"type": "portal_event", "event": "otp_cleared", "revision": {"aadhaar": "old"}})
        send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(), mime="audio/webm", card=None)
    assert "as digits" not in responses.calls[0]["input"][-2]["content"]
    assert "as digits: 560001." in responses.calls[1]["input"][-2]["content"]


@pytest.mark.parametrize("said", [
    "my aadhaar is nine eight seven six five four three two one zero nine eight",
    "ಆಧಾರ್ ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ ಒಂಬತ್ತು ಎಂಟು",
    "ஆதார் ஒன்பது எட்டு ஏழு ஆறு ஐந்து நான்கு, மூன்று இரண்டு ஒன்று பூஜ்யம் ஒன்பது எட்டு",
    "आधार नौ आठ सात छह पांच चार। तीन दो एक शून्य नौ आठ",
    "aadhaar 9876 five four three two one zero 98",
    "aadhaar nine eight seven six uh five four three two one zero nine eight",   # a filler word inside
    "aadhaar nine eight seven six, matlab, five four three two one zero nine eight",
    "aadhaar nine eight seven six five four, one sec, three two one zero nine eight",   # a counting word inside
    "आधार नौ आठ सात छह पांच चार, एक सेकंड, तीन दो एक शून्य नौ आठ",
    "aadhaar nine eight seven six, one sec, five four three two one zero nine eight thanks",
    "aadhaar nine eight seven six five, one sec, four three uh two one zero nine eight",
    "aadhaar nine eight seven six… five four three two one zero nine eight",     # "…" as one character
])
def test_a_stored_secure_value_said_in_words_is_hidden_from_the_model(ws_client, said):
    session = Session()
    session.store_vault("aadhaar", "987654321098")
    masked = session.mask_vault(said)
    assert "AADHAAR HIDDEN" in masked and not number_digits(masked) and "98" not in masked

    # Through the real turn: what the model gets holds the hidden label, not the words.
    agent, responses = make_agent(say("ಸರಿ."), say("ಸರಿ."))
    with ws_client(agent, Speech(said)) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="aadhaar", value="987654321098")
        send_turn(socket, "audio", b64=base64.b64encode(b"voice").decode(), mime="audio/webm", card=None)
    user = responses.calls[-1]["input"][-1]["content"]
    assert "AADHAAR HIDDEN" in user and not number_digits(user) and "98" not in user


def test_a_secure_value_starting_with_double_is_hidden_whole():
    session = Session()
    session.store_vault("bank_account", "0012345678")
    masked = session.mask_vault("account double zero one two three four five six seven eight, thank you")
    assert masked.startswith("account [BANK ACCOUNT HIDDEN") and masked.endswith(", thank you")
    # Numbers that are not the stored value stay as said.
    said = "pin five six zero zero zero one, mobile nine eight seven six five four three two one zero"
    assert session.mask_vault(said) == said


def test_a_reply_streaming_a_secure_value_in_words_shows_none_of_it_before_it_is_masked():
    # Twelve Kannada digit words run past the 64 characters held back while a reply streams.
    session = Session()
    session.store_vault("aadhaar", "987654321098")
    words = "ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ ಒಂಬತ್ತು ಎಂಟು".split()
    reply = "ನಿಮ್ಮ ಆಧಾರ್ " + " ".join(words) + ". ಸರಿಯೇ?"
    shown = ""
    for end in range(1, len(reply) + 1):
        now = session.mask_prefix(reply[:end], 64)
        assert now.startswith(shown) and not number_digits(now)  # Never shows a digit, never takes text back.
        shown = now
    final = session.mask_prefix(reply)
    assert final.startswith(shown) and "AADHAAR HIDDEN" in final and final.endswith(". ಸರಿಯೇ?")
    # A number that is no secure value shows once it is over.
    assert session.mask_prefix("pin ಐದು ಆರು ಸೊನ್ನೆ ಸೊನ್ನೆ ಸೊನ್ನೆ ಒಂದು, and then more words here", 0).startswith("pin ಐದು")


@pytest.mark.parametrize("reply", [
    "Step two: open the Udyam portal and press the button that says Start now. Step three: type your name as on "
    "the card. Step four: check it. And then we finish up quickly.",
    "Step 2: open the Udyam portal and press the button that says Start now. Step 3: type your name as on the "
    "card. Step four: check it. And then we finish up quickly.",
])
def test_a_reply_whose_numbers_only_happen_to_begin_a_secure_value_streams_to_the_end(ws_client, reply):
    agent, _ = make_agent(say("Got it."), say(reply))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="aadhaar", value="234567890124")
        events = send_turn(socket, "user_text", text="what next")
    final = next(event for event in events if event["type"] == "assistant")
    streamed = "".join(event["text"] for event in events if event["type"] == "assistant_delta")
    assert final["text"] == reply and streamed == reply


def test_a_secure_value_finished_far_from_where_it_began_is_masked_in_the_final_reply(ws_client):
    # The first digit shows before the rest arrives; once masking reaches back into it, nothing more streams, and
    # the final reply carries the masked text, not the digits shown or a misaligned slice.
    reply = ("Your Aadhaar begins with nine, and after that, reading slowly from the photo you sent a while ago, "
             "eight seven six five four three two one zero nine eight. Is that right?")
    agent, _ = make_agent(say("Got it."), say(reply))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        send_turn(socket, "secure_value", kind="aadhaar", value="987654321098")
        events = send_turn(socket, "user_text", text="check it")
    final = next(event for event in events if event["type"] == "assistant")
    streamed = "".join(event["text"] for event in events if event["type"] == "assistant_delta")
    assert "AADHAAR HIDDEN" in final["text"] and final["text"].endswith("Is that right?")
    assert number_digits(final["text"]) == [] and "eight" not in streamed
    assert streamed and streamed == reply[:len(streamed)]  # What streamed is the reply as it was, never a slice.


@pytest.mark.parametrize("heard", ["my acc no is wrong, I want to change it", "acct number galat hai",
                                   "please change my acc to the new one", "change acct to sbi"])
def test_an_owner_who_says_acc_no_can_reopen_the_bank_account_box(heard):
    async def send(event):
        pass

    session = Session()
    session.store_vault("bank_account", "12345678901")
    result = asyncio.run(ToolRunner(session, send, heard=heard).run(
        "ask_secure", {"kind": "bank_account", "prompt": "Enter your bank account number"}))
    assert not result.startswith("refused"), result
