"""State owned by a single connected browser."""

import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from .redact import LABELS, PAN, compact_find, hidden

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
    otp_verified: bool = False
    # Secure values read from a photo stay pending until the owner checks the masked value and says yes.
    vault_pending: set[str] = field(default_factory=set)
    # Fields the assistant read back in its last reply; only these can be confirmed by the next yes.
    read_back: dict[str, Fact] = field(default_factory=dict)
    filled: set[str] = field(default_factory=set)
    demo: bool = False
    demo_ready: bool = False

    def store_vault(self, kind: str, value: str, *, confirmed: bool = True) -> dict:
        value = normalize_secret(kind, value)
        self.vault[kind] = value
        self.filled.discard(kind)
        if confirmed:
            self.vault_pending.discard(kind)
        else:
            self.vault_pending.add(kind)
        return {
            "type": "field", "name": kind, "status": "confirmed" if confirmed else "pending",
            "display": f"XXXX XXXX {value[-4:]}",
        }

    def mask_vault(self, text: str) -> str:
        # Match the stored value however it is spaced or punctuated ("9876, 5432, 10", "abcdp 1234 f").
        for kind, value in self.vault.items():
            spans = list(compact_find(text, re.escape(value.upper()), letters=not value.isdecimal()))
            for start, end in reversed(spans):
                text = text[:start] + hidden(kind) + text[end:]
        return text

    @property
    def otp_expected(self) -> bool:
        # The owner can start OTP from the portal itself, so expect it once Aadhaar is in and until verified.
        return self.awaiting_otp or (not self.otp_verified and "aadhaar" in self.vault)

    def turn_state(self) -> str:
        statuses = ", ".join(f"{name}={fact.status}" for name, fact in self.facts.items())
        vault = ", ".join(
            f"[{LABELS[kind]} ✓{' from photo, pending' if kind in self.vault_pending else ''}]"
            for kind in VAULT_KINDS if kind in self.vault
        )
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
