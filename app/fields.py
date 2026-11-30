"""The form: field registry, choices and format validators matching SPEC.md; read-back cards and their
confirmation; the smart input boxes (+91 mobile, PIN, email, IFSC, tap options); and document photos."""

import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from .lookup import PIN, STATES, NicError, book, check_nic
from .sarvam import IFSC_CODE, shield_ids
from .session import LABELS, VAULT_KINDS, Fact, Send, Session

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
PHONE = re.compile(r"\+?[0-9 -]+")
AMOUNT = re.compile(r"[0-9]+(?:,[0-9]+)*")
EMAIL = re.compile(r"[^\s@]+@(?:[^\s@.]+\.)+[^\s@.]{2,}")
TEXT_FIELDS = (
    "name", "pan_name", "pan_dob", "mobile", "email", "business_name",
    "address_flat", "address_premises", "address_village", "address_block", "address_road", "address_city",
    "district", "state", "pin", "incorporation_date", "start_date", "bank_name", "nic_code", "ifsc",
)
OPTIONAL_FIELDS = frozenset({"address_premises", "address_block", "address_road", "workers_other"})
FIELDS = (*TEXT_FIELDS, *CHOICES, *COUNTS, *VAULT_KINDS)


# Everyday words for a choice, so a spoken answer like "mahila" or "woman" counts as the owner naming Female.
SAID = {
    "Male": ("male", "man", "purush", "पुरुष", "aadmi", "आदमी", "mard", "मर्द"),
    "Female": ("female", "woman", "lady", "mahila", "महिला", "aurat", "औरत", "stree", "स्त्री"),
    "Others": ("other", "others", "transgender", "anya", "अन्य"),
    "Exempted": ("exempt", "exempted", "chhoot", "छूट", "zaroorat nahi", "ज़रूरत नहीं", "जरूरत नहीं"),
    "Services": ("service", "services", "seva", "सेवा", "trading", "dukaan", "दुकान"),
    "Manufacturing": ("manufacturing", "manufacture", "banate", "बनाते", "banati", "बनाती", "nirmaan", "निर्माण"),
    "Proprietary": ("proprietary", "proprietor", "proprietorship", "akela", "akele", "अकेला", "अकेले", "akeli",
                    "अकेली"),
    "General": ("general", "जनरल", "samanya", "सामान्य"),
    "OBC": ("ओबीसी",),
    "SC": ("एससी",),
    "ST": ("एसटी",),
}


# Words that can sit around a standalone answer ("it's proprietary", "main mahila hoon", "GST se chhoot hai").
# Anything else in the reply (a question, "not", "in any way", a reason) makes it more than the answer.
FILLER = (
    "i", "i'm", "am", "we", "we're", "are", "it", "it's", "is", "my", "our", "a", "an", "the", "of", "in", "ok",
    "okay", "sir", "madam", "ji", "please", "business", "firm", "shop", "type", "category", "gender", "activity",
    "organisation", "organization", "gst", "gstin", "state", "district", "bank", "main", "mai", "मैं", "mein", "me",
    "में", "hum", "हम", "mera", "meri", "मेरा", "मेरी", "hamara", "hamari", "हमारा", "हमारी", "hoon", "hu", "hun", "हूँ",
    "हूं", "hai", "hain", "है", "हैं", "se", "से", "ka", "ki", "ke", "का", "की", "के", "wala", "wali", "वाला", "वाली",
    # Hesitation around a real answer ("uh yeah, I think let's go for proprietorship"). "not" is not filler.
    "uh", "um", "hmm", "oh", "yeah", "yep", "so", "think", "guess", "let's", "lets", "let", "go", "for",
    "with", "choose", "pick", "select", "would", "say", "be", "just", "mostly", "probably",
)
MAX_ANSWER_WORDS = 24
NEGATIONS = frozenset({"no", "not", "never", "nahi", "nahin", "na", "mat", "नहीं", "नही", "मत"})
LEADING_NO = frozenset({"no", "nahi", "nahin", "नहीं", "नही"})
UNSURE = frozenset({"maybe", "perhaps", "unsure", "shayad", "शायद", "pata"})
# Yes/No speech. Exactly one family may be present. "not sure" is uncertainty, not a No.
YES_FAMILY = frozenset({
    "yes", "yeah", "yep", "yup", "haan", "han", "ha", "haa", "हाँ", "हां", "हा",
})
# "I filed it" / "I have" mean Yes only when nothing says no: "I have not filed" is a No.
YES_HINTS = frozenset({"filed", "have", "has", "did", "kiya", "किया"})
NO_FAMILY = frozenset({
    "no", "nahi", "nahin", "not", "never", "नहीं", "नही",
})
UNCERTAIN = frozenset({"sure", "know", "known", "pata", "पता"})
# A reply that opens like a question is not an answer, even when speech-to-text drops the question mark.
QUESTION_STARTS = frozenset({
    "is", "are", "am", "do", "does", "did", "should", "shall", "can", "could", "will", "would", "which", "what",
    "kya", "क्या", "kaunsa", "kaunsi", "कौनसा", "कौन",
})


def words_of(text: str) -> list[str]:
    # Indic vowel signs are not \w in Python, so the Indic blocks are listed to keep words like महिला whole.
    # The danda (।, ॥) is a full stop, not part of a word.
    return re.findall(r"[\w\u0900-\u0963\u0966-\u0DFF]+", text.casefold())


def answer_words(text: str) -> list[str]:
    """Words of a spoken reply, with didn't / don't opened so "not" stays visible."""
    text = text.casefold().replace("’", "'").replace("‘", "'")
    # Speech-to-text often drops the apostrophe: dont, isnt, havent.
    text = re.sub(r"\b(do|does|did|is|was|were|are|has|have|had|ca|wo|could|should|would)nt\b", r"\1 not", text)
    text = re.sub(r"n't\b", " not", text)
    return words_of(text)


FILLER_WORDS = frozenset(word for phrase in FILLER for word in words_of(phrase))


def spans(words: list[str], phrase: str) -> list[tuple[int, int]]:
    part = words_of(phrase)
    return [(i, i + len(part)) for i in range(len(words) - len(part) + 1) if part and words[i:i + len(part)] == part]


def named_at(words: list[str], value: str) -> list[tuple[int, int]]:
    return [span for said in (value, *SAID.get(value, ())) for span in spans(words, said)]


def yes_no_named(words: list[str], value: str) -> bool:
    """True when the reply is clearly Yes or clearly No, and that is the value being saved.

    "not sure" / "nahi pata" drop out, so uncertainty is neither family. Both families, or neither, refuse.
    """
    kept = [
        word for i, word in enumerate(words)
        if not (
            (word in NO_FAMILY and i + 1 < len(words) and words[i + 1] in UNCERTAIN)
            or (word in UNCERTAIN and i > 0 and words[i - 1] in NO_FAMILY)
        )
    ]
    # Another option of the same question ("no, GST se chhoot hai" names Exempted) leaves it for a tap.
    others = {other for options in CHOICES.values() if value in options for other in options if other not in YES_NO}
    if any(named_at(words, other) for other in others):
        return False
    no_hit = any(word in NO_FAMILY for word in kept)
    yes_hit = any(word in YES_FAMILY for word in kept)
    if no_hit and yes_hit:
        return False
    if no_hit:
        return value == "No"
    if yes_hit or any(word in YES_HINTS for word in kept):
        return value == "Yes"
    return False


def owner_named(heard: str, value: str) -> bool:
    """True when the owner's reply names this value (or an everyday word for it), or a single Yes/No family
    for a yes/no field. A question, doubt, a negation next to the value, or another option ("Should I select
    Proprietary?", "I am not in any way proprietary", "proprietary or partnership") is left for the buttons."""
    if "?" in heard:
        return False
    words = answer_words(heard)
    if not words or len(words) > MAX_ANSWER_WORDS or words[0] in QUESTION_STARTS:
        return False
    if value in YES_NO:
        return yes_no_named(words, value)
    mine = named_at(words, value)
    rivals = [
        span for options in CHOICES.values() if value in options for other in options if other != value
        for span in named_at(words, other)
    ]
    inside = lambda span, spans: any(a <= span[0] and span[1] <= b and (a, b) != span for a, b in spans)  # noqa: E731
    # "Partnership" inside "Limited Liability Partnership" is one answer, not two.
    rivals = [span for span in rivals if not inside(span, mine)]
    if not mine or rivals:
        return False
    # Free words around the answer are fine ("yes, it is services", "we deliver food, so it's a service").
    # Not fine: doubt anywhere, or a negation next to the answer ("not proprietary", "महिला नहीं").
    # A leading "no" answers the question before it ("No, it's services"), so it does not negate.
    if any(word in UNSURE for word in words):
        return False
    for start, end in mine:
        near = [i for i in range(max(0, start - 4), min(len(words), end + 2)) if not start <= i < end]
        if any(words[i] in NEGATIONS and not (i == 0 and words[i] in LEADING_NO) for i in near):
            return False
    return True


class Refused(ValueError):
    """A short, model-safe reason a tool could not run."""


ADDRESS_PLACEHOLDERS = frozenset({
    "home", "house", "my home", "my house", "ghar", "mera ghar", "office", "my office",
    "shop", "my shop", "dukan", "dukaan", "same", "same as above", "na", "n a", "none", "nil", "unknown",
})
ADDRESS_LINE_FIELDS = frozenset({"address_flat", "address_premises", "address_block", "address_road"})


def clean_field(name: str, value: str) -> str:
    """Validate and normalize one non-vault field value according to SPEC."""
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise Refused("Provide a nonempty string without surrounding whitespace.")
    if name in ADDRESS_LINE_FIELDS:
        plain = " ".join(re.findall(r"[a-z0-9\u0900-\u0DFF]+", value.casefold()))
        if not plain or plain in ADDRESS_PLACEHOLDERS:
            raise Refused(
                "Do not save a generic placeholder like 'Home' or 'N/A' as an address line. "
                "Ask the owner for the actual flat/house/shop number and locality, or leave optional lines unsaved."
            )
    if name in CHOICES:
        choices = CHOICES[name]
        if value not in choices:
            raise Refused(f"Use the exact spelling of an allowed option: {', '.join(choices)}.")
    if name in WORKERS and not (value.isascii() and value.isdigit()):
        raise Refused("Use a whole number, like 0 or 3.")
    if name in AMOUNTS and not AMOUNT.fullmatch(value):
        raise Refused("Use whole rupees in digits, like 50000 or 50,000.")
    if name == "state":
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
    if name == "pin" and not PIN.fullmatch(value):
        raise Refused("Use a six-digit PIN code, like 421301.")
    if name == "mobile" and not (
        PHONE.fullmatch(value) and 10 <= sum(char.isdigit() for char in value) <= 13
    ):
        raise Refused("Use a phone number with 10 to 13 digits.")
    if name == "ifsc" and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", value):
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
                "display": f"XXXX XXXX {value[-4:]}",
            })
        else:
            session.facts[name] = Fact(value, "confirmed")
            await send({"type": "field", "name": name, "status": "confirmed", "display": value})
        confirmed.append(name)

    await send({"type": "readback_confirmed", "id": card.id})
    if fill:
        for name, value in card.snapshot:
            await send({"type": "portal_fill", "name": name, "value": value})
            session.filled.add(name)
    return confirmed


# ------------------------------------------------------------------------------------------------------------
# Smart inputs: the +91 mobile box, PIN and email boxes, IFSC (photo or type), and tap options. A value the
# owner submits through a validated box, or a tap on an option, is their confirmation: it is saved as confirmed
# and filled on the portal at once, with no "Please check" card.

BOX_KINDS = {"mobile": "mobile", "email": "email", "pin": "pin", "ifsc": "ifsc"}
INPUT_NAMES = (*BOX_KINDS, *CHOICES)
MOBILE = re.compile(r"[6-9][0-9]{9}")
IFSC = re.compile(r"[A-Z]{4}0[A-Z0-9]{6}")
# Up to three options show as reply buttons; more open a list picker.
MAX_BUTTONS = 3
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
        for option in options or allowed:
            match = next((choice for choice in allowed if choice.casefold() == option.strip().casefold()), None)
            if match is None:
                raise Refused(f"Options for {name} must come from: {', '.join(allowed)}.")
            if match not in (value for value, _ in pairs):
                pairs.append((match, match))
        kind = "choice"
    elif name == "pin" and options:
        for option in options:
            found = re.search(r"(?<!\d)[1-9]\d{5}(?!\d)", option)
            if not found:
                raise Refused("Each PIN option needs a six-digit PIN, like '421301 · Kalyan'.")
            pairs.append((found.group(), option.strip()))
        kind = "choice"
    else:
        kind = BOX_KINDS[name]
    return InputBox(secrets.token_hex(4), name, kind, prompt.strip(), tuple(pairs), session.lang)


def clean_value(box: InputBox, value: str) -> str:
    """Validate what came back from the box; raise Refused with a short reason the owner can read."""
    value = value.strip() if isinstance(value, str) else ""
    if box.kind == "choice" and box.name != "pin":
        if value not in (option for option, _ in box.options):
            raise Refused("Choose one of the options.")
        return value
    if box.name == "mobile":
        digits = re.sub(r"[\s-]", "", value)
        digits = digits[3:] if digits.startswith("+91") and len(digits) == 13 else digits
        if not MOBILE.fullmatch(digits):
            raise Refused("A mobile number has 10 digits and starts with 6, 7, 8 or 9.")
        return digits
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


async def confirm(session: Session, send: Send, name: str, value: str) -> None:
    session.facts[name] = Fact(value, "confirmed")
    await send({"type": "field", "name": name, "status": "confirmed", "display": value})
    await send({"type": "portal_fill", "name": name, "value": value})
    session.filled.add(name)


async def apply_input(session: Session, send: Send, box: InputBox, value: str) -> tuple[str, str]:
    """Save, confirm and fill the answer. Returns (owner bubble text, note for the model)."""
    value = clean_value(box, value)
    if session.mask_vault(value) != value:
        raise Refused("That looks like a number from the secure box. Keep it there.")
    session.input_box = None
    await cancel_card(session, send)
    await confirm(session, send, box.name, value)
    shown = next((label for option, label in box.options if option == value), value)
    notes = [f"[Owner answered {box.name} = {value} in the {'tap options' if box.kind == 'choice' else 'input box'}. "
             "Saved, confirmed and filled on the portal; no check needed.]"]
    if box.name == "pin" and (place := book().place(value)):
        known = {name: session.facts.get(name) for name in ("state", "district")}
        clashes = [
            f"[PIN {value} is in {place[name]} but {name} was {fact.value}. Ask which is right.]"
            for name, fact in known.items()
            if fact is not None and fact.status == "confirmed" and fact.value.casefold() != place[name].casefold()
        ]
        notes.extend(clashes)
        for name, fact in known.items():  # A clash means the PIN may be wrong: fill neither.
            if not clashes and (fact is None or fact.status == "pending"):
                await confirm(session, send, name, place[name])
                notes.append(f"[{name} = {place[name]} from the PIN, confirmed and filled.]")
    if box.name == "ifsc":
        bank = bank_names().get(value[:4])
        if bank is None:
            notes.append("[The bank code in this IFSC is not one I know. Ask the owner to check it on the passbook.]")
        elif "bank_name" not in session.facts:
            await confirm(session, send, "bank_name", bank)
            notes.append(f"[bank_name = {bank} from the IFSC, confirmed and filled.]")
        else:
            notes.append(f"[This IFSC belongs to {bank}.]")
    return shown, "\n".join(notes)


# ------------------------------------------------------------------------------------------------------------
# Turn OCR fields from a document photo into a safe note for the model.

DOC_VAULT_KIND = {"aadhaar": "aadhaar", "pan": "pan", "passbook": "bank_account"}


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
    bank_accounts = (session.vault.get("bank_account"), fields.get("bank_account"))
    if isinstance(address := fields.get("address"), str) and address.strip():
        safe_address, found = shield_ids(address.strip())
        if safe_address is None:
            note.append("[address from photo withheld — ask the owner]")
        else:
            details["address"] = safe_address
        for id_kind, secret in found:
            if id_kind in candidates and secret not in bank_accounts:
                candidates[id_kind].add(secret)

    pending = {vault_kind: fields.get(vault_kind)}
    for id_kind, values in candidates.items():
        if len(values) == 1 and not pending.get(id_kind) and (id_kind == vault_kind or id_kind not in session.vault):
            pending[id_kind] = next(iter(values))

    for id_kind, value in pending.items():
        if not value:
            continue
        try:
            field = session.store_vault(id_kind, value, confirmed=False)
        except ValueError:
            pending[id_kind] = None
            continue
        await send(field)
        note.append(f"[{LABELS[id_kind]} ✓ read from photo. The owner sees it masked on screen; "
                    "call read_back for it and ask them to check it before confirming.]")

    if not pending[vault_kind]:
        if vault_kind in session.vault_pending:  # An earlier photo's value is dropped, not silently reused.
            session.vault_pending.discard(vault_kind)
            session.vault.pop(vault_kind, None)
        note.append(f"[No {LABELS[vault_kind]} found in the photo. Ask the owner to type it in the secure box.]")
    note.extend(f"{name}: {session.mask_vault(value)}" for name, value in details.items())
    return "\n".join(note)
