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
from .nic import NicError, find_nic
from .redact import redact
from .session import VAULT_KINDS, Fact, Send, Session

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

TOOLS = [
    function("ask_secure", "Open the secure box and ask the owner to enter the value there.",
             kind={**STRING, "enum": list(VAULT_KINDS)}, prompt=STRING),
    function("save_field", "Save a regular field as pending, then read it back for approval. "
             "Use digits for counts and rupee amounts, DD/MM/YYYY for dates, and a code from find_nic for nic_code.",
             name={**STRING, "enum": [name for name in FIELDS if name not in VAULT_KINDS]},
             value=STRING),
    function("read_back", "Mark the pending fields you are reading back in this reply. Only these can be "
             "confirmed after the owner's next yes. For a secure value from a photo, ask the owner to check "
             "the masked value on their screen.", names=NAMES),
    function("confirm_fields", "Confirm the fields you read back in your last reply, once the owner says yes.",
             names=NAMES),
    function("fill_portal", "Fill the mock portal with confirmed fields or values in the secure box.",
             names=NAMES),
    function("portal_action", "Run a portal action (generate_otp, validate_pan, or switch tabs). The owner enters the OTP.",
             action={**STRING, "enum": ["generate_otp", "validate_pan", "show_portal", "show_chat"]}),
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
        except (Refused, NicError) as exc:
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
        self.session.filled.discard(name)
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
            self.session.filled.add(name)
        return "Sent to the portal: " + ", ".join(values)

    async def portal_action(self, action: str) -> str:
        if action == "generate_otp":
            await self.send({"type": "portal_action", "action": action})
            self.session.awaiting_otp = True
            self.session.otp_verified = False
            return "OTP requested. The owner enters it in the portal."
        if action == "validate_pan":
            if "pan" not in self.session.vault:
                raise Refused("Ask for PAN in the secure box before validating.")
            if "pan" in self.session.vault_pending:
                raise Refused("Confirm the PAN from the photo with read_back and confirm_fields first.")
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
            await self.send({"type": "portal_action", "action": action})
            return "PAN validation requested on the portal. Wait for the portal's confirmation event before announcing success."
        if action in ("show_portal", "show_chat"):
            tab = action.removeprefix("show_")
            await self.send({"type": "show_tab", "tab": tab})
            return f"Opened the {tab} tab."
        raise Refused("Unknown portal action.")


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
