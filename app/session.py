"""One owner's session: the vault for secrets and the exact-value redaction that keeps them from the model,
the confirmed facts, and which language the owner speaks and a reply is written in. Nothing here is stored."""

import re
import secrets
import unicodedata
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

# ------------------------------------------------------------------------------------------------------------
# Exact-value masking of secrets stored in the session vault.

LABELS = {
    "aadhaar": "AADHAAR",
    "pan": "PAN",
    "bank_account": "BANK ACCOUNT",
}
PAN = r"[A-Z]{5}[0-9]{4}[A-Z]"
# The Aadhaar block the OTP verifies: a change to either clears the verification.
OTP_DETAILS = ("aadhaar", "name")
PAN_DETAILS = ("organisation_type", "pan", "pan_name", "pan_dob")
OTP_CLEARED_NOTE = ("[The Aadhaar details on the portal changed, so the earlier OTP verification no longer counts. "
                    "Generate a new OTP; the owner types it on the portal.]")

# PAN validation recovery. The portal rejects PAN with one of these allowlisted codes. A mismatch may be retried
# only with a different value the owner has checked and confirmed; a temporary failure gets one safe retry;
# anything else is a clarification, never a guess or a raw error copied from the form.
PAN_MISMATCH_FIELDS = {"name_mismatch": "pan_name", "dob_mismatch": "pan_dob"}
PAN_RECOVERABLE = frozenset({*PAN_MISMATCH_FIELDS, "temporary"})
MAX_PAN_RETRIES = 2


def masked(value: str) -> str:
    """How a secure value shows on screen: only its last 4 characters."""
    return f"XXXX XXXX {value[-4:]}"


def hidden(kind: str) -> str:
    return f"[{LABELS[kind]} HIDDEN – ask the owner to type it in the secure box]"


def compact_find(text: str, pattern: str, *, letters: bool = False, start: int = 0):
    """Find pattern in text with separators removed; yield (start, end) spans of the original text. Matches may
    overlap, so a value written next to a similar one is found at every place it could be."""
    keep = [
        (i, str(unicodedata.decimal(c)) if c.isdecimal() else c.upper())
        for i, c in enumerate(text)
        if i >= start and (c.isdecimal() or (letters and c.isascii() and c.isalpha()))
    ]
    joined = "".join(c for _, c in keep)
    for match in re.finditer(f"(?=({pattern}))", joined):
        yield keep[match.start(1)][0], keep[match.end(1) - 1][0] + 1


# ------------------------------------------------------------------------------------------------------------
# Which language the owner is speaking, and which language a reply is written in. The picker sets only the first
# message. After that the reply follows the owner: their script, their register (romanized Hindi gets Hinglish
# back), and any explicit "speak Hindi" request, which sticks.

LANG_NAMES = {
    "en": "English", "hi": "Hindi", "kn": "Kannada", "gu": "Gujarati", "bn": "Bengali",
    "mr": "Marathi", "te": "Telugu", "ta": "Tamil", "pa": "Punjabi", "ml": "Malayalam",
}
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
LATIN = re.compile(r"[A-Za-z]")
SCRIPT_PATTERNS = (
    ("kn", re.compile(r"[ಀ-೿]")),
    ("gu", re.compile(r"[઀-૿]")),
    ("bn", re.compile(r"[ঀ-৿]")),
    ("te", re.compile(r"[ఀ-౿]")),
    ("ta", re.compile(r"[஀-௿]")),
    ("pa", re.compile(r"[਀-੿]")),
    ("ml", re.compile(r"[ഀ-ൿ]")),
)

# Everyday romanized Hindi words. Two of them (or a short message that is mostly them) mark Hinglish.
HINDI_WORDS = frozenset("""
hai hain hoon hun hu tha thi mera meri mere mujhe mujhko main mai mein aap aapka aapki aapke apna apni apne
kya kaise kyun kyon kab kahan kitna kitne kitni nahi nahin nahi haan haanji ji accha acha achha theek thik
karo karna karte karta karti kariye karenge kar sakte sakta sakti raha rahi rahe wala wali wale bhi aur lekin
ko ka ki ke se yeh ye woh wo hum tum tera tumhara bolo boliye bataiye batao bata chahiye madad naam kaam
dukaan dukan dhanda dhandha ghar paisa paise yaar bhai abhi aaj pata samajh chalata chalati chalate hoga
hogi diya liya gaya gayi sab kuch koi bahut zyada ek teen chaar paanch lakh hazaar hazar rupaye namaste
namaskar shukriya dhanyavaad dhanyawad matlab bilkul sahi galat kaunsa kaun kidhar idhar udhar wahan yahan
""".split())
ENGLISH_WORDS = frozenset("""
i i'm im my me you your is are am was the a an what how can could would please speak want need have do
does this that it and to of in for with we our name business yes no hello hi thanks thank which where when
why who sure okay ok will should shop work help
""".split())
# Words that are both ("me", "to", "do", "the") are deliberately left out of HINDI_WORDS.

_LANG_WORDS = {
    "hi": r"hindi|हिंदी|हिन्दी",
    "en": r"english|angrezi|angreji|अंग्रेज़ी|अंग्रेजी|इंग्लिश",
    "kn": r"kannada|ಕನ್ನಡ",
    "gu": r"gujarati|ગુજરાતી",
    "bn": r"bengali|bangla|বাংলা",
    "mr": r"marathi|मराठी",
    "te": r"telugu|తెలుగు",
    "ta": r"tamil|தமிழ்",
    "pa": r"punjabi|ਪੰਜਾਬੀ",
    "ml": r"malayalam|മലയാളം",
}
_ANY_LANG = "|".join(f"(?P<{code}>{words})" for code, words in _LANG_WORDS.items())
_SPEAK = r"speak|talk|reply|answer|respond|continue|switch|chat|say|write|baat|bolo|boliye|bol|बोलो|बोलिए|बात"
_HINDI_VERB = (
    r"bolo|boliye|bol|baat|karo|kariye|kijiye|bataiye|batao|samjhao|samjhaiye|jawab|reply|please|chalega|chalo|"
    r"बोलो|बोलिए|बोलें|बात|करो|करिए|कीजिए|बताइए|बताओ|समझाइए|समझाओ|जवाब"
)
_SWITCH = (
    re.compile(rf"(?:{_SPEAK})\b[^.?!।]{{0,24}}?\b(?:in|to|into)\s+(?:{_ANY_LANG})(?!\w)", re.I),
    re.compile(rf"(?<!\w)(?:{_ANY_LANG})\s+(?:please|plz|pls|only)\b", re.I),
    re.compile(rf"(?<!\w)(?:only|just)\s+(?:in\s+)?(?:{_ANY_LANG})(?!\w)", re.I),
    re.compile(rf"(?<!\w)(?:{_ANY_LANG})\s+(?:me|mein|mai|mei|में|मे)(?:\s+\S+){{0,2}}?\s*(?:{_HINDI_VERB})(?!\w)", re.I),
    re.compile(rf"^\W*(?:in\s+)?(?:{_ANY_LANG})(?:\s+(?:me|mein|में))?\W*$", re.I),
)


def explicit_switch(text: str) -> str | None:
    """Return the language the owner explicitly asked for ("speak Hindi", "हिंदी में बोलो"), if any."""
    for pattern in _SWITCH:
        if match := pattern.search(text):
            return next(code for code in _LANG_WORDS if match.group(code))
    return None


def words(text: str) -> list[str]:
    return re.findall(r"[a-z']+", text.lower())


def latin_lang(text: str, stt_code: str = "") -> str | None:
    """Classify Latin-script text as romanized Hindi ("hi"), English ("en"), or unclear (None)."""
    tokens = words(text)
    if not tokens:
        return None
    hindi = sum(token in HINDI_WORDS for token in tokens)
    english = sum(token in ENGLISH_WORDS for token in tokens)
    if hindi >= 2 and hindi >= english:
        return "hi"
    if hindi and len(tokens) <= 3 and hindi * 2 >= len(tokens) and not english:
        # "haan ji", "theek hai": short and clearly Hindi.
        return "hi" if hindi >= 2 or stt_code == "hi" else None
    # A lone "okay" or "yes" says nothing about the language, so English needs two English words.
    if english >= 2 and english > hindi:
        return "en"
    return None


def script_lang(text: str, current: str = "hi", stt_code: str = "") -> str | None:
    for code, pattern in SCRIPT_PATTERNS:
        if pattern.search(text):
            return code
    if DEVANAGARI.search(text):
        return "mr" if "mr" in (current, stt_code) else "hi"
    return None


def owner_lang(text: str, stt_language: str = "", current: str = "hi", locked: str | None = None) -> tuple[str, str]:
    """Return (language, style) for the owner's message.

    style is "native" (their script), "hinglish" (romanized Hindi), "english", or "unclear" (names,
    numbers, "ok": the conversation language carries on).
    """
    stt_code = stt_language.strip().lower().split("-", 1)[0]
    if locked:
        return locked, "locked"
    if code := script_lang(text, current, stt_code):
        if code == "hi" and LATIN.search(text):
            return "hi", "hinglish"
        return code, "native"
    latin = latin_lang(text, stt_code) if LATIN.search(text) else None
    if latin == "en":
        return "en", "english"
    if latin == "hi":
        if current in ("hi", "en"):
            return "hi", "hinglish"
        # Romanized Punjabi, Marathi or Gujarati shares many words with Hindi ("haan ji", "mera naam"),
        # so it never moves the owner away from those languages; their script or a request does.
        return current, "romanized"
    return current, "unclear"


def reply_lang(reply: str, current: str = "hi") -> str:
    """Pick the TTS language from what the reply is written in."""
    if code := script_lang(reply, current):
        return code
    if LATIN.search(reply):
        return "en"
    return current


def language_note(lang: str, style: str, *, picker: str | None, stt_language: str = "",
                  locked: str | None = None) -> str:
    """The per-turn language guidance the model reads alongside the form state."""
    name = LANG_NAMES.get(lang, "English")
    lines = [f"Owner language: {name} ({lang})."]
    hints = []
    if picker:
        hints.append(f"start-screen pick {LANG_NAMES.get(picker, 'English')}")
    if stt_language:
        hints.append(f"speech recognizer heard {stt_language}")
    if hints:
        lines.append("Hints: " + ", ".join(hints) + ".")
    if locked:
        lines.append(f"The owner asked for {LANG_NAMES[locked]}. Keep replying in {LANG_NAMES[locked]} "
                     "until they ask for another language.")
    elif style == "hinglish" and lang == "hi":
        lines.append("They wrote romanized Hindi (Hinglish). Reply in natural Hinglish: Hindi words in "
                     "Devanagari and English words in Latin, like 'आपका business कब शुरू हुआ?'.")
    elif style == "romanized":
        lines.append(f"They wrote {name} in Latin letters. Reply in {name} in its own script.")
    elif style == "unclear":
        lines.append(f"Their last message had no clear language (a name, number or 'ok'). Carry on in {name}.")
    else:
        lines.append(f"Reply in {name} in its own script"
                     f"{', mixing in the English words people really use' if lang != 'en' else ''}.")
    return " ".join(lines)


# ------------------------------------------------------------------------------------------------------------
# State owned by a single connected browser.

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
    sections: tuple[str, ...] = ()

    @classmethod
    def create(
        cls, lang: str, items: list[dict[str, str]], snapshot: list[tuple[str, str]], sections=(),
    ) -> "ReadbackCard":
        return cls(id=secrets.token_hex(4), lang=lang, items=items, snapshot=tuple(snapshot), sections=tuple(sections))

    def event(self) -> dict:
        return {"type": "readback", "id": self.id, "lang": self.lang, "items": self.items,
                "sections": list(self.sections)}

    def unchanged(self, session: "Session") -> bool:
        """Every value on the card is still pending and exactly as shown."""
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
        return True


OFFICIAL_NOTE = (
    "\nPortal: the official Udyam registration site, not a practice form. The owner ticks every declaration and "
    "presses every button there (Validate & Generate OTP, PAN Validate, Add Unit, Add Activity, Submit): when "
    "portal_action names one, ask them to press it on the portal screen. The site picks the NIC code from its "
    "own lists, so tell the owner which one to choose."
)


class AadhaarLocked(Exception):
    def __init__(self):
        super().__init__("Aadhaar is already verified. To use a different number, start a New conversation.")


@dataclass
class Session:
    history: list[dict] = field(default_factory=list)
    facts: dict[str, Fact] = field(default_factory=dict)
    vault: dict[str, str] = field(default_factory=dict, repr=False)
    lang: str = "en"
    # Secure values read from a photo stay pending until the owner checks the masked value and confirms.
    vault_pending: set[str] = field(default_factory=set)
    # Values replaced or dropped from the vault stay masked: the owner gave them as secrets this session.
    retired: list[tuple[str, str]] = field(default_factory=list, repr=False)
    # Current read-back card awaiting confirmation, and the tag of the last message sent to the owner.
    readback_card: ReadbackCard | None = None
    last_sent: str = ""
    filled: set[str] = field(default_factory=set)
    # How many times each field was sent to the portal: a PAN approval holds only until its fields are refilled.
    fill_counts: dict[str, int] = field(default_factory=dict)
    demo: bool = False
    selected_lang: str | None = None
    # Set when the owner explicitly asks for a language ("speak Hindi"); it sticks until they ask again.
    lang_lock: str | None = None
    lang_style: str = "native"
    stt_language: str = ""
    # The reply being streamed or spoken now, so a new owner message can cut it off.
    reply: object | None = field(default=None, repr=False)
    # The input box or tap options under the last reply (fields.InputBox), until answered or replaced.
    input_box: object | None = None
    # The secure box is open on the owner's screen: hands-free audio is not sent to speech-to-text.
    secure_open: bool = False
    # The portal verified the Aadhaar OTP, so it is never requested again while the Aadhaar details stay.
    otp_verified: bool = False
    # An OTP was requested for the Aadhaar details on the portal and is not verified yet.
    otp_requested: bool = False
    # A verified or pending OTP was dropped because a corrected Aadhaar number or name reached the portal.
    otp_cleared: bool = False
    # The practice portal clears approval on every PAN fill, even for an unchanged value.
    pan_sent: dict[str, str] = field(default_factory=dict, repr=False)
    pan_requests: deque[int] = field(default_factory=deque)
    pan_validated: bool = False
    plant_requested: bool = False
    # Set after reopening the portal on a fresh page until OTP and PAN validation run again.
    reverify_otp: bool = False
    reverify_pan: bool = False
    # A PAN rejection: code, the field to correct (or None), the rejected value and its fill count when it was
    # rejected, how many revalidations followed, and whether the temporary retry was used. Revalidation is gated
    # by this so the same mismatched details can never be sent twice and retries stay bounded.
    pan_recovery: dict = field(default_factory=dict, repr=False)
    # The Aadhaar number and name as last sent to the portal (memory only, like the vault).
    otp_details: dict[str, str] = field(default_factory=dict, repr=False)
    otp_revisions: dict[str, str] = field(default_factory=dict, repr=False)
    # Photo reading is on (a Sarvam key is set), so the model may offer a document photo (ask_photo).
    photos: bool = False
    # Reply audio codec: "opus" when the browser said it decodes Ogg Opus (/ws?audio=opus), else "mp3".
    audio: str = "mp3"
    # PORTAL_TARGET=official and the browser portal is up: the real Udyam form. Fields it had no place for
    # at that step are listed for the model, which asks the owner to fill them on the portal screen.
    official: bool = False
    browser_review: bool = False  # A live driver, not simply PORTAL_MODE=browser (iframe fallback).
    on_screen: set[str] = field(default_factory=set)
    # The scripted Demo's control (demo.DemoControl) while it runs: pause, resume, line acks.
    demo_ctl: object | None = field(default=None, repr=False)

    def note_sent(self, tag: str) -> None:
        self.last_sent = tag

    def card_is_last(self) -> bool:
        return self.readback_card is not None and self.last_sent == f"readback:{self.readback_card.id}"

    def mark_filled(self, name: str, value: str | None = None) -> bool:
        """Note a value sent to the portal. Returns True when it dropped a verified or pending Aadhaar OTP: the
        portal unlocks the Aadhaar block and wants a fresh OTP once the number or name on it changes."""
        self.filled.add(name)
        self.fill_counts[name] = self.fill_counts.get(name, 0) + 1
        if name in PAN_DETAILS:
            self.pan_validated = False
            if value is not None:
                self.pan_sent[name] = value
        if name not in OTP_DETAILS or value is None:
            return False
        value = str(value).strip()
        changed = name in self.otp_details and self.otp_details[name] != value
        self.otp_details[name] = value
        if changed and (self.otp_verified or self.otp_requested):
            self.clear_otp()
            return True
        return False

    def clear_otp(self) -> None:
        """A verified or pending OTP no longer counts (the portal's otp_cleared, or a changed value sent)."""
        self.otp_verified = self.otp_requested = False
        self.otp_cleared = True

    def portal_fill(self, name: str, value: str) -> dict:
        event = {"type": "portal_fill", "name": name, "value": value}
        if name == "name" and self.otp_details.get(name) != value.strip():
            self.otp_revisions[name] = secrets.token_hex(16)
        if name in self.otp_revisions:
            event["revision"] = self.otp_revisions[name]
        return event

    def matches_otp_revision(self, revision: object) -> bool:
        return ("aadhaar" in self.vault and "aadhaar" not in self.vault_pending
                and "aadhaar" in self.otp_revisions and revision == self.otp_revisions)

    def verify_otp(self, revision: object) -> bool:
        if not self.matches_otp_revision(revision):
            return False
        self.otp_verified, self.otp_cleared = True, False
        self.otp_requested = False
        self.reverify_otp = False
        return True

    def pan_revision(self) -> int:
        return sum(self.fill_counts.get(name, 0) for name in PAN_DETAILS)

    def validate_pan(self, ok: bool) -> bool:
        # Answers arrive in order. A late success for old details cannot approve a correction.
        # The owner can also press Validate directly, without a pending tool request.
        current = self.pan_revision()
        requested = self.pan_requests.popleft() if self.pan_requests else current
        self.pan_validated = ok and requested == current
        if self.pan_validated:
            self.reverify_pan = False
        return requested == current

    def pan_validation_failed(self, code: str) -> None:
        """Record a portal PAN rejection. `code` is already allowlisted; retries carry across successive failures
        so a chain of rejections cannot loop forever."""
        retries = self.pan_recovery.get("retries", 0) if self.pan_recovery else 0
        temporary_retried = self.pan_recovery.get("temporary_retried", False) if self.pan_recovery else False
        name = PAN_MISMATCH_FIELDS.get(code)
        self.pan_recovery = {
            "code": code,
            "field": name,
            "rejected": self.facts[name].value if name in self.facts else None,
            "rejected_fill": self.fill_counts.get(name, 0) if name else 0,
            "retries": retries,
            "temporary_retried": temporary_retried,
        }

    def pan_validation_succeeded(self) -> None:
        self.pan_recovery = {}

    def pan_recovery_field(self) -> str | None:
        """The field the owner must correct before PAN can be revalidated, if any."""
        return self.pan_recovery.get("field") if self.pan_recovery else None

    def pan_revalidate_gate(self) -> str | None:
        """Why this turn may not revalidate PAN, or None when it may. This enforces the recovery rules in code:
        bounded retries, no unchanged mismatch retried, one safe retry for a temporary failure, no blind retry for
        an unknown reason."""
        recovery = self.pan_recovery
        if not recovery:
            return None
        retries = recovery.get("retries", 0)
        if retries >= MAX_PAN_RETRIES:
            return ("PAN validation was already retried. Ask the owner for corrected details or to try again "
                    "later; do not keep retrying.")
        code = recovery.get("code")
        if code == "temporary":
            if recovery.get("temporary_retried"):
                return ("PAN validation failed temporarily once already. Do not retry again; ask the owner to "
                        "try again shortly.")
            return None  # The one safe retry uses the same, unchanged details.
        name = PAN_MISMATCH_FIELDS.get(code)
        if name is None:
            return ("PAN validation failed for an unknown reason. Ask the owner what the form said instead of "
                    "guessing or retrying blindly.")
        fact = self.facts.get(name)
        if (
            fact is None or fact.status != "confirmed" or fact.value == recovery.get("rejected")
            or self.fill_counts.get(name, 0) <= recovery.get("rejected_fill", 0)
        ):
            return (f"The {name} the form rejected has not been changed, confirmed by the owner and filled again. "
                    f"Ask for the value on the PAN card, read it back for the owner to confirm, fill it, then "
                    f"revalidate once. Never retry unchanged details.")
        return None

    def pan_retry_sent(self) -> None:
        """Count a revalidation sent after a rejection, so the retry limit holds."""
        if not self.pan_recovery:
            return
        self.pan_recovery["retries"] = self.pan_recovery.get("retries", 0) + 1
        if self.pan_recovery.get("code") == "temporary":
            self.pan_recovery["temporary_retried"] = True

    def clear_portal_approvals(self, *, reopened: bool = False) -> None:
        """A closed or reopened portal page has no Aadhaar OTP verification, PAN approval or rejection."""
        if self.otp_verified or self.otp_requested:
            self.clear_otp()
        self.pan_sent.clear()
        self.pan_requests.clear()
        self.pan_validated = self.plant_requested = False
        self.pan_recovery = {}
        if reopened:
            self.reverify_otp = True
            self.reverify_pan = True

    def recheck_all(self) -> None:
        """The form changed between official and practice: every confirmed detail needs the owner's check
        again before it may fill the new form."""
        self.facts = {name: Fact(fact.value, "pending") for name, fact in self.facts.items()}
        self.vault_pending.update(self.vault)
        self.pan_recovery = {}

    def store_vault(self, kind: str, value: str, *, confirmed: bool = True) -> dict:
        value = normalize_secret(kind, value)
        if kind == "aadhaar" and self.otp_verified and not self.demo:
            if self.vault.get(kind) != value:
                raise AadhaarLocked()
            confirmed = kind not in self.vault_pending
        else:
            if self.vault.get(kind) != value:
                self.retire(kind)
                if kind == "aadhaar":
                    self.otp_revisions[kind] = secrets.token_hex(16)
                    if self.otp_verified or self.otp_requested:
                        self.clear_otp()
            self.vault[kind] = value
            self.filled.discard(kind)
            self.readback_card = None
            if confirmed:
                self.vault_pending.discard(kind)
            else:
                self.vault_pending.add(kind)
        return {
            "type": "field", "name": kind, "status": "confirmed" if confirmed else "pending",
            "display": masked(value),
        }

    def retire(self, kind: str) -> None:
        """Take a value out of the vault but keep masking it."""
        self.vault_pending.discard(kind)
        if (old := self.vault.pop(kind, None)) and (kind, old) not in self.retired:
            self.retired.append((kind, old))

    def secrets(self) -> list[tuple[str, str]]:
        return [*self.vault.items(), *self.retired]

    def mask_vault(self, text: str) -> str:
        return self.mask_prefix(text)

    def vault_spans(self, text: str) -> list[tuple[int, int, str]]:
        """Where secure values sit in text, however spaced or punctuated ("9876, 5432, 10", "abcdp 1234 f").
        Overlapping matches (one value starts another) merge, so no digit of either is left showing."""
        spans: list[tuple[int, int, str]] = []
        for start, end, kind in sorted(
            (start, end, kind) for kind, value in self.secrets()
            for start, end in compact_find(text, re.escape(value.upper()), letters=not value.isdecimal())
        ):
            if spans and start < spans[-1][1]:
                spans[-1] = (spans[-1][0], max(end, spans[-1][1]), spans[-1][2])
            else:
                spans.append((start, end, kind))
        return spans

    def mask_prefix(self, text: str, hold: int | None = None) -> str:
        """Masked text that is safe to show now. With secure values stored, the last `hold` characters
        wait (a value may still be arriving), and the cut never falls inside a value."""
        held = hold is not None and bool(self.secrets())
        spans = self.vault_spans(text)
        end = max(0, len(text) - hold) if held else len(text)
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
            f"[{LABELS[kind]} ✓{', pending the owner check' if kind in self.vault_pending else ''}]"
            for kind in VAULT_KINDS if kind in self.vault
        )
        language = language_note(
            self.lang, self.lang_style, picker=self.selected_lang, stt_language=self.stt_language,
            locked=self.lang_lock,
        )
        reverify = []
        if self.reverify_otp:
            reverify.append("Aadhaar OTP verification")
        if self.reverify_pan:
            reverify.append("PAN validation")
        reverify_note = (
            f"\nThe form was reopened on a fresh page with no verification or approval: "
            f"{' and '.join(reverify)} {'have' if len(reverify) > 1 else 'has'} to be done again."
            if reverify else ""
        )
        recovery_note = ""
        if self.pan_recovery:
            code = self.pan_recovery.get("code")
            if code == "temporary":
                recovery_note = ("\nPAN validation failed temporarily. One safe retry with the same details is "
                                 "allowed; do not change details. If it fails again, ask the owner to try again "
                                 "shortly.")
            elif code in PAN_MISMATCH_FIELDS:
                name = PAN_MISMATCH_FIELDS[code]
                recovery_note = (
                    f"\nPAN validation rejected the {name}. Ask the owner for the value printed on their PAN card "
                    f"(a PAN photo works too), save it with save_field, and confirm it on a read_back card before "
                    f"it is filled and PAN is revalidated once. Even a name that matches Aadhaar needs the owner's "
                    f"confirmation. Never retry unchanged details or guess a value."
                )
            else:
                recovery_note = ("\nPAN validation failed for an unknown reason. Ask the owner what the form said; "
                                 "never paste raw errors, guess or retry blindly.")
        return (
            f"Current form fields (omitted fields are empty): {statuses or 'none'}.\n"
            f"Fields already sent to the form: {', '.join(sorted(self.filled)) or 'none'}.\n"
            f"Secure fields entered: {vault or 'none'}.\n"
            f"{language}\n"
            "Keep field values saved via save_field in English/Latin script as the portal requires."
            + (OFFICIAL_NOTE if self.official else "")
            + reverify_note
            + recovery_note
            + (f"\nThe portal had no box for {', '.join(sorted(self.on_screen))} where it was filled: ask the owner "
               "to fill these on the portal screen themselves." if self.on_screen else "")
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


def ascii_digits(value: str) -> str:
    """Map decimal digits only, leaving punctuation and non-decimal characters for validation."""
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in value)


def normalize_secret(kind: str, value: str) -> str:
    value = ascii_digits(value)
    if kind == "pan" and re.fullmatch(PAN, value.strip(), re.I | re.ASCII):
        return value.strip().upper()
    if kind in ("aadhaar", "bank_account"):
        compact = re.sub(r"[\s-]+", "", value)
        valid_length = len(compact) == 12 if kind == "aadhaar" else 9 <= len(compact) <= 18
        if valid_length and compact.isdecimal():
            return compact
    raise ValueError("Invalid secure value")


def assistant_event(text: str, lang: str, audio_b64: str | None = None, *, reply_id: str | None = None) -> dict:
    event = {"type": "assistant", "text": text, "lang": lang, "audio_b64": audio_b64}
    if reply_id:
        event["id"] = reply_id
    return event
