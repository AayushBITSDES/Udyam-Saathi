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
# Spoken digits ("nine eight seven…", "ek do teen…", "नौ आठ सात…") become digits before masking.
DIGIT_WORDS = {
    **dict.fromkeys(("zero", "shunya", "sunya", "शून्य", "ज़ीरो", "जीरो"), "0"),
    **dict.fromkeys(("one", "ek", "एक"), "1"), **dict.fromkeys(("two", "do", "दो"), "2"),
    **dict.fromkeys(("three", "teen", "tin", "तीन"), "3"),
    **dict.fromkeys(("four", "char", "chaar", "चार"), "4"),
    **dict.fromkeys(("five", "paanch", "panch", "पांच", "पाँच"), "5"),
    **dict.fromkeys(("six", "chhe", "chhah", "chah", "छह", "छः", "छे"), "6"),
    **dict.fromkeys(("seven", "saat", "sat", "सात"), "7"),
    **dict.fromkeys(("eight", "aath", "ath", "आठ"), "8"),
    **dict.fromkeys(("nine", "nau", "नौ"), "9"),
}
_WORD = "|".join(sorted(map(re.escape, DIGIT_WORDS), key=len, reverse=True))
_LETTER = r"[\w\u0900-\u097f]"
_TOKEN = rf"(?:(?<!{_LETTER})(?:(?:double|triple|डबल|ट्रिपल)\s+)?(?:{_WORD})(?!{_LETTER})|\d+)"
SPOKEN_RUN = re.compile(rf"{_TOKEN}(?:[\s,.-]+{_TOKEN}){{2,}}", re.I)
SPOKEN_TOKEN = re.compile(_TOKEN, re.I)
# Rupee amounts written with Indian or Western commas ("10,00,00,000", "1,500,000") are not IDs.
# Only up to 11 digits (₹1,000 crore) and only next to a money word, so comma-typed IDs stay masked.
COMMA_AMOUNT = re.compile(r"\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+")
AMOUNT_CONTEXT = re.compile(
    r"₹|\brs\.?|rupe\w*|rupay\w*|turnover|investment|lakh|crore|karod|रु|रुपय\w*|रुपए|लाख|करोड़|निवेश|टर्नओवर",
    re.I,
)


def spoken_digits(text: str) -> str:
    def convert(run: re.Match) -> str:
        tokens = SPOKEN_TOKEN.findall(run[0])
        if all(token.isdecimal() for token in tokens):
            return run[0]
        out = []
        for token in tokens:
            if token.isdecimal():
                out.append(token)
                continue
            *repeat, word = token.split()
            times = {"double": 2, "डबल": 2, "triple": 3, "ट्रिपल": 3}.get(repeat[0].lower(), 1) if repeat else 1
            out.append(DIGIT_WORDS[word.lower()] * times)
        return " ".join(out)

    return SPOKEN_RUN.sub(convert, text)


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
    text = spoken_digits(text)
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
            if (
                9 <= length <= 11 and COMMA_AMOUNT.fullmatch(value)
                and AMOUNT_CONTEXT.search(text[max(0, match.start() - 30):match.end() + 30])
            ):
                return value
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
