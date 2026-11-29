"""NIC-2008 search and validation helpers."""

import json
import math
import re
import unicodedata
from collections import Counter
from functools import cache
from pathlib import Path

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
    titles = {row[0]: row[1] for row in tsv_rows("nic2008.tsv") if len(row) == 2}
    return titles or {
        "56210": "Event catering",
        **{code: str(entry["title"]) for code, entry in nic_keywords().items() if "title" in entry},
    }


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
