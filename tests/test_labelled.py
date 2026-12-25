"""Numbers known by the words beside them: OTPs, bank accounts, a mistyped or half Aadhaar number. Also numbers read
out in the languages and ways that used to get through."""

import pytest

from app.idmask import mask_ids
from app.labelled import SplitNumber
from app.session import hidden
from tests.conftest import make_agent, say, send_turn
from tests.test_idmask import A, BAD, G

BANK = "50100234567891"
OTP, ACCOUNT, AADHAAR, PAN = (hidden(kind) for kind in ("otp", "bank_account", "aadhaar", "pan"))


@pytest.mark.parametrize(("text", "expected"), [
    ("my OTP is 482913", f"my OTP is {OTP}"),
    ("OTP: 4829", f"OTP: {OTP}"),
    ("the o.t.p. is 482 913 ok", f"the o.t.p. is {OTP} ok"),
    ("482913 is my otp", f"{OTP} is my otp"),
    ("482913 mera OTP hai", f"{OTP} mera OTP hai"),
    ("OTP is 6 digits 482913", f"OTP is 6 digits {OTP}"),
    ("one time password four eight two nine one three", f"one time password {OTP}"),
    ("ओटीपी चार आठ दो नौ एक तीन है", f"ओटीपी {OTP} है"),
    ("ஓடிபி 482913", f"ஓடிபி {OTP}"),
    ("ఓటీపీ 482913", f"ఓటీపీ {OTP}"),
    ("ಒಟಿಪಿ 482913", f"ಒಟಿಪಿ {OTP}"),
    ("ওটিপি ৪৮২৯১৩", f"ওটিপি {OTP}"),
    ("ഒടിപി 482913", f"ഒടിപി {OTP}"),
    ("ઓટીપી 482913", f"ઓટીપી {OTP}"),
    ("ਓਟੀਪੀ 482913", f"ਓਟੀਪੀ {OTP}"),
    (f"my bank account number is {BANK}", f"my bank account number is {ACCOUNT}"),
    (f"a/c no. {BANK}, IFSC SBIN0001234", f"a/c no. {ACCOUNT}, IFSC SBIN0001234"),
    ("account 1234 5678 9012 3456", f"account {ACCOUNT}"),
    (f"{BANK} is my account number", f"{ACCOUNT} is my account number"),
    (f"mera khata number {BANK} hai", f"mera khata number {ACCOUNT} hai"),
    (f"खाता नंबर {BANK}", f"खाता नंबर {ACCOUNT}"),
    (f"ఖాతా నంబర్ {BANK}", f"ఖాతా నంబర్ {ACCOUNT}"),
    (f"bank account {BANK} and OTP 482913", f"bank account {ACCOUNT} and OTP {OTP}"),
    (f"my aadhaar number is {BAD}", f"my aadhaar number is {AADHAAR}"),
    (f"adhar no. {G(BAD)}", f"adhar no. {AADHAAR}"),
    ("my aadhaar is 234567", f"my aadhaar is {AADHAAR}"),
    ("my permanent account number is ABCPE 1234 F", f"my permanent account number is {PAN}"),
    ("मेरा पैन ए बी सी पी ई एक दो तीन चार एफ", f"मेरा पैन {PAN}"),
])
def test_a_number_the_owner_names_is_hidden(text, expected):
    assert mask_ids(text) == expected
    assert mask_ids(expected) == expected


@pytest.mark.parametrize("text", [
    "482913", "my PIN code is 411001", "pin 411001 OTP nahi aaya", "OTP nahi aaya, 411001", "OTP nahi aaya. PIN 411001",
    "OTP aaya nahi mobile 9876543210 par", "OTP came on 98765 43210", "OTP is +91 98765 43210", "2 baar OTP aaya",
    "my NIC code is 10712, OTP", "OTP?\n411001", "the code is 10712",
    "I have 2 bank accounts since 2019", "account opened with mobile 9876543210", "turnover in account 1250000000 rupees",
    f"{BANK}", "aadhaar ends with 1234", "aadhaar mobile 9876543210", "aadhaar par dob 15-08-1986",
    "aadhaar card is from 2019", "Aadhaar done. PIN 411001", "account number bhejta hoon, 5 lakh turnover hai",
    "के लिए जी एक दुकान है", "ten twenty rupees", "twenty five lakh", "started in nineteen ninety five",
])
def test_other_numbers_near_those_words_stay(text):
    assert mask_ids(text) == text


WORDS = {
    "bn": "শূন্য এক দুই তিন চার পাঁচ ছয় সাত আট নয়", "ta": "பூஜ்யம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது",
    "te": "సున్నా ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది", "kn": "ಸೊನ್ನೆ ಒಂದು ಎರಡು ಮೂರು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು",
    "ml": "പൂജ്യം ഒന്ന് രണ്ട് മൂന്ന് നാല് അഞ്ച് ആറ് ഏഴ് എട്ട് ഒമ്പത്", "hi-en": "जीरो वन टू थ्री फोर फाइव सिक्स सेवन एट नाइन",
}


@pytest.mark.parametrize("lang", WORDS)
def test_an_aadhaar_read_out_in_every_language_is_hidden(lang):
    words = WORDS[lang].split()
    assert mask_ids(" ".join(words[int(digit)] for digit in A)) == AADHAAR


def test_an_aadhaar_read_out_in_pairs_is_hidden():
    assert A.startswith("2345678901")
    ones = "zero one two three four five six seven eight nine".split()
    spoken = f"twenty three forty five sixty seven eighty nine zero one {ones[int(A[10])]} {ones[int(A[11])]}"
    assert mask_ids(f"it is {spoken}") == f"it is {AADHAAR}"


def pieces(*texts, asked=False):
    split = SplitNumber()
    return [mask_ids(text, split, asked) for text in texts]


def test_the_rest_of_an_aadhaar_sent_in_pieces_is_hidden():
    assert pieces(f"my aadhaar is {A[:6]}", A[6:]) == [f"my aadhaar is {AADHAAR}", AADHAAR]
    assert pieces(f"my aadhaar is {A[:4]}", A[4:8], A[8:]) == [f"my aadhaar is {A[:4]}", AADHAAR, AADHAAR]
    assert pieces(A[:6], f"and then {A[6:]}", asked=True) == [A[:6], f"and then {AADHAAR}"]
    assert pieces(f"my aadhaar is {BAD[:6]}", BAD[6:])[1] == AADHAAR  # A mistyped one too.
    assert "A" not in repr(SplitNumber()).replace("SplitNumber", "")


def test_answers_that_only_happen_to_follow_each_other_stay():
    assert pieces("411001", "482913") == ["411001", "482913"]
    assert pieces("my aadhaar is ready", "411001")[1] == "411001"
    assert pieces("aadhaar ends with 1234", "411001")[1] == "411001"
    assert pieces(f"my aadhaar is {A[:6]}", "ok", A[6:])[2] == A[6:]  # Another message came between.
    assert pieces(f"my aadhaar is {A}", "411001")[1] == "411001"  # That number was whole.


def test_none_of_them_reach_the_model_or_the_screen(ws_client):
    agent, responses = make_agent(say("Use the secure box."), say("Use the OTP box."), say("Thanks."), say("OK."))
    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        socket.receive_json()
        events = send_turn(socket, "user_text", text=f"my bank account number is {BANK}")
        events += send_turn(socket, "user_text", text="OTP is 482913")
        events += send_turn(socket, "user_text", text=f"aadhaar {A[:6]}")
        events += send_turn(socket, "user_text", text=A[6:])
    assert len(responses.calls) == 4
    for private in (BANK, "482913", A[:6], A[6:]):
        assert private not in str(responses.calls) and private not in str(events)
    assert "[OTP HIDDEN" in str(responses.calls[1])
