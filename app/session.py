"""State owned by a single connected browser."""

import hashlib
import json
import re
import secrets
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from .language import LANG_NAMES, explicit_switch, language_note, owner_lang  # noqa: F401 (LANG_NAMES re-exported)
from .redact import LABELS, PAN, compact_find, hidden

Send = Callable[[dict], Awaitable[None]]
VAULT_KINDS = ("aadhaar", "pan", "bank_account")
KEYTERM_FIELDS = (
    "name", "pan_name", "business_name", "address_premises", "address_village", "address_road",
    "address_block", "address_city", "district", "bank_name",
)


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
    sections: tuple[str, ...] = ()

    @classmethod
    def create(
        cls, lang: str, items: list[dict[str, str]], snapshot: list[tuple[str, str]], sections=(),
    ) -> "ReadbackCard":
        snap = tuple(snapshot)
        fp = hashlib.sha256(json.dumps(snap, ensure_ascii=False).encode()).hexdigest()
        return cls(id=secrets.token_hex(4), lang=lang, items=items, snapshot=snap, fp=fp, sections=tuple(sections))

    def event(self) -> dict:
        return {"type": "readback", "id": self.id, "lang": self.lang, "items": self.items,
                "sections": list(self.sections)}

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
    lang: str = "en"
    # Secure values read from a photo stay pending until the owner checks the masked value and confirms.
    vault_pending: set[str] = field(default_factory=set)
    # Current read-back card awaiting confirmation, and the tag of the last message sent to the owner.
    readback_card: ReadbackCard | None = None
    last_sent: str = ""
    filled: set[str] = field(default_factory=set)
    demo: bool = False
    demo_ready: bool = False
    selected_lang: str | None = None
    # Set when the owner explicitly asks for a language ("speak Hindi"); it sticks until they ask again.
    lang_lock: str | None = None
    lang_style: str = "native"
    stt_language: str = ""
    # The reply being streamed or spoken now, so a new owner message can cut it off.
    reply: object | None = field(default=None, repr=False)
    # The input box or tap options under the last reply (inputs.InputBox), until answered or replaced.
    input_box: object | None = None
    # The secure box is open on the owner's screen: hands-free audio is not sent to speech-to-text.
    secure_open: bool = False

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

    def vault_spans(self, text: str) -> list[tuple[int, int, str]]:
        spans = []
        for kind, value in self.vault.items():
            for start, end in compact_find(text, re.escape(value.upper()), letters=not value.isdecimal()):
                spans.append((start, end, kind))
        kept, last_end = [], -1
        for start, end, kind in sorted(spans):
            if start >= last_end:
                kept.append((start, end, kind))
                last_end = end
        return kept

    def mask_prefix(self, text: str, hold: int | None = None) -> str:
        """Masked text that is safe to show now. With secure values stored, the last `hold` characters
        wait (a value may still be arriving), and the cut never falls inside a value."""
        spans = self.vault_spans(text) if self.vault else []
        end = len(text) if hold is None or not self.vault else max(0, len(text) - hold)
        for start, stop, _ in spans:
            if start < end < stop:
                end = start
        out, pos = [], 0
        for start, stop, kind in spans:
            if stop <= end:
                out.extend([text[pos:start], hidden(kind)])
                pos = stop
        out.append(text[pos:end])
        return "".join(out)

    def turn_state(self) -> str:
        statuses = ", ".join(f"{name}={fact.status}" for name, fact in self.facts.items())
        vault = ", ".join(
            f"[{LABELS[kind]} ✓{' from photo, pending' if kind in self.vault_pending else ''}]"
            for kind in VAULT_KINDS if kind in self.vault
        )
        language = language_note(
            self.lang, self.lang_style, picker=self.selected_lang, stt_language=self.stt_language,
            locked=self.lang_lock,
        )
        return (
            f"Current form fields (omitted fields are empty): {statuses or 'none'}.\n"
            f"Secure fields entered: {vault or 'none'}.\n"
            f"{language}\n"
            "Keep field values saved via save_field in English/Latin script as the portal requires."
        )

    def hear_owner(self, text: str, stt_language: str = "") -> str:
        """Follow the owner's language from their message; an explicit request locks it."""
        if requested := explicit_switch(text):
            self.lang_lock = requested
        self.stt_language = stt_language
        self.lang, self.lang_style = owner_lang(text, stt_language, self.lang, self.lang_lock)
        return self.lang

    def keyterms(self) -> list[str]:
        """Names the owner already gave, to help speech recognition spell them right. Never secrets."""
        terms: list[str] = []
        for name in KEYTERM_FIELDS:
            fact = self.facts.get(name)
            if fact is None:
                continue
            term = " ".join(fact.value.split())
            if (
                0 < len(term) <= 64 and any(char.isalpha() for char in term)
                and not re.search(r"\d{4}", term) and self.mask_vault(term) == term and term not in terms
            ):
                terms.append(term)
        return terms[:50]


def normalize_secret(kind: str, value: str) -> str:
    if kind == "pan" and re.fullmatch(PAN, value.strip(), re.I | re.ASCII):
        return value.strip().upper()
    if kind in ("aadhaar", "bank_account"):
        compact = re.sub(r"[\s-]+", "", value)
        valid_length = len(compact) == 12 if kind == "aadhaar" else 9 <= len(compact) <= 18
        if valid_length and compact.isdecimal():
            return "".join(str(unicodedata.decimal(char)) for char in compact)
    raise ValueError("Invalid secure value")


def detect_lang(text: str, language_code: str = "", current: str = "hi", *, selected: str | None = None) -> str:
    """The owner's language for one message: script first, then romanized Hindi vs English, else current."""
    return owner_lang(text, language_code, current)[0]


def assistant_event(text: str, lang: str, audio_b64: str | None = None, *, reply_id: str | None = None) -> dict:
    event = {"type": "assistant", "text": text, "lang": lang, "audio_b64": audio_b64}
    if reply_id:
        event["id"] = reply_id
    return event
