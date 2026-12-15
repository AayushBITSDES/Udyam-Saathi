"""One client message in, the events for one turn out: message checks, the owner's turns and the Demo's."""

import base64
import time

import httpx

from . import sarvam
from .agent import Agent
from .demo import DONE_LINE
from .fields import InputBox, Refused, SecureInputRefused, apply_input, cancel_card, confirm_card, document_note
from .idmask import mask_ids
from .recovery import ISSUES
from .sarvam import DOCUMENT_KINDS, SarvamClient, normalize_lang
from .session import LABELS, PAN_RECOVERABLE, VAULT_KINDS, Send, Session, assistant_event
from .speech import Voice
from .tools import ToolRunner


PORTAL_EVENTS = {
    "otp_verified": "[The owner entered the OTP and it was verified.]",
    "form_issue": None,
    "pan_validated": None,  # Formatted below from ok and the optional code.
}
PAN_FAILURES = {
    "missing_fields": "Required PAN details are missing.",
    "pan_format": "The PAN format is invalid.",
    "dob_format": "The date of birth format is invalid.",
    "no_consent": "The owner needs to give PAN consent on the portal.",
    "no_otp": "The Aadhaar OTP is not verified yet. The owner types it in the OTP box first.",
    "name_mismatch": "The entered name does not match the PAN record.",
    "dob_mismatch": "The date of birth or incorporation date does not match the PAN card.",
    "temporary": "PAN validation could not be completed right now.",
    "other": "Validation failed.",
}
# Fixed, model-safe recovery steps for the live codes. The model says this to the owner in their own words; it
# never sees a raw error. Code in Session/ToolRunner enforces the confirmation and retry rules.
PAN_RECOVERY_GUIDE = {
    "name_mismatch": (
        "If a previous PAN photo supplied a different name, propose it; otherwise ask the owner to read the "
        "name from the card or upload a PAN photo. Save only that "
        "corrected name with save_field, put it on a read_back card and wait for the owner to confirm it before "
        "filling it and revalidating once. Even if they say it is the same as Aadhaar, still confirm it on the "
        "card: never confirm a corrected name without the owner's check and never guess one."
    ),
    "dob_mismatch": (
        "Use a date from a PAN photo if available; otherwise ask for the date of birth or incorporation date "
        "printed on the PAN card. Save only that corrected date with save_field, put it on a read_back card and wait for the owner to "
        "confirm it before filling it and revalidating once. Never guess a date."
    ),
    "temporary": (
        "The details are not the problem: retry portal_action(validate_pan) once with the same details. If it "
        "fails again, stop retrying and ask the owner to try again shortly; do not change details or guess."
    ),
}


class BadMessage(ValueError):
    pass


MAX_TEXT = 4000


def required_text(message: dict, name: str) -> str:
    value = message.get(name)
    if not isinstance(value, str) or not value.strip():
        raise BadMessage("This message is missing a required value.")
    if name != "b64" and len(value) > MAX_TEXT:
        raise BadMessage("That message is too long. Please send a shorter one.")
    return value


def message_id(message: dict) -> str | None:
    value = message.get("id")
    if isinstance(value, str) and 0 < len(value) <= 64:
        return value
    return None


def with_message_id(send: Send, msg_id: str | None) -> Send:
    if not msg_id:
        return send

    async def tagged_send(event: dict) -> None:
        if event.get("type") in ("transcript", "error", "document_read") and "id" not in event:
            event = {**event, "id": msg_id}
        await send(event)

    return tagged_send


def refused_event(box: InputBox, exc: Refused) -> dict:
    """Let the screen translate the reason without sending the rejected input back."""
    code = "secure_value" if isinstance(exc, SecureInputRefused) else "format"
    return {"type": "input_error", "id": box.id, "message": str(exc), "code": code}


def pan_validated_note(message: dict) -> str:
    ok = message.get("ok")
    if not isinstance(ok, bool):
        raise BadMessage("PAN validation event is missing ok.")
    if ok:
        return "[PAN was validated on the portal.]"
    code = message.get("code")
    code = code if isinstance(code, str) and code in PAN_FAILURES else "other"
    reason = PAN_FAILURES[code]
    note = f"[PAN validation failed on the portal: {reason}]"
    if guide := PAN_RECOVERY_GUIDE.get(code):
        note += " " + guide
    return note


def media(message: dict) -> tuple[bytes, str]:
    mime = required_text(message, "mime")
    data = required_text(message, "b64")
    message.pop("b64")
    try:
        return base64.b64decode(data, validate=True), mime
    except ValueError:
        raise BadMessage("The upload could not be read.") from None


async def transcribe(client: SarvamClient, session: Session, audio: bytes, mime: str) -> tuple[str, str]:
    """Keep authored errors, but never expose a raw provider or transport error."""
    try:
        return await client.stt(audio, mime, session.lang_lock, keyterms=session.keyterms())
    except sarvam.SarvamError:
        raise
    except (httpx.HTTPError, TimeoutError, ValueError, OSError):
        raise BadMessage(
            "That voice message couldn't be transcribed. Please try again, or type your message."
        ) from None


async def read_photo(client: SarvamClient, image: bytes, mime: str, kind: str) -> dict:
    try:
        return await client.ocr(image, mime, kind)
    except sarvam.SarvamError:
        raise
    except (httpx.HTTPError, TimeoutError, ValueError, OSError):
        raise BadMessage(
            "That photo couldn't be read. Try another photo or use the secure box for private numbers."
        ) from None


DEMO_DEAF = "Demo mode plays a script and does not listen. Tap New conversation to talk."
VOICE_SWITCHED_OFF = "Sarvam voice is switched off for the test. Type, or turn the switch off."


async def demo_message(session: Session, send: Send, agent: Agent, sarvam: SarvamClient | None, message: dict):
    """A message while the scripted Demo runs. Talking or typing cuts in: with an AI key the AI answers (and may
    change the form), then the script carries on; without one the script pauses until ▶. Answers to a box the
    AI opened are applied with no turn of their own."""
    event, control = message["type"], session.demo_ctl
    if event == "readback_yes":
        await confirm_card(session, send, card_id=required_text(message, "card"), fill=True)
    elif event == "input_value":
        box = session.input_box
        if box is None or message.get("box") != box.id:
            raise BadMessage("That question has closed. Answer in the chat instead.")
        try:
            shown, _ = await apply_input(session, send, box, message.get("value"))
        except Refused as exc:
            await send(refused_event(box, exc))
            return
        await send({"type": "transcript", "text": shown, "input": box.name})
    elif event == "secure_value":
        kind, value = required_text(message, "kind"), required_text(message, "value")
        message.pop("value")
        session.secure_open = False
        if control is not None:
            control.wait_secure = False
        if kind not in VAULT_KINDS:
            raise BadMessage("Choose Aadhaar, PAN or bank account.")
        on_portal = kind in session.filled
        try:
            on_portal = on_portal or session.awaiting_fill(kind)
            await send(session.store_vault(kind, value))
        except ValueError:
            raise BadMessage("Check the secure value and try again.") from None
        del value
        await send({"type": "transcript", "text": f"[{LABELS[kind]} ✓]"})
        if on_portal:  # A correction to a number already on the portal replaces it there too.
            await ToolRunner(session, send).fill_portal([kind])
    elif event in ("user_text", "audio"):
        responder = control if agent.client is not None else None
        language_code = ""
        if event == "audio":
            if responder is None or sarvam is None:
                raise BadMessage(DEMO_DEAF)
            audio, mime = media(message)
            text, language_code = await transcribe(sarvam, session, audio, mime)
            del audio
            if not text.strip():
                raise BadMessage("No speech was detected. Try recording again.")
        else:
            text = required_text(message, "text")
        if responder is not None:
            await send({"type": "thinking", "on": True})
            try:
                await responder.interrupt(agent, sarvam, text, language_code=language_code, card_id=message.get("card"))
            finally:
                await send({"type": "thinking", "on": False})
            return
        await send({"type": "transcript", "text": mask_ids(session.mask_vault(text))})
        if control is not None and not control.done:
            await control.pause()  # No AI to answer: the presenter talks, then taps ▶.
        else:
            await send(assistant_event(DONE_LINE, "hi"))
    elif event == "portal_event":  # The portal's own result, kept for the script's closing check.
        portal_event = required_text(message, "event")
        if portal_event == "pan_validated":
            pan_validated_note(message)  # Checks the shape.
            session.validate_pan(message["ok"])
            if control is not None:
                code = message.get("code")
                control.pan_result(message["ok"], code if isinstance(code, str) and code in PAN_FAILURES else "other")
        elif portal_event == "otp_verified":
            if not session.verify_otp(message.get("revision")):
                return
            if control is not None:
                control.otp_result()
        else:
            raise BadMessage("Unrecognized portal event.")
    elif event == "document":  # Never dropped silently: the demo is a script and reads no photos.
        raise BadMessage(DEMO_DEAF)


async def handle(session: Session, send: Send, agent: Agent, sarvam: SarvamClient | None, message: dict):
    event = message["type"]
    session.photo_names = {}  # Only a photo read in this very turn can supply a name on a silent turn.
    if event == "set_lang":
        session.lang = session.selected_lang = normalize_lang(message.get("lang"))
        session.set_language_lock(None)
        return
    if event == "demo":  # run_messages starts the Demo, so one is already running here.
        raise BadMessage("Reset to replay Demo mode.")
    if event == "portal_event":
        if message.get("event") == "otp_sent":
            return
        if (message.get("event") == "otp_verified" and session.otp_verified
                and session.matches_otp_revision(message.get("revision"))):
            return  # Sent again by a phone back from a drop: already counted, so no second turn.
        if message.get("event") == "pan_validated" and "attempt" in message:
            # An answer to one validation ask, settled once: one sent again by a phone back from a drop, or for an
            # ask from before a Reset or reopen, is ignored.
            if message["attempt"] not in session.pan_attempts:
                return
            session.pan_attempts.discard(message["attempt"])
        if message.get("event") == "otp_cleared":  # The fill that caused it already told the model.
            if session.matches_otp_revision(message.get("revision")):
                session.clear_otp()
            return
        if message.get("event") == "submitted":
            # The iframe sends the certificate details directly to the chat page; the receipt follows them.
            await cancel_card(session, send)
            await send(session.receipt())
            return
    if session.demo:
        await demo_message(session, send, agent, sarvam, message)
        return
    if event in ("audio", "document") and sarvam is None:
        await send({"type": "error", "message": "Sarvam key not set"})
        return
    if event == "audio" and "voice" in session.faults:
        raise BadMessage(VOICE_SWITCHED_OFF)

    owner_text = event in ("user_text", "audio", "live_text")
    clarify_only = False
    language_code = ""
    stt_ms: int | None = None
    await send({"type": "thinking", "on": True})
    try:
        if event == "user_text":
            text = required_text(message, "text")
        elif event == "live_text":  # A finished hands-free utterance (speech.Listener), already transcribed.
            text = required_text(message, "text")
            language_code = str(message.get("language_code") or "")
        elif event == "audio":
            audio, mime = media(message)
            heard_at = time.monotonic()
            text, language_code = await transcribe(sarvam, session, audio, mime)
            stt_ms = int((time.monotonic() - heard_at) * 1000)
            del audio
            if not text.strip():
                raise BadMessage("No speech was detected. Try recording again.")
        elif event == "secure_value":
            kind = required_text(message, "kind")
            value = required_text(message, "value")
            message.pop("value")
            session.secure_open = False
            if kind not in VAULT_KINDS:
                raise BadMessage("Choose Aadhaar, PAN or bank account.")
            await cancel_card(session, send)
            try:
                await send(session.store_vault(kind, value))
            except ValueError:
                raise BadMessage("Check the secure value and try again.") from None
            del value
            if kind == "bank_account":
                await ToolRunner(session, send).fill_portal([kind])
            await send({"type": "transcript", "text": f"[{LABELS[kind]} ✓]"})
            text = f"[Owner typed {LABELS[kind]} in the secure box ✓]"
        elif event == "document":
            kind = required_text(message, "kind")
            if kind not in DOCUMENT_KINDS:
                raise BadMessage("Choose Aadhaar, PAN or passbook.")
            image, mime = media(message)
            if session.input_box is not None and session.input_box.kind == "photo":
                await send({"type": "input_closed", "id": session.input_box.id})
                session.input_box = None
            fields = await read_photo(sarvam, image, mime, kind)
            del image
            session.photos_read += 1
            await send({"type": "document_read"})  # Tagged with this upload's id: the photo was read.
            text = await document_note(session, send, kind, fields)
            del fields
        elif event == "input_value":
            box = session.input_box
            if not isinstance(box, InputBox) or message.get("box") != box.id:
                if stale := message_id({"id": message.get("box")}):
                    await send({"type": "input_closed", "id": stale})
                raise BadMessage("That question has closed. Answer in the chat instead.")
            try:
                shown, text = await apply_input(session, send, box, message.get("value"))
            except Refused as exc:
                await send(refused_event(box, exc))
                return
            await send({"type": "transcript", "text": shown, "input": box.name})
        elif event == "readback_yes":
            card_id = required_text(message, "card")
            notes: list[str] = []
            confirmed = await confirm_card(session, send, card_id=card_id, fill=True, notes=notes)
            if not confirmed or agent.client is None:
                return
            lines = [f"[Owner tapped Correct on read-back; confirmed and sent to the portal: {', '.join(confirmed)}]", *notes]
            text = "\n".join(lines)
        elif event == "portal_event":
            portal_event = required_text(message, "event")
            if portal_event not in PORTAL_EVENTS:
                raise BadMessage("Unrecognized portal event.")
            if portal_event == "form_issue":
                code = message.get("code")
                issue = ISSUES.get(code) if isinstance(code, str) else None
                clarify_only = True
                text = (f"[{issue or ISSUES['other']} Explain briefly. Ask permission before any fix. "
                        "Do not retry submission or claim success.]")
            elif portal_event == "pan_validated":
                text = pan_validated_note(message)
                if session.official and not message["ok"]:
                    # A site notice has no revision token. It cannot reject the current values or settle a request.
                    text = f"[{ISSUES['pan_check']}]"
                    clarify_only = True
                elif not session.validate_pan(message["ok"]):
                    text = "[PAN details changed since validation was requested. Validate the current details again.]"
                    if session.official:
                        # The site validates once per page and cannot say which details it checked.
                        text = ("[The official site shows PAN validated and has moved past PAN, but PAN details were "
                                "sent to the form after validation was asked for, so the app cannot tell which "
                                "details it checked. Ask the owner to check that the PAN, name and date of birth on "
                                "the site match what they confirmed. Do not say the current details are validated.]")
                        clarify_only = True
                elif message["ok"]:
                    session.pan_validation_succeeded()
                else:
                    code = message.get("code")
                    code = code if isinstance(code, str) and code in PAN_FAILURES else "other"
                    clarify_only = code == "other"
                    if code in PAN_RECOVERABLE:
                        session.pan_validation_failed(code)
                    elif code == "other" and not session.pan_recovery:
                        session.pan_validation_failed("other")
                    # A generic rejection cannot clear a known mismatch or restore the retry budget.
            else:
                if not session.verify_otp(message.get("revision")):
                    if session.official:
                        await send({"type": "error", "message": "The verified form details do not match this conversation. Start a New conversation to verify your current details."})
                    return
                text = PORTAL_EVENTS[portal_event]
        else:
            raise BadMessage("Unrecognized message type.")

        voice = Voice(send, session, sarvam, live=agent.client is not None)
        voice.stt_ms = stt_ms
        try:
            reply, lang = await agent.turn(
                session, send, text, owner_text=owner_text, language_code=language_code,
                card_id=message.get("card") if owner_text else None, voice=voice, clarify_only=clarify_only,
            )
            if not voice.used:
                await voice.say(reply, lang)
                session.note_sent("assistant")
            await voice.drain()
            if (stats := voice.stats()) is not None:
                await send(stats)
        except BaseException:  # A model error, Reset or a disconnect: nothing of this reply may keep running.
            await voice.abort()
            raise
    finally:
        await send({"type": "thinking", "on": False})
