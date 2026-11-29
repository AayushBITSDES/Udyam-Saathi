"""Which Sarvam model and speaker reads a reply aloud, and the voice's gender for the prompt.

bulbul:v4-flash personas are named <name>_<language>_<style>; `enhi` personas speak code-mixed
Hinglish. v3 short names (shubh, priya) only work with bulbul:v3 and vice versa. Malayalam has no
v4 personas yet, so it always uses v3. Persona ids are from docs.sarvam.ai (checked 30 Nov 2026).
"""

import os

V4_MODEL = "bulbul:v4-flash"
V3_MODEL = "bulbul:v3"
DEFAULT_HINGLISH = "shubh_enhi_ads"  # The owner's pick; also Sarvam's v4 default.
# One male voice family across languages, so the Hindi verb forms in the prompt match every voice.
V4_SPEAKERS = {
    "hi": DEFAULT_HINGLISH,
    "en": DEFAULT_HINGLISH,
    "bn": "arnab_bn_conversation",
    "gu": "bhavik_gu_conversation",
    "kn": "chetan_kn_conversation",
    "mr": "nilesh_mr_conversation",
    "pa": "anand_pa_conversation",
    "ta": "aravind_ta_ads",
    "te": "tarun_te_narration",
}
# bulbul:v3 speakers cover every language, Malayalam included.
V3_SPEAKERS = {"male": "shubh", "female": "priya"}
FEMALE_NAMES = frozenset("""
aarti aditi amelia aparna chaitra chandrika chhavi ishita kavitha kavya mrunal neha nupur payal pooja priya
ritu roopa rupali sanchita sarika shabana shalini shilpa shreya shruti simran sophia suchitra suhani suman
tanya vandana zarina
""".split())


def tts_model() -> str:
    return os.getenv("SARVAM_TTS_MODEL", "").strip() or V4_MODEL


def hinglish_speaker() -> str:
    """The voice for Hindi, English and Hinglish replies (SARVAM_TTS_SPEAKER overrides it)."""
    return os.getenv("SARVAM_TTS_SPEAKER", "").strip() or DEFAULT_HINGLISH


def speaker_gender(speaker: str) -> str:
    return "female" if speaker.split("_", 1)[0].lower() in FEMALE_NAMES else "male"


def voice_gender() -> str:
    """Gender of the main voice, so the model's Hindi verb forms agree with what the owner hears."""
    override = os.getenv("SARVAM_TTS_GENDER", "").strip().lower()
    if override in ("male", "female"):
        return override
    model = tts_model()
    return speaker_gender(hinglish_speaker() if model.startswith("bulbul:v4") else V3_SPEAKERS["male"])


def voice_for(lang: str, model: str | None = None) -> tuple[str, str]:
    """Return (model, speaker) for a language. Falls back to bulbul:v3 where v4 has no persona."""
    model = model or tts_model()
    if model.startswith("bulbul:v4"):
        if lang in ("hi", "en"):
            return model, hinglish_speaker()
        if lang in V4_SPEAKERS:
            return model, V4_SPEAKERS[lang]
    return V3_MODEL, v3_speaker()


def v3_speaker() -> str:
    return V3_SPEAKERS[voice_gender()]


def gender_note() -> str:
    """One prompt line that keeps Hindi first-person verbs in the voice's gender."""
    if voice_gender() == "female":
        return ("VOICE: Your voice is female. In Hindi use feminine first-person forms: "
                "'भरवा दूँगी', 'खोल रही हूँ', 'मैं देख लेती हूँ'.")
    return ("VOICE: Your voice is male. In Hindi use masculine first-person forms: "
            "'भरवा दूँगा', 'खोल रहा हूँ', 'मैं देख लेता हूँ'.")
