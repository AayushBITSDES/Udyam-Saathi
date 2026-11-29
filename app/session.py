"""State owned by a single connected browser."""

import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from .redact import LABELS, NUMBER_GAPS, PAN, hidden

Send = Callable[[dict], Awaitable[None]]
VAULT_KINDS = ("aadhaar", "pan", "bank_account")
DEVANAGARI = re.compile(r"[\u0900-\u097f]")


@dataclass(frozen=True)
class Fact:
    value: str
    status: str


@dataclass
class Session:
    history: list[dict] = field(default_factory=list)
    facts: dict[str, Fact] = field(default_factory=dict)
    vault: dict[str, str] = field(default_factory=dict, repr=False)
    lang: str = "hi"
    awaiting_otp: bool = False
    demo: bool = False
    demo_ready: bool = False

    def store_vault(self, kind: str, value: str) -> dict:
        value = normalize_secret(kind, value)
        self.vault[kind] = value
        return {
            "type": "field", "name": kind, "status": "confirmed",
            "display": f"XXXX XXXX {value[-4:]}",
        }

    def mask_vault(self, text: str) -> str:
        for kind, value in self.vault.items():
            pattern = f"{NUMBER_GAPS}*".join(map(re.escape, value))
            text = re.sub(pattern, lambda _: hidden(kind), text, flags=re.I)
        return text

    def turn_state(self) -> str:
        statuses = ", ".join(f"{name}={fact.status}" for name, fact in self.facts.items())
        vault = ", ".join(f"[{LABELS[kind]} ✓]" for kind in VAULT_KINDS if kind in self.vault)
        return (
            f"Current form fields (omitted fields are empty): {statuses or 'none'}.\n"
            f"Secure fields entered: {vault or 'none'}.\n"
            f"Detected language: {self.lang}. Reply in the owner's language. "
            "Latin-script messages can be Hindi. When replying in Hindi, use Devanagari."
        )


def normalize_secret(kind: str, value: str) -> str:
    if kind == "pan" and re.fullmatch(PAN, value.strip(), re.I | re.ASCII):
        return value.strip().upper()
    if kind in ("aadhaar", "bank_account"):
        compact = re.sub(r"[\s-]+", "", value)
        valid_length = len(compact) == 12 if kind == "aadhaar" else 9 <= len(compact) <= 18
        if valid_length and compact.isdecimal():
            return "".join(str(unicodedata.decimal(char)) for char in compact)
    raise ValueError("Invalid secure value")


def detect_lang(text: str, language_code: str = "") -> str:
    return "hi" if DEVANAGARI.search(text) or language_code.lower().split("-")[0] == "hi" else "en"


def assistant_event(text: str, lang: str, audio_b64: str | None = None) -> dict:
    return {"type": "assistant", "text": text, "lang": lang, "audio_b64": audio_b64}
