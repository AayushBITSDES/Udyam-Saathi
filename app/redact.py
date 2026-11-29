"""Mask IDs before owner text is shown in chat or sent to the model."""

import re
import unicodedata

LABELS = {
    "aadhaar": "AADHAAR",
    "vid": "VID",
    "pan": "PAN",
    "bank_account": "BANK ACCOUNT",
    "otp": "OTP",
}
# Verhoeff tables and checksum are from Bizki's ID scrubber.
_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6), (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4), (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2), (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)

def is_aadhaar(digits: str) -> bool:
    if len(digits) != 12 or not digits.isascii() or not digits.isdecimal() or digits[0] in "01":
        return False
    checksum = 0
    for i, digit in enumerate(reversed(digits)):
        checksum = _D[checksum][_P[i % 8][int(digit)]]
    return checksum == 0


PAN = r"[A-Z]{5}[0-9]{4}[A-Z]"
# Common OCR and typed separators, including invisible marks and a line wrap.
NUMBER_GAPS = r"[\s\-\u00ad\u200b-\u200f\u2010-\u2015\u202a-\u202e\u2060-\u2069\ufeff]"
# Between digit groups: any run of spaces/invisible marks; one . / _ : with optional spaces around it, before
# a digit; or a comma touching digits ("1,50,000", "1234 / 5678 / 9012" stay one number; "50000, 300000" and
# "482913. Valid" split).
GAP = rf"(?:{NUMBER_GAPS}*+[./_:]{NUMBER_GAPS}*+(?=\d)|{NUMBER_GAPS}++|,(?=\d))"
PAN_GAP = rf"(?:{NUMBER_GAPS}|[./_:]){{0,3}}"
NUMBERS_OR_PAN = re.compile(
    rf"(?P<pan>(?ai:[A-Z]{{5}}{PAN_GAP}[0-9]{{4}}{PAN_GAP}[A-Z]))|(?P<number>\d++(?:{GAP}\d++)*)"
)
# Bizki's pattern looks at digit groups inside a run, including IDs wrapped by OCR.
ID_RUN = re.compile(
    r"\d++(?:(?:(?:[^\w\n]|_){1,3}"
    r"|(?:[^\w\n]|_)*+\n(?:[^\w\n]|_)*+"
    r"|(?:[^\w\r\n]|_)*+\r(?:[^\w\r\n]|_)*+)\d++)*"
)
DIGIT_GROUP = re.compile(r"\d+")
OTP_WORD = re.compile(r"(?<![A-Za-z])otp(?![A-Za-z])|ओटीपी|ओ\s*टी\s*पी", re.I)


def decimal_digits(text: str) -> str:
    return "".join(str(unicodedata.decimal(char)) for char in text if char.isdecimal())


def aadhaar_matches(text: str):
    for run in ID_RUN.finditer(text):
        groups = list(DIGIT_GROUP.finditer(text, run.start(), run.end()))
        for first in range(len(groups)):
            digits = ""
            for index in range(first, len(groups)):
                group = groups[index]
                digits += decimal_digits(group[0])
                if len(digits) >= 12:
                    if is_aadhaar(digits) and text[groups[first].start():group.end()].count("\n") <= 1:
                        yield groups[first].start(), group.end(), digits
                    break


def hidden(kind: str) -> str:
    destination = "the portal OTP box" if kind == "otp" else "the secure box"
    return f"[{LABELS[kind]} HIDDEN – ask the owner to type it in {destination}]"


def redact(text: str, *, otp_expected: bool = False) -> tuple[str, set[str]]:
    found: set[str] = set()
    aadhaar_spans: list[tuple[int, int]] = []
    for start, end, _ in aadhaar_matches(text):
        if aadhaar_spans and start <= aadhaar_spans[-1][1]:
            aadhaar_spans[-1] = (aadhaar_spans[-1][0], max(end, aadhaar_spans[-1][1]))
        else:
            aadhaar_spans.append((start, end))

    def replace(match: re.Match) -> str:
        value = match.group()
        if match.lastgroup == "pan":
            kind = "pan"
        else:
            length = len(decimal_digits(value))
            if length == 16:
                kind = "vid"
            elif length >= 9:
                kind = "bank_account"
            elif (length == 6 or any(len(decimal_digits(g)) == 6 for g in DIGIT_GROUP.findall(value))) and (
                otp_expected or OTP_WORD.search(text[max(0, match.start() - 24):match.end() + 24])
            ):
                # A 6-digit group next to the OTP word hides the whole run, even if it merged with other digits.
                kind = "otp"
            else:
                return value
        found.add(kind)
        return hidden(kind)

    # Mask whole Aadhaar spans first so punctuation and adjacent digits cannot expose a fragment.
    if aadhaar_spans:
        found.add("aadhaar")
        pieces = []
        previous = 0
        for start, end in aadhaar_spans:
            pieces.extend([text[previous:start], hidden("aadhaar")])
            previous = end
        text = "".join([*pieces, text[previous:]])
    return NUMBERS_OR_PAN.sub(replace, text), found
