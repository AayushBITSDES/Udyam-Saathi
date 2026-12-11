"""Numbers as owners say and type them: digits in any Indian script, mobile numbers with +91, dates with any
separator, and phone numbers or PIN codes read out digit by digit in Kannada, Tamil, Hindi or English.

Speech-to-text usually writes a dictated number as digits. When it writes the words instead ("ಒಂಬತ್ತು ಎಂಟು …",
"double five", "नौ आठ …"), the model is given the digits as a hint. Only the two shapes a form asks people to
read out (a 10-digit mobile and a 6-digit PIN) are read, so an Aadhaar or bank account said aloud gets no hint.
"""

import re
import unicodedata

# Unicode decimal digits from every script ("೯", "௯", "९") read as 0-9. str.isdecimal() is that set.
def ascii_digits(text: str) -> str:
    return "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in text)


MOBILE = re.compile(r"[6-9][0-9]{9}")
_MOBILE_CHARS = re.compile(r"\+?[0-9 ().-]+")


def mobile_digits(value: str) -> str | None:
    """A mobile number as the form takes it (10 digits, 6 to 9 first), from "+91 98765 43210", "098765-43210",
    "919876543210" or the same in any script's digits. None when it is not one."""
    value = ascii_digits(value.strip())
    if not _MOBILE_CHARS.fullmatch(value):
        return None
    digits = re.sub(r"\D", "", value)
    if value.startswith("+") and not (len(digits) == 12 and digits.startswith("91")):
        return None  # "+98765 43210", "+0 …" or "+1 …": not an Indian mobile written with its country code.
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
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


def _key(word: str) -> str:
    return unicodedata.normalize("NFC", word).casefold()


DIGIT_WORDS = {_key(word): str(digit) for digit, words in _WORDS.items() for word in words.split()}
REPEAT_WORDS = {_key(word): times for times, words in _REPEAT.items() for word in words.split()}
PLUS_WORDS = frozenset(_key(word) for word in _PLUS.split())

# A word is anything between spaces and punctuation. Indic vowel signs are not \w, so split on what is not a word.
_TOKEN = re.compile(r"[^\s,.;:!?()\[\]{}\"'“”‘’/|–—-]+")


def _runs(text: str):
    """Each run of number tokens: (digits, whether any were words or non-Latin digits, whether "plus" or "+"
    came first). A token that is not a number ends the run."""
    digits, converted, plus = "", False, False
    repeat = 0
    for match in _TOKEN.finditer(unicodedata.normalize("NFC", text)):
        token = match[0]
        key = _key(token)
        lead = token.startswith("+") and len(token) > 1
        body = token[1:] if lead else token
        if body.isdecimal() and not repeat:
            value, word = ascii_digits(body), not body.isascii()
        elif key in DIGIT_WORDS:
            value, word = DIGIT_WORDS[key] * (repeat or 1), True
            repeat = 0
        elif body.isdecimal() and len(body) == 1:  # "double 5"
            value, word = ascii_digits(body) * repeat, True
            repeat = 0
        elif key in REPEAT_WORDS and not repeat:
            repeat = REPEAT_WORDS[key]
            continue
        elif key in PLUS_WORDS or token == "+":
            if digits:
                yield digits, converted, plus
            digits, converted, plus, repeat = "", False, True, 0
            continue
        else:
            if digits:
                yield digits, converted, plus
            digits, converted, plus, repeat = "", False, False, 0
            continue
        if lead:
            if digits:
                yield digits, converted, plus
            digits, converted, plus = "", False, True
        digits += value
        converted = converted or word
    if digits:
        yield digits, converted, plus


def spoken_numbers(text: str, hidden=lambda digits: False) -> list[str]:
    """Mobile numbers and PIN codes the owner read out in words, as digits ("9876543210", "560001"). Numbers
    already written in 0-9 are left to the model as they are; any other length gets no reading. A number whose
    whole run of digits, before any +91 or 0 comes off, is hidden(run) gets no reading either."""
    found = []
    for digits, converted, plus in _runs(text):
        if not converted or hidden(digits):
            continue
        if plus and len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        elif plus:
            continue
        elif len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if MOBILE.fullmatch(digits) or (len(digits) == 6 and digits[0] != "0" and not plus):
            if digits not in found:
                found.append(digits)
    return found
