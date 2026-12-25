"""Mask an Aadhaar number, VID or PAN the owner types or says in chat, before the model sees it.

Ported from the bizki-app scrub and numwords modules. Threat model: an owner shares their own ID by
habit, in any common form: odd separators, small digit groups, a line break, hidden characters,
digits from any script, OCR-style O/I/l for 0/1, or digit words ("two three four ..." in English,
Hinglish or any of the app's Indian languages, and English pairs like "twenty three"). A 12-digit run is an Aadhaar only when its Verhoeff
check digit holds, and a 16-digit run is a VID the same way, so ordinary numbers (mobile, PIN, dates,
amounts) stay as written. A GSTIN is public and stays. OTPs, bank account numbers and a mistyped or
half Aadhaar number have no pattern of their own: app/labelled.py finds those by the words beside them.
No logging, no I/O.
"""

import re
import unicodedata
from dataclasses import dataclass
from itertools import pairwise

from app.labelled import SplitNumber, labelled_spans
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
# Near the word PAN, separators may sit anywhere between the five letters, four digits and last
# letter ("ABCDP1234 F", "ABCDP 1234F", "ABCDP 12 34 F", "A B C D P 1 2 3 4 F"). The pieces are
# then checked as one compact PAN. An unlabeled group and a GSTIN stay.
_PAN_LABEL = re.compile(
    r"(?<![A-Za-z])(?:pan|permanent account (?:number|no))(?![A-Za-z])|पैन|பான்|పాన్|ಪ್ಯಾನ್|প্যান|പാൻ|പാന്‍|પાન|ਪੈਨ", re.IGNORECASE
)
_PAN_CANDIDATE = re.compile(
    r"(?<![A-Za-z0-9])[A-Za-z](?:[\s./-]*[A-Za-z]){4}[\s./-]*"
    r"[0-9](?:[\s./-]*[0-9]){3}[\s./-]*[A-Za-z](?![A-Za-z0-9])"
)
_PAN_SHAPE = re.compile(r"[A-Za-z]{5}[0-9]{4}[A-Za-z]")
# "… is my Aadhaar" names this number. "Mobile …, Aadhaar …" names the next one.
_ID_PREDICATE = re.compile(r"(?i)^[\s,:-]*is\s+(?:my|our|the|an|a)?\s*(?:aadhaar|aadhar|vid)\b")
# "91 98765 43210" and "+919876543210" are how a mobile with the country code is written. A 12-digit
# Aadhaar written in one of these shapes and starting 91[6-9] would stay, unless the owner calls it
# an Aadhaar or VID. "plus nine one …" is the spoken form of the same mobile.
_PHONE_SHAPES = ([2, 10], [2, 5, 5], [2, 3, 3, 4], [2, 4, 3, 3])
_ID_CUE = re.compile(r"(?i)(?<![A-Za-z])(?:aadhaar|aadhar|vid)(?![A-Za-z])|आधार")
_PHONE_CUE = re.compile(r"(?i)(?<![A-Za-z])(?:mobile|phone|plus)(?![A-Za-z])|मोबाइल")
# A sentence ends at ".", except the abbreviation "no." ("Aadhaar no. 2345…").
_BREAK = re.compile(r"(?i)(?<!no)\.|[;\n!?।]|\d")
AADHAAR, PAN = "[AADHAAR]", "[PAN]"


@dataclass(frozen=True)
class Scrubbed:
    text: str  # [AADHAAR] and [PAN] where a pattern matched; other text normalised
    pan: bool  # a PAN was found
    blocked: bool  # an Aadhaar number or VID was found


def _normalize_mapped(text: str) -> tuple[str, list[tuple[int, int]]]:
    """Same text as _normalize, plus the original span of each kept character."""
    chars: list[str] = []
    origins: list[tuple[int, int]] = []
    for i, c in enumerate(text):
        cat = unicodedata.category(c)
        if c.isdigit():
            chars.append(str(unicodedata.digit(c)))
            origins.append((i, i + 1))
        elif cat in ("Mn", "Me") and chars and chars[-1].isdigit():
            start, _ = origins[-1]
            origins[-1] = (start, i + 1)  # a mark on a digit ("2️⃣") belongs to that digit
        elif cat == "Zs":
            chars.append(" ")
            origins.append((i, i + 1))
        elif cat == "Pd" or c == chr(0x2212):
            chars.append("-")
            origins.append((i, i + 1))
        else:
            chars.append(c)
            origins.append((i, i + 1))
    raw = "".join(chars)
    kept: list[str] = []
    kept_at: list[tuple[int, int]] = []
    last = 0
    for match in _HIDDEN.finditer(raw):
        kept.append(raw[last:match.start()])
        kept_at.extend(origins[last:match.start()])
        if kept_at:  # a hidden character between digits stays inside the neighbouring span
            start, _ = kept_at[-1]
            kept_at[-1] = (start, origins[match.end() - 1][1])
        last = match.end()
    kept.append(raw[last:])
    kept_at.extend(origins[last:])
    return "".join(kept), kept_at


def _normalize(text: str) -> str:
    """Any-script, superscript and circled digits -> ASCII; marks on digits dropped ("2️⃣" -> "2");
    odd spaces -> " "; dashes -> "-"; hidden characters between digits dropped."""
    return _normalize_mapped(text)[0]


def _is_id(t: str, groups: list[re.Match], digits: str) -> bool:
    sizes = [len(g[0]) for g in groups]
    seps = [t[a.end() : b.start()] for a, b in pairwise(groups)]
    if sum(s.count("\n") for s in seps) > 1:  # one wrap only: a column of numbers is not one ID
        return False
    if len(digits) == 16:  # VID: its last digit is a Verhoeff check digit (UIDAI circular 1/2018)
        return _verhoeff(digits)  # a 16-digit bank account number usually fails
    if len(digits) != 12:
        return False
    cue = _cue_for(t, groups[0].start(), groups[-1].end())
    phone_shape = sizes in _PHONE_SHAPES or (cue == "phone" and sizes == [12])
    # Unlabeled, a 91[6-9] number in a mobile shape stays. The label has to sit on this number,
    # before it ("Aadhaar no.") or after it ("is my Aadhaar"), not in an earlier sentence.
    if digits.startswith("91") and digits[2] in "6789" and phone_shape and cue != "id":
        return False
    return digits[0] in "23456789" and _verhoeff(digits)


def _intro_before(t: str, start: int) -> str:
    """Words before the number, back to the previous number or a real sentence break."""
    prefix = t[:start]
    cut = 0
    for match in _BREAK.finditer(prefix):
        cut = match.end()
    return prefix[cut:]


def _intro_after(t: str, end: int) -> str:
    """The few words after the number, stopping at a sentence break ("… is my Aadhaar")."""
    rest = t[end:end + 32]
    stop = _BREAK.search(rest)
    return rest[:stop.start()] if stop else rest


def _nearest_cue(intro: str) -> str | None:
    """The last Aadhaar/VID or mobile label in `intro`. The nearer label wins."""
    found: tuple[int, str] | None = None
    for kind, pattern in (("id", _ID_CUE), ("phone", _PHONE_CUE)):
        for match in pattern.finditer(intro):
            if found is None or match.start() >= found[0]:
                found = (match.start(), kind)
    if intro.rstrip().endswith("+"):
        return "phone"
    return None if found is None else found[1]


def _cue_for(t: str, start: int, end: int) -> str | None:
    """The label before this number, unless the words right after it say it is an Aadhaar or VID."""
    if _ID_PREDICATE.match(_intro_after(t, end)):
        return "id"
    return _nearest_cue(_intro_before(t, start))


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


def _merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def _pan_candidate(window: str) -> list[tuple[int, int]]:
    """Spans whose letters and digits, separators removed, are exactly one PAN."""
    found = []
    for match in _PAN_CANDIDATE.finditer(window):
        compact = re.sub(r"[\s./-]+", "", match.group())
        if _PAN_SHAPE.fullmatch(compact):
            found.append((match.start(), match.end()))
    return found


def _labeled_pan_spans(t: str) -> list[tuple[int, int]]:
    """A PAN, however the separators fall, in the few words before or after the word PAN."""
    found = []
    for label in _PAN_LABEL.finditer(t):
        after = t[label.end():label.end() + 80]
        before_at = max(0, label.start() - 80)
        before = t[before_at:label.start()]
        for start, end in _pan_candidate(after):
            if start > 32:  # "PAN ABCDP 1234 F, not ABCDP 2345 F" — both, not only the first
                break
            found.append((label.end() + start, label.end() + end))
        for start, end in _pan_candidate(before):
            if len(before) - end <= 32:  # "ABCDP 1234 F is my PAN"
                found.append((before_at + start, before_at + end))
    return found


def _pan_spans(t: str) -> list[tuple[int, int]]:
    return _merge([(match.start(), match.end()) for match in _PAN.finditer(t)] + _labeled_pan_spans(t))


def _hits(t: str) -> list[tuple[int, int, str]]:
    """Non-overlapping Aadhaar/VID and PAN spans in t. PAN wins a tie, so a GSTIN's digits stay put."""
    tagged = [(start, end, "pan") for start, end in _pan_spans(t)]
    tagged += [(start, end, "aadhaar") for start, end in _id_spans(t)]
    kept: list[tuple[int, int, str]] = []
    for start, end, kind in sorted(tagged):
        if end <= start:
            continue
        if kept and start < kept[-1][1]:
            prev_start, prev_end, prev_kind = kept[-1]
            if kind == prev_kind:
                kept[-1] = (prev_start, max(prev_end, end), prev_kind)
            elif end > prev_end:
                kept.append((prev_end, end, kind))
        else:
            kept.append((start, end, kind))
    return kept


def scrub(text: str) -> Scrubbed:
    """Aadhaar and VID (Verhoeff) to [AADHAAR], a PAN to [PAN]. A plain number stays."""
    t = _normalize(text)
    hits = _hits(t)
    for start, end, kind in reversed(hits):
        t = t[:start] + (PAN if kind == "pan" else AADHAAR) + t[end:]
    return Scrubbed(t, any(kind == "pan" for _, _, kind in hits), any(kind == "aadhaar" for _, _, kind in hits))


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
        # Bengali
        "শূন্য": "0", "জিরো": "0", "এক": "1", "দুই": "2", "তিন": "3", "চার": "4", "পাঁচ": "5", "ছয়": "6",
        "সাত": "7", "আট": "8", "নয়": "9",
        # Tamil
        "பூஜ்யம்": "0", "பூஜ்ஜியம்": "0", "சுழியம்": "0", "ஜீரோ": "0", "ஒன்று": "1", "ஒண்ணு": "1", "இரண்டு": "2",
        "ரெண்டு": "2", "மூன்று": "3", "மூணு": "3", "நான்கு": "4", "நாலு": "4", "ஐந்து": "5", "அஞ்சு": "5",
        "ஆறு": "6", "ஏழு": "7", "எட்டு": "8", "ஒன்பது": "9", "ஒம்பது": "9",
        # Telugu
        "సున్నా": "0", "సున్న": "0", "జీరో": "0", "ఒకటి": "1", "రెండు": "2", "మూడు": "3", "నాలుగు": "4",
        "ఐదు": "5", "అయిదు": "5", "ఆరు": "6", "ఏడు": "7", "ఎనిమిది": "8", "తొమ్మిది": "9",
        # Kannada
        "ಸೊನ್ನೆ": "0", "ಶೂನ್ಯ": "0", "ಜೀರೋ": "0", "ಒಂದು": "1", "ಎರಡು": "2", "ಮೂರು": "3", "ನಾಲ್ಕು": "4",
        "ಐದು": "5", "ಆರು": "6", "ಏಳು": "7", "ಎಂಟು": "8", "ಒಂಬತ್ತು": "9", "ಒಂಭತ್ತು": "9",
        # Malayalam
        "പൂജ്യം": "0", "സീറോ": "0", "ഒന്ന്": "1", "രണ്ട്": "2", "മൂന്ന്": "3", "നാല്": "4", "അഞ്ച്": "5",
        "ആറ്": "6", "ഏഴ്": "7", "എട്ട്": "8", "ഒമ്പത്": "9", "ഒൻപത്": "9",
        # English digits as speech-to-text writes them in Hindi
        "जीरो": "0", "ज़ीरो": "0", "वन": "1", "टू": "2", "थ्री": "3", "फोर": "4", "फाइव": "5", "सिक्स": "6",
        "सेवन": "7", "एट": "8", "नाइन": "9",
    }.items()
}
# "twenty three forty five" is how many people read out a long number.
_TENS = {"twenty": "2", "thirty": "3", "forty": "4", "fourty": "4", "fifty": "5", "sixty": "6", "seventy": "7",
         "eighty": "8", "ninety": "9"}
_TEENS = {"ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13", "fourteen": "14", "fifteen": "15",
          "sixteen": "16", "seventeen": "17", "eighteen": "18", "nineteen": "19"}
# Letter names as Hindi speech-to-text writes a spelled-out PAN. Read as letters only to look for a PAN.
_LETTERS = {
    "ए": "A", "बी": "B", "सी": "C", "डी": "D", "ई": "E", "एफ": "F", "एफ़": "F", "जी": "G", "एच": "H", "आई": "I",
    "जे": "J", "के": "K", "एल": "L", "एम": "M", "एन": "N", "ओ": "O", "पी": "P", "क्यू": "Q", "आर": "R", "एस": "S",
    "टी": "T", "यू": "U", "वी": "V", "डब्ल्यू": "W", "डब्लू": "W", "एक्स": "X", "वाई": "Y", "वाय": "Y", "जेड": "Z",
    "ज़ेड": "Z",
}
_ONES, _LETTERS = ({unicodedata.normalize("NFC", k): v for k, v in words.items()} for words in (_ONES, _LETTERS))
_MULTI = {k.casefold(): n for k, n in {"double": 2, "triple": 3, "डबल": 2, "ट्रिपल": 3}.items()}
MIN_DIGITS = 4  # shorter runs are ordinary speech ("do one thing", "ek do teen")
_PUNCT = ".,;:!?।॥\"'()[]{}/-"
_PAUSE = ",.;/-।"  # on a number word ("six, one sec") a pause, like a "-" token between words


def _bare(tok: str) -> str:
    return unicodedata.normalize("NFC", tok.strip(_PUNCT).casefold())


def _as_digit(word: str) -> str | None:
    if word in _ONES:
        return _ONES[word]
    return word if word.isdigit() else None


def _trim_space(digits: str, origins: list[int]) -> tuple[str, list[int]]:
    trimmed = digits.rstrip()
    return trimmed, origins[:len(trimmed)]


def _run(tokens: list[str], i: int) -> tuple[str, int, bool, list[int]]:
    """Digit text, token count, whether a digit word was used, and the token index of each output char."""
    digits, origins, n, words, j = "", [], 0, False, i
    while j < len(tokens):
        word = _bare(tokens[j])
        if digits and tokens[j - 1][-1] in _PAUSE:
            digits, origins = _trim_space(digits, origins)
            digits += " "
            origins.append(j - 1)
        nxt = _bare(tokens[j + 1]) if j + 1 < len(tokens) else ""
        d_nxt = _as_digit(nxt)
        if word in _MULTI and d_nxt is not None:
            count = _MULTI[word]
            emitted = d_nxt * count  # "double 12" is four characters, not two
            digits += emitted
            for copy in range(count):
                origins.extend([j if copy else j + 1] * len(d_nxt))
            n, words, j = n + 2, True, j + 2
        elif word in _ONES:
            digits += _ONES[word]
            origins.append(j)
            n, words, j = n + 1, True, j + 1
        elif word in _TENS and _ONES.get(nxt, "0") != "0" and nxt.isascii():
            digits += _TENS[word] + _ONES[nxt]
            origins.extend([j, j + 1])
            n, words, j = n + 2, True, j + 2
        elif word in _TENS or word in _TEENS:
            digits += _TEENS.get(word) or _TENS[word] + "0"
            origins.extend([j, j])
            n, words, j = n + 1, True, j + 1
        elif word.isdigit():
            digits += word
            origins.extend([j] * len(word))
            n, j = n + 1, j + 1
        elif digits and d_nxt is not None and not any(c.isalnum() for c in word):
            # A pause between groups ("two three four - one two three") becomes a space: "234 123".
            # numerals() also tries the groups joined, for one Aadhaar the pauses split.
            digits, origins = _trim_space(digits, origins)
            digits += " "
            origins.append(j)
            n, j = n + 1, j + 1
        else:
            break
    digits, origins = _trim_space(digits, origins)
    return digits, n, words, origins


def _left(text: str) -> int:
    """Digits scrub leaves in text: the fewer, the more of an ID it found."""
    return sum(c.isdigit() for c in scrub(text).text)


def _core_span(start: int, token: str) -> tuple[int, int]:
    """The word inside a token, without the punctuation stuck to it ("four." -> "four")."""
    bare = token.strip(_PUNCT)
    if not bare:
        return start, start + len(token)
    offset = token.find(bare)
    return start + offset, start + offset + len(bare)


def _char_spans(located: list[tuple[int, int, str]], digits: str, indexes: list[int]) -> list[tuple[int, int]]:
    spans = []
    for char, index in zip(digits, indexes):
        start, end, token = located[index]
        spans.append((start, end) if char == " " else _core_span(start, token))
    return spans


def _drop_spaces(text: str, spans: list[tuple[int, int]]) -> tuple[str, list[tuple[int, int]]]:
    chars, kept = [], []
    for char, span in zip(text, spans):
        if char != " ":
            chars.append(char)
            kept.append(span)
    return "".join(chars), kept


def _numeral_pieces(text: str) -> list[tuple[str, list[tuple[int, int]]]]:
    """Collapsed digit-word runs as (text, per-character source spans). Other tokens stay as written."""
    located = [(match.start(), match.end(), match.group()) for match in re.finditer(r"\S+", text)]
    if not located:
        return []
    tokens = [token for _, _, token in located]
    pieces: list[tuple[str, list[tuple[int, int]]]] = []
    i = 0
    while i < len(tokens):
        digits, n, words, indexes = _run(tokens, i)
        # Only collapse when a digit *word* is in the run: numeral groups ("91 98765 43210") stay as the
        # owner wrote them, since regrouping them 4-4-4 would look like an Aadhaar.
        if words and n and sum(c.isdigit() for c in digits) >= MIN_DIGITS:
            pieces.append((digits, _char_spans(located, digits, indexes)))
            i += n
        elif (letter := _LETTERS.get(_bare(tokens[i]))) is not None:
            pieces.append((letter, [_core_span(located[i][0], tokens[i])]))
            i += 1
        else:
            start, end, token = located[i]
            pieces.append((token, [(start + offset, start + offset + 1) for offset in range(len(token))]))
            i += 1
    chosen = [[part, spans] for part, spans in pieces]
    for k, part in enumerate(chosen):
        if " " not in part[0]:
            continue
        spaced = " ".join(item[0] for item in chosen)  # a run with pauses: keep the form scrub catches more of
        part[0], part[1] = _drop_spaces(part[0], part[1])
        if _left(" ".join(item[0] for item in chosen)) >= _left(spaced):
            part[0], part[1] = pieces[k]
    return [(item[0], item[1]) for item in chosen]


def numerals(text: str) -> str:
    """Spelled-out digit runs to numerals, so scrub can catch a spoken Aadhaar or VID."""
    if not text.split():
        return text
    return " ".join(part for part, _ in _numeral_pieces(text))


def _numerals_mapped(text: str) -> tuple[str, list[tuple[int, int]]]:
    """numerals(text), with each output character's own span in `text`."""
    if not text.split():
        return text, [(i, i + 1) for i in range(len(text))]
    pieces = _numeral_pieces(text)
    chars: list[str] = []
    origins: list[tuple[int, int]] = []
    for n, (part, part_at) in enumerate(pieces):
        if n and origins and part_at:
            chars.append(" ")
            origins.append((origins[-1][1], part_at[0][0]))
        chars.extend(part)
        origins.extend(part_at)
    return "".join(chars), origins


def _cover(span: tuple[int, int], origins: list[tuple[int, int]]) -> tuple[int, int]:
    start, end = span
    covered = origins[start:min(end, len(origins))]
    if not covered:  # a short map must not take down hands-free listening
        return 0, 0
    return min(item[0] for item in covered), max(item[1] for item in covered)


def mask_ids(text: str, split: SplitNumber | None = None, asked: bool = False) -> str:
    """Owner chat with any Aadhaar, VID or PAN, or a number the owner calls an OTP or bank account, in digits
    or in words, replaced by a placeholder that sends the model to the right box. Only the matched text
    changes; everything else stays as given. `split` remembers a number sent in pieces from one message to
    the next, and `asked` says the app was just talking of Aadhaar."""
    if not text:
        return text
    norm, norm_at = _normalize_mapped(text)
    spoken, spoken_at = _numerals_mapped(norm)
    found: list[tuple[int, int, str]] = []
    for start, end, kind in _hits(norm):
        found.append((*_cover((start, end), norm_at), kind))
    for start, end, kind in _hits(spoken):
        found.append((*_cover(_cover((start, end), spoken_at), norm_at), kind))
    for start, end, kind in labelled_spans(spoken):
        found.append((*_cover(_cover((start, end), spoken_at), norm_at), kind))
    if split is not None and (rest := split.continues(spoken, asked)) is not None:
        found.append((*_cover(_cover(rest, spoken_at), norm_at), "aadhaar"))
    if not found:
        return text
    kept: list[tuple[int, int, str]] = []
    for start, end, kind in sorted(found):
        end = min(end, len(text))
        if end <= start:
            continue
        if kept and start < kept[-1][1]:
            prev_start, prev_end, prev_kind = kept[-1]
            if kind == prev_kind:
                kept[-1] = (prev_start, max(prev_end, end), prev_kind)
            elif end > prev_end:
                kept.append((max(start, prev_end), end, kind))
        else:
            kept.append((start, end, kind))
    out = text
    for start, end, kind in reversed(kept):
        out = out[:start] + hidden(kind) + out[end:]
    return out
