"""NIC-2008 search and validation helpers."""

import json
import math
import re
from collections import Counter
from functools import cache
from pathlib import Path

DATA = Path(__file__).parent / "data"
# Adapted from Bizki's NIC index. Titles stay official and codes keep their leading zeros.
TOKEN = re.compile(r"[\w\u0900-\u097f]+(?:-[\w\u0900-\u097f]+)*")
STOP = {"and", "the", "for", "with", "other", "etc", "service", "services"}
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


def stem(word: str) -> str:
    for suffix, replacement in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", ""), ("e", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not (
            suffix == "s" and word.endswith("ss")
        ):
            return word[:-len(suffix)] + replacement
    return word


def words(text: str) -> set[str]:
    terms = set()
    for word in TOKEN.findall(text.casefold()):
        parts = {word.replace("-", ""), *word.split("-")}
        for part in parts:
            if len(part) > 2 and part not in STOP:
                terms.add(stem(part))
                if part.endswith("ves") and len(part) >= 6:
                    terms.add(part[:-3] + "f")
    return terms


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
        scores = {code: sum(weights[word] for word in sorted(wanted & group)) for code, group in terms.items()}
        for code, entry in nic_keywords().items():
            if code in scores:
                aliases = [words(str(keyword)) for keyword in entry.get("keywords", [])]
                scores[code] += max((len(wanted & alias) * 8 for alias in aliases), default=0)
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
