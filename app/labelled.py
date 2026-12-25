"""Private numbers known by what the owner calls them, for app/idmask.py.

An OTP or a bank account number has no check digit, so only the words beside it tell it from a PIN code or a mobile
("my OTP is 482913", "खाता नंबर 50100234567891"). The same goes for an Aadhaar number with a digit mistyped, or half
of one. A number with no such word beside it is left alone. No logging, no I/O.
"""

import re

from .sarvam import _verhoeff


def _latin(words: str) -> str:
    return rf"(?<![A-Za-z])(?:{words})(?![A-Za-z])"


# Indian-language words take endings ("ఖాతాకు"), so those have no boundary after them.
AADHAAR_WORDS = re.compile(
    _latin(r"a{1,2}dha{1,2}r|vid|uid") + "|आधार|ஆதார்|ఆధార్|ಆಧಾರ್|আধার|ആധാർ|ആധാര്‍|આધાર|ਆਧਾਰ", re.IGNORECASE)
_OTP_WORDS = re.compile(
    _latin(r"o\.t\.p\.?|o[. ]?t[. ]?p|one[ -]time (?:password|passcode|code|pin)")
    + "|ओ\\.?\\s?टी\\.?\\s?पी|ஓ\\.?\\s?டி\\.?\\s?பி|ஒ\\.?\\s?டி\\.?\\s?பி|ఓ\\.?\\s?టీ\\.?\\s?పీ|ఓటిపి|ಒ\\.?\\s?ಟಿ\\.?\\s?ಪಿ|ಓಟಿಪಿ"
    + "|ও\\.?\\s?টি\\.?\\s?পি|ഒ\\.?\\s?ടി\\.?\\s?പി|ઓ\\.?\\s?ટી\\.?\\s?પી|ਓ\\.?\\s?ਟੀ\\.?\\s?ਪੀ", re.IGNORECASE)
_BANK_WORDS = re.compile(
    _latin(r"accounts?|a/?c|acct?|khat[ae]") + "|खाता|खाते|अकाउंट|अकाउन्ट|கணக்கு|அக்கவுண்ட்|ఖాతా|అకౌంట్|ಖಾತೆ|ಅಕೌಂಟ್"
    + "|অ্যাকাউন্ট|একাউন্ট|অ্যাকাউণ্ট|അക്കൗണ്ട്|ખાતા|ખાતું|એકાઉન્ટ|ਖਾਤਾ|ਖਾਤੇ|ਅਕਾਊਂਟ|ਅਕਾਉਂਟ", re.IGNORECASE)
# The label, and how many digits the number it names may have. The last four of an Aadhaar number may be shown.
_KINDS = (("otp", _OTP_WORDS, 4, 8), ("bank_account", _BANK_WORDS, 9, 18), ("aadhaar", AADHAAR_WORDS, 5, 16))
# A word here, between the label and the number, says the number is something else.
_OTHER = re.compile(
    _latin(r"mobile|phone|plus|call|contact|whatsapp|pin|pincode|zip|dob|birth|date|year|since|turnover|investment|rs|inr"
           r"|rupees?|lakhs?|crores?|gst|gstin|nic|ifsc|not|no longer|didn'?t|nahi|nahin|nahee")
    + "|₹|मोबाइल|फ़ोन|फोन|पिन|जन्म|तारीख|रुपये|लाख|नहीं|नाही|மொபைல்|பின்|మొబైల్|పిన్|ಮೊಬೈಲ್|ಪಿನ್|মোবাইল|পিন|മൊബൈൽ|പിൻ"
    + "|મોબાઇલ|પિન|ਮੋਬਾਈਲ|ਪਿੰਨ", re.IGNORECASE)
_MONEY = re.compile(r"(?i)\s*(?:/-|(?:rs|inr|rupees?|lakhs?|crores?)\b|रुपये|रुपए|लाख|करोड़)")  # Right after the number.
_STOP = re.compile(r"(?i)(?<!no)(?<!a/c)\.(?!\w)|[;\n!?।\[\]]")  # A sentence or a placeholder ends, but not at "no."
_NUMBER = re.compile(r"\d+(?:[ \-.]{1,3}\d+)*")
_GROUP = re.compile(r"\d+")
_DATE = re.compile(r"\d{1,2}[-./]\d{1,2}[-./]\d{4}(?![-.]?\d)")
REACH = 60  # Characters between a label and its number.
MAX_WORDS = 6


def _names(gap: str) -> bool:
    """Whether these words can join a label to its number."""
    return len(gap.split()) <= MAX_WORDS and not _STOP.search(gap) and not _OTHER.search(gap)


def _fit(text: str, start: int, end: int, least: int, most: int) -> tuple[int, int] | None:
    """The longest run of whole digit groups from `start` that has an allowed length. A next number is left out."""
    if _DATE.match(text, start) or _MONEY.match(text, end) or text[:start].endswith("+"):
        return None
    if most < 10 <= sum(len(group) for group in _GROUP.findall(text, start, end)) <= 13:
        return None  # An OTP is shorter: this is a mobile or landline number.
    size, best = 0, None
    for group in _GROUP.finditer(text, start, end):
        size += len(group[0])
        if size > most:
            break
        if size >= least:
            best = (start, group.end())
    return best


def labelled_spans(text: str) -> list[tuple[int, int, str]]:
    """OTPs, bank accounts and Aadhaar numbers in text (ASCII digits), told by the words beside them."""
    found = []
    for kind, words, least, most in _KINDS:
        for label in words.finditer(text):
            if (span := _after(text, label.end(), least, most)) is not None:
                found.append((*span, kind))
            elif (span := _before(text, label.start(), least, most)) is not None:
                found.append((*span, kind))
    return found


def _after(text: str, at: int, least: int, most: int) -> tuple[int, int] | None:
    """ "OTP is 482913", and "OTP, 6 digits: 482913" past the short number."""
    for number in _NUMBER.finditer(text, at, at + REACH + most * 2):
        if number.start() - at > REACH or not _names(text[at:number.start()]):
            return None
        if (span := _fit(text, number.start(), number.end(), least, most)) is not None:
            return span
        if number.end() - number.start() > 2:
            return None
    return None


def _before(text: str, at: int, least: int, most: int) -> tuple[int, int] | None:
    """ "482913 is my OTP". Not across a comma, and not a number something else already names ("PIN 411001 OTP")."""
    from_ = max(0, at - REACH)
    numbers = list(_NUMBER.finditer(text, from_, at))
    if not numbers:
        return None
    number = numbers[-1]
    gap, intro = text[number.end():at], text[max(0, number.start() - 24):number.start()]
    if "," in gap or not _names(gap) or _OTHER.search(_STOP.split(intro)[-1]):
        return None
    span = _fit(text, number.start(), number.end(), least, most)
    return span if span is not None and span[1] == number.end() else None


class SplitNumber:
    """An Aadhaar number sent in pieces, one message after another. Remembers only the digits the last message ended
    with, so the piece that completes the number is hidden (the earlier piece had already gone)."""

    def __init__(self) -> None:
        self.digits, self.named = "", False

    def __repr__(self) -> str:
        return "SplitNumber()"

    def continues(self, text: str, asked: bool) -> tuple[int, int] | None:
        """Where text (ASCII digits) carries on the last message's number. `asked`: the app was just talking of
        Aadhaar."""
        held, named = self.digits, self.named
        numbers = list(_NUMBER.finditer(text))
        first, last = (numbers[0], numbers[-1]) if numbers else (None, None)
        now_named = bool(AADHAAR_WORDS.search(text))
        span = None
        if held and first is not None and len(text[:first.start()].split()) <= 3 and _names(text[:first.start()]):
            for group in _GROUP.finditer(text, first.start(), first.end()):
                piece = "".join(_GROUP.findall(text[first.start():group.end()]))
                whole = held + piece
                valid = len(whole) in (12, 16) and _verhoeff(whole)
                if (valid and (named or now_named or asked)) or (
                        named and (len(whole) in (12, 16) or (len(piece) == 4 and len(whole) < 12))):
                    span = (first.start(), group.end())
        self.digits, self.named = "", False
        if last is not None and not re.search(r"\w", text[last.end():]):
            tail = "".join(_GROUP.findall(last[0]))
            carries_on = span is not None and last is first
            whole = held + tail if carries_on else tail
            if len(whole) < 16 and len(whole) != 12:
                self.digits = whole
                self.named = (now_named and _names(text[_last_end(text):last.start()])) or (named and carries_on)
        return span


def _last_end(text: str) -> int:
    ends = [match.end() for match in AADHAAR_WORDS.finditer(text)]
    return ends[-1] if ends else 0
