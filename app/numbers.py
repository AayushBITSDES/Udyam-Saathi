"""Numbers as owners say and type them: digits in any Indian script, mobile numbers with +91, dates with any
separator, and phone numbers or PIN codes read out digit by digit in Kannada, Tamil, Hindi or English.

Speech-to-text usually writes a dictated number as digits. When it writes the words instead ("ಒಂಬತ್ತು ಎಂಟು …",
"double five", "नौ आठ …"), the model is given the digits as a hint. Only the two shapes a form asks people to
read out (a 10-digit mobile and a 6-digit PIN) are read, so an Aadhaar said aloud gets no hint; the caller
keeps a bank account (which can be 10 digits) out by what the message says (see agent.digits_note).
"""

import re
import unicodedata

# Unicode decimal digits from every script ("೯", "௯", "९") read as 0-9. str.isdecimal() is that set.
def ascii_digits(text: str) -> str:
    return "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in text)


MOBILE = re.compile(r"[6-9][0-9]{9}")
_MOBILE_CHARS = re.compile(r"\(?\+?[0-9 ().-]+")


def mobile_digits(value: str) -> str | None:
    """A mobile number as the form takes it (10 digits, 6 to 9 first), from "+91 98765 43210", "(+91) 98765-43210",
    "91 98765 43210", "0 98765 43210" or the same in any script's digits. None when it is not one.

    A 91 or 0 in front comes off only after a "+", as its own group or as the 0 of "098765 43210": run together
    ("919876543210", "09876543211") it could as well be an Aadhaar or a bank account typed in the wrong box."""
    value = ascii_digits(value.strip())
    if not _MOBILE_CHARS.fullmatch(value):
        return None
    groups = re.findall(r"[0-9]+", value)
    digits = "".join(groups)
    if value.lstrip("(").startswith("+"):
        if not (len(digits) == 12 and digits.startswith("91")):
            return None  # "+98765 43210", "+0 …" or "+1 …": not an Indian mobile written with its country code.
        digits = digits[2:]
    elif len(groups) > 1 and groups[0] in ("91", "0") and len(digits) == len(groups[0]) + 10:
        digits = digits[len(groups[0]):]
    elif len(groups) == 2 and groups[0].startswith("0") and len(groups[0]) == 6 and len(groups[1]) == 5:
        digits = digits[1:]  # "098765 43210": the trunk 0 written on the first half of the number.
    return digits if MOBILE.fullmatch(digits) else None


_DATE = re.compile(r"([0-9]{1,2})([./-])([0-9]{1,2})\2([0-9]{4})")


def date_digits(value: str) -> str:
    """DD/MM/YYYY from "5/3/1990", "05-03-1990", "05.03.1990" or the same in any script's digits. Anything else
    comes back unchanged (with its digits made 0-9) for the caller to refuse."""
    value = ascii_digits(value)
    if match := _DATE.fullmatch(value):
        day, _, month, year = match.groups()
        return f"{int(day):02d}/{int(month):02d}/{year}"
    return value


# ------------------------------------------------------------------------------------------------------------
# Digit words. Spellings as speech-to-text writes them: native script, and romanized for code-mixed speech.

_WORDS = {
    0: "zero sifar shunya shoonya sunya sonne poojyam pujyam boojyam "
       "शून्य ज़ीरो जीरो ज़ेरो सिफ़र सिफर ಸೊನ್ನೆ ಸೊನ್ನ ಶೂನ್ಯ ಜೀರೋ ಝೀರೋ பூஜ்யம் பூஜ்ஜியம் பூஜியம் சுழியம் ஜீரோ",
    1: "one ek ondu onnu ondru onru एक ಒಂದು ஒன்று ஒண்ணு ஒன்னு",
    2: "two do eradu yeradu rendu irandu दो ಎರಡು இரண்டு ரெண்டு",
    3: "three teen mooru muru moonu munu moondru तीन ಮೂರು மூன்று மூணு மூனு",
    4: "four char chaar naalku nalku naaku naalu nalu naangu चार ನಾಲ್ಕು ನಾಕು நான்கு நாலு",
    5: "five paanch panch aidu aydu anju aindhu aindu पांच पाँच ಐದು ಅಯ್ದು ஐந்து அஞ்சு",
    6: "six chhe chhah chheh chah aaru छह छः छे छै ಆರು ஆறு",
    7: "seven saat elu yelu ezhu yezhu सात ಏಳು ஏழு",
    8: "eight aath aat entu yentu ettu आठ ಎಂಟು எட்டு",
    9: "nine nau ombattu ombhattu ombathu onbadhu onbathu ombadhu ombodhu ombothu "
       "नौ ಒಂಬತ್ತು ಒಂಭತ್ತು ஒன்பது ஒம்பது ஒம்போது ஒன்போது",
}
_REPEAT = {
    2: "double dabal डबल ಡಬಲ್ டபுள் டபிள்",
    3: "triple tripal ट्रिपल ಟ್ರಿಪಲ್ ட்ரிபிள் டிரிபிள் ட்ரிப்பிள்",
}
_PLUS = "plus प्लस ಪ್ಲಸ್ பிளஸ் ப்ளஸ்"


# Sounds speech-to-text writes for a pause, drawn out or not ("uhhh", "hmmm"), in Latin letters, Devanagari,
# Kannada and Tamil. Numbers with only these between them may be one number.
# Not "हम" (we), "आ" (come) or Kannada "ಆ" (that): those are words.
_FILLER_SOUND = re.compile(r"u+h+|u+h*m+|h+m+|m+h+m+|m{2,}|a+h+|e+r+m*")
_FILLERS = frozenset("अ उम उम्म हम्म ಅ ಅಂ ಉಂ ಹ್ಮ್ ಮ್ ಮ್ಮ್ அ ஆ ம் ம்ம் ஹ்ம் உம்".split())


def _filler(key: str) -> bool:
    return key in _FILLERS or bool(_FILLER_SOUND.fullmatch(key))


def _key(word: str) -> str:
    return unicodedata.normalize("NFC", word).casefold()


DIGIT_WORDS = {_key(word): str(digit) for digit, words in _WORDS.items() for word in words.split()}
REPEAT_WORDS = {_key(word): times for times, words in _REPEAT.items() for word in words.split()}
PLUS_WORDS = frozenset(_key(word) for word in _PLUS.split())
# Digit words that are also everyday words ("de do", "लिख दो": give; Gujarati "chhe": is; "chah": want). One at
# the end of a number counts only if another number follows it, so "… ek do" loses its last digit (no reading)
# rather than gaining one; one in front is dropped when that leaves a whole number ("likh do nau aath …").
AMBIGUOUS = frozenset(_key(word) for word in ("do", "दो", "chhe", "chah"))
_WHOLE = (6, 10, 12)  # A PIN, a mobile, a mobile with 91 in front.
# Words a lone "one" can count rather than end a number with ("…, ek minute", "…, one moment").
_WAIT = frozenset(_key(word) for word in (
    "min minute minutes minit mint sec secs second seconds moment pal "
    "मिनट मिनिट सेकंड सेकेंड सेकण्ड पल क्षण ನಿಮಿಷ ನಿಮಿಷಾ ಸೆಕೆಂಡ್ ಸೆಕೆಂಡು ಕ್ಷಣ நிமிஷம் நிமிடம் செகண்ட் வினாடி"
).split())


def _words(text: str):
    """(start, end) of each word in text: what lies between spaces and punctuation or symbols (any script's, so
    "…" and "—" split too). "+" stays part of a word, for "+91". Indic vowel signs are not \\w, so this is no regex."""
    start = None
    for index, char in enumerate(text):
        if char.isspace() or (char != "+" and unicodedata.category(char)[0] in "PS"):
            if start is not None:
                yield start, index
                start = None
        elif start is None:
            start = index
    if start is not None:
        yield start, len(text)


def _pause(gap: str) -> bool:
    return any(unicodedata.category(char)[0] == "P" for char in gap)


def _tokens(text: str):
    """Each token of text, in order: ("num", start, end, digits, word, maybe, gap) for a number (a repeat word
    folds into the digit it repeats, its start included; word: said in words or non-Latin digits; maybe: an
    AMBIGUOUS word; gap: the text since the last token), ("plus", …) for "plus" or "+", ("other", …) otherwise."""
    repeat, repeat_start, repeat_gap, end = 0, 0, "", 0
    for start, stop in _words(text):
        token, key = text[start:stop], _key(text[start:stop])
        gap = text[end:start]
        end = stop
        if token.startswith("+") and len(token) > 1 and token[1:].isdecimal():
            yield "plus", start, start + 1, "", False, False, gap
            token, start, gap = token[1:], start + 1, ""
        if repeat:
            start, gap = repeat_start, repeat_gap
        if token.isdecimal() and not repeat:
            yield "num", start, end, ascii_digits(token), not token.isascii(), False, gap
        elif key in DIGIT_WORDS:
            yield "num", start, end, DIGIT_WORDS[key] * (repeat or 1), True, key in AMBIGUOUS and not repeat, gap
        elif token.isdecimal():  # "double 5", "double 55": the first digit is the one said twice.
            digits = ascii_digits(token)
            yield "num", start, end, digits[0] * repeat + digits[1:], True, False, gap
        elif key in REPEAT_WORDS and not repeat:
            repeat, repeat_start, repeat_gap = REPEAT_WORDS[key], start, gap
            continue
        else:
            yield ("plus" if key in PLUS_WORDS or token == "+" else "other"), start, end, "", False, False, gap
        repeat = 0


def _runs(text: str):
    """Each number said in text: (digits, whether any were words or non-Latin digits, whether "plus" or "+" came
    first). A token that is not a number ends a run; punctuation does not, so a run longer than 12 digits (two
    numbers with only a full stop between, or a bank account read out with a pause) is never one reading.
    AMBIGUOUS words and counting words: above. Each run also carries what came between it and the run before:
    None for the first, 0 for nothing but pause sounds ("uh", "umm"), 3 for any other word or a "plus"; and how
    many digits were said, before any AMBIGUOUS word came off."""
    runs, group = [], []
    plus, others = False, None

    def close(after=None):
        nonlocal others
        if not group:
            return
        if len(group) > 1 and _counts(group[-1], after):  # "…, ek minute": "ek" counts the minute.
            rest = sum(len(item[3]) for item in group[:-1])
            if _key(text[after[1]:after[2]]) in _WAIT or rest in _WHOLE:
                group.pop()
        digits = "".join(item[3] for item in group)
        said = len(digits)  # Before an AMBIGUOUS word comes off: "… uh ek do" is still two digits said.
        tail = len(group[-1][3]) if group[-1][5] else 0
        if tail and len(group) > 1:  # "… ek do": the last word may be "give".
            group.pop()
            digits = digits[:-tail]
        if group[0][5] and len(digits) not in _WHOLE and len(digits) - len(group[0][3]) in _WHOLE:
            digits = digits[len(group[0][3]):]  # "likh do nau aath …": "do" is "give".
            group.pop(0)
        runs.append((digits, any(item[4] for item in group), plus, others, said))
        others = 0

    for item in _tokens(text):
        if item[0] == "num":
            group.append(item)
            continue
        close(item)
        group, plus = [], item[0] == "plus"
        if others is not None and (plus or not _filler(_key(text[item[1]:item[2]]))):
            others = 3
    close()
    return runs


def _counts(item, after) -> bool:
    """Whether a digit counts the word right after it ("ek minute", "one moment", "ಒಂದು ನಿಮಿಷ", "2 minutes") rather
    than ending a number: one digit, said as a word or written, set off from the number before it by a comma or
    full stop, with only a space before the next word."""
    return (after is not None and after[0] == "other" and not after[6].strip() and len(item[3]) == 1
            and _pause(item[6]))


def number_digits(text: str) -> list[tuple[int, int, str]]:
    """Every digit said or written in text, in order, as (start, end, digit) of the token it came from. Empty when
    no number in text is in words or non-Latin digits: digits alone are found as they are."""
    items = [item for item in _tokens(text) if item[0] == "num"]
    if not any(item[4] for item in items):
        return []
    return [(start, end, digit) for _, start, end, digits, *_ in items for digit in digits]


def said_spans(text: str, value: str) -> list[tuple[int, int]]:
    """(start, end) of each place where the digits of value are said or written in text, in words, digits or both,
    across any words between ("nine eight seven uh six …"), so a secure value read out can be masked
    (Session.vault_spans). A one-digit word that counts the next word ("one sec", "ek minute") may be part of
    the value or not. Empty when no number in text is in words or non-Latin digits: digits alone are found as
    they are."""
    found = []
    for first, said, index, matched in _matches(text, value):
        if len(value) in matched:
            found.append((said[first][0], said[index][1]))
    return found


def _matches(text: str, value: str):
    """For each said digit where value may start: (first, said, index, matched) at the digit where the match
    ends, complete (len(value) in matched) or still partial at the last digit said in text; a failed match
    yields nothing. said holds (start, end, digit,
    whether it may be a counting word); matched is how many of value's digits the said digits from first to index
    can account for."""
    tokens = list(_tokens(text))
    if not value or not any(item[0] == "num" and item[4] for item in tokens):
        return
    said = []
    for index, (kind, start, end, digits, word, *_) in enumerate(tokens):
        if kind != "num":
            continue
        after = tokens[index + 1] if index + 1 < len(tokens) else None
        counts = len(digits) == 1 and after is not None and after[0] == "other" and not after[6].strip()
        said += [(start, end, digit, counts) for digit in digits]
    for first in range(len(said)):
        matched = {0}
        for index in range(first, len(said)):
            digit, counts = said[index][2], said[index][3]
            matched = {k + 1 for k in matched if digit == value[k]} | {k for k in matched if counts and k}
            if len(value) in matched or not matched or index == len(said) - 1:
                if matched:
                    yield first, said, index, matched
                break


def spoken_numbers(text: str, hidden=lambda digits: False) -> list[str]:
    """Mobile numbers and PIN codes the owner read out in words, as digits ("9876543210", "560001"). Numbers
    already written in 0-9 are left to the model as they are; any other length gets no reading. A number whose
    digits as said (before any +91 comes off) are hidden(digits) gets no reading.

    Numbers with only pause sounds between them ("… zero uh one two") may be one longer number (an Aadhaar with
    a pause in it): when the pieces said in words that are not a whole PIN or mobile come to two digits or more,
    or all the pieces said in words come to twelve ("… four, umm, three two …", two halves of six), none of them
    gets a reading. Any other word between ("… hai, teen chaar din", "… and one or two more") keeps them apart,
    and a lone digit word or a number already in 0-9 does not count."""
    runs, clusters = _runs(text), []
    for run in runs:
        if run[3] is None or run[3] > 2:
            clusters.append([])
        clusters[-1].append(run)
    found = []
    for cluster in clusters:
        # A piece counts as said, before any "do" came off, once there is more than one piece: an Aadhaar
        # "… shunya do, uh, teen" is 11 + 1. A mobile said alone with "do" (give) after it is still whole.
        pieces = [run for run in cluster if run[1]]
        said = [run[4] if len(pieces) > 1 or len(run[0]) not in _WHOLE else len(run[0]) for run in pieces]
        if sum(n for n in said if n not in _WHOLE) >= 2 or (len(said) > 1 and sum(said) == 12):
            continue
        found += [digits for digits in _readings(cluster, hidden) if digits not in found]
    return found


def _readings(runs, hidden):
    found = []
    for digits, converted, plus, *_ in runs:
        if not converted or hidden(digits):
            continue
        if plus and len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        elif plus:
            continue
        if MOBILE.fullmatch(digits) or (len(digits) == 6 and digits[0] != "0" and not plus):
            if digits not in found:
                found.append(digits)
    return found


def open_number(text: str) -> int | None:
    """Where a number still being said in words at the end of text starts (a streamed reply may go on with more
    of it), so its start is not shown before the rest can be checked. Up to two other words ("uh", "and") may sit
    between its digits, as Session.vault_spans allows. None when text does not end in such a number."""
    start, others, word = None, 0, False
    for kind, token_start, *_rest in _tokens(text):
        if kind == "num":
            if start is None:
                start, word = token_start, False
            word = word or _rest[2]
            others = 0
        elif start is not None:
            others += 1
            if others > 2:
                start = None
    return start if start is not None and word else None
