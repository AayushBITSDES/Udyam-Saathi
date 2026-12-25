"""One owner's session: the vault for secrets and the exact-value redaction that keeps them from the model,
the confirmed facts, and which language the owner speaks and a reply is written in. Nothing here is stored."""

import asyncio
import re
import secrets
import unicodedata
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, TypedDict

if TYPE_CHECKING:  # fields, speech and demo all import this module: type-only references, no runtime cycle.
    from .demo import DemoControl
    from .fields import InputBox
    from .speech import Reply
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .labelled import SplitNumber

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
    if kind == "otp":
        return "[OTP HIDDEN – ask the owner to type it in the OTP box]"
    return f"[{LABELS[kind]} HIDDEN – ask the owner to type it in the secure box]"


def _compact(text: str, *, letters: bool = False, start: int = 0) -> list[tuple[int, str]]:
    """The digits (and, for alphanumeric values, ASCII letters) of text with separators removed, each with its
    index in the original text."""
    return [
        (i, str(unicodedata.decimal(c)) if c.isdecimal() else c.upper())
        for i, c in enumerate(text)
        if i >= start and (c.isdecimal() or (letters and c.isascii() and c.isalpha()))
    ]


def compact_find(text: str, pattern: str, *, letters: bool = False, start: int = 0):
    """Find pattern in text with separators removed; yield (start, end) spans of the original text. Matches may
    overlap, so a value written next to a similar one is found at every place it could be."""
    keep = _compact(text, letters=letters, start=start)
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
# A bare "Speak Hindi" / "Please speak Hindi" has no "in" or "to". Anchor it at a clause boundary with
# only polite words before the verb, so a narrative "I speak Hindi at home" is not read as a request.
_POLITE = (
    r"(?:(?:please|plz|pls|kindly|kripya|कृपया|can you|could you|would you|will you|"
    r"i want to|i'd like to|i would like to|let's|lets|just|ab|ji)\s+)*"
)
_LANG_ALONE = re.compile(rf"^\W*(?:in\s+)?(?:{_ANY_LANG})(?:\s+(?:me|mein|में))?\W*$", re.I)
_SWITCH = (
    re.compile(rf"(?:{_SPEAK})\b[^.?!।]{{0,24}}?\b(?:in|to|into)\s+(?:{_ANY_LANG})(?!\w)", re.I),
    re.compile(rf"(?<!\w)(?:{_ANY_LANG})\s+(?:please|plz|pls|only)\b", re.I),
    re.compile(rf"(?<!\w)(?:only|just)\s+(?:in\s+)?(?:{_ANY_LANG})(?!\w)", re.I),
    re.compile(rf"(?<!\w)(?:{_ANY_LANG})\s+(?:me|mein|mai|mei|में|मे)(?:\s+\S+){{0,2}}?\s*(?:{_HINDI_VERB})(?!\w)", re.I),
    re.compile(
        rf"^\s*{_POLITE}(?:{_SPEAK})\b"
        rf"(?:\s+(?:to\s+(?:me|us)|in|to|into|mein|में|मे))?\s*(?:{_ANY_LANG})(?!\w)",
        re.I,
    ),
)

# A language named inside a refusal ("don't speak in Hindi", "मत बोलो") is not a request for it. Look at the
# language's own clause only, so a refused language on one side of a comma can't cancel a positive request on
# the other ("Don't speak in Hindi, speak English").
_NEGATION = re.compile(
    r"(?<!\w)(?:don'?t|not|never|no|stop|avoid|won'?t|can'?t|cannot|mat|मत|नहीं|ना)(?!\w)",
    re.I,
)
_CLAUSE_BREAK = re.compile(r"[.!?।,;\n]+|\b(?:and|but)\b", re.I)


def explicit_switch(text: str) -> str | None:
    """Return the language the owner explicitly asked for ("Speak Hindi", "हिंदी में बोलो", "English
    please"), if any. A refused language is skipped; a positive request for another language in the same
    message still counts."""
    # A language alone is a request only as a whole message, not in a list like "Hindi and English".
    if match := _LANG_ALONE.fullmatch(text):
        return match.lastgroup
    for clause in _CLAUSE_BREAK.split(text.replace("’", "'")):
        if _NEGATION.search(clause):
            continue
        for pattern in _SWITCH:
            if match := pattern.search(clause):
                return match.lastgroup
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


class HistoryEntry(TypedDict):
    """One prior turn kept for the model: a user message or the assistant's text (agent.py)."""

    role: Literal["user", "assistant"]
    content: str


VAULT_KINDS = ("aadhaar", "pan", "bank_account")
KEYTERM_FIELDS = (
    "name", "pan_name", "business_name", "address_premises", "address_village", "address_road",
    "address_block", "address_city", "district", "bank_name",
    "plant_premises", "plant_village", "plant_road", "plant_block", "plant_city", "plant_district",
)



INDIA = ZoneInfo("Asia/Kolkata")


def form_year(today: date | None = None) -> dict[str, str]:
    """The financial year the form asks about: the last one that ended (1 April to 31 March) before today."""
    today = today or datetime.now(INDIA).date()  # Udyam runs on India time, whatever the server's zone.
    start = today.year - 1 if today.month >= 4 else today.year - 2
    return {
        "py": f"{start}–{str(start + 1)[2:]}", "portal_py": f"{start}-{str(start + 1)[2:]}",
        "start": str(start), "end": f"31 March {start + 1}", "today": f"{today.day} {today:%B %Y}",
    }

@dataclass(frozen=True)
class Fact:
    value: str
    status: Literal["pending", "confirmed"]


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
    "\nPortal: the owner ticks every declaration and "
    "presses every button there (Validate & Generate OTP, PAN Validate, Add Unit, Add Activity, Submit): when "
    "portal_action names one, ask them to press it on the portal screen. The site picks the NIC code from its "
    "own lists, so tell the owner which ones to choose (main activity first) and to press Add Activity for each."
)


class AadhaarLocked(Exception):
    def __init__(self):
        super().__init__("Aadhaar is already verified. To use a different number, start a New conversation.")


@dataclass
class Session:
    history: list[HistoryEntry] = field(default_factory=list)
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
    # Fills sent to the portal but not yet confirmed taken by it, by their per-attempt id: id -> (name, value).
    pending_fills: dict[str, tuple[str, str]] = field(default_factory=dict, repr=False)
    # Lazily created on the running loop: set exactly while no fill attempt is outstanding, so a waiter
    # (the Demo's closing check) can sleep until the last acknowledgement instead of polling pacing sleeps.
    _fills_settled: asyncio.Event | None = field(default=None, repr=False)
    _fills_loop: asyncio.AbstractEventLoop | None = field(default=None, repr=False)
    # Fields whose latest acknowledged attempt the portal did not take (or never could place).
    fill_failed: set[str] = field(default_factory=set)
    filled: set[str] = field(default_factory=set)
    # NIC codes find_nic actually returned this session: save_field may confirm only one of these, so a code
    # the model offers from memory cannot reach the portal. Per session only (a reset starts a new Session).
    nic_suggested: set[str] = field(default_factory=set)
    # How many times each field was sent to the portal: a PAN approval holds only until its fields are refilled.
    fill_counts: dict[str, int] = field(default_factory=dict)
    demo: bool = False
    selected_lang: str | None = None
    # Set when the owner explicitly asks for a language ("speak Hindi"); it sticks until they ask again.
    lang_lock: str | None = None
    on_language_change: Callable[[], None] | None = field(default=None, repr=False, compare=False)
    lang_style: str = "native"
    stt_language: str = ""
    # The reply being streamed or spoken now, so a new owner message can cut it off.
    reply: "Reply | None" = field(default=None, repr=False)
    # Hands-free duplex (app/duplex.py): on while listening, the last reply that played audio, recent replies.
    duplex: bool = False
    last_spoken: "Reply | None" = field(default=None, repr=False)
    spoken: dict = field(default_factory=dict, repr=False)
    # The input box or tap options under the last reply (fields.InputBox), until answered or replaced.
    input_box: "InputBox | None" = None
    # The secure box is open on the owner's screen: hands-free audio is not sent to speech-to-text.
    secure_open: bool = False
    # The PAN button was shown once (by the model or the server), so the server never offers it again.
    pan_offered: bool = False
    # The name a photo read this turn showed, by the field it belongs to: a silent turn can save only that name.
    photo_names: dict[str, str] = field(default_factory=dict, repr=False)
    # The portal verified the Aadhaar OTP, so it is never requested again while the Aadhaar details stay.
    otp_verified: bool = False
    # An OTP was requested for the Aadhaar details on the portal and is not verified yet.
    otp_requested: bool = False
    # A verified or pending OTP was dropped because a corrected Aadhaar number or name reached the portal.
    otp_cleared: bool = False
    # The practice portal clears approval on every PAN fill, even for an unchanged value.
    pan_sent: dict[str, str] = field(default_factory=dict, repr=False)
    pan_requests: deque[int] = field(default_factory=deque)
    pan_attempts: set[str] = field(default_factory=set, repr=False)  # Validation asks the form has not answered.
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
    demo_ctl: "DemoControl | None" = field(default=None, repr=False)
    # TEST_SWITCHES: parts this conversation simulates as down ("model", "voice"). Kept across New conversation.
    faults: set[str] = field(default_factory=set)
    # The end of the last message, if it may be the first half of an Aadhaar number (app/labelled.py).
    split_number: SplitNumber = field(default_factory=SplitNumber, repr=False)
    # The privacy receipt: counts only, never content. AI turns started, ID values hidden from the model
    # (vault values masked in text bound for it, IDs taken out of photo text), and document photos read.
    model_messages: int = 0
    ids_hidden: int = 0
    photos_read: int = 0

    def receipt(self) -> dict:
        """The `privacy_receipt` event: what this conversation sent to the AI and what it kept from it."""
        return {
            "type": "privacy_receipt", "model_messages": self.model_messages, "ids_hidden": self.ids_hidden,
            # What the box holds now; a retired value is still masked (secrets()) but no longer in the box.
            "vault": [kind for kind in VAULT_KINDS if kind in self.vault], "photos": self.photos_read,
        }

    def mask_for_model(self, text: str) -> str:
        """mask_vault for text on its way to the model, counting each value it hides for the receipt."""
        self.ids_hidden += len(self.vault_spans(text))
        return self.mask_vault(text)

    def note_sent(self, tag: str) -> None:
        self.last_sent = tag

    def card_is_last(self) -> bool:
        return self.readback_card is not None and self.last_sent == f"readback:{self.readback_card.id}"

    def mark_filled(self, name: str, value: str | None = None, *, dispatched: bool = False) -> bool:
        """Note a value the portal has taken. Returns True when it dropped a verified or pending Aadhaar OTP: the
        portal unlocks the Aadhaar block and wants a fresh OTP once the number or name on it changes."""
        if not dispatched:  # A direct placement without an earlier begin_fill.
            self.fill_counts[name] = self.fill_counts.get(name, 0) + 1
        self.filled.add(name)
        self.fill_failed.discard(name)
        if name in PAN_DETAILS:
            if not dispatched:
                self.pan_validated = False
            if value is not None:
                self.pan_sent[name] = value  # What the portal holds: an unchanged detail is not sent again.
        if name not in OTP_DETAILS or value is None:
            return False
        value = str(value).strip()
        changed = name in self.otp_details and self.otp_details[name] != value
        self.otp_details[name] = value
        if changed and (self.otp_verified or self.otp_requested):
            self.clear_otp()
            return True
        return False

    def begin_fill(self, name: str, value: str) -> str:
        """Register one dispatched fill attempt and return its opaque id, echoed only by the portal's
        acknowledgement (never with the value). A new attempt for a field supersedes its earlier ones, and
        until the portal acknowledges this one the field no longer counts as filled with the current value."""
        for fill_id, (pending_name, _) in list(self.pending_fills.items()):
            if pending_name == name:
                del self.pending_fills[fill_id]
        fill_id = secrets.token_hex(16)
        self.fill_counts[name] = self.fill_counts.get(name, 0) + 1
        if name in PAN_DETAILS:  # The practice portal clears its approval on every PAN fill.
            self.pan_validated = False
            self.pan_sent.pop(name, None)
        self.pending_fills[fill_id] = (name, value)
        self.fill_failed.discard(name)
        self.filled.discard(name)
        self._sync_fills_settled()
        return fill_id

    def _sync_fills_settled(self) -> None:
        """Keep the settled event level with pending_fills: set iff nothing is outstanding. Called on every
        mutation (dispatch, acknowledgement, clear); a no-op without a running loop, where no one can wait."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if self._fills_settled is None or self._fills_loop is not loop:
            self._fills_settled, self._fills_loop = asyncio.Event(), loop
        if self.pending_fills:
            self._fills_settled.clear()
        else:
            self._fills_settled.set()

    def fills_settled(self) -> asyncio.Event:
        """The event a waiter sleeps on until every dispatched fill has been answered (or the attempts are
        forgotten). Level-triggered, so a waiter that arrives after the last answer returns at once."""
        self._sync_fills_settled()
        if self._fills_settled is None:  # No running loop: still hand back a usable, correctly-level event.
            self._fills_settled = asyncio.Event()
            if not self.pending_fills:
                self._fills_settled.set()
        return self._fills_settled

    def awaiting_fill(self, name: str) -> bool:
        """A fill for this field was sent and the portal has not answered yet."""
        return any(pending_name == name for pending_name, _ in self.pending_fills.values())

    def note_fill_sent(self, name: str, value: str) -> bool:
        """Drop a verified or pending Aadhaar OTP as soon as a changed Aadhaar number or name is sent: the
        current details no longer match the OTP, whether or not the portal has taken the new value yet.
        (The portal itself drops it when the value lands; the acknowledgement repeats this via mark_filled.)"""
        if name not in OTP_DETAILS:
            return False
        current = self.otp_details.get(name)
        if current is None or current == str(value).strip():
            return False
        if self.otp_verified or self.otp_requested:
            self.clear_otp()
            return True
        return False

    def apply_fill_ack(self, fill_id: object, ok: object) -> bool:
        """The portal's answer for one dispatched attempt. Only a positive answer for the attempt still
        pending, still carrying the field's current confirmed value, marks the field filled. Stale,
        duplicate, superseded and unknown ids are ignored; a failed answer is remembered per field."""
        if not isinstance(fill_id, str):
            return False
        try:
            attempt = self.pending_fills.pop(fill_id, None)
            if attempt is None:
                return False
            name, value = attempt
            if name in VAULT_KINDS:
                current = self.vault.get(name) if name not in self.vault_pending else None
            else:
                fact = self.facts.get(name)
                current = fact.value if fact is not None and fact.status == "confirmed" else None
            if current != value:
                return False  # Superseded or no longer the confirmed value: this attempt proves nothing now.
            if ok is not True:
                self.filled.discard(name)
                self.fill_failed.add(name)
                return False
            self.mark_filled(name, value, dispatched=True)
            return True
        finally:
            self._sync_fills_settled()

    def clear_pending_fills(self) -> None:
        """Forget every unacknowledged attempt (reset, a reopened or closed page, a changed destination):
        their acknowledgements, whenever they arrive, will be stale and ignored."""
        self.pending_fills.clear()
        self.fill_failed.clear()
        self._sync_fills_settled()

    def clear_otp(self) -> None:
        """A verified or pending OTP no longer counts (the portal's otp_cleared, or a changed value sent)."""
        self.otp_verified = self.otp_requested = False
        self.otp_cleared = True

    def portal_fill(self, name: str, value: str) -> dict:
        event: dict[str, str | bool] = {"type": "portal_fill", "name": name, "value": value}
        if self.demo and name == "mobile":
            # The scripted Demo's placeholder mobile number is not a real one; the practice portal lets
            # exactly that fill through (demo:true), and hand edits of the same digits still fail there.
            event["demo"] = True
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
        # A success nobody asked for counts for the current details only once every PAN fill sent has landed.
        current = self.pan_revision()
        if self.official and self.pan_requests:
            # The site answers once and does not say which press it answers: every ask since its last answer
            # must be for the current details, or the success is ambiguous.
            asked = set(self.pan_requests)
            self.pan_requests.clear()
            requested = current if asked == {current} else None
            if ok:
                self.reverify_pan = False  # This page did validate, once; it will not be asked to again.
        elif self.pan_requests:
            requested = self.pan_requests.popleft()
        else:
            requested = None if ok and any(self.awaiting_fill(name) for name in PAN_DETAILS) else current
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
        """A closed or reopened portal page has no Aadhaar OTP verification, PAN approval or rejection. The
        identity revisions are renewed too: a result from the old page, delivered late, matches nothing now, and
        the details sent to the new page carry the new ones."""
        if self.otp_verified or self.otp_requested:
            self.clear_otp()
        self.otp_revisions = {name: secrets.token_hex(16) for name in self.otp_revisions}
        self.pan_sent.clear()
        self.pan_requests.clear()
        self.pan_attempts.clear()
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
        self.filled.clear()
        self.clear_pending_fills()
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
        if kind == "pan":
            self.pan_offered = False  # A dropped PAN is owed again, so its button can be offered again.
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

    def _partial_start(self, text: str) -> int | None:
        """Earliest index where a secure value could still be arriving at the tail of text: the longest tail
        (separators ignored, as in compact_find) that is a proper prefix of a secure value, active or retired.
        A value arriving with long separators between its characters starts far back in raw characters, however
        few of its characters have arrived, so no fixed raw-character wait can hold it. None when no secure
        value is arriving, so ordinary text is not held back."""
        starts = []
        for letters in (False, True):
            values = [value.upper() for _, value in self.secrets() if (not value.isdecimal()) == letters]
            if not values:
                continue
            keep = _compact(text, letters=letters)
            joined = "".join(char for _, char in keep)
            for value in values:
                for size in range(min(len(value) - 1, len(joined)), 0, -1):
                    if joined.endswith(value[:size]):
                        starts.append(keep[-size][0])
                        break
        return min(starts, default=None)

    def mask_prefix(self, text: str, streaming: bool = False) -> str:
        """Masked text that is safe to show now. Whole text when final; while streaming, text waits only from
        the earliest point where a secure value could still be arriving (see _partial_start), and the cut
        never falls inside a value. The result only grows as text grows, so streamed deltas never retract."""
        spans = self.vault_spans(text)
        end = len(text)
        if streaming and self.secrets():
            if (start := self._partial_start(text)) is not None:
                end = start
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
        year = form_year()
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
        pending = sorted({name for name, _ in self.pending_fills.values()})
        fill_note = ""
        if self.fill_failed:
            fill_note += (f"\nThe form did not take {', '.join(sorted(self.fill_failed))}: fill them again with "
                          "fill_portal, or ask the owner to type them on the form themselves.")
        if self.otp_cleared:
            fill_note += ("\nThe Aadhaar details on the form changed, so the earlier OTP verification no longer "
                          "counts: generate a new OTP.")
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
            f"Fields the form has confirmed taking (only these are on the form): "
            f"{', '.join(sorted(self.filled)) or 'none'}.\n"
            f"Sent to the form but not yet confirmed taken: {', '.join(pending) or 'none'}. "
            "Do not tell the owner these are on the form yet." + fill_note + "\n"
            f"Secure fields entered: {vault or 'none'}.\n"
            f"{language}\n"
            f"Today is {year['today']}. The form's previous financial year is {year['py']} "
            f"(1 April {year['start']} to {year['end']}).\n"
            "Keep field values saved via save_field in English/Latin script as the portal requires."
            + (OFFICIAL_NOTE if self.official else "")
            + reverify_note
            + recovery_note
            + (f"\nThe portal had no box for {', '.join(sorted(self.on_screen))} where it was filled: ask the owner "
               "to fill these on the portal screen themselves." if self.on_screen else "")
        )

    def set_language_lock(self, language: str | None) -> None:
        """An explicit request sets the recognition language; the picker restores auto-detection."""
        if language != self.lang_lock:
            self.lang_lock = language
            if self.on_language_change is not None:
                self.on_language_change()

    def hear_owner(self, text: str, stt_language: str = "") -> str:
        """Follow the owner's language from their message; an explicit request locks it."""
        if requested := explicit_switch(text):
            self.set_language_lock(requested)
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
