"""NIC-2008 activity codes: the official list, Udyam's exclusions, validation, and find_nic.

find_nic does not match words. It embeds the assistant's English description of the owner's work and returns the
ten codes whose official title and everyday English names are nearest in meaning; the assistant picks from those.
When the search fails, the assistant browses the list by digits instead. Either way a code only ever comes from
the data."""

import asyncio
import json
import logging
import math
import operator
import re
from collections.abc import Awaitable, Callable
from functools import cache
from pathlib import Path

LOG = logging.getLogger(__name__)
DATA = Path(__file__).parent / "data" / "nic"
MAX_MATCHES = 10
MAX_ACTIVITIES = 3
SEARCH_TIMEOUT_S = 20.0
EMBED_BATCH = 64
SEPARATOR = "|"
TAGS = {
    "excluded": "excluded: not covered by Udyam",
    "trade": "trade: Udyam benefits limited to priority sector lending",
}
ENTRY = re.compile(r"([0-9]{5})(?: (?:[-–—] )?(.+))?")

Search = Callable[[str], Awaitable[list[str]]]


class NicError(ValueError):
    """Reason a NIC code or query was rejected."""


# ------------------------------------------------------------------------------------------------------------
# The bundled lists (app/data/nic): official codes and heads, Udyam's exclusion rules, everyday names.

def tsv_rows(filename: str) -> list[list[str]]:
    try:
        lines = (DATA / filename).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [line.split("\t") for line in lines if line and not line.startswith("#")][1:]


@cache
def nic_titles() -> dict[str, str]:
    return {row[0]: row[1] for row in tsv_rows("nic2008.tsv") if len(row) == 2}


@cache
def nic_names() -> dict[str, str]:
    return {row[0]: row[1] for row in tsv_rows("nic_names.tsv") if len(row) == 2}


@cache
def nic_rules() -> list[tuple[str, str]]:
    rules = [(row[0], row[1]) for row in tsv_rows("udyam_excluded.tsv") if len(row) >= 2]
    return sorted(rules, key=lambda rule: -len(rule[0]))


def nic_rule(code: str) -> str:
    return next((rule for prefix, rule in nic_rules() if code.startswith(prefix)), "")


@cache
def nic_lists() -> dict[str, dict[str, str]]:
    """Divisions, classes and codes Udyam covers: the portal's three dropdowns and find_nic's browsing."""
    heads = {row[0]: row[1] for row in tsv_rows("nic2008_heads.tsv") if len(row) == 2}
    codes = {code: title for code, title in nic_titles().items() if nic_rule(code) != "excluded"}
    for code, title in codes.items():  # MoSPI's list has a code (20313) whose class has no row of its own.
        heads.setdefault(code[:4], title)
    return {
        "divisions": {code: title for code, title in heads.items()
                      if len(code) == 2 and any(c.startswith(code) for c in codes)},
        "classes": {code: title for code, title in heads.items()
                    if len(code) == 4 and any(c.startswith(code) for c in codes)},
        "codes": codes,
    }


def nic_activity_hint(code: str) -> str:
    """Udyam's Major Activity: divisions 10-33 make goods; trade (45-47) and everything else count as Services."""
    return "Manufacturing" if 10 <= int(code[:2]) <= 33 else "Services"


def check_nic(value: str) -> None:
    """One to three activities, main first, separated by |: each a code alone or a code and its official title."""
    entries = [entry.strip() for entry in value.split(SEPARATOR)]
    if not 1 <= len(entries) <= MAX_ACTIVITIES:
        raise NicError(f"Give one to {MAX_ACTIVITIES} NIC codes, the main activity first, separated by '{SEPARATOR}'.")
    codes = []
    for entry in entries:
        match = ENTRY.fullmatch(entry)
        if not match or (title := nic_titles().get(match[1])) is None:
            raise NicError("Use a five-digit NIC-2008 code from find_nic.")
        if nic_rule(match[1]) == "excluded":
            raise NicError(f"NIC code {match[1]} is excluded: not covered by Udyam.")
        if match[2] and match[2].casefold() != title.casefold():
            raise NicError("Use the five-digit code alone or include its official title from find_nic.")
        codes.append(match[1])
    if len(set(codes)) != len(codes):
        raise NicError("List each NIC code once.")


# ------------------------------------------------------------------------------------------------------------
# find_nic: the nearest codes by meaning; browsing by digits when the search cannot run.

def nic_documents() -> dict[str, str]:
    """What each code is searched by: its official title and its everyday English names."""
    names = nic_names()
    return {code: f"{title}. {names[code]}" if code in names else title for code, title in sorted(nic_titles().items())}


def unit(vector: list[float]) -> list[float]:
    length = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / length for x in vector]


class NicSearch:
    """Embedding search over every NIC code. The code vectors are made once, on the first search, and kept."""

    def __init__(self, client, model: str):
        self.client, self.model = client, model
        self.codes: list[str] = []
        self.vectors: list[list[float]] = []
        self.lock = asyncio.Lock()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        response = await self.client.embeddings.create(model=self.model, input=texts)
        return [unit(item.embedding) for item in response.data]

    async def ready(self) -> None:
        async with self.lock:
            if self.vectors:
                return
            documents = nic_documents()
            texts = list(documents.values())
            parts = await asyncio.gather(*(self.embed(texts[i:i + EMBED_BATCH])
                                           for i in range(0, len(texts), EMBED_BATCH)))
            self.codes, self.vectors = list(documents), [vector for part in parts for vector in part]

    async def warm(self) -> None:
        """Make the code vectors at startup, so the first owner does not wait; a failure leaves it to the search."""
        try:
            await self.ready()
        except Exception as exc:
            LOG.info("nic_search_warm_failed %s", type(exc).__name__)

    async def __call__(self, query: str) -> list[str]:
        await self.ready()
        [target] = await self.embed([query])
        scores = [sum(map(operator.mul, target, vector)) for vector in self.vectors]
        best = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:MAX_MATCHES]
        return [self.codes[i] for i in best]


def nic_match(code: str) -> dict:
    match = {"code": code, "title": nic_titles()[code], "activity_hint": nic_activity_hint(code)}
    if names := nic_names().get(code):
        match["everyday"] = names
    if note := TAGS.get(nic_rule(code)):
        match["note"] = note
    return match


def nic_browse(prefix: str) -> list[dict]:
    """Nothing lists the divisions, two digits a division's classes, four digits a class's codes."""
    lists = nic_lists()
    if len(prefix) == 4:
        return [nic_match(code) for code in sorted(lists["codes"]) if code.startswith(prefix)]
    level, size = ("class", 4) if prefix else ("division", 2)
    heads = lists["classes"] if prefix else lists["divisions"]
    return [{"code": code, "title": title, "level": level}
            for code, title in sorted(heads.items()) if len(code) == size and code.startswith(prefix)]


async def find_nic(query: str, search: Search | None = None) -> str:
    if not isinstance(query, str) or not query.strip():
        raise NicError("Describe the business activity.")
    query = query.strip()
    if query.isascii() and query.isdigit():
        if len(query) == 5 and query in nic_titles():
            return json.dumps([nic_match(query)], ensure_ascii=False)
        if len(query) in (2, 4):
            return json.dumps(nic_browse(query), ensure_ascii=False)
        raise NicError("Use two digits for a division, four for a class, or a five-digit code.")
    codes: list[str] = []
    if search is not None:
        try:
            found = await asyncio.wait_for(search(query), SEARCH_TIMEOUT_S)
            codes = list(dict.fromkeys(code for code in found if code in nic_titles()))[:MAX_MATCHES]
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # The search is a convenience: browsing still reaches every code.
            LOG.info("nic_search_failed %s", type(exc).__name__)
    if not codes:
        return json.dumps(nic_browse(""), ensure_ascii=False)
    return json.dumps([nic_match(code) for code in codes], ensure_ascii=False)
