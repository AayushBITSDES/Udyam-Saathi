"""The form: field registry, choices and format validators matching SPEC.md; read-back cards and their
confirmation; the smart input boxes (+91 mobile, PIN, email, IFSC, tap options); and document photos."""

import asyncio
import json
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from .lookup import PIN, STATES, book, pin_place
from .nic import NicError, check_nic
from .sarvam import IFSC_CODE, shield_ids
from .session import LABELS, OTP_CLEARED_NOTE, PAN_DETAILS, VAULT_KINDS, Fact, Send, Session, ascii_digits, masked

# ------------------------------------------------------------------------------------------------------------
# Field registry, choices, and format validators matching SPEC.md.

ORGANISATIONS = (
    "Proprietary", "Hindu Undivided Family", "Partnership", "Co-Operative",
    "Private Limited Company", "Public Limited Company", "Self Help Group",
    "Limited Liability Partnership", "Society", "Trust", "Others",
)
ACTIVITIES = ("Manufacturing", "Services")
YES_NO = ("Yes", "No")
GSTIN = ("Yes", "No", "Exempted")
SOCIAL_CATEGORIES = ("General", "SC", "ST", "OBC")
GENDERS = ("Male", "Female", "Others")
CHOICES = {
    "organisation_type": ORGANISATIONS,
    "itr_filed": YES_NO,
    "gstin": GSTIN,
    "social_category": SOCIAL_CATEGORIES,
    "gender": GENDERS,
    "divyang": YES_NO,
    "activity": ACTIVITIES,
}
WORKERS = ("workers_male", "workers_female", "workers_other")
AMOUNTS = ("investment", "turnover")
COUNTS = (*WORKERS, *AMOUNTS)
DATES = ("pan_dob", "incorporation_date", "start_date")
# Adapted from Bizki's skills/formats.py. These checks preserve the owner's string.
AMOUNT = re.compile(r"[0-9]+(?:,[0-9]+)*")
EMAIL = re.compile(r"[^\s@]+@(?:[^\s@.]+\.)+[^\s@.]{2,}")
MOBILE = re.compile(r"[6-9][0-9]{9}")
# "+91", "(+91)", "91 " or "0 " in front of a mobile. A 91 or 0 run straight into the number is kept, so
# "919876543210" stays 12 digits and is refused: it could be an Aadhaar or a bank account in the wrong place.
MOBILE_PREFIX = re.compile(r"^(?:\(?\+91\)?|91(?=[\s-])|0(?=[\s-]*[6-9]))[\s-]*")
DEMO_MOBILE = "0000000042"  # The Demo's made-up mobile: no phone has it, so it is no one's number.
IFSC = re.compile(r"[A-Z]{4}0[A-Z0-9]{6}")
TEXT_FIELDS = (
    "name", "pan_name", "pan_dob", "mobile", "email", "business_name",
    "address_flat", "address_premises", "address_village", "address_block", "address_road", "address_city",
    "district", "state", "pin", "incorporation_date", "start_date", "bank_name", "nic_code", "ifsc",
)
OPTIONAL_FIELDS = frozenset({"address_premises", "address_block", "address_road", "workers_other"})
FIELDS = (*TEXT_FIELDS, *CHOICES, *COUNTS, *VAULT_KINDS)
DIGIT_FIELDS = frozenset((*COUNTS, *DATES, "mobile", "pin", "ifsc", "nic_code"))


def readiness_note(session: Session) -> str:
    """What the assistant has left to do, not a claim about manual edits or portal-only controls."""
    if session.official or session.demo:
        return ""
    missing = [name for name in FIELDS if name not in OPTIONAL_FIELDS and name not in session.filled]
    if not session.otp_verified:
        missing.append("Aadhaar OTP verification")
    if not session.pan_validated:
        missing.append("PAN validation")
    if not session.plant_requested:
        missing.append("add_plant or add_other_plant unless the owner added the unit manually")
    return "\nStill needed before Submit (based on app actions): " + (", ".join(missing) or "none") + "."
# A plant/unit address other than the official one (section 15). These are not form fields of their own: they
# stay in the session until portal_action add_other_plant types them into the plant rows on screen.
PLANT_FIELDS = (
    "plant_flat", "plant_premises", "plant_village", "plant_block", "plant_road", "plant_city",
    "plant_pin", "plant_state", "plant_district",
)
SAVED_FIELDS = (*FIELDS, *PLANT_FIELDS)


class Refused(ValueError):
    """A short, model-safe reason a tool could not run."""


class SecureInputRefused(Refused):
    """A checked input matched a vault value, even though its format was correct."""


def clean_field(name: str, value: str) -> str:
    """Validate and normalize one non-vault field value according to SPEC."""
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise Refused("Provide a nonempty string without surrounding whitespace.")
    if name in DIGIT_FIELDS:
        value = ascii_digits(value)
    if name in CHOICES:
        choices = CHOICES[name]
        if value not in choices:
            raise Refused(f"Use the exact spelling of an allowed option: {', '.join(choices)}.")
    if name in WORKERS and not (value.isascii() and value.isdigit()):
        raise Refused("Use a whole number, like 0 or 3.")
    if name in AMOUNTS and not AMOUNT.fullmatch(value):
        raise Refused("Use whole rupees in digits, like 50000 or 50,000.")
    if name in ("state", "plant_state"):
        match = next((state for state in STATES if state.casefold() == value.casefold()), None)
        if match is None:
            raise Refused("Use the state's English name, like Maharashtra.")
        value = match
    if name in DATES:
        try:
            if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", value):
                raise ValueError
            if not 1900 <= datetime.strptime(value, "%d/%m/%Y").year <= 2100:
                raise ValueError
        except ValueError:
            raise Refused("Use a valid date in DD/MM/YYYY format.") from None
    if name == "email" and not EMAIL.fullmatch(value):
        raise Refused("Use a valid email address, like name@example.com.")
    if name in ("pin", "plant_pin") and not PIN.fullmatch(value):
        raise Refused("Use a six-digit PIN code, like 421301.")
    if name == "mobile":
        value = mobile_digits(value)
    if name == "ifsc" and not IFSC.fullmatch(value):
        raise Refused("Use an 11-character uppercase IFSC with zero in the fifth position.")
    if name == "nic_code":
        try:
            check_nic(value)
        except NicError as exc:
            raise Refused(str(exc)) from None
    return value


# ------------------------------------------------------------------------------------------------------------
# Read-back card confirmation and cancellation (Bizki-style clear yes).

async def cancel_card(session: Session, send: Send) -> bool:
    """Drop any active read-back card and notify the client; drafts stay as drafts."""
    card = session.readback_card
    if card is None:
        return False
    session.readback_card = None
    await send({"type": "readback_cancelled", "id": card.id})
    return True


async def confirm_card(
    session: Session,
    send: Send,
    *,
    card_id: str | None = None,
    require_last: bool = False,
    fill: bool = False,
    notes: list[str] | None = None,
) -> list[str] | None:
    """Atomically confirm the exact values shown on the current read-back card.

    Returns the confirmed field names if accepted, or None if stale, superseded, or changed.
    """
    card = session.readback_card
    if card is None:
        if card_id:
            await send({"type": "readback_cancelled", "id": card_id})
        return None
    if card_id is not None and card.id != card_id:
        await send({"type": "readback_cancelled", "id": card_id})
        return None
    if require_last and not session.card_is_last():
        await cancel_card(session, send)
        return None
    if not card.unchanged(session):
        await cancel_card(session, send)
        return None

    session.readback_card = None
    confirmed: list[str] = []
    for name, value in card.snapshot:
        if name in VAULT_KINDS:
            session.vault_pending.discard(name)
            await send({
                "type": "field",
                "name": name,
                "status": "confirmed",
                "display": masked(value),
            })
        else:
            session.facts[name] = Fact(value, "confirmed")
            await send({"type": "field", "name": name, "status": "confirmed", "display": value})
        confirmed.append(name)

    await send({"type": "readback_confirmed", "id": card.id})
    if fill:
        for name, value in card.snapshot:
            await send_fill(session, send, name, value, notes)
        for name, value in card.snapshot:
            if name in ("pin", "plant_pin"):
                extra = await fill_pin_place(session, send, value, plant=name == "plant_pin")
                if notes is not None:
                    notes.extend(extra)
    return confirmed


# ------------------------------------------------------------------------------------------------------------
# Smart inputs: the +91 mobile box, PIN and email boxes, IFSC (photo or type), and tap options. A value the
# owner submits through a validated box, or a tap on an option, is their confirmation: it is saved as confirmed
# and filled on the portal at once, with no "Please check" card.

BOX_NAMES = ("mobile", "email", "pin", "ifsc")
INPUT_NAMES = (*BOX_NAMES, *CHOICES)
BANKS = Path(__file__).parent / "data" / "banks.json"


@lru_cache(maxsize=1)
def bank_names() -> dict[str, str]:
    """IFSC bank codes (first four letters) to bank names, from razorpay/ifsc (MIT)."""
    return json.loads(BANKS.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class InputBox:
    id: str
    name: str
    kind: str
    prompt: str
    options: tuple[tuple[str, str], ...]
    lang: str

    def event(self) -> dict:
        return {
            "type": "input_box", "id": self.id, "name": self.name, "kind": self.kind, "prompt": self.prompt,
            "options": [{"value": value, "label": label} for value, label in self.options], "lang": self.lang,
        }


def build_box(session: Session, name: str, prompt: str, options: list[str]) -> InputBox:
    if name not in INPUT_NAMES:
        raise Refused(f"ask_input works for: {', '.join(INPUT_NAMES)}.")
    if not isinstance(prompt, str) or not isinstance(options, list) or not all(isinstance(o, str) for o in options):
        raise Refused("Give a prompt and a list of option strings.")
    texts = [prompt, *options]
    if any(session.mask_vault(text) != text or " HIDDEN – " in text for text in texts):
        raise Refused("Secure values never go in an input box or its options.")
    pairs: list[tuple[str, str]] = []
    if name in CHOICES:
        allowed = CHOICES[name]
        for option in options:
            if not any(choice.casefold() == option.strip().casefold() for choice in allowed):
                raise Refused(f"Options for {name} must come from: {', '.join(allowed)}.")
        # Always offer every official portal choice so the owner is never shown a truncated subset.
        pairs = [(choice, choice) for choice in allowed]
        kind = "choice"
    elif name == "pin" and options:
        for option in options:
            found = re.search(r"(?<!\d)[1-9]\d{5}(?!\d)", option)
            if not found:
                raise Refused("Each PIN option needs a six-digit PIN, like '421301 · Kalyan'.")
            pairs.append((found.group(), option.strip()))
        kind = "choice"
    else:
        kind = name
    return InputBox(secrets.token_hex(4), name, kind, prompt.strip(), tuple(pairs), session.lang)


def mobile_digits(value: str) -> str:
    """A mobile in the form's own shape, its 10 digits: "+91 98765 43210", "(+91) 98765-43210", "91 98765 43210"
    and "0 98765 43210" all give 9876543210, whether typed in the box or said in chat."""
    raw = value.strip()
    # A leading 91 is the country code only if a whole number follows: "91 0000 0000" is itself the number.
    for candidate in (MOBILE_PREFIX.sub("", raw, count=1), raw):
        digits = re.sub(r"[\s-]", "", candidate)
        if MOBILE.fullmatch(digits) or digits == DEMO_MOBILE:
            return digits
    raise Refused("A mobile number has 10 digits and starts with 6, 7, 8 or 9.")


def clean_value(box: InputBox, value: str) -> str:
    """Validate what came back from the box; raise Refused with a short reason the owner can read."""
    value = value.strip() if isinstance(value, str) else ""
    if box.kind == "choice" and box.name != "pin":
        if value not in (option for option, _ in box.options):
            raise Refused("Choose one of the options.")
        return value
    if box.name in DIGIT_FIELDS:
        value = ascii_digits(value)
    if box.name == "mobile":
        return mobile_digits(value)
    if box.name == "pin":
        if not PIN.fullmatch(value):
            raise Refused("A PIN code has 6 digits, like 421301.")
        return value
    if box.name == "email":
        if not EMAIL.fullmatch(value):
            raise Refused("That email doesn't look complete, like name@example.com.")
        return value
    if box.name == "ifsc":
        value = value.upper().replace(" ", "")
        if not IFSC.fullmatch(value):
            raise Refused("An IFSC has 11 characters: 4 letters, a zero, then 6 letters or digits.")
        return value
    raise Refused("Unknown input.")


def confirmed_values(session: Session) -> list[tuple[str, str]]:
    """Confirmed fields and confirmed vault values in form order, for refilling a reopened portal page."""
    values: list[tuple[str, str]] = []
    for name in FIELDS:
        if name in VAULT_KINDS:
            if name in session.vault and name not in session.vault_pending:
                values.append((name, session.vault[name]))
        else:
            fact = session.facts.get(name)
            if fact is not None and fact.status == "confirmed":
                values.append((name, fact.value))
    return values


class _FillEvent(dict):
    """A portal_fill payload carrying a skip hook as an attribute only, never a serialized key."""

    def __init__(self, event: dict, on_skip: Callable[[], None]):
        super().__init__(event)
        self.on_skip = on_skip


async def send_fill(session: Session, send: Send, name: str, value: str, notes: list[str] | None = None) -> bool:
    """The one way a value is dispatched to the form, and only while it is still confirmed: a fill already under
    way when the owner moves to the other kind of form stops here. Returns whether it was sent, not whether the
    form took it: that is known only when the portal acknowledges this attempt (session.apply_fill_ack)."""
    if (name, value) not in confirmed_values(session):
        return False
    if (name in PAN_DETAILS and not session.official and not session.demo
            and session.pan_sent.get(name) == value and not session.awaiting_fill(name)):
        # The practice portal acknowledged this exact value and still holds it (pan_sent clears on close or
        # reopen); sending it again would clear its PAN approval.
        session.filled.add(name)
        return True
    if (name in PAN_DETAILS and not session.official and not session.demo
            and (name, value) in session.pending_fills.values()):
        return True  # This exact value is already on its way: sending it again would only clear the approval.
    event = session.portal_fill(name, value)
    fill_id = event["fill"] = session.begin_fill(name, value)
    skipped = False

    def on_skip() -> None:  # An interrupted reply dropped this queued job before it touched the form.
        nonlocal skipped
        skipped = True
        session.apply_fill_ack(fill_id, False)

    try:
        await send(_FillEvent(event, on_skip))
    except (Exception, asyncio.CancelledError):
        session.apply_fill_ack(fill_id, False)
        raise
    if skipped:
        return False
    if session.note_fill_sent(name, value) and notes is not None:
        notes.append(OTP_CLEARED_NOTE)
    return True


async def confirm(session: Session, send: Send, name: str, value: str) -> None:
    session.facts[name] = Fact(value, "confirmed")
    await send({"type": "field", "name": name, "status": "confirmed", "display": value})
    await send_fill(session, send, name, value)


async def fill_pin_place(session: Session, send: Send, pin: str, *, plant: bool = False) -> list[str]:
    """Fill state and district (plant_state and plant_district for a plant PIN) from a confirmed PIN unless a
    confirmed value clashes."""
    prefix = "plant_" if plant else ""
    source = session.facts.get(prefix + "pin")
    place = await asyncio.to_thread(pin_place, pin)
    if session.facts.get(prefix + "pin") is not source:  # Cleared or corrected during the lookup.
        return []
    if not place:
        return [f"[No location resolved from the PIN. Ask for any missing {prefix}state and {prefix}district.]"]
    known = {part: session.facts.get(prefix + part) for part in ("state", "district")}
    clashes = [
        f"[PIN {pin} is in {place[part]} but {prefix}{part} was {fact.value}. Ask which is right.]"
        for part, fact in known.items()
        if fact is not None and fact.status == "confirmed" and fact.value.casefold() != place[part].casefold()
    ]
    if clashes:
        return clashes
    notes: list[str] = []
    done = "confirmed" if plant else "confirmed and sent to the portal"
    for part, fact in known.items():
        if fact is None or fact.status == "pending":
            await confirm(session, send, prefix + part, place[part])
            notes.append(f"[{prefix}{part} = {place[part]} from the PIN, {done}.]")
    return notes


def accepted_value(session: Session, box: InputBox, value: str) -> str:
    """What the box keeps of the owner's answer, or Refused: its format, and never a number from the secure box."""
    value = clean_value(box, value)
    if session.mask_vault(value) != value:
        raise SecureInputRefused("That looks like a number from the secure box. Keep it there.")
    return value


async def apply_input(session: Session, send: Send, box: InputBox, value: str) -> tuple[str, str]:
    """Save, confirm and fill the answer. Returns (owner bubble text, note for the model)."""
    value = accepted_value(session, box, value)
    session.input_box = None
    await cancel_card(session, send)
    await confirm(session, send, box.name, value)
    shown = next((label for option, label in box.options if option == value), value)
    notes = [f"[Owner answered {box.name} = {value} in the {'tap options' if box.kind == 'choice' else 'input box'}. "
             "Saved, confirmed and sent to the portal; no check needed. Do not say it is on the form until the "
             "form state lists it as confirmed taken.]"]
    if box.name == "pin":
        notes.extend(await fill_pin_place(session, send, value))
    if box.name == "ifsc":
        bank = bank_names().get(value[:4])
        if bank is None:
            notes.append("[The bank code in this IFSC is not one I know. Ask the owner to check it on the passbook.]")
        elif "bank_name" not in session.facts:
            await confirm(session, send, "bank_name", bank)
            notes.append(f"[bank_name = {bank} from the IFSC, confirmed and sent to the portal.]")
        else:
            notes.append(f"[This IFSC belongs to {bank}.]")
    return shown, "\n".join(notes)


# ------------------------------------------------------------------------------------------------------------
# Turn OCR fields from a document photo into a safe note for the model.

DOC_VAULT_KIND = {"aadhaar": "aadhaar", "pan": "pan", "passbook": "bank_account"}
PHOTO_NAME_FIELD = {"aadhaar": "name", "pan": "pan_name"}  # The form field a name on this document fills.


def photo_field(name: str, value: str) -> str | None:
    value = value.strip()
    if name == "name" and any(char.isalpha() for char in value) and all(
        char.isalpha() or char in " ." for char in value
    ):
        return value
    if name == "ifsc" and IFSC_CODE.fullmatch(value):
        return value.upper()
    if name == "dob":
        for date_format in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y"):
            try:
                return datetime.strptime(value, date_format).strftime("%d/%m/%Y")
            except ValueError:
                continue
    return None


async def document_note(session: Session, send: Send, kind: str, fields: dict) -> str:
    vault_kind = DOC_VAULT_KIND[kind]
    note = [f"[Owner uploaded a {kind} photo. Read back the extracted details.]"]
    await cancel_card(session, send)

    details = {}
    for name in ("name", "dob", "ifsc"):
        if isinstance(raw := fields.get(name), str) and (value := photo_field(name, raw)):
            details[name] = value
    candidates: dict[str, set[str]] = {"aadhaar": set(), "pan": set()}
    found: list[tuple[str, str]] = []
    accounts: list[str] = []
    bank_accounts = (session.vault.get("bank_account"), fields.get("bank_account"))
    if isinstance(address := fields.get("address"), str) and address.strip():
        safe_address, found, accounts = shield_ids(address.strip())
        if safe_address is None:
            note.append("[address from photo withheld — ask the owner]")
        else:
            details["address"] = safe_address
        session.ids_hidden += len(found) + len(accounts)  # Taken out of the address before the model sees it.
        for id_kind, secret in found:
            if id_kind in candidates and secret not in bank_accounts:
                candidates[id_kind].add(secret)

    pending = {vault_kind: fields.get(vault_kind)}
    for id_kind, values in candidates.items():
        if len(values) == 1 and not pending.get(id_kind) and (id_kind == vault_kind or id_kind not in session.vault):
            pending[id_kind] = next(iter(values))

    for id_kind, value in pending.items():
        if not value or (session.vault.get(id_kind) == value and id_kind not in session.vault_pending):
            continue  # Already typed and confirmed: staging it again would let a later photo drop it.
        try:
            field = session.store_vault(id_kind, value, confirmed=False)
        except ValueError:
            pending[id_kind] = None
            continue
        await send(field)
        stored = session.vault.get(id_kind, value)
        if stored not in accounts and not any(secret in (value, stored) for _, secret in found):
            session.ids_hidden += 1  # Read into the vault, never put in the note.
        if id_kind == "aadhaar" and session.otp_verified:
            note.append("[Aadhaar is already verified.]")
            continue
        note.append(f"[{LABELS[id_kind]} ✓ read from photo. The owner sees it masked on screen; "
                    "call read_back for it and ask them to check it before confirming.]")

    if not pending[vault_kind] and not (vault_kind == "aadhaar" and session.otp_verified):
        if vault_kind in session.vault_pending:  # An earlier photo's value is dropped, not silently reused.
            session.retire(vault_kind)
        note.append(f"[No {LABELS[vault_kind]} found in the photo. Ask the owner to type it in the secure box.]")
    if name_field := PHOTO_NAME_FIELD.get(kind):
        session.photo_names = {name_field: details["name"]} if "name" in details else {}
    note.extend(f"{name}: {session.mask_vault(value)}" for name, value in details.items())
    return "\n".join(note)
