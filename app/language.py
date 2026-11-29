"""Which language the owner is speaking, and which language a reply is written in.

The picker sets only the first message. After that the reply follows the owner: their script, their
register (romanized Hindi gets Hinglish back), and any explicit "speak Hindi" request, which sticks.
"""

import re

SUPPORTED = ("en", "hi", "kn", "gu", "bn", "mr", "te", "ta", "pa", "ml")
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
