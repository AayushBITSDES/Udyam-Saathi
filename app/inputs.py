"""Smart inputs: the +91 mobile box, PIN and email boxes, IFSC (photo or type), and tap options.

A value the owner submits through a validated box, or a tap on an option, is their confirmation:
it is saved as confirmed and filled on the portal at once, with no "Please check" card.
"""

import json
import re
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .fields import CHOICES, EMAIL, Refused
from .pin import book
from .postal import PIN
from .readback import cancel_card
from .session import Fact, Send, Session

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
