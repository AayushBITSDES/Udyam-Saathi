"""Form tools. Vault contents only leave this module in portal_fill events."""

import json
import math
import re
from collections import Counter
from datetime import datetime
from functools import cache
from pathlib import Path

from .redact import redact
from .session import VAULT_KINDS, Fact, Send, Session

DATA = Path(__file__).parent / "data"
ORGANISATIONS = (
    "Proprietary", "Hindu Undivided Family", "Partnership", "Co-Operative",
    "Private Limited Company", "Public Limited Company", "Self Help Group",
    "Limited Liability Partnership", "Society", "Trust", "Others",
)
ACTIVITIES = ("Manufacturing", "Services", "Trading")
WORKERS = ("workers_male", "workers_female")
AMOUNTS = ("investment", "turnover")
COUNTS = (*WORKERS, *AMOUNTS)
# Adapted from Bizki's skills/formats.py. These checks preserve the owner's string.
PHONE = re.compile(r"\+?[0-9 -]+")
AMOUNT = re.compile(r"[0-9]+(?:,[0-9]+)*")
# Must match the mock portal's state dropdown (web/portal/data.js STATES).
STATES = (
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
    "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
    "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal",
)
PIN = re.compile(r"[1-9][0-9]{5}")
TEXT_FIELDS = ("name", "mobile", "business_name", "address", "district", "state", "pin",
               "start_date", "nic_code", "ifsc")
FIELDS = (*TEXT_FIELDS, "organisation_type", "activity", *COUNTS, *VAULT_KINDS)


def function(name: str, description: str, /, **properties: dict) -> dict:
    return {
        "type": "function", "name": name, "description": description, "strict": True,
        "parameters": {
            "type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False,
        },
    }


STRING = {"type": "string"}
INTEGER = {"type": "integer"}
NAMES = {"type": "array", "items": {**STRING, "enum": list(FIELDS)}}

TOOLS = [
    function("ask_secure", "Open the secure box and ask the owner to enter the value there.",
             kind={**STRING, "enum": list(VAULT_KINDS)}, prompt=STRING),
    function("save_field", "Save a regular field as pending, then read it back for approval. "
             "Use digits for counts and rupee amounts, and a code from find_nic for nic_code.",
             name={**STRING, "enum": [name for name in FIELDS if name not in VAULT_KINDS]},
             value=STRING),
    function("read_back", "Mark the pending fields you are reading back in this reply. Only these can be "
             "confirmed after the owner's next yes. For a secure value from a photo, ask the owner to check "
             "the masked value on their screen.", names=NAMES),
    function("confirm_fields", "Confirm the fields you read back in your last reply, once the owner says yes.",
             names=NAMES),
    function("fill_portal", "Fill the mock portal with confirmed fields or values in the secure box.",
             names=NAMES),
    function("portal_action", "Generate the mock OTP or switch tabs. The owner enters the OTP.",
             action={**STRING, "enum": ["generate_otp", "show_portal", "show_chat"]}),
    function("find_nic", "Find up to five NIC codes matching a business activity.", query=STRING),
    function("classify", "Classify an enterprise. Use rupees for investment and turnover.",
             investment=INTEGER, turnover=INTEGER),
]


class Refused(ValueError):
    """A short, model-safe reason a tool could not run."""


def clean_field(name: str, value: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise Refused("Provide a nonempty string without surrounding whitespace.")
    if name in ("organisation_type", "activity"):
        choices = ORGANISATIONS if name == "organisation_type" else ACTIVITIES
        if value not in choices:
            raise Refused("Use the exact spelling of an allowed option.")
    if name in WORKERS and not (value.isascii() and value.isdigit()):
        raise Refused("Use a whole number, like 0 or 3.")
    if name in AMOUNTS and not AMOUNT.fullmatch(value):
        raise Refused("Use whole rupees in digits, like 50000 or 50,000.")
    if name == "state":
        match = next((state for state in STATES if state.casefold() == value.casefold()), None)
        if match is None:
            raise Refused("Use the state's English name, like Maharashtra.")
        value = match
    if name == "start_date":
        try:
            if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", value):
                raise ValueError
            if not 1900 <= datetime.strptime(value, "%d/%m/%Y").year <= 2100:
                raise ValueError
        except ValueError:
            raise Refused("Use a valid date in DD/MM/YYYY format.") from None
    if name == "pin" and not PIN.fullmatch(value):
        raise Refused("Use a six-digit PIN code, like 421301.")
    if name == "mobile" and not (
        PHONE.fullmatch(value) and 10 <= sum(char.isdigit() for char in value) <= 13
    ):
        raise Refused("Use a phone number with 10 to 13 digits.")
    if name == "ifsc" and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", value):
        raise Refused("Use an 11-character uppercase IFSC with zero in the fifth position.")
    if name == "nic_code":
        check_nic(value)
    return value


def field_event(name: str, fact: Fact) -> dict:
    return {"type": "field", "name": name, "status": fact.status, "display": fact.value}


def check_names(names: list[str]) -> list[str]:
    if not isinstance(names, list) or not names or any(name not in FIELDS for name in names):
        raise Refused("Provide a nonempty list of known field names.")
    return list(dict.fromkeys(names))


class ToolRunner:
    def __init__(self, session: Session, send: Send, confirmable: dict[str, Fact]):
        self.session = session
        self.send = send
        self.confirmable = confirmable

    async def run(self, tool: str, args: dict) -> str:
        handlers = {
            "ask_secure": self.ask_secure, "save_field": self.save_field, "read_back": self.read_back,
            "confirm_fields": self.confirm_fields, "fill_portal": self.fill_portal,
            "portal_action": self.portal_action, "find_nic": find_nic, "classify": classify,
        }
        if tool not in handlers:
            return "refused: Unknown tool."
        try:
            return await handlers[tool](**args)
        except Refused as exc:
            return f"refused: {exc}"
        except TypeError:
            return "refused: Invalid tool arguments."

    async def ask_secure(self, kind: str, prompt: str) -> str:
        if kind not in VAULT_KINDS or not isinstance(prompt, str) or not prompt.strip():
            raise Refused("Provide a secure field kind and a prompt.")
        prompt, _ = redact(self.session.mask_vault(prompt))
        await self.send({"type": "secure_box", "kind": kind, "prompt": prompt})
        return "Secure box opened. Wait for the owner to enter the value."

    async def save_field(self, name: str, value: str) -> str:
        if name in VAULT_KINDS:
            raise Refused("Use the secure box for this field.")
        if name not in FIELDS:
            raise Refused("Unknown field.")
        value = clean_field(name, value)
        if self.session.mask_vault(value) != value or " HIDDEN – " in value:
            raise Refused("A hidden value cannot be saved in a regular field.")
        fact = Fact(value, "pending")
        self.session.facts[name] = fact
        await self.send(field_event(name, fact))
        return f"{name} is pending. Read it back and wait for the owner to confirm."

    async def read_back(self, names: list[str]) -> str:
        staged, values, shown = {}, [], []
        for name in check_names(names):  # Check every name before staging any, so a refusal stages nothing.
            if name in VAULT_KINDS:
                if name not in self.session.vault_pending:
                    raise Refused(f"{name} has no secure value waiting for a check.")
                staged[name] = Fact("", "pending")
                values.append(f"{name}: [masked, shown on the owner's screen]")
                shown.append({"name": name, "display": f"XXXX XXXX {self.session.vault[name][-4:]}"})
                continue
            fact = self.session.facts.get(name)
            if fact is None or fact.status != "pending":
                raise Refused(f"{name} has no pending value.")
            staged[name] = fact
            values.append(f"{name}: {fact.value}")
            shown.append({"name": name, "display": fact.value})
        # The owner sees exactly what they are approving, whatever the spoken reply says.
        await self.send({"type": "readback", "lang": self.session.lang, "items": shown})
        self.session.read_back.update(staged)
        return "Read these back and ask for a yes: " + "; ".join(values)

    async def confirm_fields(self, names: list[str]) -> str:
        names = check_names(names)
        for name in names:
            if name in VAULT_KINDS:
                if name in self.session.vault_pending and name not in self.confirmable:
                    raise Refused(f"Call read_back for {name} and wait for the owner's yes first.")
                if name not in self.session.vault:
                    raise Refused(f"{name} has no secure value.")
                continue
            fact = self.session.facts.get(name)
            if fact is None:
                raise Refused(f"{name} has no pending regular value.")
            if fact.status == "pending" and self.confirmable.get(name) is not fact:
                raise Refused(f"Call read_back for {name}, read it back and wait for the owner's yes first.")
        for name in names:
            if name in VAULT_KINDS:
                if name in self.session.vault_pending:
                    self.session.vault_pending.discard(name)
                    value = self.session.vault[name]
                    await self.send({"type": "field", "name": name, "status": "confirmed",
                                     "display": f"XXXX XXXX {value[-4:]}"})
                continue
            fact = self.session.facts[name]
            if fact.status == "pending":
                fact = Fact(fact.value, "confirmed")
                self.session.facts[name] = fact
                await self.send(field_event(name, fact))
        return "Confirmed: " + ", ".join(names)

    async def fill_portal(self, names: list[str]) -> str:
        values = {}
        for name in check_names(names):
            if name in VAULT_KINDS:
                if name not in self.session.vault:
                    raise Refused(f"{name} has no secure value.")
                if name in self.session.vault_pending:
                    raise Refused(f"{name} came from a photo. Call read_back and get the owner's yes first.")
                values[name] = self.session.vault[name]
            else:
                fact = self.session.facts.get(name)
                if fact is None or fact.status != "confirmed":
                    raise Refused(f"{name} must be confirmed before filling.")
                values[name] = fact.value
        for name, value in values.items():
            await self.send({"type": "portal_fill", "name": name, "value": value})
        return "Sent to the portal: " + ", ".join(values)

    async def portal_action(self, action: str) -> str:
        if action == "generate_otp":
            await self.send({"type": "portal_action", "action": action})
            self.session.awaiting_otp = True
            self.session.otp_verified = False
            return "OTP requested. The owner enters it in the portal."
        if action in ("show_portal", "show_chat"):
            tab = action.removeprefix("show_")
            await self.send({"type": "show_tab", "tab": tab})
            return f"Opened the {tab} tab."
        raise Refused("Unknown portal action.")


# Adapted from Bizki's NIC index. Titles stay official and codes keep their leading zeros.
TOKEN = re.compile(r"[\w\u0900-\u097f]+(?:-[\w\u0900-\u097f]+)*")
STOP = {"and", "the", "for", "with", "other", "etc", "service", "services"}
TAGS = {
    "excluded": "excluded: not covered by Udyam",
    "trade": "trade: Udyam benefits limited to priority sector lending",
}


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
        raise Refused("Use a five-digit NIC-2008 code from find_nic.")
    if nic_rule(match[1]) == "excluded":
        raise Refused("This NIC code is excluded: not covered by Udyam.")
    if match[2] and match[2].casefold() != title.casefold():
        raise Refused("Use the five-digit code alone or include its official title from find_nic.")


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
    if activity in ACTIVITIES:
        return activity
    division = int(code[:2])
    if 45 <= division <= 47:
        return "Trading"
    if 10 <= division <= 33:
        return "Manufacturing"
    return "Services"


async def find_nic(query: str) -> str:
    if not isinstance(query, str) or not query.strip():
        raise Refused("Describe the business activity.")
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


async def classify(investment: int, turnover: int) -> str:
    if any(type(amount) is not int or amount < 0 for amount in (investment, turnover)):
        raise Refused("Give nonnegative whole rupee amounts.")
    for name, max_investment, max_turnover in (
        ("Micro", 25_000_000, 100_000_000),
        ("Small", 250_000_000, 1_000_000_000),
        ("Medium", 1_250_000_000, 5_000_000_000),
    ):
        if investment <= max_investment and turnover <= max_turnover:
            return name
    return "Above the Medium limits."
