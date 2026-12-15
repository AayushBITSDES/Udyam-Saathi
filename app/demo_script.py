"""The Demo's script: Sunita Devi's lines and answers as steps that read the form first, so a step re-run after
someone cuts in skips what is already there and never overwrites what the AI changed. Also the in-memory cache of
Sarvam audio for those (fictional) lines. demo.DemoControl runs it, pauses it and resumes it."""

import asyncio
import base64
import logging
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

from .fields import AMOUNTS, DATES, FIELDS, apply_input, build_box, confirm_card
from .sarvam import voice_for
from .session import LABELS, VAULT_KINDS, assistant_event, form_year
from .tools import classify

LOG = logging.getLogger("uvicorn.error")

LINE_AUDIO_LIMIT = 6.0  # Waiting for one line's audio before it goes out as text for the browser voice.
MOVE_ON = {"hi": "चलिए, आगे बढ़ते हैं।", "en": "Let's carry on."}
NOT_READY = {
    "hi": "फ़ॉर्म अभी पूरा नहीं है: कुछ बातें जाँचनी बाकी हैं। नया फ़ॉर्म शुरू करने के लिए रीसेट दबाइए।",
    "en": "The form is not complete yet: some details still need checking. Press Reset to start again.",
}
REQUIRED_ACTIONS = ("generate_otp", "validate_pan", "add_plant")
DEMO_PAN_NAME = "SUNITA KUMARI DEVI"  # The fictional name printed on the demo PAN; Aadhaar says "Sunita Devi".
PAN_WAIT = 5.0  # How long the closing step waits for the portal's answer on PAN.
FILL_WAIT = 5.0  # How long the closing step waits for outstanding fill acknowledgements.
OTP_WAIT = 12.0  # How long it waits for a fresh Aadhaar OTP, which the portal types itself in the Demo.
ADDRESS = {
    "address_flat": "12", "address_road": "Station Road", "address_village": "Kalyan", "address_city": "Kalyan",
    "pin": "421301", "state": "Maharashtra", "district": "Thane",
}
# Short labels for a spoken card summary. The card itself shows every value.
SPOKEN = {
    "name": ("नाम", "Name"), "pan_name": ("पैन पर नाम", "Name on PAN"), "pan_dob": ("जन्म तारीख़", "Date of birth"),
    "business_name": ("उद्यम", "Business"), "mobile": ("मोबाइल", "Mobile"), "pin": ("पिन", "PIN"),
    "investment": ("निवेश", "Investment"), "turnover": ("सेल", "Sales"), "ifsc": ("IFSC", "IFSC"),
    "start_date": ("काम शुरू", "Started"), "incorporation_date": ("रजिस्ट्रेशन", "Registered"),
    "workers_female": ("महिलाएँ", "Women"), "workers_male": ("पुरुष", "Men"), "workers_other": ("अन्य", "Others"),
}
UNSPOKEN = {"email", "state", "district", "address_premises", "address_block"}


class Interrupted(Exception):
    """Someone cut in. Raised only at a wait, so a step is never half-applied."""


@dataclass(frozen=True)
class Ask:
    """One field in a scripted question: what the line asks, and what Sunita answers."""

    name: str
    value: str
    question: dict[str, str]
    answer: dict[str, str]


# ------------------------------------------------------------------------------------------------------------
# Sarvam audio for script lines: one MP3 per line, cached in memory. Only the prewarmed lines of an uninterrupted
# run are shared across sessions (they are fictional); a line built from someone's own details is made for that
# line alone and never kept.

_AUDIO: dict[tuple, bytes] = {}
_PENDING: dict[tuple, asyncio.Task] = {}
SHARED_LINES: set[tuple[str, str]] = set()  # (text, lang) of the fictional lines, set by demo.prewarm.
MAX_CACHED = 300


async def _synth(speech, text: str, lang: str) -> bytes | None:
    try:
        return await speech.tts(text, lang) or None
    except Exception as exc:  # A failed line falls back to the browser voice.
        LOG.info("demo_tts_failed %s", type(exc).__name__)
        return None


async def line_audio(speech, text: str, lang: str) -> bytes | None:
    if speech is None:
        return None
    if (text, lang) not in SHARED_LINES:
        return await _synth(speech, text, lang)
    key = (text, lang, *voice_for(lang))
    if (audio := _AUDIO.get(key)) is not None:
        return audio
    task = _PENDING.get(key)
    if task is None or task.done() or task.get_loop() is not asyncio.get_running_loop():
        task = _PENDING[key] = asyncio.ensure_future(_synth(speech, text, lang))
    audio = await asyncio.shield(task)
    _PENDING.pop(key, None)
    if audio:
        if len(_AUDIO) >= MAX_CACHED:
            _AUDIO.pop(next(iter(_AUDIO)))
        _AUDIO[key] = audio
    return audio


class ScriptSteps:
    """The script and what its steps are made of. Mixed into demo.DemoControl, which supplies the session, send,
    the runner, _wait, until_resumed and state."""

    # What a step is made of. Each piece reads the form first, so a re-run after an interruption skips
    # what is already there and never overwrites what the AI changed.

    def pick(self, text: dict[str, str] | str) -> str:
        return text if isinstance(text, str) else text.get(self.lang) or text["hi"]

    def g(self, female: str, male: str) -> str:
        """Hindi first-person verb in the voice's gender."""
        return female if self.female else male

    def has(self, name: str) -> bool:
        return name in self.session.vault if name in VAULT_KINDS else name in self.session.facts

    async def say(self, text: dict[str, str] | str) -> None:
        text, lang = self.session.mask_vault(self.pick(text)), self.lang  # Before it is spoken, shown or noted.
        self.session.lang = lang
        audio = None
        if self.speech is not None:
            fetch = asyncio.ensure_future(line_audio(self.speech, text, lang))
            await self._wait(LINE_AUDIO_LIMIT, fetch, real=True)
            audio = fetch.result() if fetch.done() and not fetch.cancelled() else None
        line_id = secrets.token_hex(4)
        spoken = self._acks[line_id] = asyncio.Event()
        self.last_line = text
        self.session.note_sent("assistant")
        event = assistant_event(text, lang, base64.b64encode(audio).decode("ascii") if audio else None,
                                reply_id=line_id)
        event["ack"] = True
        await self.send(event)
        try:  # The browser acks when the line has been spoken; the timeout covers a browser that never does.
            await self._wait(max(3.0, len(text) / 9 + 2), spoken.wait())
        finally:
            self._acks.pop(line_id, None)

    async def owner(self, text: dict[str, str] | str) -> None:
        text = self.session.mask_vault(self.pick(text))
        await self.send({"type": "transcript", "text": text})
        await self.send({"type": "ai_view", "text": f"{self.session.turn_state()}\n\n{text}"})
        await self._wait(0.65)

    async def hear(self, **fields: str) -> None:
        """Save what Sunita just said, skipping anything already on the form."""
        for name, value in fields.items():
            if not self.has(name):
                self.runner.heard = value  # Each scripted answer is said on its own.
                await self.runner.save_field(name, value)
                if (fact := self.session.facts.get(name)) is not None:
                    self.scripted[name] = fact.value  # Sunita's own answer: the script may confirm it.

    def join(self, parts: list[str]) -> str:
        if len(parts) < 2:
            return "".join(parts)
        word = " और " if self.lang == "hi" else " and "
        return ", ".join(parts[:-1]) + word + parts[-1]

    async def ask(self, asks: list[Ask], form: dict[str, str] | str = "{}") -> None:
        """One question for the fields still missing, Sunita's answer for those, then save them."""
        missing = [ask for ask in asks if not self.has(ask.name)]
        if not missing:
            return
        question = self.join([self.pick(ask.question) for ask in missing])
        await self.say(self.pick(form).format(question))
        answer = self.join([self.pick(ask.answer) for ask in missing])
        await self.owner(answer[:1].upper() + answer[1:] + ("।" if self.lang == "hi" else "."))
        await self.hear(**{ask.name: ask.value for ask in missing})

    def pending(self) -> list[str]:
        s = self.session
        names = [name for name, fact in s.facts.items() if fact.status == "pending"]
        return [name for name in FIELDS if name in names or name in s.vault_pending]

    def card_line(self, names: list[str]) -> str:
        parts = []
        for name in names:
            if name in UNSPOKEN or name in VAULT_KINDS or name.startswith("address_"):
                continue
            value = self.session.facts[name].value
            if name in DATES:
                date = datetime.strptime(value, "%d/%m/%Y")
                value = f"{date.day} {date:%B %Y}"
            elif name in AMOUNTS and value.isdigit():
                value = "₹" + indian(int(value))
            label = SPOKEN.get(name, ("", ""))[0 if self.lang == "hi" else 1]
            parts.append(f"{label} {value}".strip())
        hi = self.lang == "hi"
        shown = parts[:3]
        if len(parts) > 3 or len(parts) < len(names):  # Some values are only on the card (address, email).
            if shown:
                shown.append("और बाकी कार्ड पर" if hi else "and the rest on the card")
            else:
                shown.append("कार्ड देख लीजिए" if hi else "Please check the card")
        text = ", ".join(shown)
        return f"{text}, सही है?" if hi else f"{text}. Look right?"

    async def card(self, *, reply: dict[str, str] | str = "", tap: bool = False) -> None:
        """A check card for the pending values the script supplied, confirmed by a scripted tap or a spoken yes.
        A value someone watching gave goes on its own card, and the script waits for them: a tap confirms it,
        ▶ leaves it unconfirmed and off the portal."""
        names = self.pending()
        facts = self.session.facts
        own = [name for name in names if name in facts and self.scripted.get(name) == facts[name].value]
        theirs = [name for name in names if name not in own and (name, self.value_of(name)) not in self.offered]
        if own:
            await self.say(self.card_line(own))
            await self.runner.read_back(own)
            card = self.session.readback_card
            if tap:
                await self._wait(0.55)
                await self.send({"type": "demo_tap_readback", "id": card.id})
                await self._wait(0.55)
                # Headless tests have no browser to echo readback_yes back; confirm if still open.
                if self.session.readback_card is card:
                    await confirm_card(self.session, self.send, card_id=card.id, fill=True)
            else:
                await self._wait(0.45)
                await self.owner(reply)
                await confirm_card(self.session, self.send, require_last=True, fill=True)
        if theirs:
            await self.say(self.card_line(theirs))
            await self.runner.read_back(theirs)
            self.offered.update((name, self.value_of(name)) for name in theirs)  # Only once the card is out.
            await self.pause()
            self.auto = True  # Carries on once the card is answered; ▶ drops it.
            raise Interrupted

    def value_of(self, name: str) -> str:
        fact = self.session.facts.get(name)
        return fact.value if fact is not None else self.session.vault.get(name, "")

    async def tap(self, name: str, prompt: dict[str, str] | str, value: str) -> None:
        """Reply buttons under the line; Sunita's tap is her confirmation, so no card follows."""
        if self.has(name):
            return
        await self.say(prompt)
        box = build_box(self.session, name, self.pick(prompt), [])
        await self.runner.send_input(box)
        await self._wait(0.6)
        if self.session.input_box is not box:  # Someone watching tapped an answer first: theirs stands.
            return
        await self.send({"type": "demo_tap_input", "id": box.id, "value": value})
        await self._wait(0.35)
        if self.session.input_box is not box:
            return
        shown, _ = await apply_input(self.session, self.send, box, value)
        await self.send({"type": "transcript", "text": shown, "input": name})

    async def secure(self, kind: str, value: str, prompt: str, *, intro: dict[str, str] | str = "",
                     fill: bool = True) -> None:
        if kind not in self.session.vault:
            if intro:
                await self.say(intro)
            await self.runner.ask_secure(kind, prompt)
            await self._wait(0.9)
            if kind not in self.session.vault:  # Someone watching may have typed their own: theirs stands.
                await self.send(self.session.store_vault(kind, value))
                await self.owner(f"[{LABELS[kind]} ✓]")
        if fill and kind not in self.session.filled and not self.session.awaiting_fill(kind) \
                and kind not in self.session.vault_pending:
            await self.runner.fill_portal([kind])

    async def action(self, name: str) -> None:
        """A portal step, once. Anything left pending (the AI changed it) goes on a card first."""
        if name in self.actions:
            return
        try:
            await self.portal(name)
        except Exception as exc:  # Refused: confirm what is pending, then try once more.
            await self.card(tap=True)
            try:
                await self.portal(name)
            except Exception:
                LOG.info("demo_action_skipped %s %s", name, type(exc).__name__)
                self.skipped.add(name)
        self.actions.add(name)

    async def portal(self, name: str) -> None:
        if name != "validate_pan":
            await self.runner.portal_action(name)
            return
        revision = self.pan_revision()  # What this request asks the portal to approve.
        self.pan_requests.append(revision)
        try:
            await self.runner.portal_action(name)
        except Exception:
            self.pan_requests.pop()
            raise
        self.pan_asked = revision

    def pan_revision(self) -> int:
        """Changes each time a PAN detail is sent to the portal, which clears the portal's approval."""
        return self.session.pan_revision()

    def pan_result(self, ok: bool, code: str | None = None) -> None:
        """The portal's pan_validated answer. The portal answers requests in order (it may drop one, never
        reorder), so each answer settles the oldest open request and counts only for the fields as they were
        when that request went out. A dropped answer can only make the Demo more cautious."""
        revision = self.pan_requests.popleft() if self.pan_requests else None
        if ok and revision is not None:
            self.pan_approved, self.pan_rejected = revision, False
            self.pan_failed = self.pan_failed_code = None
        elif not ok:
            self.pan_approved, self.pan_rejected = None, True
            self.pan_failed = revision
            self.pan_failed_code = code
        self._pan_answer.set()

    async def pan_answer(self, revision: int) -> None:
        """Wait for the answer to the validation request for `revision`, up to PAN_WAIT."""
        deadline = time.monotonic() + PAN_WAIT
        while self.pan_requests and self.pan_approved != revision and (left := deadline - time.monotonic()) > 0:
            self._pan_answer.clear()
            await self._wait(left, self._pan_answer.wait(), real=True)

    async def correct_scripted(self, name: str, value: str) -> None:
        """Replace a value the script itself gave; the portal rejected it, so it needs a fresh card."""
        self.runner.heard = value
        await self.runner.save_field(name, value)
        if (fact := self.session.facts.get(name)) is not None:
            self.scripted[name] = fact.value

    async def pan_recovery(self) -> None:
        """The demo's own answer to a real name_mismatch: Sunita reads the fuller name printed on her PAN,
        confirms it on a card, and the portal is asked once more. Any value someone watching gave stands."""
        if "validate_pan" not in self.actions or "validate_pan" in self.skipped or self.pan_retried:
            return
        current = self.pan_revision()
        await self.pan_answer(current)
        if self.pan_approved == current or self.pan_failed_code != "name_mismatch":
            return
        if self.pan_failed != current or self.session.vault.get("pan") != "DEMOX0042Z":
            return  # A stale request's rejection says nothing about these details.
        fact = self.session.facts.get("pan_name")
        if fact is None or self.scripted.get("pan_name") != fact.value:
            return  # Someone watching changed the name: their value stays, and the closing check revalidates it.
        await self.say({"hi": "पोर्टल पर नाम पैन रिकॉर्ड से नहीं मिला। पैन कार्ड पर आपका पूरा नाम क्या लिखा है?",
                        "en": "The name didn't match the PAN record. What's the full name on your PAN card?"})
        await self.owner({"hi": "सुनीता कुमारी देवी।", "en": "Sunita Kumari Devi."})
        await self.correct_scripted("pan_name", DEMO_PAN_NAME)
        await self.card(reply={"hi": "हाँ, यही नाम डालकर फिर से जाँचिए।", "en": "Yes, try again with that name."})
        self.pan_retried = True
        try:
            await self.portal("validate_pan")
        except Exception as exc:
            LOG.info("demo_pan_retry_skipped %s", type(exc).__name__)
            return
        await self.pan_answer(self.pan_revision())
        if self.pan_approved == self.pan_revision():
            await self.say({"hi": "हो गया! पैन की जाँच पूरी हो गई।", "en": "That worked. Your PAN is verified."})

    def otp_result(self) -> None:
        """The portal posted otp_verified (the session already counts it)."""
        self._otp_answer.set()

    async def check_otp(self) -> None:
        """Before the closing line: a corrected Aadhaar number or name cleared the OTP, so ask for a new one
        (the portal types the mock OTP itself in the Demo) and give it up to OTP_WAIT."""
        if not self.session.otp_cleared or "generate_otp" not in self.actions or "generate_otp" in self.skipped:
            return
        self._otp_answer.clear()
        try:
            await self.runner.portal_action("generate_otp")
        except Exception as exc:
            LOG.info("demo_otp_again_skipped %s", type(exc).__name__)
            return
        deadline = time.monotonic() + OTP_WAIT
        while self.session.otp_cleared and (left := deadline - time.monotonic()) > 0:
            self._otp_answer.clear()
            await self._wait(left, self._otp_answer.wait(), real=True)

    async def check_pan(self) -> None:
        """Before the closing line: PAN details refilled since the last request are sent for validation again,
        and open requests get up to PAN_WAIT for their answers."""
        current = self.pan_revision()
        if "validate_pan" not in self.actions or "validate_pan" in self.skipped or self.pan_approved == current:
            return
        if self.pan_asked != current:
            try:
                await self.portal("validate_pan")
            except Exception as exc:
                LOG.info("demo_revalidate_skipped %s", type(exc).__name__)
                return
        deadline = time.monotonic() + PAN_WAIT
        while self.pan_requests and (left := deadline - time.monotonic()) > 0:
            self._pan_answer.clear()
            await self._wait(left, self._pan_answer.wait(), real=True)

    # --------------------------------------------------------------------------------------------------------
    # The script.

    def steps(self) -> list[Callable[[], Awaitable[None]]]:
        return [
            lambda: self.say("नमस्ते! यह फ़्री उद्यम फ़ॉर्म है, किसी को पैसे मत दीजिए। आप क्या काम करती हैं?"),
            lambda: self.owner("कल्याण में शादियों और पार्टियों के लिए खाना बनाती हूँ।"),
            lambda: self.say("बढ़िया! आधार, पैन और पासबुक पास रखिए। पहले आधार सुरक्षित बॉक्स में भरते हैं।"),
            lambda: self.secure("aadhaar", "000000000042", "डेमो का आधार नंबर सुरक्षित बॉक्स में भरा जा रहा है।",
                                fill=False),
            lambda: self.ask([Ask("name", "Sunita Devi", {"hi": "आधार पर आपका नाम क्या लिखा है?"},
                                  {"hi": "सुनीता देवी"})]),
            lambda: self.card(tap=True),
            self.otp,
            lambda: self.ask(
                [Ask("organisation_type", "Proprietary", {"hi": "काम अकेले चलाती हैं या पार्टनर के साथ?"},
                     {"hi": "मैं अकेली चलाती हूँ"})],
                f"{{}} पैन बॉक्स {self.g('खोलती', 'खोलता')} हूँ।",
            ),
            lambda: self.secure("pan", "DEMOX0042Z", "डेमो का पैन सुरक्षित बॉक्स में भरा जा रहा है।"),
            self.pan_details,
            lambda: self.card(tap=True),
            lambda: self.action("validate_pan"),
            self.pan_recovery,
            lambda: self.tap("itr_filed", f"{form_year()['py']} का ITR भरा था?", "No"),
            lambda: self.tap("gstin", "GST नंबर है?", "No"),
            lambda: self.tap("gender", "Gender बता दीजिए।", "Female"),
            lambda: self.ask([
                Ask("business_name", "Sunita Catering", {"hi": "उद्यम का नाम"}, {"hi": "सुनीता कैटरिंग"}),
                Ask("mobile", "0000000042", {"hi": "मोबाइल"}, {"hi": "मोबाइल 0000000042"}),
                Ask("email", "sunita.catering@example.com", {"hi": "ईमेल"},
                    {"hi": "ईमेल sunita.catering@example.com"}),
                Ask("social_category", "OBC", {"hi": "कैटेगरी"}, {"hi": "ओबीसी"}),
            ], "{} बताइए।"),
            lambda: self.tap("divyang", "क्या आप दिव्यांग हैं?", "No"),
            self.address,
            lambda: self.card(reply="जी।"),
            lambda: self.action("add_plant"),
            self.english,
            lambda: self.ask([
                Ask("investment", "50000", {"en": f"the value of your machines and equipment on {form_year()['end']}"},
                    {"en": "₹50,000 of equipment"}),
                Ask("turnover", "300000", {"en": f"your total sales in {form_year()['py']}"}, {"en": "₹3,00,000 in sales"}),
            ], {"en": "What was {}?"}),
            self.category,
            self.dates,
            lambda: self.secure("bank_account", "0000000000042", "The demo account number is going into the "
                                "secure box.", intro={"en": "Now your bank account, in the secure box."}),
            lambda: self.ask([
                Ask("bank_name", "State Bank of India", {"en": "your bank's name"}, {"en": "State Bank of India"}),
                Ask("ifsc", "DEMO0504020", {"en": "its IFSC code"}, {"en": "DEMO0504020"}),
            ], {"en": "Tell me {}."}),
            self.nic,
            lambda: self.ask([
                Ask("workers_female", "2", {"en": "women"}, {"en": "two women"}),
                Ask("workers_male", "0", {"en": "men"}, {"en": "no men"}),
                Ask("workers_other", "0", {"en": "others"}, {"en": "no one else"}),
            ], {"en": "Who works here: {}?"}),
            lambda: self.card(reply={"en": "Yes, all correct."}),
            self.finish,
        ]

    async def otp(self) -> None:
        if "generate_otp" not in self.actions:
            await self.card(tap=True)
            if "aadhaar" not in self.session.filled and not self.session.awaiting_fill("aadhaar"):
                await self.runner.fill_portal(["aadhaar"])
            await self.action("generate_otp")
        if "generate_otp" in self.skipped:  # No OTP was sent, so there is nothing to type.
            return
        await self.runner.portal_action("show_portal")
        # Chat returns when the portal posts otp_verified.
        await self.say("पोर्टल के बॉक्स में ओटीपी खुद डालिए, मुझे मत बताइए।")

    async def pan_details(self) -> None:
        name = self.session.facts.get("name")  # Only a confirmed Aadhaar name is copied to the PAN.
        upper = name.value.upper() if name is not None and name.status == "confirmed" else "SUNITA DEVI"
        await self.ask([
            Ask("pan_name", upper, {"hi": f"पैन पर नाम {upper} ही है ना"}, {"hi": f"हाँ, {upper}"}),
            Ask("pan_dob", "12/08/1986", {"hi": "जन्म तारीख़"}, {"hi": "12 अगस्त 1986"}),
        ], "{}?")

    async def address(self) -> None:
        if all(self.has(name) for name in ADDRESS):
            return
        await self.say("अब काम का पूरा पता और पिन कोड बताइए।")
        await self.owner("12, स्टेशन रोड, कल्याण, ठाणे, महाराष्ट्र, 421301।")
        await self.hear(**ADDRESS)

    async def english(self) -> None:
        if self.lang == "en":
            return
        await self.owner("English please.")
        self.session.hear_owner("English please.")
        self.lang = "en"
        await self.say("Sure, English it is.")

    async def category(self) -> None:
        facts = self.session.facts
        amounts = [facts.get(name) for name in ("investment", "turnover")]
        if all(fact is not None and fact.value.isdigit() for fact in amounts):
            size = await classify(*(int(fact.value) for fact in amounts))
            await self.say(f"That makes it a {size} enterprise." if size in ("Micro", "Small", "Medium")
                           else "That is above the Medium limits.")

    async def dates(self) -> None:
        if self.has("incorporation_date") and self.has("start_date"):
            return
        await self.say("When did the business start? For a sole owner, both dates are the same.")
        await self.owner("15 March 2024.")
        await self.hear(incorporation_date="15/03/2024", start_date="15/03/2024")

    async def nic(self) -> None:
        if self.has("nic_code"):
            await self.say(f"Your activity code is {self.session.facts['nic_code'].value}.")
        else:
            await self.runner.find_nic("56210")  # Check the scripted example against the same local list.
            await self.say("Wedding and party catering is NIC code 56210, under Services.")
        await self.hear(activity="Services", nic_code="56210 Event catering")

    def problems(self) -> list[str]:
        """Why the form cannot be submitted yet; empty when it is ready. The closing line and the AI's
        follow-up answers both go by this."""
        s, found = self.session, []
        if pending := self.pending():
            found.append("not confirmed yet: " + ", ".join(pending))
        if skipped := [name for name in REQUIRED_ACTIONS if name in self.skipped]:
            found.append("portal steps not done: " + ", ".join(skipped))
        if s.otp_cleared:
            found.append("the Aadhaar details changed, so the portal needs a new OTP")
        if "validate_pan" in self.actions and "validate_pan" not in self.skipped and \
                self.pan_approved != self.pan_revision():
            found.append("the portal rejected the PAN details" if self.pan_rejected
                         else "the portal has not approved the current PAN details")
        unfilled = [name for name, fact in s.facts.items() if fact.status == "confirmed" and name not in s.filled]
        unfilled += [kind for kind in s.vault if kind not in s.filled and kind not in s.vault_pending]
        if unfilled:
            found.append("confirmed but not on the portal: " + ", ".join(unfilled))
        return found

    async def check_fills(self) -> None:
        """Before the closing line: give fills already sent a chance to be acknowledged by the portal. A real,
        bounded, event-driven wait (never the script's pacing sleeps, which a headless run may skip instantly
        while the portal's answers are still travelling): it ends the moment the last acknowledgement lands,
        and giving up after FILL_WAIT is safe because a value the portal never confirms is not on the form,
        however confidently it was sent, so the closing line must not call the form ready. Like every _wait it
        stops at once when someone cuts in, and the closing step then re-runs from its start on resume."""
        deadline = time.monotonic() + FILL_WAIT
        while self.session.pending_fills and (left := deadline - time.monotonic()) > 0:
            await self._wait(left, self.session.fills_settled().wait(), real=True)

    async def finish(self) -> None:
        await self.check_fills()
        await self.check_otp()
        await self.check_fills()
        await self.check_pan()
        if self.problems():
            await self.say(NOT_READY)
            return
        await self.runner.portal_action("review_form")
        facts = self.session.facts
        if all(k in facts for k in ("business_name", "address_city", "activity", "investment", "turnover")):
            await self.say(f"{facts['business_name'].value} in {facts['address_city'].value}, "
                           f"under {facts['activity'].value}. Investment: {facts['investment'].value} rupees. "
                           f"Turnover: {facts['turnover'].value} rupees.")
        await self.say("The form is ready. Check the portal, press Submit, then OK twice, and type the OTP yourself.")
        if not self.session.browser_review:
            await self.runner.portal_action("show_portal")

    async def run(self) -> None:
        for step in self.steps():
            resumed = False
            while True:
                try:
                    if resumed:
                        resumed = False
                        await self.say(MOVE_ON)
                    await step()
                    break
                except Interrupted:
                    await self.until_resumed()
                    resumed = True
        self.done = True
        await self.state("done")


def indian(amount: int) -> str:
    """₹ grouping as people write it: 3,00,000."""
    text = str(amount)
    if len(text) <= 3:
        return text
    head, tail = text[:-3], text[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head, *groups, tail]) if head else ",".join([*groups, tail])
