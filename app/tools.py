"""Form tools. Vault contents only leave this module in portal_fill events."""

from .fields import (
    ACTIVITIES,
    AMOUNTS,
    CHOICES,
    COUNTS,
    DATES,
    FIELDS,
    OPTIONAL_FIELDS,
    ORGANISATIONS,
    STATES,
    TEXT_FIELDS,
    WORKERS,
    Refused,
    clean_field,
)
from .inputs import INPUT_NAMES, InputBox, build_box, confirm
from .nic import NicError, find_nic
from .pin import find_pin
from .readback import cancel_card
from .session import VAULT_KINDS, Fact, ReadbackCard, Send, Session

__all__ = [
    "ACTIVITIES", "AMOUNTS", "CHOICES", "COUNTS", "DATES", "FIELDS", "OPTIONAL_FIELDS",
    "ORGANISATIONS", "STATES", "TEXT_FIELDS", "TOOLS", "WORKERS", "Refused", "ToolRunner",
    "clean_field", "classify", "find_nic",
]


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
# Yes/no and short single-choice answers are hard to mishear: saved as confirmed and filled, no card.
# What the portal copies into the first plant/unit when the owner says the work happens at the office.
PLANT_NEEDS = ("business_name", "address_flat", "address_village", "address_city", "pin", "state", "district")
NO_CARD = frozenset({"itr_filed", "gstin", "divyang", "gender", "social_category"})

TOOLS = [
    function("ask_secure", "Open the secure box and ask the owner to enter the value there.",
             kind={**STRING, "enum": list(VAULT_KINDS)}, prompt=STRING),
    function("save_field", "Save a regular field as pending, then read it back for approval. "
             "Use digits for counts and rupee amounts, DD/MM/YYYY for dates, and a code from find_nic for nic_code.",
             name={**STRING, "enum": [name for name in FIELDS if name not in VAULT_KINDS]},
             value=STRING),
    function("read_back", "Show one 'Please check' card with the pending fields to confirm. "
             "For a secure value from a photo, ask the owner to check the masked value on their screen.", names=NAMES),
    function("confirm_fields", "Verify that the fields from the read-back card have been confirmed by the owner.",
             names=NAMES),
    function("fill_portal", "Fill the mock portal with confirmed fields or values in the secure box.",
             names=NAMES),
    function("portal_action", "Run a portal action (generate_otp, validate_pan, add_plant, or switch tabs). "
             "The owner enters the OTP. add_plant adds the official address as the first plant/unit, on screen.",
             action={**STRING, "enum": ["generate_otp", "validate_pan", "add_plant", "show_portal", "show_chat"]}),
    function("ask_input", "Show a box or tap options under your reply for the owner to answer with. "
             "mobile, email, pin: a checked input box. ifsc: passbook photo or typed IFSC. A choice field: "
             "reply buttons (up to 3) or a list (more); options [] means all of them. pin with options: PIN "
             "choices from find_pin, labelled exactly as find_pin gave them. A submit or tap is the owner's "
             "confirmation: the value is saved and filled, no card.",
             name={**STRING, "enum": list(INPUT_NAMES)}, prompt=STRING, options={"type": "array", "items": STRING}),
    function("find_pin", "Find up to three PIN codes from the India Post list for a locality the owner names. "
             "Use empty strings for parts you don't know.",
             locality=STRING, city=STRING, district=STRING, state=STRING),
    function("find_nic", "Find up to five NIC codes matching a business activity.", query=STRING),
    function("classify", "Classify an enterprise. Use rupees for investment and turnover.",
             investment=INTEGER, turnover=INTEGER),
]


def field_event(name: str, fact: Fact) -> dict:
    return {"type": "field", "name": name, "status": fact.status, "display": fact.value}


def check_names(names: list[str]) -> list[str]:
    if not isinstance(names, list) or not names or any(name not in FIELDS for name in names):
        raise Refused("Provide a nonempty list of known field names.")
    return list(dict.fromkeys(names))


class ToolRunner:
    def __init__(self, session: Session, send: Send, _unused=None, *, defer_readback: bool = False):
        self.session = session
        self.send = send
        self.defer_readback = defer_readback
        self.pending_card: ReadbackCard | None = None
        self.pending_input: InputBox | None = None

    async def run(self, tool: str, args: dict) -> str:
        handlers = {
            "ask_secure": self.ask_secure, "save_field": self.save_field, "read_back": self.read_back,
            "confirm_fields": self.confirm_fields, "fill_portal": self.fill_portal,
            "portal_action": self.portal_action, "find_nic": find_nic, "classify": classify,
            "ask_input": self.ask_input, "find_pin": pin_lookup,
        }
        if tool not in handlers:
            return "refused: Unknown tool."
        try:
            return await handlers[tool](**args)
        except (Refused, NicError) as exc:
            return f"refused: {exc}"
        except TypeError:
            return "refused: Invalid tool arguments."

    async def ask_secure(self, kind: str, prompt: str) -> str:
        if kind not in VAULT_KINDS or not isinstance(prompt, str) or not prompt.strip():
            raise Refused("Provide a secure field kind and a prompt.")
        prompt = self.session.mask_vault(prompt)
        self.session.secure_open = True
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
        self.pending_card = None
        await cancel_card(self.session, self.send)
        if name in NO_CARD:
            await confirm(self.session, self.send, name, value)
            return f"{name} = {value} saved, confirmed and filled on the portal. No card needed."
        fact = Fact(value, "pending")
        self.session.facts[name] = fact
        self.session.filled.discard(name)
        await self.send(field_event(name, fact))
        return f"{name} is pending. Call read_back when ready to check with the owner."

    async def ask_input(self, name: str, prompt: str, options: list[str]) -> str:
        if self.pending_card is not None:
            raise Refused("A card is waiting for the owner this turn. Ask the next question after they confirm it.")
        box = build_box(self.session, name, prompt, options)
        if self.defer_readback:
            self.pending_input = box
        else:
            await self.send_input(box)
        shown = ", ".join(label for _, label in box.options)
        what = f"Tap options shown: {shown}." if shown else f"The {box.kind} box opens under your reply."
        return f"{what} Ask in one short line and wait; the owner can also say or type the answer."

    async def send_input(self, box: InputBox) -> None:
        self.session.input_box = box
        self.session.note_sent(f"input:{box.id}")
        await self.send(box.event())

    async def read_back(self, names: list[str]) -> str:
        if self.pending_input is not None:
            raise Refused("An input box is already waiting this turn. Read back after the owner answers it.")
        snapshot: list[tuple[str, str]] = []
        values, shown = [], []
        for name in check_names(names):  # Check every name before building the card, so a refusal sends nothing.
            if name in VAULT_KINDS:
                if name not in self.session.vault_pending:
                    raise Refused(f"{name} has no secure value waiting for a check.")
                secret = self.session.vault[name]
                snapshot.append((name, secret))
                values.append(f"{name}: [masked, shown on the owner's screen]")
                shown.append({"name": name, "display": f"XXXX XXXX {secret[-4:]}"})
                continue
            fact = self.session.facts.get(name)
            if fact is None or fact.status != "pending":
                raise Refused(f"{name} has no pending value.")
            snapshot.append((name, fact.value))
            values.append(f"{name}: {fact.value}")
            shown.append({"name": name, "display": fact.value})
        card = ReadbackCard.create(self.session.lang, shown, snapshot, sections(name for name, _ in snapshot))
        if self.defer_readback:
            self.pending_card = card
        else:
            await cancel_card(self.session, self.send)
            self.session.readback_card = card
            self.session.note_sent(f"readback:{card.id}")
            await self.send(card.event())
        return "Read these back and ask the owner to check the card and confirm: " + "; ".join(values)

    async def confirm_fields(self, names: list[str]) -> str:
        names = check_names(names)
        for name in names:
            if name in VAULT_KINDS:
                if name in self.session.vault_pending:
                    raise Refused(f"Call read_back for {name} and wait for the owner to confirm the card first.")
                if name not in self.session.vault:
                    raise Refused(f"{name} has no secure value.")
                continue
            fact = self.session.facts.get(name)
            if fact is None:
                raise Refused(f"{name} has no pending regular value.")
            if fact.status == "pending":
                raise Refused(f"Call read_back for {name} and wait for the owner to confirm the card first.")
        return "Confirmed: " + ", ".join(names)

    async def fill_portal(self, names: list[str]) -> str:
        values = {}
        for name in check_names(names):
            if name in VAULT_KINDS:
                if name not in self.session.vault:
                    raise Refused(f"{name} has no secure value.")
                if name in self.session.vault_pending:
                    raise Refused(f"{name} came from a photo. Call read_back and wait for the owner to confirm first.")
                values[name] = self.session.vault[name]
            else:
                fact = self.session.facts.get(name)
                if fact is None or fact.status != "confirmed":
                    raise Refused(f"{name} must be confirmed before filling.")
                values[name] = fact.value
        for name, value in values.items():
            await self.send({"type": "portal_fill", "name": name, "value": value})
            self.session.filled.add(name)
        return "Sent to the portal: " + ", ".join(values)

    async def portal_action(self, action: str) -> str:
        event = {"type": "portal_action", "action": action}
        if self.session.demo:
            event["demo"] = True
        if action == "generate_otp":
            await self.send(event)
            return "OTP requested. The owner enters it in the portal."
        if action == "validate_pan":
            if "pan" not in self.session.vault:
                raise Refused("Ask for PAN in the secure box before validating.")
            if "pan" in self.session.vault_pending:
                raise Refused("Confirm the PAN from the photo with read_back first.")
            for name in ("organisation_type", "pan_name", "pan_dob"):
                fact = self.session.facts.get(name)
                if fact is None or fact.status != "confirmed":
                    raise Refused(f"Confirm {name} before validating PAN.")
            missing = [
                name for name in ("organisation_type", "pan", "pan_name", "pan_dob")
                if name not in self.session.filled
            ]
            if missing:
                raise Refused(f"Fill {', '.join(missing)} on the portal before validating PAN.")
            await self.send(event)
            return "PAN validation requested on the portal. Wait for the portal's confirmation event before announcing success."
        if action == "add_plant":
            missing = [name for name in PLANT_NEEDS if name not in self.session.filled]
            if missing:
                raise Refused(f"Fill {', '.join(missing)} on the portal before adding the plant.")
            await self.send(event)
            return "The official address was added as the first plant/unit on the portal."
        if action in ("show_portal", "show_chat"):
            tab = action.removeprefix("show_")
            await self.send({"type": "show_tab", "tab": tab})
            return f"Opened the {tab} tab."
        raise Refused("Unknown portal action.")


async def pin_lookup(locality: str, city: str, district: str, state: str) -> str:
    return find_pin(locality, city, district, state)


SECTIONS = {
    "business": ("business_name", "organisation_type", "activity", "nic_code", "incorporation_date", "start_date",
                 "itr_filed", "gstin"),
    "address": ("address_flat", "address_premises", "address_village", "address_block", "address_road",
                "address_city", "district", "state", "pin"),
    "money": ("investment", "turnover", *WORKERS, "bank_name", "ifsc", "bank_account"),
}


def sections(names) -> list[str]:
    """Card sections in form order, so one card can say "Business details · Address"."""
    found = {next((key for key, members in SECTIONS.items() if name in members), "owner") for name in names}
    return [key for key in ("owner", *SECTIONS) if key in found]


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
