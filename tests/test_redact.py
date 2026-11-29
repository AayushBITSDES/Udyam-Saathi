import pytest

from app.agent import plain_yes
from app.redact import redact
from app.session import Session


@pytest.mark.parametrize(
    "text, otp_expected, secret",
    [
        ("OTP 48 29 13 30 seconds", True, "48 29 13"),
        ("ओ टी पी चार आठ दो, फिर नौ एक तीन", False, "नौ"),
        ("Account number: 9876, 5432, 10", False, "5432"),
        ("Turnover 3 lakh, account 9,87,65,43,210", False, "43,210"),
        ("PAN A B C D P one two three four F", False, "A B C D P"),
        ("aadhaar 2345 then 6789 then 0124", False, "6789"),
        ("Address: 12 MG Road | PAN ABCDP१२३४F", False, "१२३४"),
        ("८३१०६४ मेरा ओटीपी है", False, "८३१०६४"),
        ("12-34-5678-9012-3456", False, "9012"),
        ("12/34/5678 9012 3456", False, "9012"),
        ("9012 3456 12/34/5678", False, "5678"),
        ("1234 5678 12/34/5678", False, "5678"),
        ("12345 67/89/0123", False, "0123"),
        ("mera abcde 1234 f hai", False, "abcde"),
        ("idABCDE1234Fok", False, "ABCDE1234F"),
        ("MARCH 1234 F", False, "MARCH"),
        ("March 1234 F", False, "March 1234"),
        ("abcdp 1234fhai", False, "abcdp"),
        ("Here is 482,913", True, "482,913"),
        ("12/34/5678\n9012 3456 78", False, "9012"),
        ("account from 12/34/5678\n9012 3456", False, "9012"),
        ("start date 12/34/5678\n9012 3456", False, "9012"),
        ("account 12/34/5678\n9012\u200b3456_7890:1234\u20131111", False, "1111"),
        ("account 123456\n7890, 1234", False, "1234"),
        ("account 123456\n7890..1234", False, "1234"),
        ("1234 5678 /12/34/5678", False, "5678 /"),
        ("1234 5678 -12-34-5678", False, "-12-34"),
        ("1234 5678" + " " * 20 + "\u200b" * 5 + "12/34/5678", False, "12/34"),
        ("My OTP is.\n482913", False, "482913"),
        ("482913. That is the OTP", False, "482913"),
        ("date 15/03/2024, otp 4829 13", True, "4829"),
        ("march 2024 f", False, "march 2024 f"),
        ("March 2024 a", False, "March 2024 a"),
        ("The code is 482913 and turnover is 50000", True, "482913"),
        ("turnover is 50000 and the code is 482913", True, "482913"),
        ("The code is 482913 turnover 50000", True, "482913"),
    ],
)
def test_review_leaks_are_masked(text, otp_expected, secret):
    masked, found = redact(text, otp_expected=otp_expected)
    assert found and secret not in masked


def test_otp_masked_while_same_sentence_turnover_stays_visible():
    masked, found = redact("The code is 482913 and turnover is 500000", otp_expected=True)
    assert found == {"otp"}
    assert "482913" not in masked and "500000" in masked


@pytest.mark.parametrize(
    "text, otp_expected",
    [
        ("OTP done. PIN 421301", False),
        ("Started 15/03/2024. 2 women", False),
        ("turnover 3,00,000", True),
        ("Rs. 500000", True),
        ("teen lakh", False),
        ("2 male 3 female", True),
        ("shop number 12, Kalyan 421301", False),
        ("15 March 2024 se", False),
        ("15 March 2024 se shuru kiya.", False),
        ("Start date 15/03/2024\n2 workers", False),
        ("Since April 2023 a small shop", False),
    ],
)
def test_ordinary_answers_stay_visible(text, otp_expected):
    assert redact(text, otp_expected=otp_expected) == (text, set())


def test_vault_value_is_masked_however_it_is_punctuated():
    session = Session()
    session.store_vault("bank_account", "9876543210")
    session.store_vault("pan", "ABCDP1234F")
    masked = session.mask_vault("Account 9876, 5432, 10 and pan abcdp 1234 f")
    assert "5432" not in masked and "abcdp" not in masked


@pytest.mark.parametrize(
    "text, ok",
    [
        ("Yes, Sunita Mehta.", False), ("हाँ, मेरा नाम सुनीता मेहता है।", False), ("Yes, I work alone.", False),
        ("Everything is correct.", True), ("सब सही है।", True), ("हाँजी", True), ("haan sahi hai", True),
        ("Yes, no changes", True), ("That's correct", True),
    ],
)
def test_plain_yes(text, ok):
    assert plain_yes(text) is ok


def test_redact_is_fast_on_many_dates():
    import time
    text = "12/03/2024 x " * 3000 + " " * 20000 + "12/03/2024"
    began = time.perf_counter()
    redact(text)
    assert time.perf_counter() - began < 1


@pytest.mark.parametrize("text", [
    "mera mobile 9876543210 hai",
    "mobile number 98765 43210",
    "phone +91 98765 43210",
    "मोबाइल 09876543210, email a@b.com",
])
def test_labelled_mobile_stays_visible(text):
    out, found = redact(text)
    assert "HIDDEN" not in out and not found


@pytest.mark.parametrize("text", [
    "mobile 1234567890",            # not a mobile shape
    "mobile aur account 9876543210",
    "account 9876543210",
    "9876543210",                   # no mobile word: still masked
])
def test_unlabelled_or_account_ten_digits_masked(text):
    out, found = redact(text)
    assert "HIDDEN" in out
