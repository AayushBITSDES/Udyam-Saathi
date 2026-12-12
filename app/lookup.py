"""Bundled reference data: states, PIN codes (India Post office list, GeoNames, CC BY 4.0), NIC 2008
activity codes, and the portal's lookup data. All read from app/data at first use."""

import gzip
import json
import math
import re
import unicodedata
from collections import Counter
from functools import cache, lru_cache
from pathlib import Path

# ------------------------------------------------------------------------------------------------------------
# Postal fields shared by form validation and OCR address screening.

# Must match the mock portal's state dropdown (web/portal/forms.js STATES).
STATES = (
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
    "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
    "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal",
)
PIN = re.compile(r"[1-9][0-9]{5}")


# ------------------------------------------------------------------------------------------------------------
# PIN code lookup from the bundled India Post office list (GeoNames, CC BY 4.0). `find_pin("Shahad", "Kalyan")`
# returns Shahad's 421103 and Kalyan's 421301, best match first, so the owner can tap theirs. A chosen PIN also
# tells us the state and district.

PIN_DATA = Path(__file__).parent / "data" / "pincodes.json.gz"
MAX_RESULTS = 3


# Devanagari place names are transliterated to the English spellings in the bundled list, so a Hindi
# locality, city, district or state can be searched. This is partial by design: regular spellings go
# through the transliteration (शहाड -> shahad, कल्याण -> kalyan), while common names whose English
# spelling is conventional rather than phonetic (दिल्ली -> delhi, लक्ष्मी -> laxmi) are listed here.
# Medial inherent vowels are kept as spelled; the aliases cover the conventional deletions. A Hindi
# part that resolves to no word in the list is reported as unmatched (see PinBook.search), never
# silently dropped, and find_pin then asks for an English-letter spelling or the PIN itself.
_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh",
    "ञ": "ny", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d",
    "ध": "dh", "न": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r",
    "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    "क़": "k", "ख़": "kh", "ग़": "g", "ज़": "z", "फ़": "f", "ड़": "r", "ढ़": "rh",
}
_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "uu", "ऋ": "ri", "ॠ": "ri", "ऌ": "li",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ॐ": "om", "ऍ": "e", "ऑ": "o",
}
_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "uu", "ृ": "ri", "ॄ": "ri", "ॢ": "li",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॅ": "e", "ॊ": "o",
}
_NUKTA = {"d": "r", "dh": "rh", "j": "z", "ph": "f"}  # ड़ ढ़ ज़ फ़; क़ ख़ ग़ keep their base.
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_PIN_WORD_ALIASES = {
    "दिल्ली": "delhi", "मुंबई": "mumbai", "कोलकाता": "kolkata", "चेन्नई": "chennai",
    "बैंगलोर": "bangalore", "हैदराबाद": "hyderabad", "अहमदाबाद": "ahmedabad", "नागपुर": "nagpur",
    "जयपुर": "jaipur", "लखनऊ": "lucknow", "कानपुर": "kanpur", "इंदौर": "indore", "इन्दौर": "indore",
    "पटना": "patna", "अमृतसर": "amritsar", "हरिद्वार": "haridwar", "गुवाहाटी": "guwahati",
    "देहरादून": "dehradun", "भुवनेश्वर": "bhubaneswar", "आगरा": "agra", "मेरठ": "meerut",
    "ग्वालियर": "gwalior", "जबलपुर": "jabalpur", "रायपुर": "raipur", "प्रयागराज": "prayagraj",
    "इलाहाबाद": "allahabad", "नोएडा": "noida", "गोवा": "goa", "लक्ष्मी": "laxmi",
    "गोरखपुर": "gorakhpur", "अलीगढ़": "aligarh", "झाँसी": "jhansi", "सहारनपुर": "saharanpur",
    "बरेली": "bareilly", "अहमदनगर": "ahmednagar", "सांगली": "sangli", "गुड़गाँव": "gurgaon",
    "लुधियाना": "ludhiana", "गाजियाबाद": "ghaziabad", "शिमला": "shimla", "श्रीनगर": "srinagar",
    "अगरतला": "agartala", "आईजोल": "aizawl", "इंफाल": "imphal", "शिलांग": "shillong",
    "गंगटोक": "gangtok", "ठाणे": "thane",
}
_PIN_PHRASE_ALIASES = {
    "अंडमान और निकोबार द्वीप": "andaman and nicobar islands", "आंध्र प्रदेश": "andhra pradesh",
    "अरुणाचल प्रदेश": "arunachal pradesh", "असम": "assam", "बिहार": "bihar", "चंडीगढ़": "chandigarh",
    "छत्तीसगढ़": "chhattisgarh", "दादर और नगर हवेली और दमन और दीव": "dadra and nagar haveli and daman and diu",
    "दिल्ली": "delhi", "गोवा": "goa", "गुजरात": "gujarat", "हरियाणा": "haryana",
    "हिमाचल प्रदेश": "himachal pradesh", "जम्मू और कश्मीर": "jammu and kashmir", "झारखंड": "jharkhand",
    "कर्नाटक": "karnataka", "केरल": "kerala", "लद्दाख": "ladakh", "लक्षद्वीप": "lakshadweep",
    "मध्य प्रदेश": "madhya pradesh", "महाराष्ट्र": "maharashtra", "मणिपुर": "manipur",
    "मेघालय": "meghalaya", "मिज़ोरम": "mizoram", "मिजोरम": "mizoram", "नागालैंड": "nagaland",
    "ओडिशा": "odisha", "पुडुचेरी": "puducherry", "पंजाब": "punjab", "राजस्थान": "rajasthan",
    "सिक्किम": "sikkim", "तमिल नाडु": "tamil nadu", "तेलंगाना": "telangana", "त्रिपुरा": "tripura",
    "उत्तर प्रदेश": "uttar pradesh", "उत्तराखंड": "uttarakhand", "पश्चिम बंगाल": "west bengal",
}
# Transliterated forms of the same common names, for spelling variants of the Hindi word.
_PIN_FOLDED_ALIASES = {
    "dili": "delhi", "dilli": "delhi", "lakshami": "laxmi", "lakshmi": "laxmi",
    "munbai": "mumbai", "munbi": "mumbai", "shrinagar": "srinagar", "shimala": "shimla",
    "kolakata": "kolkata", "indaur": "indore", "indor": "indore", "pashchim": "west", "paschim": "west",
    "bangal": "bengal", "bangala": "bengal", "aur": "and", "asam": "assam", "gova": "goa",
    "keral": "kerala", "karnatak": "karnataka", "maharashtr": "maharashtra",
    "chandigadh": "chandigarh", "chhattisagarh": "chhattisgarh",
}


def _transliterate(token: str) -> str:
    """One Devanagari (possibly mixed) token to folded Latin: long vowels fold to short ones
    (कल्याण -> kalyan) and a word-final inherent vowel drops (शहाड -> shahad)."""
    pieces: list[str] = []
    inherent: list[bool] = []  # Whether the piece still ends in its inherent "a".
    for ch in token.translate(_DIGITS):
        if ch == "\u093c" and pieces:  # Nukta modifies the consonant just written.
            base = pieces[-1][:-1] if inherent[-1] else pieces[-1]
            pieces[-1] = _NUKTA.get(base, base) + ("a" if inherent[-1] else "")
        elif ch in _CONSONANTS:
            pieces.append(_CONSONANTS[ch] + "a")
            inherent.append(True)
        elif ch in _VOWELS:
            pieces.append(_VOWELS[ch])
            inherent.append(False)
        elif ch in _MATRAS:
            if pieces and inherent[-1]:
                pieces[-1] = pieces[-1][:-1] + _MATRAS[ch]
                inherent[-1] = False
            else:
                pieces.append(_MATRAS[ch])
                inherent.append(False)
        elif ch == "\u094d":  # Virama: close the syllable, dropping its inherent vowel.
            if pieces and inherent[-1]:
                pieces[-1] = pieces[-1][:-1]
                inherent[-1] = False
        elif ch in ("ं", "ँ"):
            if pieces:
                pieces[-1] += "n"
                inherent[-1] = False
            else:
                pieces.append("n")
                inherent.append(False)
        elif ch == "ः":
            if pieces:
                pieces[-1] += "h"
                inherent[-1] = False
            else:
                pieces.append("h")
                inherent.append(False)
        elif ch.isascii() and ch.isalnum():
            pieces.append(ch)
            inherent.append(False)
    if len(pieces) > 1 and inherent[-1] and pieces[-1].endswith("a"):  # Final inherent vowel drops.
        pieces[-1] = pieces[-1][:-1]
    folded = "".join(pieces)
    folded = re.sub(r"aa+", "a", folded)
    folded = re.sub(r"ee+", "i", folded)
    folded = re.sub(r"uu+", "u", folded)
    return _PIN_FOLDED_ALIASES.get(folded, folded)


def norm(text: str) -> str:
    if text.isascii():  # Includes the hot path when building the index from the bundled office list.
        return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))
    tokens = re.findall(r"[a-z0-9\u0900-\u097f]+", unicodedata.normalize("NFC", text).casefold())
    phrase = " ".join(tokens)
    if phrase in _PIN_PHRASE_ALIASES:
        return _PIN_PHRASE_ALIASES[phrase]
    out = []
    for token in tokens:
        if not any("\u0900" <= ch <= "\u097f" for ch in token):
            out.append(token)
        elif token in _PIN_WORD_ALIASES:
            out.append(_PIN_WORD_ALIASES[token])
        elif folded := _transliterate(token):
            out.append(folded)
    return " ".join(out)


class PinBook:
    def __init__(self, data: dict):
        self.states = data["states"]
        self.districts = data["districts"]
        self.subs = data["subs"]
        self.pins: dict[str, tuple[int, int, int, list[str]]] = {
            pin: (s, d, sub, places.split("|") if places else [])
            for pin, (s, d, sub, places) in data["pins"].items()
        }
        # Every word of a place, sub-district or district name points at its PINs.
        self.words: dict[str, set[str]] = {}
        for pin, (_, d, sub, places) in self.pins.items():
            for name in (*places, self.subs[sub], self.districts[d]):
                for word in norm(name).split():
                    self.words.setdefault(word, set()).add(pin)

    def place(self, pin: str) -> dict | None:
        if pin not in self.pins:
            return None
        s, d, sub, places = self.pins[pin]
        return {"pin": pin, "state": self.states[s], "district": self.districts[d], "area": self.subs[sub],
                "places": places}

    def search(self, locality: str, city: str = "", district: str = "", state: str = "") -> list[dict]:
        raw = (locality, city, district, state)
        locality, city, district, state = (norm(part) for part in raw)
        normed = (locality, city, district, state)
        # Never drop an unsupported script and return matches for only the English part.
        if any(ch.isalpha() and not ch.isascii() and not "\u0900" <= ch <= "\u097f"
               for part in raw for ch in part):
            return []
        if any(original.strip() and not folded for original, folded in zip(raw, normed)):
            return []
        # A transliteration is tentative. Require every supplied part to match the same PIN,
        # rather than matching e.g. an unknown locality's generic 'Nagar' or just its city.
        strict = any("\u0900" <= ch <= "\u097f" for part in raw[:3] for ch in part)
        if strict and not state and (city or locality) == "delhi":
            state = "delhi"  # The list also has offices named Delhi in Madhya Pradesh.
        candidates: set[str] = set()
        for part in (locality, city, district):
            for word in part.split():
                if len(word) >= 3:
                    candidates |= self.words.get(word, set())
        scored = []
        for pin in candidates:
            s, d, sub, places = self.pins[pin]
            if state and norm(self.states[s]) != state:
                continue
            names = [norm(label(place)) for place in places]
            area, dist, state_name = norm(self.subs[sub]), norm(self.districts[d]), norm(self.states[s])
            if strict:
                if district and not set(district.split()) <= set(dist.split()):
                    continue
                names_here = [set(name.split()) for name in (*names, area, dist, state_name)]
                if any(part and not any(set(part.split()) <= words for words in names_here)
                       for part in (locality, city)):
                    continue
            score, best = 0.0, None
            for target, exact, partial in ((locality, 10, 6), (city, 5, 3)):
                if not target:
                    continue
                for place, raw in zip(names, places):
                    hit = exact if place == target else partial if target in place.split() or place.startswith(target) else 0
                    if hit > score:
                        score, best = hit, raw
                # "Kalyan" the taluka, "Delhi" in "East Delhi", "Bangalore" for the city's offices.
                words = set(target.split())
                if any(words <= set(name.split()) for name in (area, dist, state_name)):
                    score += 2
            if district and district in (dist, area):
                score += 2
            if score:
                scored.append([score, len(places), pin, best or self.subs[sub], d])
        if scored:
            top = max(scored, key=lambda row: (row[0], row[1]))
            for row in scored:  # Neighbours of the best match before same-named places elsewhere.
                row[0] += 1 if row[4] == top[4] else 0
        scored.sort(key=lambda row: (-row[0], -row[1], row[2]))
        return [
            {**self.place(pin), "label": f"{pin} · {label(name)}"} for _, _, pin, name, _ in scored[:MAX_RESULTS]
        ]


def label(place: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", place).strip() or place


@lru_cache(maxsize=1)
def book() -> PinBook:
    return PinBook(json.loads(gzip.decompress(PIN_DATA.read_bytes())))


def find_pin(locality: str, city: str = "", district: str = "", state: str = "") -> str:
    """Tool result for the model: up to three PINs with their area, best first."""
    if not any(part.strip() for part in (locality, city, district)):
        return "refused: Give the locality, area or city name."
    results = book().search(locality, city, district, state)
    if not results:
        unrecognised = any(not part.isascii() for part in (locality, city, district, state))
        if unrecognised:
            return ("No PIN found for that place in the spelling given. Do not guess a PIN: ask the owner to spell "
                    "the locality or city in English letters, give a nearby landmark or city in English letters, "
                    "or type the six-digit PIN directly.")
        return ("No PIN found for that place. Ask the owner for a nearby landmark, area or the city, "
                "or to type the six-digit PIN directly.")
    lines = [
        f"{row['label']} ({', '.join(dict.fromkeys(p for p in (row['area'], row['district'], row['state']) if p != 'NA'))})"
        for row in results
    ]
    return ("PIN matches, best first: " + "; ".join(lines) + ". Offer them as tap options with ask_input "
            "name=pin, options exactly as labelled here; the owner can also type their PIN.")


# ------------------------------------------------------------------------------------------------------------
# NIC-2008 search and validation helpers.

DATA = Path(__file__).parent / "data"
# Adapted from Bizki's NIC index. Titles stay official and codes keep their leading zeros.
TOKEN = re.compile(r"[\w\u0900-\u097f]+(?:-[\w\u0900-\u097f]+)*")
STOP = {"and", "the", "for", "with", "other", "etc", "service", "services"}
# Two-letter words that are real business words. Other strings of length 1–2 are dropped.
SHORT_OK = {"dj", "ca", "ac", "tv", "pc", "pg"}
# Postpositions and fillers. Dropped on both the query and the keyword so the rest can match.
HI_STOP = {
    "के", "का", "की", "को", "से", "में", "ने", "पर", "भी", "ही", "तो", "और", "या",
    "है", "हैं", "हो", "यह", "वह", "एक", "लिए", "कर", "मेरे", "मेरी", "मेरा",
    "अपना", "अपनी", "हम", "मैं", "जो", "कि", "नहीं", "नही", "इस", "उस", "तक",
    "था", "थे", "थी", "हूं", "हूँ", "रहा", "रही", "रहे",
}
# A curated keyword phrase that sits inside the query must beat any title-only overlap.
# +40 per word so a longer phrase beats a shorter one by more than title IDF can make up.
KEYWORD_HIT = 120.0
KEYWORD_WORD = 40.0
MIN_TITLE_SCORE = 2.0
TAGS = {
    "excluded": "excluded: not covered by Udyam",
    "trade": "trade: Udyam benefits limited to priority sector lending",
}


class NicError(ValueError):
    """Reason a NIC code or query was rejected."""


def tsv_rows(filename: str) -> list[list[str]]:
    try:
        lines = (DATA / "nic" / filename).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [line.split("\t") for line in lines if line and not line.startswith("#")][1:]


@cache
def nic_keywords() -> dict[str, dict]:
    try:
        entries = json.loads((DATA / "nic.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(entries, list):
        return {}
    return {str(entry["code"]): entry for entry in entries if isinstance(entry, dict) and "code" in entry}


@cache
def nic_titles() -> dict[str, str]:
    return {row[0]: row[1] for row in tsv_rows("nic2008.tsv") if len(row) == 2}


@cache
def nic_rules() -> list[tuple[str, str]]:
    rules = [(row[0], row[1]) for row in tsv_rows("udyam_excluded.tsv") if len(row) >= 2]
    return sorted(rules, key=lambda rule: -len(rule[0]))


def nic_rule(code: str) -> str:
    return next((rule for prefix, rule in nic_rules() if code.startswith(prefix)), "")


def check_nic(value: str) -> None:
    match = re.fullmatch(r"([0-9]{5})(?: (?:[-–—] )?(.+))?", value)
    if not match or (title := nic_titles().get(match[1])) is None:
        raise NicError("Use a five-digit NIC-2008 code from find_nic.")
    if nic_rule(match[1]) == "excluded":
        raise NicError("This NIC code is excluded: not covered by Udyam.")
    if match[2] and match[2].casefold() != title.casefold():
        raise NicError("Use the five-digit code alone or include its official title from find_nic.")


def _devanagari(word: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in word)


def stem(word: str) -> str:
    if _devanagari(word):
        return word
    for suffix, replacement in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", ""), ("e", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not (
            suffix == "s" and word.endswith("ss")
        ):
            return word[:-len(suffix)] + replacement
    return word


def words(text: str) -> set[str]:
    terms = set()
    text = unicodedata.normalize("NFC", text)
    for word in TOKEN.findall(text.casefold()):
        parts = {word.replace("-", ""), *word.split("-")}
        for part in parts:
            if not part or part in STOP or part in HI_STOP:
                continue
            if _devanagari(part):
                if len(part) >= 2:
                    terms.add(part)
                continue
            if len(part) <= 2 and part not in SHORT_OK:
                continue
            terms.add(stem(part))
            if part.endswith("ves") and len(part) >= 6:
                terms.add(part[:-3] + "f")
    return terms


@cache
def nic_aliases() -> dict[str, tuple[frozenset[str], ...]]:
    aliases = {}
    for code, entry in nic_keywords().items():
        phrases = tuple(
            frozenset(tokens)
            for keyword in entry.get("keywords", [])
            if (tokens := words(str(keyword)))
        )
        if phrases:
            aliases[code] = phrases
    return aliases


def keyword_bonus(wanted: set[str], aliases: tuple[frozenset[str], ...]) -> float:
    best = 0.0
    for alias in aliases:
        if alias <= wanted:
            best = max(best, KEYWORD_HIT + KEYWORD_WORD * len(alias))
    return best


@cache
def nic_index() -> tuple[dict[str, set[str]], dict[str, float]]:
    terms = {code: words(title) for code, title in nic_titles().items()}
    frequency = Counter(word for group in terms.values() for word in group)
    weights = {word: math.log(len(terms) / count) for word, count in frequency.items()}
    return terms, weights


def nic_activity_hint(code: str) -> str:
    activity = nic_keywords().get(code, {}).get("activity")
    if activity in ("Manufacturing", "Services"):
        return activity
    if activity == "Trading" or 45 <= int(code[:2]) <= 47:
        return "Services"
    if 10 <= int(code[:2]) <= 33:
        return "Manufacturing"
    return "Services"


async def find_nic(query: str) -> str:
    if not isinstance(query, str) or not query.strip():
        raise NicError("Describe the business activity.")
    query = query.strip()
    titles = nic_titles()
    if query.isascii() and query.isdigit():
        hits = sorted(code for code in titles if code.startswith(query))
    else:
        terms, weights = nic_index()
        wanted = words(query)
        # Home and delivery add context to an activity, so they only count in curated aliases.
        title_query = wanted - words("home delivery")
        scores = {}
        for code, group in terms.items():
            overlap = title_query & group
            if len(overlap) * 2 >= len(title_query):
                score = sum(weights[word] for word in sorted(overlap))
                if score >= MIN_TITLE_SCORE:
                    scores[code] = score
        for code, aliases in nic_aliases().items():
            if code in titles and (bonus := keyword_bonus(wanted, aliases)):
                scores[code] = scores.get(code, 0.0) + bonus
        best = max(scores.values(), default=0)
        hits = sorted(
            (code for code, score in scores.items() if score > 0 and score >= best / 3),
            key=lambda code: (-scores[code], code),
        )
    matches = []
    for code in hits[:5]:
        match = {"code": code, "title": titles[code], "activity_hint": nic_activity_hint(code)}
        if note := TAGS.get(nic_rule(code)):
            match["note"] = note
        matches.append(match)
    return json.dumps(matches, ensure_ascii=False)


# ------------------------------------------------------------------------------------------------------------
# Lists the practice portal loads once: districts per state (from the PIN data) and NIC-2008 titles. The
# portal's State, District and DIC dropdowns and its three NIC dropdowns read these, so what the assistant fills
# (a district from a PIN, a five-digit NIC code) is always one of the options shown.

@lru_cache(maxsize=1)
def portal_data() -> dict:
    pins = book()
    districts: dict[str, set[str]] = {state: set() for state in pins.states}
    for s, d, _, _ in pins.pins.values():
        name = pins.districts[d]
        if name and name != "NA":
            districts[pins.states[s]].add(name)
    heads = {row[0]: row[1] for row in tsv_rows("nic2008_heads.tsv") if len(row) == 2}
    codes = {code: title for code, title in nic_titles().items() if nic_rule(code) != "excluded"}
    for code, title in codes.items():  # MoSPI's list has a code (20313) whose class has no row of its own.
        heads.setdefault(code[:4], title)
    return {
        "districts": {state: sorted(names) for state, names in sorted(districts.items())},
        "nic": {
            "divisions": {code: title for code, title in heads.items() if len(code) == 2},
            "classes": {code: title for code, title in heads.items() if len(code) == 4},
            "codes": codes,
        },
    }
