"""The model's form tools (the scripted Demo in demo.py drives the same runner with fictional data).
Vault contents leave this module only in portal_fill events."""

import json
import re
import secrets
from asyncio import to_thread
from datetime import datetime

from .fields import (
    CHOICES,
    DATES,
    INPUT_NAMES,
    PLANT_FIELDS,
    SAVED_FIELDS,
    WORKERS,
    InputBox,
    Refused,
    build_box,
    cancel_card,
    clean_field,
    confirm,
    confirm_card,
    send_fill,
)
from .lookup import find_pin
from .nic import SEPARATOR, NicError, Search, find_nic
from .recovery import review_warnings
from .session import (
    LABELS,
    OTP_CLEARED_NOTE,
    PAN_DETAILS,
    VAULT_KINDS,
    AadhaarLocked,
    Fact,
    ReadbackCard,
    Send,
    Session,
    masked,
)

# ------------------------------------------------------------------------------------------------------------
# Form tools.

BRACKETED_NOTE = re.compile(r"\[[^\]]*\]")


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
NAMES = {"type": "array", "items": {**STRING, "enum": list(SAVED_FIELDS)}}
# Yes/no and short single-choice answers are hard to mishear: saved as confirmed and filled, no card.
# What the portal copies into the first plant/unit when the owner says the work happens at the office.
PLANT_NEEDS = ("business_name", "address_flat", "address_village", "address_city", "pin", "state", "district")
# A plant/unit elsewhere: the confirmed plant_* address the portal types in, under the business name as the unit.
OTHER_PLANT_NEEDS = ("plant_flat", "plant_village", "plant_city", "plant_pin", "plant_state", "plant_district")
PORTAL_ACTIONS = ("generate_otp", "validate_pan", "add_plant", "add_other_plant", "review_form")
# Cards are only for what speech-to-text can mishear: names, address lines and numbers. Choices, and values
# looked up from reference data (state, district, bank_name, nic_code), do not need a read-back card.
# A name is saved only from the owner's own words or a photo read this turn, never guessed from earlier chat.
OWNER_NAMES = frozenset({"name", "pan_name", "business_name"})
NO_CARD = frozenset({*CHOICES, "state", "district", "plant_state", "plant_district", "bank_name", "nic_code"})
# The documents a photo can be read from (ask_photo, and the photo buttons in the secure box and IFSC question).
PHOTO_DOCUMENTS = ("aadhaar", "pan", "passbook")


def plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text).split()).casefold()


def same_name(value: str, aadhaar: Fact | None) -> bool:
    """The PAN name matches the confirmed Aadhaar name, ignoring case, spaces and dots: no card needed."""
    if aadhaar is None or aadhaar.status != "confirmed":
        return False
    return plain(value) == plain(aadhaar.value)

TOOLS = [
    function("ask_secure", "Open the secure box ONLY for the 12-digit Aadhaar number (aadhaar), 10-character PAN "
             "number (pan), or bank account number (bank_account) — never for names, dates of birth, or any other "
             "field. Reopen an already entered value only when the owner asks to change that number.",
             kind={**STRING, "enum": list(VAULT_KINDS)}, prompt=STRING),
    function("save_field", "Save a regular field as pending, then read it back for approval. "
             "For name use only the owner's stated or documented Aadhaar name, never a location or business. "
             "Save a rupee amount or worker count only when the owner answered the question for this exact field — "
             "never save 0 or guess before asking. A yes to a card supplies no new numbers. "
             "For a solo owner with no hired staff, count the working owner as 1 (matching their gender) and 0 for "
             "the others, then read the counts back. The optional workers_other may be 0 once the other two are given. "
             "Use digits for counts and amounts, DD/MM/YYYY for dates, and for nic_code only codes find_nic "
             "returned in this conversation (a code from memory is refused): the main activity first, then up to "
             f"two more for other work the owner does, separated by '{SEPARATOR}'.",
             name={**STRING, "enum": [name for name in SAVED_FIELDS if name not in VAULT_KINDS]},
             value=STRING),
    function("read_back", "Show one 'Please check' card with the pending fields to confirm. "
             "For a secure value from a photo, ask the owner to check the masked value on their screen.", names=NAMES),
    function("confirm_fields", "Confirm and fill the fields shown on the open 'Please check' card when the "
             "owner agrees without changing any value, or verify fields already confirmed. Refuses pending "
             "fields when no matching card was the last message answered by the owner.",
             names=NAMES),
    function("fill_portal", "Fill the portal with confirmed fields or values in the secure box.",
             names=NAMES),
    # No tab switching for the model: each call costs a model round the owner hears as silence. The server
    # brings the form forward for the OTP, and the chat comes back by itself.
    function("portal_action", "Run a portal action (generate_otp, validate_pan, add_plant, add_other_plant, "
             "review_form). For generate_otp, first fill Aadhaar and name. It brings the form into view, and the "
             "owner enters the OTP. add_plant adds the official address as the plant/unit. add_other_plant adds "
             "the separate plant/unit address saved and confirmed in the plant_* fields instead. At final review "
             "and after corrections, review_form checks for inconsistencies and requests private screenshots; "
             "read a short summary aloud.",
             action={**STRING, "enum": list(PORTAL_ACTIONS)}),
    function("ask_input", "Show a box or tap options to answer the question in this very reply. The prompt must "
             "ask about the selected field. Only call this tool when asking for one of these exact form fields — "
             "never for a general follow-up question, another field, or a number (PIN, mobile, email, IFSC) the owner "
             "already gave in their message (use save_field and read_back instead). "
             "mobile, email, pin: a checked input box. ifsc: passbook photo or typed IFSC. A choice field: "
             "always pass options [] to show all official choices (buttons up to 3, or a scrollable list for more). "
             "pin with options: PIN choices from find_pin, labelled exactly as find_pin gave them. A submit or tap "
             "is the owner's confirmation: the value is saved and filled, no card. Reopen an already confirmed field "
             "only when the owner asks to change it.",
             name={**STRING, "enum": list(INPUT_NAMES)}, prompt=STRING, options={"type": "array", "items": STRING}),
    function("ask_photo", "Show a photo button under your reply for one document: aadhaar, pan, or passbook "
             "(a bank passbook or cheque). Offer it when a photo is easier than typing: they have the card or "
             "passbook at hand, mention a photo, or struggle with a long number. The photo is read for them: an ID "
             "number in it goes to the secure store and comes back masked on a card; you get the name, date of "
             "birth, address or IFSC to save and read back. Only these three documents.",
             document={**STRING, "enum": list(PHOTO_DOCUMENTS)}, prompt=STRING),
    function("find_pin", "Find up to three PIN codes from the India Post list for a locality the owner names. "
             "Write each part in English letters as India Post spells it (Jaipur, not जयपुर; Lucknow, not "
             "लखनऊ). Use empty strings for parts you don't know. If nothing matches, try once more with "
             "another common spelling (Laxmi or Lakshmi) or just the city and district.",
             locality=STRING, city=STRING, district=STRING, state=STRING),
    function("find_nic", "Find NIC codes for the owner's work. query is a short English description of what "
             "they actually do, keeping the specific product or trade and whether they make it, sell it or do it as a "
             "service: \"makes cricket bats\", \"sells vegetables from a handcart\", \"repairs mobile phones and "
             "sells phones\", never the owner's own sentence. It returns up to ten codes nearest in meaning first, "
             "each with its official title and everyday names; pick the one that fits. If it returns divisions "
             "instead, call again with a division's two digits for its classes, then a class's four digits for its "
             "codes. Divisions and classes are not codes.",
             query=STRING),
    function("classify", "Classify an enterprise. Use rupees for investment and turnover.",
             investment=INTEGER, turnover=INTEGER),
]


def field_event(name: str, fact: Fact) -> dict:
    return {"type": "field", "name": name, "status": fact.status, "display": fact.value}


def check_names(names: list[str]) -> list[str]:
    if not isinstance(names, list) or not names or any(name not in SAVED_FIELDS for name in names):
        raise Refused("Provide a nonempty list of known field names.")
    return list(dict.fromkeys(names))


class ToolRunner:
    def __init__(
        self, session: Session, send: Send, *,
        defer_readback: bool = False, heard: str = "", answering_card: str | None = None,
        allow_portal: bool = True, clarify_only: bool = False,
        nic_search: Search | None = None,
    ):
        self.session = session
        self.nic_search = nic_search
        self.send = send
        self.heard = BRACKETED_NOTE.sub(" ", heard)  # Only an owner message this turn can endorse a choice.
        self.defer_readback = defer_readback
        self.answering_card = answering_card
        self.pending_card: ReadbackCard | None = None
        self.pending_input: InputBox | None = None
        self.pending_secure: dict | None = None
        self.pan_validation_requested = False
        # False while the scripted Demo runs: the script presses its own portal steps.
        self.allow_portal = allow_portal
        self.clarify_only = clarify_only

    async def run(self, tool: str, args: dict) -> str:
        if self.clarify_only and tool not in ("find_pin", "find_nic", "classify"):
            return "refused: Ask the owner for clarification and permission before attempting a fix."
        handlers = {
            "ask_secure": self.ask_secure, "save_field": self.save_field, "read_back": self.read_back,
            "confirm_fields": self.confirm_fields, "fill_portal": self.fill_portal,
            "portal_action": self.portal_action, "find_nic": self.find_nic, "classify": classify,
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

    async def find_nic(self, query: str) -> str:
        """The model's NIC lookup: record the five-digit codes actually returned (structured, never scraped from
        model text) on this session, so save_field can accept them in this or a later turn."""
        if isinstance(query, str) and self.session.mask_vault(query) != query:
            raise NicError("Describe only the kind of work, in a few words, with no numbers or ID details.")
        result = await find_nic(query, self.nic_search)
        for item in json.loads(result):
            code = item.get("code", "")
            if len(code) == 5 and code.isdigit():
                self.session.nic_suggested.add(code)
        return result

    async def ask_secure(self, kind: str, prompt: str) -> str:
        if kind not in VAULT_KINDS or not isinstance(prompt, str) or not prompt.strip():
            raise Refused("Provide a secure field kind and a prompt.")
        if self.pending_input is not None:
            raise Refused(
                f"Only {self.pending_input.name} is on screen. Ask only that question now. "
                f"No secure button was shown. Call ask_secure for {kind} after the owner answers."
            )
        if self.pending_card is not None:
            raise Refused("Wait for the owner to answer the card before opening a secure box.")
        if kind == "aadhaar" and self.session.otp_verified and not self.session.demo:
            raise Refused(str(AadhaarLocked()))
        already = kind in self.session.vault and kind not in self.session.vault_pending
        if already and not self.heard.strip():
            raise Refused(
                f"{LABELS[kind]} is already entered in the secure box. "
                "Ask for the next field in chat — never use ask_secure for names or other regular fields."
            )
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
        note = f" ({LABELS[kind]} is already entered; ask again only if the owner wants to change it.)" if already else ""
        return f"Secure button ready under your reply. Ask only for this value, then wait for the owner.{note}"

    async def save_field(self, name: str, value: str) -> str:
        if name in VAULT_KINDS:
            raise Refused("Use the secure box for this field.")
        if name not in SAVED_FIELDS:
            raise Refused("Unknown field.")
        value = clean_field(name, value)
        if self.session.mask_vault(value) != value or " HIDDEN – " in value:
            raise Refused("A hidden value cannot be saved in a regular field.")
        if name == self.session.pan_recovery_field():
            # A correction after PAN was rejected never confirms on its own, not even the "same as Aadhaar"
            # name shortcut: the owner checks it on a card before it may be filled and revalidated.
            rejected = self.session.pan_recovery.get("rejected")
            if rejected is not None and value == rejected:
                raise Refused("That is the same value the form rejected. Ask the owner for the value printed on "
                              "their PAN card; do not retry unchanged details or guess one.")
            self.pending_card = None
            self.answering_card = None
            await cancel_card(self.session, self.send)
            fact = Fact(value, "pending")
            self.session.facts[name] = fact
            self.session.filled.discard(name)
            await self.send(field_event(name, fact))
            return (f"{name} = {value} is saved but not confirmed. Put it on a read_back card and wait for the "
                    "owner to confirm it before filling it and revalidating PAN once. Even if it matches Aadhaar, "
                    "confirm with the owner first; never guess a value.")
        if self.session.facts.get(name) == Fact(value, "confirmed"):
            filled = " and filled on the portal" if name in self.session.filled else ""
            return f"{name} is already confirmed{filled}. No card needed."
        # Separate from eligibility (clean_field/check_nic above): a nic_code auto-confirms with no card, so
        # only a code find_nic returned this session may take that path. Refuse before anything is stored or
        # sent, so an invented code reaches neither the facts nor the portal; the model can look it up and retry.
        photo = self.session.photo_names.get(name, "")
        if name in OWNER_NAMES and not self.heard.strip() and not (photo and plain(value) == plain(photo)) and not (
            name == "pan_name" and same_name(value, self.session.facts.get("name"))
        ):
            raise Refused(f"The owner has not given {name} this turn. Ask them for it in chat and wait for their answer.")
        if name == "nic_code":
            codes = [part.strip().split()[0] for part in value.split(SEPARATOR)]
            if any(code not in self.session.nic_suggested for code in codes):
                raise Refused("Call find_nic for this activity first and save a code from its matches.")
        self.pending_card = None
        self.answering_card = None
        await cancel_card(self.session, self.send)
        aadhaar = self.session.facts.get("name")
        if name == "nic_code":
            await confirm(self.session, self.send, name, value)
            return (f"{name} = {value} saved, confirmed and sent to the portal. "
                    "Tell the owner in plain words what you registered their work as (use the everyday names, "
                    "in their language, never the official title); no card needed.")
        if name in NO_CARD and not self.heard.strip():
            fact = Fact(value, "pending")
            self.session.facts[name] = fact
            self.session.filled.discard(name)
            self.session.fill_failed.discard(name)
            await self.send(field_event(name, fact))
            if name in INPUT_NAMES:
                how = f"Call ask_input for {name} so the owner can tap an option, or ask them in chat."
            else:
                how = "Put it on the next card."
            return f"{name} = {value} is pending. The owner did not speak this turn. {how}"
        if name in NO_CARD or (name == "pan_name" and same_name(value, aadhaar)):
            await confirm(self.session, self.send, name, value)
            why = " It matches the confirmed Aadhaar name." if name == "pan_name" else ""
            return f"{name} = {value} saved, confirmed and sent to the portal.{why} No card needed."
        fact = Fact(value, "pending")
        self.session.facts[name] = fact
        self.session.filled.discard(name)
        self.session.fill_failed.discard(name)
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
        aadhaar_name = self.session.facts.get("name")
        if ("aadhaar" in self.session.vault and not self.session.demo
                and (aadhaar_name is None or aadhaar_name.status != "confirmed")):
            raise Refused("Step 1 is not done: ask for their full name as printed on Aadhaar in chat, with no box.")
        fact = self.session.facts.get(name)
        already = fact is not None and fact.status == "confirmed"
        if already and name in CHOICES:  # A spoken change saves directly, so a confirmed picker never comes back.
            raise Refused(
                f"{name} is already confirmed ({fact.value}). If the owner named a different choice, save_field it; "
                "if they want to change it without saying to what, ask which one in chat. Otherwise ask the next "
                "missing field."
            )
        if already and not self.heard.strip():
            raise Refused(
                f"{name} is already confirmed ({fact.value}). "
                "Ask for the next missing field — never reopen a confirmed field unless the owner asked to change it."
            )
        box = build_box(self.session, name, prompt, options)
        await self.offer(box)
        if name in CHOICES:
            what = "All choices are displayed in the owner's language. Do not recite the list or English labels."
        elif box.options:
            what = "Tap options shown: " + ", ".join(label for _, label in box.options) + "."
        else:
            what = f"The {box.kind} box opens under your reply."
        note = f" ({name} is already confirmed; ask again only if the owner wants to change it.)" if already else ""
        return f"{what} Ask for {name} in this reply, then wait. The owner can also say or type the answer.{note}"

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
                shown.append({"name": name, "display": masked(secret)})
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
                    f"Confirmed and sent to the form: {', '.join(confirmed)}. "
                    f"This confirmation supplies no new values; continue with the next step.{extra}"
                )
        for name in names:
            self._require_confirmed(name)
        return "Confirmed: " + ", ".join(names)

    async def fill_portal(self, names: list[str]) -> str:
        values = {}
        names = check_names(names)
        if plant := [name for name in names if name in PLANT_FIELDS]:
            raise Refused(f"{', '.join(plant)} reach the portal with portal_action add_other_plant, not fill_portal.")
        for name in names:
            if name in VAULT_KINDS:
                if name not in self.session.vault:
                    raise Refused(f"{name} has no secure value.")
                if name in self.session.vault_pending:
                    raise Refused(f"{name} needs the owner's check. Call read_back and wait for them to confirm first.")
                values[name] = self.session.vault[name]
            else:
                fact = self.session.facts.get(name)
                if fact is None or fact.status != "confirmed":
                    raise Refused(f"{name} must be confirmed before filling.")
                values[name] = fact.value
        notes: list[str] = []
        sent = [name for name, value in values.items() if await send_fill(self.session, self.send, name, value, notes)]
        reply = "Sent to the portal (the form confirms taking each one separately): " + ", ".join(sent)
        if unsent := [name for name in values if name not in sent]:
            reply += f". Not sent, the owner must check them again first: {', '.join(unsent)}."
        return reply + (" " + OTP_CLEARED_NOTE if notes else "")

    def _not_on_its_way(self, names) -> list[str]:
        """Prerequisites neither acknowledged on the form nor dispatched to it (they run in dispatch order
        on the portal, so a fill sent just before its action still lands first)."""
        return [name for name in names
                if name not in self.session.filled and not self.session.awaiting_fill(name)]

    def _refuse_unfilled(self, names, before: str) -> None:
        if missing := self._not_on_its_way(names):
            failed = [name for name in missing if name in self.session.fill_failed]
            parts = []
            if failed:
                parts.append(f"the form did not take {', '.join(failed)}; fill them again first")
            if rest := [name for name in missing if name not in failed]:
                parts.append(f"fill {', '.join(rest)} on the portal first")
            raise Refused(f"Not yet: {'; '.join(parts)} (needed before {before}).")

    async def portal_action(self, action: str) -> str:
        if not self.allow_portal:
            raise Refused("The demo walkthrough runs portal steps itself. Do not run them.")
        event = {"type": "portal_action", "action": action}
        if self.session.demo:
            event["demo"] = True
        official = self.session.official
        if action == "review_form":
            if self.session.vault_pending or any(f.status == "pending" for f in self.session.facts.values()):
                raise Refused("Confirm pending changes before reviewing. Never describe drafts as filled.")
            if not self.session.filled:
                raise Refused("No fields have been sent to the form yet.")
            if self.session.browser_review:
                await self.send(event)
                result = "Review images requested; ask the owner to check the portal if unavailable."
            else:
                result = "No images available. Review directly on the portal."
            warnings = review_warnings(self.session)
            if warnings:
                return result + " Check before proceeding: " + " ".join(warnings)
            return result + " Read a short summary aloud and ask what to change. Only the owner presses Submit."
        if action == "generate_otp":
            if self.session.otp_verified:
                return "The Aadhaar OTP is already verified. Do not ask for it again; go on with the form."
            self._refuse_unfilled(("aadhaar", "name"), "generating the OTP")
            await self.send(event)
            self.session.otp_requested = True
            if official and not self.session.demo:  # Only the official site needs the owner to request it.
                await self.send({"type": "show_tab", "tab": "portal"})
            if official:
                return ("On the form the owner checks the Aadhaar declaration is ticked, presses "
                        "Validate & Generate OTP, then types the OTP there. Ask them to; the portal says when it "
                        "is verified.")
            return "OTP requested. An OTP box opens; the owner types the OTP there."
        if action == "validate_pan":
            gate = self.session.pan_revalidate_gate()
            if gate is not None:
                raise Refused(gate)
            if "pan" not in self.session.vault:
                raise Refused("Ask for PAN in the secure box before validating.")
            if "pan" in self.session.vault_pending:
                raise Refused("Confirm the PAN from the photo with read_back first.")
            for name in ("organisation_type", "pan_name", "pan_dob"):
                fact = self.session.facts.get(name)
                if fact is None or fact.status != "confirmed":
                    raise Refused(f"Confirm {name} before validating PAN.")
            self._refuse_unfilled(
                ("organisation_type", "pan", "pan_name", "pan_dob"), "validating PAN")
            if official and self.session.pan_site_passed and not self.session.pan_validated:
                # The site already moved past PAN and will not validate again; the owner checked its details.
                self.session.pan_validated = True
                self.session.pan_requests.clear()
                self.session.pan_validation_succeeded()
                return "Recorded: the owner checked that the PAN details on the form match. Go on to the next step."
            revision = self.session.pan_revision()
            await self.send(event)
            if not self.session.demo:
                self.session.pan_requests.append(revision)
            self.pan_validation_requested = True
            self.session.pan_retry_sent()
            self.pending_input = None
            if official:
                return ("Ask the owner to tick the PAN declaration and press PAN Validate on the portal. "
                        "Wait for the pan_validated event before asking the next question.")
            return "PAN validation requested. Wait for the pan_validated event before asking the next question."
        if action == "add_plant":
            self._refuse_unfilled(PLANT_NEEDS, "adding the plant")
            await self.send(event)
            if official:
                return ("On the form the owner adds the plant/unit: Add Unit, then the unit's address "
                        "(the same as the official address), then Add Plant. Guide them through it on screen.")
            self.session.plant_requested = True
            return "Adding the official address as the first plant/unit on the portal."
        if action == "add_other_plant":
            self._refuse_unfilled(("business_name",), "adding the plant")
            unit = {}
            for name in PLANT_FIELDS:
                fact = self.session.facts.get(name)
                if fact is not None and fact.status == "confirmed":
                    unit[name.removeprefix("plant_")] = fact.value
            if missing := [name for name in OTHER_PLANT_NEEDS if name.removeprefix("plant_") not in unit]:
                raise Refused(f"Save and confirm {', '.join(missing)} before adding the plant.")
            if official:
                await self.send(event)
                return ("On the official site the owner adds the plant/unit: Add Unit, then this address, then "
                        f"Add Plant: {plant_text(unit)}. Guide them through it on screen.")
            await self.send({**event, "unit": unit})
            self.session.plant_requested = True
            return f"Adding the plant/unit at {plant_text(unit)} on the portal."
        if action == "show_portal":  # The scripted demo only: the model's tool has no tab actions.
            await self.send({"type": "show_tab", "tab": "portal"})
            return "The form is in view for the owner."
        raise Refused("Unknown portal action.")


async def pin_lookup(locality: str, city: str, district: str, state: str) -> str:
    return await to_thread(find_pin, locality, city, district, state)


SECTIONS = {
    "business": ("business_name", "organisation_type", "activity", "nic_code", "incorporation_date", "start_date",
                 "itr_filed", "gstin", *WORKERS),
    "address": ("address_flat", "address_premises", "address_village", "address_block", "address_road",
                "address_city", "district", "state", "pin"),
    "plant": PLANT_FIELDS,
    "money": ("investment", "turnover", "bank_name", "ifsc", "bank_account"),
}


def plant_text(unit: dict[str, str]) -> str:
    parts = ("flat", "premises", "village", "block", "road", "city", "district", "state")
    return ", ".join(unit[part] for part in parts if part in unit) + f" - {unit['pin']}"


def sections(names) -> list[str]:
    """Card sections in form order, so one card can say "Business details · Address"."""
    found = {next((key for key, members in SECTIONS.items() if name in members), "owner") for name in names}
    return [key for key in ("owner", *SECTIONS) if key in found]


# Inclusive rupee limits for the tool and model guidance. The standalone portal mirrors them;
# tests/test_classification.py exercises both implementations at the boundaries.
CLASSIFICATION_BANDS = (
    ("Micro", 25_000_000, 100_000_000),
    ("Small", 250_000_000, 1_000_000_000),
    ("Medium", 1_250_000_000, 5_000_000_000),
)


async def classify(investment: int, turnover: int) -> str:
    if any(type(amount) is not int or amount < 0 for amount in (investment, turnover)):
        raise Refused("Give nonnegative whole rupee amounts.")
    for name, max_investment, max_turnover in CLASSIFICATION_BANDS:
        if investment <= max_investment and turnover <= max_turnover:
            return name
    return "Above the Medium limits."
