"""Mask an Aadhaar number, VID or PAN the owner types or says in chat, before the model sees it.

Ported from the bizki-app scrub and numwords modules. Threat model: an owner shares their own ID by
habit, in any common form: odd separators, small digit groups, a line break, hidden characters,
digits from any script, OCR-style O/I/l for 0/1, or digit words ("two three four ..." in English,
Hinglish, Hindi, Marathi, Gujarati or Punjabi). A 12-digit run is an Aadhaar only when its Verhoeff
check digit holds, and a 16-digit run is a VID the same way, so ordinary numbers (mobile, PIN, dates,
amounts) stay as written. A GSTIN is public and stays. OTPs and bank account numbers are not
recognised here: the prompt sends those to their own boxes. No logging, no I/O.
"""

import re
import unicodedata
from dataclasses import dataclass
from itertools import pairwise

from app.sarvam import _verhoeff
from app.session import hidden

# Zero-width, bidi and soft-hyphen characters that can hide a number between digits.
_HIDDEN_CHARS = "".join(
    map(chr, [0xAD, *range(0x200B, 0x2010), *range(0x202A, 0x202F), *range(0x2060, 0x206A), 0xFEFF])
)
_HIDDEN = re.compile(r"(?<=[\d ])[" + re.escape(_HIDDEN_CHARS) + "]+")
# An ID run may cross one line break ("2345 6789" / "0124"): separator characters around one \n, or
# around a lone \r, count as one separator. Each branch has one way to match (possessive), so a long
# run of separators is read in linear time.
_ID_RUN = re.compile(
    r"\d++(?:(?:(?:[^\w\n]|_){1,3}"  # on one line
    r"|(?:[^\w\n]|_)*+\n(?:[^\w\n]|_)*+"  # around one \n (\r\n included)
    r"|(?:[^\w\r\n]|_)*+\r(?:[^\w\n]|_)*+"  # no \n: from the first lone \r
    r")\d++)*"
)
_GROUP = re.compile(r"\d+")
# A token of only digits and O/o/I/l, with a digit in it, is also read as digits ("2345 6789 O124").
# "PO", "Hello" and "INV1234" stay as they are.
_OCR = re.compile(r"(?<!\w)(?=[OoIl]*\d)[\dOoIl]++(?!\w)")
_OCR_DIGITS = str.maketrans("OoIl", "0011")
# Letters and digits bound a PAN, not \b: "_" is a word character, so "pan_ABCDE1234F" hid one from \b.
# A GSTIN embeds a PAN (chars 3-12); the digits around it keep this pattern out.
_PAN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])")
# "91 98765 43210" and "+919876543210" are how a mobile with the country code is written. A 12-digit
# Aadhaar written in one of these shapes and starting 91[6-9] would stay; any other shape is checked.
_PHONE_SHAPES = ([2, 10], [2, 5, 5], [2, 3, 3, 4], [2, 4, 3, 3])
AADHAAR, PAN = "[AADHAAR]", "[PAN]"


@dataclass(frozen=True)
class Scrubbed:
    text: str  # [AADHAAR] and [PAN] where a pattern matched; other text normalised
    pan: bool  # a PAN was found
    blocked: bool  # an Aadhaar number or VID was found


def _normalize(text: str) -> str:
    """Any-script, superscript and circled digits -> ASCII; marks on digits dropped ("2️⃣" -> "2");
    odd spaces -> " "; dashes -> "-"; hidden characters between digits dropped."""
    out: list[str] = []
    for c in text:
        cat = unicodedata.category(c)
        if c.isdigit():
            out.append(str(unicodedata.digit(c)))
        elif cat in ("Mn", "Me") and out and out[-1].isdigit():
            continue
        elif cat == "Zs":
            out.append(" ")
        elif cat == "Pd" or c == chr(0x2212):
            out.append("-")
        else:
            out.append(c)
    return _HIDDEN.sub("", "".join(out))


def _is_id(t: str, groups: list[re.Match], digits: str) -> bool:
    sizes = [len(g[0]) for g in groups]
    seps = [t[a.end() : b.start()] for a, b in pairwise(groups)]
    if sum(s.count("\n") for s in seps) > 1:  # one wrap only: a column of numbers is not one ID
        return False
    if len(digits) == 16:  # VID: its last digit is a Verhoeff check digit (UIDAI circular 1/2018)
        return _verhoeff(digits)  # a 16-digit bank account number usually fails
    if len(digits) != 12:
        return False
    plus = t[: groups[0].start()].rstrip().endswith("+")
    if digits.startswith("91") and digits[2] in "6789" and (sizes in _PHONE_SHAPES or (plus and sizes == [12])):
        return False  # a mobile number with the country code
    return digits[0] in "23456789" and _verhoeff(digits)


def _digit_id_spans(t: str) -> list[tuple[int, int]]:
    """Every Aadhaar/VID-shaped window of whole digit groups inside each run, overlapping ones too:
    _id_spans masks their union, so no window can leave part of a neighbouring ID visible."""
    spans = []
    for run in _ID_RUN.finditer(t):
        groups = list(_GROUP.finditer(t, run.start(), run.end()))
        for i in range(len(groups)):
            digits = ""
            for j in range(i, len(groups)):
                digits += groups[j][0]
                if len(digits) > 16:
                    break
                if len(digits) in (12, 16) and _is_id(t, groups[i : j + 1], digits):
                    spans.append((groups[i].start(), groups[j].end()))
    return spans


def _id_spans(t: str) -> list[tuple[int, int]]:
    """Aadhaar/VID windows found in t or in t with OCR letters read as digits, overlaps merged.
    Both, because a letter at a run's edge ("2345 6789 0124O") would make a 13th digit."""
    spans: list[list[int]] = []
    ocr = _OCR.sub(lambda m: m[0].translate(_OCR_DIGITS), t)  # 1:1, so spans fit the original text
    for s, e in sorted(_digit_id_spans(t) + _digit_id_spans(ocr)):
        if spans and s <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], e)
        else:
            spans.append([s, e])
    return [(s, e) for s, e in spans]


def scrub(text: str) -> Scrubbed:
    """Aadhaar and VID (Verhoeff) to [AADHAAR], a PAN to [PAN]. A plain number stays."""
    t = _normalize(text)
    pan = bool(_PAN.search(t))
    t = _PAN.sub(PAN, t)
    spans = _id_spans(t)
    for s, e in reversed(spans):
        t = t[:s] + AADHAAR + t[e:]
    return Scrubbed(t, pan, bool(spans))


# ------------------------------------------------------------------------------------------------------------
# Spoken digits: speech-to-text writes "two three four ..." or "दो तीन चार ..." as words.

_ONES = {
    k.casefold(): v
    for k, v in {
        "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
        "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
        # Hinglish
        "shunya": "0", "shoonya": "0", "ek": "1", "do": "2", "teen": "3", "char": "4",
        "paanch": "5", "panch": "5", "chhe": "6", "saat": "7", "aath": "8", "nau": "9",
        # Hindi and Marathi
        "शून्य": "0", "सिफर": "0", "एक": "1", "दो": "2", "दोन": "2", "तीन": "3", "चार": "4",
        "पांच": "5", "पाँच": "5", "पाच": "5", "छह": "6", "छः": "6", "सहा": "6", "सात": "7",
        "आठ": "8", "नौ": "9", "नऊ": "9",
        # Gujarati
        "શૂન્ય": "0", "એક": "1", "બે": "2", "ત્રણ": "3", "ચાર": "4", "પાંચ": "5", "છ": "6",
        "સાત": "7", "આઠ": "8", "નવ": "9",
        # Punjabi
        "ਸਿਫਰ": "0", "ਇੱਕ": "1", "ਦੋ": "2", "ਤਿੰਨ": "3", "ਚਾਰ": "4", "ਪੰਜ": "5", "ਛੇ": "6",
        "ਸੱਤ": "7", "ਅੱਠ": "8", "ਨੌਂ": "9",
    }.items()
}
_MULTI = {k.casefold(): n for k, n in {"double": 2, "triple": 3, "डबल": 2, "ट्रिपल": 3}.items()}
MIN_DIGITS = 4  # shorter runs are ordinary speech ("do one thing", "ek do teen")
_PUNCT = ".,;:!?।॥\"'()[]{}/-"
_PAUSE = ",.;/-।"  # on a number word ("six, one sec") a pause, like a "-" token between words


def _bare(tok: str) -> str:
    return tok.strip(_PUNCT).casefold()


def _as_digit(word: str) -> str | None:
    if word in _ONES:
        return _ONES[word]
    return word if word.isdigit() else None


def _run(tokens: list[str], i: int) -> tuple[str, int, bool]:
    digits, n, words, j = "", 0, False, i
    while j < len(tokens):
        word = _bare(tokens[j])
        if digits and tokens[j - 1][-1] in _PAUSE:
            digits = digits.rstrip() + " "
        nxt = _bare(tokens[j + 1]) if j + 1 < len(tokens) else ""
        d_nxt = _as_digit(nxt)
        if word in _MULTI and d_nxt is not None:
            digits += d_nxt * _MULTI[word]
            n, words, j = n + 2, True, j + 2
        elif word in _ONES:
            digits += _ONES[word]
            n, words, j = n + 1, True, j + 1
        elif word.isdigit():
            digits += word
            n, j = n + 1, j + 1
        elif digits and d_nxt is not None and not any(c.isalnum() for c in word):
            # A pause between groups ("two three four - one two three") becomes a space: "234 123".
            # numerals() also tries the groups joined, for one Aadhaar the pauses split.
            digits = digits.rstrip() + " "
            n, j = n + 1, j + 1
        else:
            break
    return digits.rstrip(), n, words


def _left(text: str) -> int:
    """Digits scrub leaves in text: the fewer, the more of an ID it found."""
    return sum(c.isdigit() for c in scrub(text).text)


def numerals(text: str) -> str:
    """Spelled-out digit runs to numerals, so scrub can catch a spoken Aadhaar or VID."""
    tokens = text.split()
    if not tokens:
        return text
    out: list[str] = []
    i = 0
    while i < len(tokens):
        digits, n, words = _run(tokens, i)
        # Only collapse when a digit *word* is in the run: numeral groups ("91 98765 43210") stay as the
        # owner wrote them, since regrouping them 4-4-4 would look like an Aadhaar.
        if words and n and sum(c.isdigit() for c in digits) >= MIN_DIGITS:
            out.append(digits)
            i += n
        else:
            out.append(tokens[i])
            i += 1
    for k, part in enumerate(out):
        if " " in part:  # a run with pauses: keep the form, spaced or joined, that scrub catches more of
            spaced = " ".join(out)
            out[k] = part.replace(" ", "")
            if _left(" ".join(out)) >= _left(spaced):
                out[k] = part
    return " ".join(out)


def mask_ids(text: str) -> str:
    """Owner chat with any Aadhaar, VID or PAN, in digits or in words, replaced by a placeholder that
    sends the model to the secure box. Text with none comes back exactly as given."""
    first = scrub(text)
    spoken = scrub(numerals(first.text))
    if not (first.blocked or first.pan or spoken.blocked or spoken.pan):
        return text
    masked = spoken.text if spoken.blocked or spoken.pan else first.text
    return masked.replace(AADHAAR, hidden("aadhaar")).replace(PAN, hidden("pan"))
