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
# What find_nic sends out to be embedded is a few words about the work, never an identity number. Refused before
# anything leaves: four digits with nothing but spaces or punctuation between them (however Aadhaar, PAN, account
# numbers, OTPs and phones are written), six digits anywhere, four numbers in all (digits or number words, English
# or Hindi), any mention of an ID or OTP, and a long text.
MAX_DESCRIPTION = 160
MAX_DIGITS = 5
MAX_NUMBERS = 3
DIGIT_RUN = re.compile(r"\d(?:[\W_]*\d){3,}")
NUMBER_WORDS = frozenset("""
    zero nil one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen
    seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand lakh double
    triple shunya shoonya sunya ek do teen char chaar panch paanch paach chhe chhah saat aath nau das
    शून्य एक दो तीन चार पांच पाँच छह छः छे सात आठ नौ दस
""".split())
WORDS = re.compile(r"[\w\u0900-\u097f]+")  # Devanagari vowel signs are not \w, so the block is named.
ID_TERMS = re.compile(
    r"\b(?:otp|one[\W_]*time|aadhaa?r|adhaa?r|uidai|pan[\W_]*(?:card|no|num(?:ber)?)|permanent[\W_]*account"
    r"|account[\W_]*(?:no|num(?:ber)?)|a/c|acct|ifsc|password|passcode|pin[\W_]*code|cvv)\b"
    r"|आधार|ओटीपी|पैन|खाता", re.I)
# EmbeddingGemma is trained with a task prefix on every text and the API does not add it (Sarvam's model page).
PREFIXES = {"embeddinggemma-2": ("task: search result | query: ", "title: none | text: ")}
SEPARATOR = "|"
TAGS = {
    "excluded": "excluded: not covered by Udyam",
    "trade": "trade: Udyam benefits limited to priority sector lending",
}
ENTRY = re.compile(r"([0-9]{5})(?: (?:[-–—] )?(.+))?")
NIC_RULES = frozenset({"excluded", "allowed", "trade"})
# Division (2 digits), class (4) or sub-class (5) prefixes, as in udyam_excluded.tsv.
NIC_PREFIX = re.compile(r"[0-9]{2}|[0-9]{4}|[0-9]{5}")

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
    """Eligibility rules from udyam_excluded.tsv, longest prefix first.

    Fail closed: a missing, unreadable, empty or malformed file raises NicError instead of returning no rules
    (which would let excluded codes through). `cache` does not cache exceptions, so a restored file is picked up
    on the next call."""
    invalid = NicError("NIC eligibility rules are unavailable or invalid.")
    try:
        lines = (DATA / "udyam_excluded.tsv").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        raise invalid from None
    rows = [line.split("\t") for line in lines if line.strip() and not line.startswith("#")]
    if not rows or rows[0][:2] != ["prefix", "rule"]:
        raise invalid
    rules: dict[str, str] = {}
    for row in rows[1:]:
        if len(row) < 2 or not NIC_PREFIX.fullmatch(row[0]) or row[1] not in NIC_RULES or row[0] in rules:
            raise invalid
        rules[row[0]] = row[1]
    if "excluded" not in rules.values():
        raise invalid
    return sorted(rules.items(), key=lambda rule: -len(rule[0]))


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
    nic_rules()  # Fail closed: never validate a code without eligibility rules.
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


def check_description(query: str) -> None:
    words = WORDS.findall(query.casefold())
    numbers = sum(word in NUMBER_WORDS or word.isdigit() for word in words)
    digits = sum(char.isdigit() for char in query)
    if (len(query) > MAX_DESCRIPTION or digits > MAX_DIGITS or numbers > MAX_NUMBERS or DIGIT_RUN.search(query)
            or ID_TERMS.search(query)):
        raise NicError("Describe only the kind of work, in a few words, with no numbers or ID details.")


def unit_vectors(response, count: int, size: int | None = None) -> list[list[float]]:
    """One finite, non-zero vector per text, in input order and all one size, or the batch is refused."""
    items = sorted(response.data, key=lambda item: item.index)
    if [item.index for item in items] != list(range(count)):
        raise ValueError("embedding batch does not match its input")
    vectors = []
    for item in items:
        vector = [float(x) for x in item.embedding]
        length = math.sqrt(sum(x * x for x in vector))
        if not vector or not math.isfinite(length) or length == 0 or len(vector) != (size or len(vector)):
            raise ValueError("embedding has the wrong shape")
        size = len(vector)
        vectors.append([x / length for x in vector])
    return vectors


class NicSearch:
    """Embedding search over every NIC code. The code vectors are made at startup (warm), or else on the first
    search, and kept; a failed or malformed batch leaves nothing cached, so the next search tries again."""

    def __init__(self, client, model: str):
        self.client, self.model = client, model
        self.query_prefix, self.document_prefix = PREFIXES.get(model, ("", ""))
        self.codes: list[str] = []
        self.vectors: list[list[float]] = []
        self.lock = asyncio.Lock()

    async def embed(self, texts: list[str], size: int | None = None) -> list[list[float]]:
        response = await self.client.embeddings.create(model=self.model, input=texts)
        return unit_vectors(response, len(texts), size)

    async def ready(self) -> None:
        async with self.lock:
            if self.vectors:
                return
            documents = nic_documents()
            texts = [self.document_prefix + text for text in documents.values()]
            async with asyncio.TaskGroup() as group:  # One batch failing cancels and awaits the rest.
                batches = [group.create_task(self.embed(texts[i:i + EMBED_BATCH]))
                           for i in range(0, len(texts), EMBED_BATCH)]
            vectors = [vector for batch in batches for vector in batch.result()]
            if len(vectors) != len(documents) or len({len(vector) for vector in vectors}) != 1:
                raise ValueError("embedding batches disagree")
            self.codes, self.vectors = list(documents), vectors

    async def warm(self) -> None:
        """Make the code vectors at startup, so the first owner does not wait; a failure leaves it to the search."""
        try:
            await self.ready()
        except Exception as exc:
            LOG.info("nic_search_warm_failed %s", type(exc).__name__)

    async def __call__(self, query: str) -> list[str]:
        check_description(query)
        await self.ready()
        [target] = await self.embed([self.query_prefix + query], len(self.vectors[0]))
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
    nic_rules()  # Fail closed: never offer codes without eligibility rules.
    if query.isascii() and query.isdigit():
        if len(query) == 5 and query in nic_titles():
            return json.dumps([nic_match(query)], ensure_ascii=False)
        if len(query) in (2, 4):
            return json.dumps(nic_browse(query), ensure_ascii=False)
        raise NicError("Use two digits for a division, four for a class, or a five-digit code.")
    check_description(query)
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
