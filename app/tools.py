"""The model's form tools, and the scripted Hindi Demo that drives the same runner with fictional data.
Vault contents leave this module only in portal_fill events."""

import asyncio
import re
import secrets
from collections.abc import Awaitable, Callable
from datetime import datetime

from .fields import (
    ACTIVITIES,
    AMOUNTS,
    CHOICES,
    COUNTS,
    DATES,
    FIELDS,
    INPUT_NAMES,
    OPTIONAL_FIELDS,
    ORGANISATIONS,
    STATES,
    TEXT_FIELDS,
    WORKERS,
    InputBox,
    Refused,
    apply_input,
    build_box,
    cancel_card,
    clean_field,
    confirm,
    confirm_card,
)
from .lookup import NicError, find_nic, find_pin
from .session import (
    LABELS,
    VAULT_KINDS,
    AadhaarLocked,
    Fact,
    ReadbackCard,
    Send,
    Session,
    assistant_event,
)

# ------------------------------------------------------------------------------------------------------------
# Form tools.

# The owner talking about a number already in the vault (to change it), in their own words this turn.
SECURE_WORDS = {
    "aadhaar": r"aadha+r|aadhar|adhar|आधार",
    "pan": r"\bpan\b|पैन",
    "bank_account": r"\bbank\b|account|khata|खाता|बैंक",
}
BRACKETED_NOTE = re.compile(r"\[[^\]]*\]")
INPUT_FIELD_WORDS = {
    "mobile": r"mobile|phone|मोबाइल|फ़ोन|फोन",
    "email": r"email|e-mail|ईमेल",
    "pin": r"pin(?: ?code)?|postal code|पिन",
    "ifsc": r"ifsc|आईएफएससी|आई एफ एस सी",
    "organisation_type": r"organi[sz]ation(?: type)?|business type|proprietorship|partnership|संगठन",
    "itr_filed": r"itr|tax return|आईटीआर|आयकर",
    "gstin": r"gstin?|जीएसटी",
    "social_category": r"(?:social )?category|श्रेणी|वर्ग",
    "gender": r"gender|लिंग",
    "divyang": r"divyang|disability|दिव्यांग",
    "activity": r"(?:major )?activity|गतिविधि",
}
CHANGE_WORDS = re.compile(
    r"\b(?:chang(?:e|ed|ing)|correct(?:ion)?|updat(?:e|ed|ing)|replace|wrong|new|instead|meant|"
    r"galat|badal(?:na|na hai)?|गलत|बदल\w*|सुधार)\b", re.I,
)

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
# Cards are only for what speech-to-text can mishear: names, address lines and numbers. Choices, and values
# looked up from reference data (state, district, bank_name, nic_code), do not need a read-back card.
NO_CARD = frozenset({*CHOICES, "state", "district", "bank_name", "nic_code"})
# The documents a photo can be read from (ask_photo, and the photo buttons in the secure box and IFSC question).
PHOTO_DOCUMENTS = ("aadhaar", "pan", "passbook")


def same_name(value: str, aadhaar: Fact | None) -> bool:
    """The PAN name matches the confirmed Aadhaar name, ignoring case, spaces and dots: no card needed."""
    if aadhaar is None or aadhaar.status != "confirmed":
        return False
    plain = lambda text: " ".join(re.sub(r"[^\w\s]", " ", text).split()).casefold()  # noqa: E731
    return plain(value) == plain(aadhaar.value)

TOOLS = [
    function("ask_secure", "Open the secure box and ask the owner to enter the value there.",
             kind={**STRING, "enum": list(VAULT_KINDS)}, prompt=STRING),
    function("save_field", "Save a regular field as pending, then read it back for approval. "
             "Save a rupee amount or worker count only when the owner answered the question for this exact field — "
             "never save 0 or guess before asking. A yes to a card supplies no new numbers. "
             "For a solo owner with no hired staff, count the working owner as 1 (matching their gender) and 0 for "
             "the others, then read the counts back. The optional workers_other may be 0 once the other two are given. "
             "Use digits for counts and amounts, DD/MM/YYYY for dates, and a code from find_nic for nic_code.",
             name={**STRING, "enum": [name for name in FIELDS if name not in VAULT_KINDS]},
             value=STRING),
    function("read_back", "Show one 'Please check' card with the pending fields to confirm. "
             "For a secure value from a photo, ask the owner to check the masked value on their screen.", names=NAMES),
    function("confirm_fields", "Confirm and fill the fields shown on the open 'Please check' card when the "
             "owner agrees without changing any value, or verify fields already confirmed. Refuses pending "
             "fields when no matching card was the last message answered by the owner.",
             names=NAMES),
    function("fill_portal", "Fill the mock portal with confirmed fields or values in the secure box.",
             names=NAMES),
    # No tab switching for the model: each call costs a model round the owner hears as silence. The server
    # brings the form forward for the OTP, and the chat comes back by itself.
    function("portal_action", "Run a portal action (generate_otp, validate_pan, add_plant). For generate_otp, "
             "first fill Aadhaar and name. It brings the form into view, and the owner enters the OTP. "
             "add_plant adds the official address as the first plant/unit.",
             action={**STRING, "enum": ["generate_otp", "validate_pan", "add_plant"]}),
    function("ask_input", "Show a box or tap options to answer the question in this very reply. The prompt must "
             "ask about the selected field. For a question about another field, do not call this tool. "
             "mobile, email, pin: a checked input box. ifsc: passbook photo or typed IFSC. A choice field: "
             "reply buttons (up to 3) or a list (more); options [] means all of them. pin with options: PIN "
             "choices from find_pin, labelled exactly as find_pin gave them. A submit or tap is the owner's "
             "confirmation: the value is saved and filled, no card.",
             name={**STRING, "enum": list(INPUT_NAMES)}, prompt=STRING, options={"type": "array", "items": STRING}),
    function("ask_photo", "Show a photo button under your reply for one document: aadhaar, pan, or passbook "
             "(a bank passbook or cheque). Offer it when a photo is easier than typing: they have the card or "
             "passbook at hand, mention a photo, or struggle with a long number. The photo is read for them: an ID "
             "number in it goes to the secure store and comes back masked on a card; you get the name, date of "
             "birth, address or IFSC to save and read back. Only these three documents.",
             document={**STRING, "enum": list(PHOTO_DOCUMENTS)}, prompt=STRING),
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
    def __init__(
        self, session: Session, send: Send, *,
        defer_readback: bool = False, heard: str = "", answering_card: str | None = None,
    ):
        self.session = session
        self.send = send
        self.heard = BRACKETED_NOTE.sub(" ", heard)  # Only an owner message this turn can endorse a choice.
        self.defer_readback = defer_readback
        self.answering_card = answering_card
        self.pending_card: ReadbackCard | None = None
        self.pending_input: InputBox | None = None
        self.pending_secure: dict | None = None
        self.pan_validation_requested = False

    async def run(self, tool: str, args: dict) -> str:
        handlers = {
            "ask_secure": self.ask_secure, "save_field": self.save_field, "read_back": self.read_back,
            "confirm_fields": self.confirm_fields, "fill_portal": self.fill_portal,
            "portal_action": self.portal_action, "find_nic": find_nic, "classify": classify,
            "ask_input": self.ask_input, "ask_photo": self.ask_photo, "find_pin": pin_lookup,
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
        if self.pending_card is not None or self.pending_input is not None:
            raise Refused("Wait for the owner to answer the card or box before opening a secure box.")
        if kind == "aadhaar" and self.session.otp_verified:
            raise Refused(str(AadhaarLocked()))
        # Already entered: reopen only when the owner's own words this turn are about that number.
        if kind in self.session.vault and kind not in self.session.vault_pending and not re.search(
                SECURE_WORDS[kind], self.heard, re.I):
            raise Refused(f"{LABELS[kind]} is already entered. Do not ask for it again; go on.")
        if self.answering_card is not None:
            self.answering_card = None
            await cancel_card(self.session, self.send)
        prompt = self.session.mask_vault(prompt)
        event = {"type": "secure_box", "kind": kind, "prompt": prompt}
        if self.defer_readback:
            if self.pending_secure is not None:
                raise Refused("A secure button is already waiting this turn.")
            self.pending_secure = event
        else:
            await self.send(event)
        return "Secure button ready under your reply. Ask only for this value, then wait for the owner."

    async def save_field(self, name: str, value: str) -> str:
        if name in VAULT_KINDS:
            raise Refused("Use the secure box for this field.")
        if name not in FIELDS:
            raise Refused("Unknown field.")
        value = clean_field(name, value)
        if self.session.mask_vault(value) != value or " HIDDEN – " in value:
            raise Refused("A hidden value cannot be saved in a regular field.")
        if self.session.facts.get(name) == Fact(value, "confirmed"):
            filled = " and filled on the portal" if name in self.session.filled else ""
            return f"{name} is already confirmed{filled}. No card needed."
        self.pending_card = None
        self.answering_card = None
        await cancel_card(self.session, self.send)
        aadhaar = self.session.facts.get("name")
        if name == "nic_code":
            await confirm(self.session, self.send, name, value)
            return (f"{name} = {value} saved, confirmed and filled on the portal. "
                    "Tell the owner in plain words what category you picked; no card needed.")
        if name in NO_CARD and not self.heard.strip():
            fact = Fact(value, "pending")
            self.session.facts[name] = fact
            self.session.filled.discard(name)
            await self.send(field_event(name, fact))
            if name in INPUT_NAMES:
                how = f"Call ask_input for {name} so the owner can tap an option, or ask them in chat."
            else:
                how = "Put it on the next card."
            return f"{name} = {value} is pending. The owner did not speak this turn. {how}"
        if name in NO_CARD or (name == "pan_name" and same_name(value, aadhaar)):
            await confirm(self.session, self.send, name, value)
            why = " It matches the confirmed Aadhaar name." if name == "pan_name" else ""
            return f"{name} = {value} saved, confirmed and filled on the portal.{why} No card needed."
        fact = Fact(value, "pending")
        self.session.facts[name] = fact
        self.session.filled.discard(name)
        await self.send(field_event(name, fact))
        if name == "pan_name" and aadhaar is not None:
            return (f"pan_name is pending: it differs from the Aadhaar name ({aadhaar.value}). Put it on the card "
                    "and say in a few words how it differs, so the owner checks it against the PAN card.")
        return f"{name} is pending. Call read_back when ready to check with the owner."

    async def ask_input(self, name: str, prompt: str, options: list[str]) -> str:
        if self.pan_validation_requested:
            raise Refused("Wait for the pan_validated event before asking the next question.")
        if self.pending_card is not None:
            raise Refused("A card is waiting for the owner this turn. Ask the next question after they confirm it.")
        box = build_box(self.session, name, prompt, options)
        fact = self.session.facts.get(name)
        if fact is not None and fact.status == "confirmed":
            field_mentioned = re.search(rf"\b(?:{INPUT_FIELD_WORDS[name]})\b", self.heard, re.I)
            if not field_mentioned or not CHANGE_WORDS.search(self.heard):
                raise Refused(f"{name} is already confirmed. Reopen it only when the owner asks to change it.")
        await self.offer(box)
        shown = ", ".join(label for _, label in box.options)
        what = f"Tap options shown: {shown}." if shown else f"The {box.kind} box opens under your reply."
        return f"{what} Ask for {name} in this reply, then wait. The owner can also say or type the answer."

    async def ask_photo(self, document: str, prompt: str) -> str:
        if not self.session.photos:
            raise Refused("Photo reading is off here. Ask them to type it (ask_secure for an ID number).")
        if document not in PHOTO_DOCUMENTS or not isinstance(prompt, str) or not prompt.strip():
            raise Refused("Give a document (aadhaar, pan or passbook) and a prompt.")
        if self.pending_card is not None:
            raise Refused("A card is waiting for the owner this turn. Ask the next question after they confirm it.")
        if self.session.mask_vault(prompt) != prompt:
            raise Refused("Secure values never go in a prompt.")
        box = InputBox(secrets.token_hex(4), document, "photo", prompt.strip(), (), self.session.lang)
        await self.offer(box)
        return "A photo button shows under your reply. Ask in one short line and wait; they can still type instead."

    async def offer(self, box: InputBox) -> None:
        if self.defer_readback:
            if self.pending_secure is not None or self.session.secure_open:
                raise Refused("Wait for the owner to finish with the secure box first.")
            if self.pending_input is not None:
                raise Refused("A box is already waiting this turn. Ask the question for that box.")
            self.pending_input = box
        else:
            await self.send_input(box)

    async def send_input(self, box: InputBox) -> None:
        self.session.input_box = box
        self.session.note_sent(f"input:{box.id}")
        await self.send(box.event())

    async def read_back(self, names: list[str]) -> str:
        if self.defer_readback and (self.pending_secure is not None or self.session.secure_open):
            raise Refused("Wait for the owner to finish with the secure box before showing a check card.")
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
            display = fact.value
            if name in DATES:
                date = datetime.strptime(fact.value, "%d/%m/%Y")
                display = f"{date.day} {date:%B %Y}"
            values.append(f"{name}: {display}")
            shown.append({"name": name, "display": display})
        card = ReadbackCard.create(self.session.lang, shown, snapshot, sections(name for name, _ in snapshot))
        if self.defer_readback:
            self.pending_card = card
        else:
            await cancel_card(self.session, self.send)
            self.session.readback_card = card
            self.session.note_sent(f"readback:{card.id}")
            await self.send(card.event())
        return "Read these back and ask the owner to check the card and confirm: " + "; ".join(values)

    def _require_confirmed(self, name: str) -> None:
        if name in VAULT_KINDS:
            if name in self.session.vault_pending:
                raise Refused(f"Call read_back for {name} and wait for the owner to confirm the card first.")
            if name not in self.session.vault:
                raise Refused(f"{name} has no secure value.")
            return
        fact = self.session.facts.get(name)
        if fact is None:
            raise Refused(f"{name} has no pending regular value.")
        if fact.status == "pending":
            raise Refused(f"Call read_back for {name} and wait for the owner to confirm the card first.")

    async def confirm_fields(self, names: list[str]) -> str:
        names = check_names(names)
        if self.answering_card is not None:
            card = self.session.readback_card
            if card is not None and card.id == self.answering_card:
                card_names = [name for name, _ in card.snapshot]
                card_set = set(card_names)
                for name in names:
                    if name not in card_set:
                        self._require_confirmed(name)
                if not (card_set <= set(names)):
                    raise Refused(
                        f"This card shows {', '.join(card_names)}. Confirm all of them together with "
                        "confirm_fields, or save any correction and call read_back again."
                    )
                notes: list[str] = []
                confirmed = await confirm_card(
                    self.session, self.send, card_id=self.answering_card, fill=True, notes=notes,
                )
                self.answering_card = None
                if not confirmed:
                    raise Refused("The card could not be confirmed. Call read_back again.")
                extra = (" " + " ".join(notes)) if notes else ""
                return (
                    f"Confirmed and filled on the form: {', '.join(confirmed)}. "
                    f"This confirmation supplies no new values; continue with the next step.{extra}"
                )
        for name in names:
            self._require_confirmed(name)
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
        official = self.session.official
        if action == "generate_otp":
            if self.session.otp_verified:
                return "The Aadhaar OTP is already verified. Do not ask for it again; go on with the form."
            missing = [name for name in ("aadhaar", "name") if name not in self.session.filled]
            if missing:
                raise Refused(f"Fill {', '.join(missing)} on the portal before generating the OTP.")
            await self.send(event)
            if not self.session.demo:  # The scripted demo shows the form itself.
                await self.send({"type": "show_tab", "tab": "portal"})
            if official:
                return ("On the official site the owner checks the Aadhaar declaration is ticked, presses "
                        "Validate & Generate OTP, then types the OTP there. Ask them to; the portal says when it "
                        "is verified.")
            return "OTP requested. An OTP box opens; the owner types the OTP there."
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
            self.pan_validation_requested = True
            self.pending_input = None
            if official:
                return ("Ask the owner to tick the PAN declaration and press PAN Validate on the portal. "
                        "Wait for the pan_validated event before asking the next question.")
            return "PAN validation requested. Wait for the pan_validated event before asking the next question."
        if action == "add_plant":
            missing = [name for name in PLANT_NEEDS if name not in self.session.filled]
            if missing:
                raise Refused(f"Fill {', '.join(missing)} on the portal before adding the plant.")
            await self.send(event)
            if official:
                return ("On the official site the owner adds the plant/unit: Add Unit, then the unit's address "
                        "(the same as the official address), then Add Plant. Guide them through it on screen.")
            return "The official address was added as the first plant/unit on the portal."
        if action in ("show_portal", "show_chat"):
            tab = action.removeprefix("show_")
            await self.send({"type": "show_tab", "tab": tab})
            # Mode-neutral: with PORTAL_WINDOW=1 the form is its own window and the app has no Portal tab.
            return "The form is in view for the owner." if tab == "portal" else "The chat is in view."
        raise Refused("Unknown portal action.")


async def pin_lookup(locality: str, city: str, district: str, state: str) -> str:
    return find_pin(locality, city, district, state)


SECTIONS = {
    "business": ("business_name", "organisation_type", "activity", "nic_code", "incorporation_date", "start_date",
                 "itr_filed", "gstin", *WORKERS),
    "address": ("address_flat", "address_premises", "address_village", "address_block", "address_road",
                "address_city", "district", "state", "pin"),
    "money": ("investment", "turnover", "bank_name", "ifsc", "bank_account"),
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


# ------------------------------------------------------------------------------------------------------------
# A local Hindi walkthrough with fictional portal data.

async def run_demo(
    session: Session, send: Send, *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    session.history.clear()
    session.facts.clear()
    session.vault.clear()
    session.vault_pending.clear()
    session.readback_card = None
    session.last_sent = ""
    session.filled.clear()
    session.lang = "hi"
    session.demo = True
    await send({"type": "show_tab", "tab": "chat"})
    runner = ToolRunner(session, send)

    async def say(text: str) -> None:
        session.note_sent("assistant")
        await send(assistant_event(text, "hi"))
        # Roughly how long the browser takes to speak it, so the screen never runs ahead of the voice.
        await sleep(max(1.3, len(text) / 13.5 + 0.35))

    async def owner(text: str) -> None:
        await send({"type": "transcript", "text": text})
        await send({"type": "ai_view", "text": f"{session.turn_state()}\n\n{text}"})
        await sleep(0.65)

    async def hear(**fields: str) -> None:
        """Save what the owner just said. Choices are confirmed and filled at once; the rest wait for a card."""
        for name, value in fields.items():
            runner.heard = value  # Each scripted answer is said on its own.
            await runner.save_field(name, value)

    async def check_step(prompt: str, reply: str = "", *, tap: bool = False, earlier: tuple = (), **fields: str) -> None:
        """One card for what was heard in this step and any still-pending values from earlier steps."""
        await hear(**fields)
        await say(prompt)
        pending = [name for name in (*earlier, *fields) if getattr(session.facts.get(name), "status", "") == "pending"]
        await runner.read_back(pending)
        if tap and session.readback_card is not None:
            card_id = session.readback_card.id
            await sleep(0.55)
            await send({"type": "demo_tap_readback", "id": card_id})
            await sleep(0.55)
            # Headless tests have no browser to echo readback_yes back; confirm if still pending.
            if session.readback_card is not None and session.readback_card.id == card_id:
                await confirm_card(session, send, card_id=card_id, fill=True)
            return
        await sleep(0.45)
        await owner(reply)
        await confirm_card(session, send, require_last=True, fill=True)

    async def tap(name: str, prompt: str, value: str) -> None:
        """Reply buttons under the message; the owner's tap is the confirmation, so no card follows."""
        await say(prompt)
        box = build_box(session, name, prompt, [])
        await runner.send_input(box)
        await sleep(0.6)
        await send({"type": "demo_tap_input", "id": box.id, "value": value})
        await sleep(0.35)
        shown, _ = await apply_input(session, send, box, value)
        await send({"type": "transcript", "text": shown, "input": name})

    async def secure(kind: str, value: str, prompt: str, *, fill: bool = True) -> None:
        await runner.ask_secure(kind, prompt)
        await sleep(0.9)
        await send(session.store_vault(kind, value))
        await owner(f"[{LABELS[kind]} ✓]")
        if fill:
            await runner.fill_portal([kind])

    await say("नमस्ते! यह फ़्री उद्यम फ़ॉर्म है, किसी को पैसे मत दीजिए। आप क्या काम करती हैं?")
    await owner("कल्याण में शादियों और पार्टियों के लिए खाना बनाती हूँ।")
    await say("बढ़िया! आधार, पैन और पासबुक पास रखिए। पहले आधार सुरक्षित बॉक्स में भरते हैं।")
    await secure("aadhaar", "000000000042", "डेमो का आधार नंबर सुरक्षित बॉक्स में भरा जा रहा है।", fill=False)

    await say("आधार पर आपका नाम क्या लिखा है?")
    await owner("सुनीता देवी।")
    await check_step("नाम सुनीता देवी, सही है?", tap=True, name="Sunita Devi")
    await runner.fill_portal(["aadhaar"])
    await runner.portal_action("generate_otp")
    await runner.portal_action("show_portal")
    await say("पोर्टल के बॉक्स में ओटीपी खुद डालिए, मुझे मत बताइए।")
    # Chat returns when the portal posts otp_verified. A timer switches away while the OTP box is still on screen.

    await say("काम अकेले चलाती हैं या पार्टनर के साथ? पैन बॉक्स खोलती हूँ।")
    await owner("मैं अकेली चलाती हूँ।")
    await secure("pan", "DEMOX0042Z", "डेमो का पैन सुरक्षित बॉक्स में भरा जा रहा है।")
    await say("पैन पर नाम SUNITA DEVI ही है ना, और जन्म तारीख़?")
    await owner("हाँ, SUNITA DEVI और 12 अगस्त 1986।")
    await check_step(  # The PAN name matches the Aadhaar name, so only the date goes on the card.
        "नाम आधार जैसा ही है। जन्म तारीख़ 12 अगस्त 1986, ठीक है?",
        tap=True,
        organisation_type="Proprietary", pan_name="SUNITA DEVI", pan_dob="12/08/1986",
    )
    await runner.portal_action("validate_pan")

    await tap("itr_filed", "2024–25 का ITR भरा था?", "No")
    await tap("gstin", "GST नंबर है?", "No")
    await tap("gender", "Gender बता दीजिए।", "Female")
    await say("उद्यम का नाम, मोबाइल, ईमेल और कैटेगरी बताइए।")
    await owner("सुनीता कैटरिंग, मोबाइल 0000000042, ईमेल sunita.catering@example.com, ओबीसी।")
    await hear(business_name="Sunita Catering", mobile="0000000042", email="sunita.catering@example.com",
               social_category="OBC")
    await tap("divyang", "कैटेगरी भर दी। क्या आप दिव्यांग हैं?", "No")
    await say("अब काम का पूरा पता और पिन कोड बताइए।")
    await owner("12, स्टेशन रोड, कल्याण, ठाणे, महाराष्ट्र, 421301।")
    await check_step(
        "सुनीता कैटरिंग, 0000000042, यह ईमेल, और पता 12 स्टेशन रोड, कल्याण, पिन 421301। सही है?",
        "जी।",
        earlier=("business_name", "mobile", "email"),
        address_flat="12",
        address_road="Station Road",
        address_village="Kalyan",
        address_city="Kalyan",
        pin="421301",
        state="Maharashtra",
        district="Thane",
    )
    # She cooks at this address (said at the start), so it is also the first unit, typed in on screen.
    await runner.portal_action("add_plant")

    await say("31 मार्च 2025 को मशीनों की क़ीमत और 2024–25 की कुल सेल कितनी थी?")
    await owner("पचास हज़ार निवेश और तीन लाख की कुल सेल।")
    await hear(investment="50000", turnover="300000")
    await say("यानी माइक्रो श्रेणी। काम कब शुरू किया? अकेले का काम है तो दोनों तारीख़ें एक ही रखती हूँ।")
    await owner("15 मार्च 2024।")
    await hear(incorporation_date="15/03/2024", start_date="15/03/2024")
    await say("अब बैंक खाते के लिए सुरक्षित बॉक्स खोलती हूँ।")
    await secure("bank_account", "0000000000042", "डेमो का खाता नंबर सुरक्षित बॉक्स में भरा जा रहा है।")
    await say("बैंक का नाम और आईएफ़एससी कोड बताइए।")
    await owner("स्टेट बैंक ऑफ़ इंडिया, DEMO0504020।")
    await hear(bank_name="State Bank of India", ifsc="DEMO0504020")
    await say("शादियों और पार्टियों की कैटरिंग का कोड 56210 है। यहाँ कितनी महिलाएँ, पुरुष या बाकी लोग काम करते हैं?")
    await owner("दो महिलाएँ, बाकी शून्य।")
    await check_step(
        "₹50,000 निवेश, ₹3,00,000 सेल, दोनों तारीख़ें 15 मार्च 2024, IFSC DEMO0504020, कोड 56210, दो महिलाएँ। सब सही?",
        "हाँ, सब सही है।",
        earlier=("investment", "turnover", "incorporation_date", "start_date", "ifsc"),
        activity="Services", nic_code="56210 Event catering",
        workers_male="0", workers_female="2", workers_other="0",
    )

    await say(
        "फ़ॉर्म तैयार है। पोर्टल जांचिए, Submit दबाकर दोनों बार OK कीजिए और ओटीपी खुद डालिए।"
    )
    await runner.portal_action("show_portal")
