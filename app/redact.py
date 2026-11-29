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
PAN_ANY_DIGITS = r"[A-Z]{5}\d{4}[A-Z]"
# Common OCR and typed separators, including invisible marks and a line wrap.
NUMBER_GAPS = r"[\s\-\u00ad\u200b-\u200f\u2010-\u2015\u202a-\u202e\u2060-\u2069\ufeff]"
# Between digit groups: any run of spaces/invisible marks; one . / _ : with optional spaces around it, before
# a digit; or a comma touching digits ("1,50,000", "1234 / 5678 / 9012" stay one number; "50000, 300000" and
# "482913. Valid" split).
GAP = rf"(?:{NUMBER_GAPS}*+[./_:]{NUMBER_GAPS}*+(?=\d)|{NUMBER_GAPS}++|,(?=\d))"
PAN_GAP = rf"(?:{NUMBER_GAPS}|[./_:]){{0,3}}"
# "15 March 2024 se", "Since April 2023 a small shop": a month word + 4-digit year followed by an ordinary word,
# not a lone letter that completes a PAN-like shape ("march 2024 f").
_NOT_MONTH_YEAR = rf"(?!(?i:march|april){PAN_GAP}(?:19|20)\d\d\s+(?:[a-z]{{2,}}|a\s+[a-z]))"
NUMBERS_OR_PAN = re.compile(
    # PAN written solid (even glued to letters), or spaced out as its own word in any case. A five-letter
    # month and a year ("March 2024 se", "April 2023 a") is not a PAN.
    rf"(?P<pan>(?i:[A-Z]{{5}}\d{{4}}[A-Z])"
    rf"|(?<![A-Za-z])[A-Z]{{5}}{PAN_GAP}\d{{4}}{PAN_GAP}[A-Z](?![A-Za-z])"  # capitals: always a PAN
    rf"|(?<![A-Za-z]){_NOT_MONTH_YEAR}(?i:[A-Z]{{5}}{PAN_GAP}\d{{4}}{PAN_GAP}[A-Z])(?![A-Za-z])"
    rf"|(?<![A-Za-z]){_NOT_MONTH_YEAR}(?i:[A-Z]{{5}}{PAN_GAP}\d{{4}}[A-Z]))"  # "abcdp 1234fhai": glued tail
    rf"|(?P<number>\d++(?:{GAP}\d++)*)"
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
_LETTER = r"[\w\u0900-\u0963\u0966-\u097f]"  # Devanagari minus the danda
_TOKEN = rf"(?:(?<!{_LETTER})(?:(?:double|triple|डबल|ट्रिपल)\s+)?(?:{_WORD})(?!{_LETTER})|\d+)"
_FILLER = r"(?:then|phir|fir|aur|and|फिर|और)"
_SEP = rf"(?:[\s,.-]+(?:{_FILLER}[\s,.-]+)?)"
SPOKEN_RUN = re.compile(rf"{_TOKEN}(?:{_SEP}{_TOKEN}){{2,}}", re.I)
FILLER_WORD = re.compile(rf"(?<!{_LETTER}){_FILLER}(?!{_LETTER})", re.I)
SPOKEN_TOKEN = re.compile(_TOKEN, re.I)
# Rupee amounts written with Indian or Western commas ("10,00,00,000", "1,500,000") are not IDs.
# Only up to 11 digits (₹1,000 crore) and only next to a money word, so comma-typed IDs stay masked.
COMMA_AMOUNT = re.compile(r"\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+")
AMOUNT_CONTEXT = re.compile(
    r"₹|\brs\.?|rupe\w*|rupay\w*|turnover|investment|lakh|crore|karod|रु|रुपय\w*|रुपए|लाख|करोड़|निवेश|टर्नओवर",
    re.I,
)
_SUBCLAUSE_BREAK = re.compile(
    r"\d|[,;!?।()\n]|(?<!\brs)\.(?=\s|$)|\b(?:and|or|but|aur|phir|fir|ya)\b|और|या|फिर",
    re.I,
)
_AMOUNT_LABEL = re.compile(r"₹|turnover|investment|निवेश|टर्नओवर", re.I)
_LABEL_BEFORE_NUM = re.compile(r"\s*(?:is|was|of|are|hai|हैं|है|का|की|के|:|=)?\s*\d", re.I)


def amount_describes(text: str, start: int, end: int) -> bool:
    """True if a nearby money word in the same sub-clause describes this number, not another."""
    before = _SUBCLAUSE_BREAK.split(text[max(0, start - 30):start])[-1]
    if AMOUNT_CONTEXT.search(before):
        return True
    after_window = text[end:min(len(text), end + 30)]
    after = _SUBCLAUSE_BREAK.split(after_window)[0]
    match = AMOUNT_CONTEXT.search(after)
    if not match:
        return False
    # "482913 turnover 50000": a label followed by another number describes that number, not the preceding one.
    if _AMOUNT_LABEL.fullmatch(match[0]) and _LABEL_BEFORE_NUM.match(after_window, len(after)):
        return False
    return True


def spoken_digits(text: str) -> str:
    def convert(run: re.Match) -> str:
        tokens = SPOKEN_TOKEN.findall(run[0])
        if all(token.isdecimal() for token in tokens) and not FILLER_WORD.search(run[0]):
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
# A sentence that names an ID hides every number after the name, however it is spaced or spelled.
ID_WORDS = {
    "bank_account": re.compile(r"(?<![A-Za-z])(?:account|acct|a/c|khata|khaata)(?![A-Za-z])|खाता|अकाउंट", re.I),
    "aadhaar": re.compile(r"(?<![A-Za-z])aadh?aa?r(?![A-Za-z])|आधार", re.I),
    "vid": re.compile(r"(?<![A-Za-z])vid(?![A-Za-z])|virtual id", re.I),
    "pan": re.compile(r"(?<![A-Za-z])pan(?![A-Za-z])|पैन", re.I),
    "otp": OTP_WORD,
}
CLAUSE_END = re.compile(r"[!?।;\n]|\.(?=\s|$)")
# A date only when it stands alone: no digits glued on by a separator ("12-34-5678-9012" is an ID).
# A sentence end like "15/03/2024. 2 women" still counts as a date.
DATE = re.compile(
    r"(?<![\d/.\-])\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})(?!\d|[/\-_:,]\s*\d|\.\d|[^\S\n]+\d)"
)
GLUE = re.compile(rf"{NUMBER_GAPS}|[/.\-_:,]")


def glued_before(text: str, start: int) -> bool:
    """True if a digit sits before start with only separators between.

    Uncapped but linear overall: each separator run is walked only by the date right after it."""
    for i in range(start - 1, -1, -1):
        if text[i].isdecimal():
            return True
        if not GLUE.fullmatch(text[i]):
            return False
    return False


# After a labelled ID: any mix of gaps and , . / _ : between digit groups on the next line ("7890, 1234").
WRAPPED_DIGITS = re.compile(rf"[^\S\n]*\n\s*\d++(?:(?:{NUMBER_GAPS}|[,./_:])++\d++)*")
NEXT_LINE_NUMBER = re.compile(r"[^\S\n]*\n\s*(\d[\d\s,./-]*)")
DATE_WORD = re.compile(r"\bdate\b|tarikh|taareekh|तारीख|dinank|दिनांक|commencement|started|shuru|शुरू", re.I)


def date_matches(text: str):
    """Dates with no digits glued on either side ("9012 3456 12/34/5678" is an ID, not a date).

    A date followed by a new line that starts with a number ("…15/03/2024\n2 workers") stays a date
    only when a date word comes just before it; otherwise it may be an ID wrapped onto two lines."""
    for match in DATE.finditer(text):
        if glued_before(text, match.start()):
            continue
        following = NEXT_LINE_NUMBER.match(text, match.end())
        if following and (
            sum(c.isdecimal() for c in following[1]) >= 4  # a long run on the next line: likely a wrapped ID
            or not DATE_WORD.search(text, max(0, match.start() - 40), match.start())
        ):
            continue
        yield match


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


def compact_find(text: str, pattern: str, *, letters: bool = False, start: int = 0):
    """Find pattern in text with separators removed; yield (start, end) spans of the original text."""
    keep = [(i, str(unicodedata.decimal(c)) if c.isdecimal() else c.upper())
            for i, c in enumerate(text) if i >= start and (c.isdecimal() or (letters and c.isascii() and c.isalpha()))]
    joined = "".join(c for _, c in keep)
    for match in re.finditer(pattern, joined):
        yield keep[match.start()][0], keep[match.end() - 1][0] + 1


def clause_spans(text: str, otp_expected: bool):
    """Spans to hide because the sentence names an ID or OTP, or an OTP is due."""
    ends = [m.end() for m in CLAUSE_END.finditer(text)] + [len(text)]
    # Drop empty sentences (a "." then a line break) so neighbours are real sentences.
    bounds = [(a, b) for a, b in zip([0, *ends[:-1]], ends) if re.sub(r"[\s\W_]", "", text[a:b])]
    for index, (start, end) in enumerate(bounds):
        clause = text[start:end]
        digits = [i for i, c in enumerate(clause) if c.isdecimal()]
        in_date = {i for m in date_matches(clause) for i in range(m.start(), m.end())}
        for kind, word in ID_WORDS.items():
            label = word.search(clause)
            if not label:
                continue
            if kind == "pan":
                for a, b in compact_find(clause, PAN_ANY_DIGITS, letters=True, start=label.end()):
                    yield start + a, start + b, kind
                continue
            after = [i for i in digits if i >= label.end()]
            need = 4 if kind == "otp" else 6
            if len(after) < need and kind == "otp":
                after = digits  # "८३१०६४ मेरा ओटीपी है": the OTP can come before the word.
            if len(after) >= need:
                end_at = start + after[-1] + 1
                if kind != "otp" and (wrapped := WRAPPED_DIGITS.match(text, end_at)):
                    end_at = wrapped.end()  # The ID continues on the next line.
                yield start + after[0], end_at, kind
        loose = [i for i in digits if i not in in_date]  # Skip only the date itself, not the whole sentence.
        if otp_expected and 4 <= len(loose) <= 8:
            if not amount_describes(text, start + loose[0], start + loose[-1] + 1):
                yield start + loose[0], start + loose[-1] + 1, "otp"
        # "My OTP is.\n482913": a sentence that is only a number, next to a sentence naming the OTP.
        bare = not re.sub(r"[\d\s\W_]", "", clause)
        nearby = [text[a:b] for a, b in bounds[max(0, index - 1):index + 2] if (a, b) != (start, end)]
        if bare and 4 <= len(digits) <= 8 and any(OTP_WORD.search(other) for other in nearby):
            yield start + digits[0], start + digits[-1] + 1, "otp"


# A mobile number is a form answer, not a secret: keep a 10-digit Indian mobile (6–9 first) visible
# when its sentence says mobile/phone and names no ID.
MOBILE_WORD = re.compile(r"mobile|phone|whatsapp|मोबाइल|फ़ोन|फोन", re.I)


def is_mobile(text: str, start: int, value: str) -> bool:
    digits = decimal_digits(value)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        return False
    before = CLAUSE_END.split(text[max(0, start - 60):start])[-1]
    return bool(MOBILE_WORD.search(before)) and not any(word.search(before) for word in ID_WORDS.values())


def hidden(kind: str) -> str:
    destination = "the portal OTP box" if kind == "otp" else "the secure box"
    return f"[{LABELS[kind]} HIDDEN – ask the owner to type it in {destination}]"


def redact(text: str, *, otp_expected: bool = False) -> tuple[str, set[str]]:
    found: set[str] = set()
    text = spoken_digits(text.replace("\x00", ""))  # \x00 is reserved for the date placeholder below.
    spans = [(start, end, "aadhaar") for start, end, _ in aadhaar_matches(text)]
    spans += list(clause_spans(text, otp_expected))

    def replace(match: re.Match) -> str:
        value = match.group()
        if match.lastgroup == "pan":
            kind = "pan"
        else:
            length = len(decimal_digits(value))
            if (
                9 <= length <= 11 and COMMA_AMOUNT.fullmatch(value)
                and amount_describes(text, match.start(), match.end())
            ):
                return value
            if is_mobile(text, match.start(), value):
                return value
            if length == 16:
                kind = "vid"
            elif length >= 9:
                kind = "bank_account"
            elif length == 6 and otp_expected and not amount_describes(text, match.start(), match.end()):
                # While an OTP is due, a bare 6-digit number is treated as one. Sentences naming the OTP are
                # handled by clause_spans.
                kind = "otp"
            else:
                return value
        found.add(kind)
        return hidden(kind)

    # Mask Aadhaar and labelled spans first so punctuation and adjacent digits cannot expose a fragment.
    merged: list[list] = []
    for start, end, kind in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(end, merged[-1][1])
        else:
            merged.append([start, end, kind])
    pieces, previous = [], 0
    for start, end, kind in merged:
        found.add(kind)
        pieces.extend([text[previous:start], hidden(kind)])
        previous = end
    text = "".join([*pieces, text[previous:]])
    # Keep dates whole so "15/03/2024. 2 women" is not joined into one long number.
    dates, pieces, previous = [], [], 0
    for match in date_matches(text):
        dates.append(match[0])
        pieces.extend([text[previous:match.start()], "\x00"])
        previous = match.end()
    text = "".join([*pieces, text[previous:]])
    text = NUMBERS_OR_PAN.sub(replace, text)
    return re.sub("\x00", lambda _: dates.pop(0), text), found
