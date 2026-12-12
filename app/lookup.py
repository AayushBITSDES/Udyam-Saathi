"""Bundled reference data: states, PIN codes (India Post office list, GeoNames, CC BY 4.0), NIC 2008
activity codes, and the portal's lookup data. All read from app/data at first use."""

import asyncio
import gzip
import json
import logging
import math
import re
import threading
import unicodedata
from collections import Counter
from functools import cache, lru_cache
from pathlib import Path

LOG = logging.getLogger(__name__)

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


def norm(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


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
        locality, city, district, state = (norm(part) for part in (locality, city, district, state))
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


_PIN_LOCK = threading.Lock()
_pin_book: PinBook | None = None


def _load_pin_book() -> PinBook:
    return PinBook(json.loads(gzip.decompress(PIN_DATA.read_bytes())))


def book() -> PinBook:
    """The shared PIN book, built at most once across threads.

    Building it (decompress, parse, word index) takes a noticeable chunk of a second, so
    concurrent first uses — the event loop, the portal-data threadpool — must not each
    build their own copy. Waiters block on the lock in their own thread while the one
    builder runs. A failed build is not cached: the next call retries, so data restored
    after a missing/malformed file is picked up without a restart.
    """
    global _pin_book
    if _pin_book is None:
        with _PIN_LOCK:
            if _pin_book is None:
                _pin_book = _load_pin_book()
    return _pin_book


def _clear_pin_book() -> None:
    global _pin_book
    with _PIN_LOCK:
        _pin_book = None


# Tests (and the old lru_cache interface) call book.cache_clear().
book.cache_clear = _clear_pin_book  # type: ignore[attr-defined]


def book_or_none() -> PinBook | None:
    """The PIN book, or None when the bundled data is missing or malformed. Logs the type only."""
    try:
        return book()
    except Exception as exc:
        LOG.info("pin_book_unavailable %s", type(exc).__name__)
        return None


def pin_place(pin: str) -> dict | None:
    """State/district/area for a PIN, or None when unknown or the PIN book is unavailable."""
    available = book_or_none()
    return available.place(pin) if available is not None else None


async def prewarm_pin_book() -> bool:
    """Build the shared PIN book in a thread, once, before first use. Never raises.

    Startup awaits this so the first owner lookup does not construct the book on the
    event loop; a missing or malformed data file only disables PIN lookups (see
    find_pin / pin_place), it must not stop the app from starting.
    """
    try:
        await asyncio.to_thread(book)
    except Exception as exc:
        LOG.info("pin_book_unavailable %s", type(exc).__name__)
        return False
    return True


def find_pin(locality: str, city: str = "", district: str = "", state: str = "") -> str:
    """Tool result for the model: up to three PINs with their area, best first."""
    if not any(part.strip() for part in (locality, city, district)):
        return "refused: Give the locality, area or city name."
    available = book_or_none()
    if available is None:
        return "No PIN found for that place. Ask the owner for a nearby landmark, area or the city."
    results = available.search(locality, city, district, state)
    if not results:
        return "No PIN found for that place. Ask the owner for a nearby landmark, area or the city."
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
    # PIN data unavailable: empty district lists (the portal adds filled values as their
    # own options), with the NIC lists below still served. This cached fallback lasts
    # until a restart, like the rest of this cache; find_pin retries on every call.
    pins = book_or_none()
    districts: dict[str, set[str]] = {state: set() for state in (pins.states if pins else STATES)}
    if pins is not None:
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
