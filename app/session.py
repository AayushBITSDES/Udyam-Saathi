"""State owned by a single connected browser."""

import hashlib
import json
import re
import secrets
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


@dataclass(frozen=True)
class ReadbackCard:
    id: str
    lang: str
    items: list[dict[str, str]]
    snapshot: tuple[tuple[str, str], ...]
    fp: str

    @classmethod
    def create(cls, lang: str, items: list[dict[str, str]], snapshot: list[tuple[str, str]]) -> "ReadbackCard":
        snap = tuple(snapshot)
        fp = hashlib.sha256(json.dumps(snap, ensure_ascii=False).encode()).hexdigest()
        return cls(id=secrets.token_hex(4), lang=lang, items=items, snapshot=snap, fp=fp)

    def event(self) -> dict:
        return {"type": "readback", "id": self.id, "lang": self.lang, "items": self.items}

    def unchanged(self, session: "Session") -> bool:
        current: list[tuple[str, str]] = []
        for name, expected in self.snapshot:
            if name in VAULT_KINDS:
                if name not in session.vault_pending:
                    return False
                val = session.vault.get(name)
            else:
                fact = session.facts.get(name)
                if fact is None or fact.status != "pending":
                    return False
                val = fact.value
            if val != expected:
                return False
            current.append((name, val))
        fp = hashlib.sha256(json.dumps(tuple(current), ensure_ascii=False).encode()).hexdigest()
        return fp == self.fp


@dataclass
class Session:
    history: list[dict] = field(default_factory=list)
    facts: dict[str, Fact] = field(default_factory=dict)
    vault: dict[str, str] = field(default_factory=dict, repr=False)
    lang: str = "hi"
    # Secure values read from a photo stay pending until the owner checks the masked value and confirms.
    vault_pending: set[str] = field(default_factory=set)
    # Current read-back card awaiting confirmation, and the tag of the last message sent to the owner.
    readback_card: ReadbackCard | None = None
    last_sent: str = ""
    filled: set[str] = field(default_factory=set)
    demo: bool = False
    demo_ready: bool = False

    def note_sent(self, tag: str) -> None:
        self.last_sent = tag

    def card_is_last(self) -> bool:
        return self.readback_card is not None and self.last_sent == f"readback:{self.readback_card.id}"

    def store_vault(self, kind: str, value: str, *, confirmed: bool = True) -> dict:
        value = normalize_secret(kind, value)
        self.vault[kind] = value
        self.filled.discard(kind)
        self.readback_card = None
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
