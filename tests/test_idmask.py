"""Aadhaar, VID and PAN in owner chat, typed or spoken. Ported from the bizki-app scrub and numwords tests."""

import pytest

from app.idmask import _PAN, _normalize_mapped, _numerals_mapped, mask_ids, numerals, scrub
from app.session import hidden

# Independent Verhoeff: dihedral group D5 table, p[i] = p[1] composed i times.
_P1 = (1, 5, 7, 6, 2, 8, 3, 0, 9, 4)


def _d(j, k):
    if j < 5 and k < 5:
        return (j + k) % 5
    if j < 5:
        return (j + k - 5) % 5 + 5
    if k < 5:
        return (j - 5 - k) % 5 + 5
    return (j - k) % 5


def _p(i, x):
    for _ in range(i % 8):
        x = _P1[x]
    return x


def check_digit(body: str) -> str:
    c = 0
    for i, ch in enumerate(reversed(body)):
        c = _d(c, _p(i + 1, int(ch)))
    return str(next(x for x in range(10) if _d(c, x) == 0))


def aadhaar(body="23456789012") -> str:
    return body + check_digit(body)


A = aadhaar()
BAD = A[:-1] + str((int(A[-1]) + 1) % 10)  # wrong checksum, same shape
DEVA = A.translate(str.maketrans("0123456789", "०१२३४५६७८९"))
GUJ = A.translate(str.maketrans("0123456789", "૦૧૨૩૪૫૬૭૮૯"))
G = lambda s: f"{s[:4]} {s[4:8]} {s[8:]}"
VID = "912345678901234" + check_digit("912345678901234")  # Verhoeff-valid 16 digits
ACCOUNT = "1234567890123456"  # 16-digit bank account: fails Verhoeff


@pytest.mark.parametrize(
    "text",
    [
        A,
        G(A),
        f"{A[:4]}-{A[4:8]}-{A[8:]}",
        f"{A[:4]}.{A[4:8]}.{A[8:]}",
        f"my aadhaar is {A}, please check",
        f"aadhaar: {G(A)} thanks",
        DEVA,
        G(DEVA),
        GUJ,
        VID,
        f"{VID[:4]} {VID[4:8]} {VID[8:12]} {VID[12:]}",
        f"{VID[:4]}-{VID[4:8]}-{VID[8:12]}-{VID[12:]}",
        f"my VID is {VID}",
    ],
)
def test_aadhaar_and_vid_blocked(text):
    r = scrub(text)
    assert r.blocked
    assert "[AADHAAR]" in r.text
    assert not any(c.isdigit() for c in r.text)


@pytest.mark.parametrize(
    "text",
    [
        BAD,  # plain 12 digits, bad checksum: bank account
        G(BAD),  # grouped 4-4-4 too: the checksum decides, not the shape (SPEC rule 1)
        "1234 5678 9012",
        "1234 5678 9012 3456",
        "123456789012345",  # 15-digit account
        "12345678901234567",
        ACCOUNT,  # a bank account is not a VID
        "My PNB account number is 0123456789012346",
        "123456789",
        "+919876543210",
        "+91 98765 43210",
        "+91-98765-43210",
        "91 98765 43210",
        "9876543210",
        "09876543210",
        "98765 43210",
        "98765-43210",
        "0141 2345678",
        "0141-2345678",
        "011 23456789",
        "+91 141 2345678",
        "+911412345678",
        "(0141) 2345678",
        "₹5,00,000",
        "₹ 5000",
        "Rs. 12500",
        "inr 25000",
        "50000 rs",
        "50000 rupees",
        "5 lakh",
        "capital 25 lakh",
        "12,50,000",
        "1,234,567",
        "5000k",
        "05/10/2026",
        "2026-10-05",
        "5.10.2026",
        "10:30",
        "in 2026",
        "since 1998",
        "UDYAM-MH-12-1234567",
        "hello",
        "",
        "HSN code 8471",
        "SAC code 998314",
        "code 4521",
        "125000",
        "OTP 482193",
        "411001",
        "my pincode is 411001",
        "pin code 411001",
        "482913",
    ],
)
def test_passes_through(text):
    r = scrub(text)
    assert r.text == text
    assert not r.blocked


@pytest.mark.parametrize(
    "text",
    [
        "482913",
        "my number is 482913",
        "my otp is 4821",
        "OTP: 482913",
        "o.t.p 4821",
        "the code is 123456",
        "passcode 1234",
        "ओटीपी 4821",
        "कोड 482913",
        "4821 is my otp",
        "otp 411001",
        "otp 2026",
        "otp is 123456",
        "the otp4821",
        "४८२१ is the otp",
        "411001",
        "12345678",
        "otp 0141 2345678",
    ],
)
def test_plain_numbers_and_otp_words_are_not_guessed(text):
    r = scrub(text)
    assert not r.blocked and "[OTP]" not in r.text
    assert any(c.isdigit() for c in r.text)


def test_pan():
    r = scrub("my pan is abcde1234f ok")
    assert r.text == "my pan is [PAN] ok"
    assert r.pan
    assert not r.blocked
    assert scrub("PQRST9876Z and ABCDE1234F").text == "[PAN] and [PAN]"
    assert not scrub("xABCDE1234F").pan


def test_a_pan_beside_an_underscore_is_masked():
    for text in ("pan_ABCDE1234F", "ABCDE1234F_scan.pdf", "id__abcde1234f__x", "_ABCDE1234F_"):
        r = scrub(text)
        assert "[PAN]" in r.text and "1234" not in r.text and r.pan, r.text


GSTIN = "27AAAPL1234C1Z5"  # state 27, PAN AAAPL1234C, entity 1, Z, check 5


def test_gstin_stays_whole_and_a_bare_pan_is_masked():
    assert _PAN.findall(GSTIN) == []  # the PAN regex never matches inside a GSTIN
    r = scrub(f"GSTIN {GSTIN}, PAN AAAPL1234C")
    assert r.text == f"GSTIN {GSTIN}, PAN [PAN]"  # not "27[PAN]1Z5"
    assert (r.pan, r.blocked) == (True, False)
    assert scrub(GSTIN.lower()).text == GSTIN.lower() and not scrub(GSTIN.lower()).pan
    assert scrub(f"gst no.{GSTIN}.").text == f"gst no.{GSTIN}."
    assert scrub("AAAPL1234C").text == "[PAN]"
    assert scrub("27AAAPL1234C1Y5").text == "27AAAPL1234C1Y5"  # no Z: not a GSTIN, and no half-PAN


def test_a_code_next_to_a_gstin_stays():
    for text in (f"my GSTIN code is {GSTIN}", f"code {GSTIN}", f"otp {GSTIN.lower()}"):
        r = scrub(text)
        assert (r.text, r.blocked) == (text, False)
    r = scrub(f"my GSTIN is {GSTIN}, otp 482913")
    assert (r.text, r.blocked) == (f"my GSTIN is {GSTIN}, otp 482913", False)
    assert not scrub("code 1234").blocked
    r = scrub(f"{GSTIN} and {GSTIN} AAAPL1234C, code 1234")
    assert (r.text, r.blocked) == (f"{GSTIN} and {GSTIN} [PAN], code 1234", False)


def test_mixed_message():
    text = (
        f"Hi, aadhaar {G(A)}, pan abcde1234f, call +91 98765 43210, "
        "otp 482913, capital ₹5,00,000 on 05/10/2026, a/c 123456789012345"
    )
    r = scrub(text)
    assert r.text == (
        "Hi, aadhaar [AADHAAR], pan [PAN], call +91 98765 43210, "
        "otp 482913, capital ₹5,00,000 on 05/10/2026, a/c 123456789012345"
    )
    assert r.pan
    assert r.blocked


@pytest.mark.parametrize(
    "text",
    [
        "",
        f"aadhaar {A} pan abcde1234f otp 4821 phone 9876543210",
        f"{DEVA} and {VID}",
        "411001",
        "already [AADHAAR] [OTP] [PAN] here",
    ],
)
def test_idempotent(text):
    once = scrub(text)
    twice = scrub(once.text)
    assert twice.text == once.text
    assert not twice.blocked


def test_empty():
    r = scrub("")
    assert (r.text, r.pan, r.blocked) == ("", False, False)


@pytest.mark.parametrize(
    "text",
    ["0141 2345678", "0141-2345678", "011 23456789", "+91 141 2345678", "(0141) 2345678"],
)
def test_landline_shape_passes(text):
    r = scrub(text)
    assert r.text == text and not r.blocked


@pytest.mark.parametrize(
    "text",
    ["otp 0141 2345678", "my code is 0 1234 567890", "0 4821 93 1234", "01 4 1 2345678"],
)
def test_a_landline_next_to_an_otp_word_stays(text):
    r = scrub(text)
    assert r.text == text and not r.blocked


@pytest.mark.parametrize(
    "text",
    [
        "OTP is +91 11 23456789",
        "OTP is +911123456789",
        "code 011 23456789",
        "code 01123456789",
        "otp +91-11-23456789",
        "the code is 0141-2345678",
    ],
)
def test_otp_word_near_a_landline_leaves_the_number(text):
    r = scrub(text)
    assert r.text == text and not r.blocked
    assert "2345678" in r.text or "23456789" in r.text


@pytest.mark.parametrize(
    "text",
    [
        "otp (0141) 2345678 9876543210\n48 21 code",
        "otp (0141) 2345678 9876543210\n48-21-93",
        "otp 0141-2345678 call 9876543210\n4 8 2 1",
        "code (011) 23456789 9876543210\n48 21",
        "otp (0141) 2345678 then (011) 23456789 9876543210\n48 21 code",
        "otp (0141) 2345678 9876543210\n482 193",
    ],
)
def test_spaced_digits_after_a_landline_stay(text):
    r = scrub(text)
    assert r.text == text and not r.blocked
    assert "9876543210" in r.text


def test_a_code_or_otp_word_does_not_hide_the_number():
    for t in ("my NIC code is 10712", "NIC code: 10712", "nic code 01462",
              "OTP code 104523", "code 1234", "my code is 10712", "my NIC code is 99999",
              "my NIC code is 10712, OTP", "my otp is 482-193", "otp: 48-219", "code: 482-193",
              "10-20", "pages 10-20", "10-20 employees", "from 1200-1500 rupees"):
        r = scrub(t)
        assert not r.blocked and r.text == t, t


def test_ocr_letters_for_digits_still_read_as_an_id():
    t = "Aadhaar No: 2345 6789 O124"  # OCR read a 0 as the letter O
    assert scrub(t).text == "Aadhaar No: [AADHAAR]"
    for t in (A.replace("0", "O"), A.replace("1", "l"), G(A).replace("1", "I"), VID.replace("0", "o")):
        r = scrub(t)  # the mask covers the letters too
        assert r.blocked and r.text == "[AADHAAR]", t
    for t in (f"{G(A)}O", f"O{G(A)}", f"{A}l", f"{A}I", f"Aadhaar {A}lol", "2345 6789 0124O"):
        r = scrub(t)  # a letter at the edge adds no digit
        assert r.blocked and not any(c.isdigit() for c in r.text), t
    for t in ("PO Box 1234", "Room O12", "INV-O124", GSTIN, f"GSTIN {GSTIN}", "Hello 2345", "lol IOI 2345"):
        assert scrub(t).text == t, t  # ordinary words, and IDs with other letters, are untouched


def test_a_91_mobile_shape_stays_and_other_shapes_are_checked():
    p = "91987654321" + check_digit("91987654321")  # Verhoeff-valid, starts 91[6-9]
    for t in (f"91 {p[2:7]} {p[7:]}", f"91-{p[2:7]}-{p[7:]}", f"call 91 {p[2:]}", f"+91 {p[2:7]} {p[7:]}",
              f"+{p}", f"+91-{p[2:7]}-{p[7:]}", f"91 {p[2:5]} {p[5:8]} {p[8:]}"):
        assert scrub(t).text == t, t  # written as a mobile with the country code
    for t in (p, f"{p[:4]} {p[4:8]} {p[8:]}", f"aadhaar {p}"):
        assert scrub(t).blocked, t  # no "+", or grouped 4-4-4: the checksum decides
    for t in ("+91 98765 43210", "+919876543210", "91 98765 43210"):
        assert scrub(t).text == t, t  # 919876543210 fails the checksum


# ------------------------------------------------------------------------------------------------------------
# Spoken digits


def test_english_digit_words():
    assert numerals("my otp is four eight two one nine three") == "my otp is 482193"


def test_hindi_marathi_gujarati_punjabi():
    assert numerals("चार आठ दो एक नौ तीन") == "482193"
    assert numerals("दोन तीन चार पाच") == "2345"
    assert numerals("ચાર આઠ બે એક") == "4821"
    assert numerals("ਚਾਰ ਅੱਠ ਦੋ ਇੱਕ") == "4821"


def test_double_triple_and_aadhaar_grouping():
    assert numerals("double four triple two") == "44222"
    assert numerals("double 4 triple 2") == "44222"
    spoken = "two three four five six seven eight nine zero one two four"
    assert numerals(spoken) == "234567890124"
    assert scrub(numerals(spoken)).blocked


def test_ordinary_speech_with_digit_words_is_left_alone():
    # "do", "one", "teen", "char" are everyday words; short runs stay words
    for text in ("I do sell food", "just four", "I want to do one thing", "do two", "teen char", "ek do teen"):
        assert numerals(text) == text
    assert numerals("it is one two three four ok") == "it is 1234 ok"


@pytest.mark.parametrize("sep", ["-", ",", "–", "/"])
def test_aadhaar_said_in_short_groups_is_still_caught(sep):
    # 3-3-3-3 (or 1-1-...) with pauses the transcript writes as a separator: each group is under 4 digits
    for spoken in (f"two three four {sep} one two three {sep} four one two {sep} three four six",
                   "two three four one two three four one two three four six".replace(" ", f" {sep} ")):
        assert scrub(numerals(spoken)).blocked, spoken
    assert numerals(f"do {sep} two") == f"do {sep} two"  # a short phrase stays words


def test_the_pause_between_spoken_groups_is_kept():
    assert numerals("two three four - one two three - four one two - three four six") == "234 123 412 346"
    assert numerals("91 98765 43210") == "91 98765 43210"
    assert numerals("two three four, one two three; four one two/ three four six") == "234 123 412 346"


def test_digits_after_a_pause_do_not_hide_an_aadhaar():
    for spoken in ("my otp is four eight two one nine three - seven eight nine",
                   "my otp is four eight two - one nine three",
                   "my otp is four eight two one nine three, seven eight nine"):
        assert not scrub(numerals(spoken)).blocked, spoken
    aadhaar = "my aadhaar is two three four one two three four one two three four six"
    for tail in ("- one", ", one sec", "- one two", "/ nine", ". one more thing", "; one", "। एक"):
        out = numerals(f"{aadhaar} {tail}")
        assert scrub(out).blocked, out  # 13 or 14 digits matched neither


def test_an_otp_split_into_groups_is_not_guessed():
    for spoken in ("my otp is four eight two - one nine three five", "it is four eight two, one nine three five"):
        out = scrub(numerals(spoken))
        assert not out.blocked and any(c.isdigit() for c in out.text), (spoken, out.text)


@pytest.mark.parametrize(
    "spoken",
    ["my OTP is four 8 two 1 nine 3", "चार 8 दो 1 नौ 3", "दोन 3 चार 5 सहा 6", "ચાર 8 બે 1 નવ 3", "ਚਾਰ 8 ਦੋ 1 ਨੌਂ 3"],
)
def test_mixed_words_and_numerals_collapse(spoken):
    out = numerals(spoken)
    assert "482193" in out or "234566" in out
    assert not scrub(out).blocked


def test_spoken_mobile_is_not_aadhaar():
    spoken = "plus nine one nine eight seven six five four three two one zero"
    assert numerals(spoken) == "plus 919876543210"
    assert not scrub(numerals(spoken)).blocked


# ------------------------------------------------------------------------------------------------------------
# What the model gets


def test_mask_ids_hides_ids_typed_or_spoken_in_any_language():
    aadhaar, pan = hidden("aadhaar"), hidden("pan")
    spell = dict(zip("0123456789", "शून्य एक दो तीन चार पाँच छह सात आठ नौ".split()))
    assert mask_ids(f"mera aadhaar {G(A)} hai") == f"mera aadhaar {aadhaar} hai"
    assert mask_ids(f"मेरा आधार {G(DEVA)} है") == f"मेरा आधार {aadhaar} है"
    assert mask_ids("मेरा आधार " + " ".join(spell[d] for d in A) + " है") == f"मेरा आधार {aadhaar} है"
    assert mask_ids(f"VID {VID[:4]}-{VID[4:8]}-{VID[8:12]}-{VID[12:]}.") == f"VID {aadhaar}."
    assert mask_ids("my pan is abcde1234f") == f"my pan is {pan}"
    assert mask_ids(f"pan ABCDE1234F aadhaar {A}") == f"pan {pan} aadhaar {aadhaar}"


@pytest.mark.parametrize(
    "text",
    [
        "Mera mobile 9876543210 hai, PIN 421301, started 15/03/2024.",
        "+91 98765 43210", f"GSTIN {GSTIN}", "IFSC SBIN0001234", "OTP 482193", "a/c 123456789012345",
        "मेरा मोबाइल ९८७६५४३२१० है", "I do sell food, ek do teen", "  spaced\n\ttext  ", "",
    ],
)
def test_mask_ids_leaves_other_text_exactly_as_given(text):
    assert mask_ids(text) == text


def test_a_pan_split_or_spelled_next_to_the_word_is_masked():
    pan = hidden("pan")
    assert mask_ids("My PAN is ABCDP 1234 F.") == f"My PAN is {pan}."
    assert mask_ids("My PAN is abcdp-1234-f.") == f"My PAN is {pan}."
    assert mask_ids("My PAN is A B C D P one two three four F.") == f"My PAN is {pan}."
    assert mask_ids("My PAN is A B C D P 1 2 3 4 F.") == f"My PAN is {pan}."
    assert mask_ids("My PAN is ABCDP 1 2 3 4 F.") == f"My PAN is {pan}."
    assert mask_ids("ABCDP 1234 F is my PAN.") == f"{pan} is my PAN."
    assert mask_ids("ABCDP 1 2 3 4 F is my PAN.") == f"{pan} is my PAN."
    assert scrub("My PAN is ABCDP 1234 F.").text == "My PAN is [PAN]."
    # No label: an unlabeled letter group is not a PAN. A GSTIN stays whole beside a real one.
    assert mask_ids("ABCDP 1 2 3 4 F.") == "ABCDP 1 2 3 4 F."
    assert mask_ids("A B C D P one two three four F.") == "A B C D P one two three four F."
    assert mask_ids(f"GSTIN {GSTIN}, PAN AAAPL1234C") == f"GSTIN {GSTIN}, PAN {pan}"
    assert mask_ids(f"GSTIN {GSTIN}") == f"GSTIN {GSTIN}"
    assert mask_ids("PAN ABCDP 1234 F, not ABCDP 2345 F.") == f"PAN {pan}, not {pan}."
    assert mask_ids("ABCDP 1234 F, not ABCDP 2345 F.") == "ABCDP 1234 F, not ABCDP 2345 F."
    assert mask_ids("PAN ABCDP1234 F.") == f"PAN {pan}."
    assert mask_ids("PAN ABCDP 1234F.") == f"PAN {pan}."
    assert mask_ids("PAN ABCDP 12 34 F.") == f"PAN {pan}."
    assert mask_ids("ABCDP1234 F.") == "ABCDP1234 F."
    assert mask_ids("ABCDP 1234F.") == "ABCDP 1234F."
    assert mask_ids("ABCDP 12 34 F.") == "ABCDP 12 34 F."


def test_one_checksum_decides_a_labeled_aadhaar_and_a_spoken_mobile():
    number = "91876543210" + check_digit("91876543210")  # 91[6-9], Verhoeff-valid, same fixture both ways
    grouped = f"{number[:2]} {number[2:7]} {number[7:]}"
    assert scrub(grouped).text == grouped  # unlabeled mobile shape stays
    assert mask_ids(f"call {grouped} please") == f"call {grouped} please"
    assert mask_ids(f"my aadhaar is {grouped}.") == f"my aadhaar is {hidden('aadhaar')}."
    words = " ".join("zero one two three four five six seven eight nine".split()[int(d)] for d in number)
    spoken = f"Mobile plus {words}"
    assert numerals(spoken) == f"Mobile plus {number}"
    assert not scrub(numerals(spoken)).blocked
    assert mask_ids(spoken) == spoken
    assert mask_ids(f"My Aadhaar no. {grouped}.") == f"My Aadhaar no. {hidden('aadhaar')}."
    assert mask_ids(f"My Aadhaar No. {grouped}.") == f"My Aadhaar No. {hidden('aadhaar')}."
    assert mask_ids(f"{grouped} is my Aadhaar.") == f"{hidden('aadhaar')} is my Aadhaar."
    assert mask_ids(f"My Aadhaar is ready. Call {grouped}.") == f"My Aadhaar is ready. Call {grouped}."
    assert mask_ids(f"Mobile {grouped}, Aadhaar {G(A)}") == f"Mobile {grouped}, Aadhaar {hidden('aadhaar')}"
    other = G(A)
    beside = f"My Aadhaar is {other}; mobile plus {words}"
    assert mask_ids(beside) == f"My Aadhaar is {hidden('aadhaar')}; mobile plus {words}"


def test_masking_one_id_leaves_the_rest_of_the_message_unchanged():
    names = "zero one two three four five six seven eight nine".split()
    words = " ".join(names[int(d)] for d in A)
    pin = "४२१३०१"
    text = (
        f"aadhaar {words}. mobile nine eight seven six five four three two one zero, "
        f"otp four eight two one nine three, ek do teen, pin {pin}"
    )
    assert mask_ids(text) == (
        f"aadhaar {hidden('aadhaar')}. mobile nine eight seven six five four three two one zero, "
        f"otp four eight two one nine three, ek do teen, pin {pin}"
    )
    assert mask_ids(f"aadhaar {A} pin {pin}") == f"aadhaar {hidden('aadhaar')} pin {pin}"
    code = "four eight two one nine three"
    assert mask_ids(f"{words}. {code}.") == f"{hidden('aadhaar')}. {code}."


def test_a_repeated_number_token_keeps_a_span_per_character():
    pan = hidden("pan")
    mixed = "Say double 12. My PAN is A B C D P one two three four F. Thanks."
    norm, norm_at = _normalize_mapped(mixed)
    spoken, spoken_at = _numerals_mapped(norm)
    assert len(norm) == len(norm_at) and len(spoken) == len(spoken_at)
    assert numerals("double 12") == "1212"
    assert mask_ids("My PAN is ABCDP double 12 F.") == f"My PAN is {pan}."
    assert mask_ids(mixed) == f"Say double 12. My PAN is {pan}. Thanks."
