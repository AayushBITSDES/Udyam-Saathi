"""One client message in, the events for one turn out."""

import base64

from .agent import Agent
from .demo import run_demo
from .documents import document_note
from .fields import Refused
from .inputs import apply_input
from .readback import cancel_card, confirm_card
from .redact import LABELS
from .sarvam import DOCUMENT_KINDS, SarvamClient, normalize_lang
from .session import Send, Session, assistant_event
from .stream import Voice

PORTAL_EVENTS = {
    "otp_verified": "[The owner entered the OTP in the portal and it was verified.]",
    "pan_validated": None,  # Formatted below from ok and the optional code.
}
PAN_FAILURES = {
    "missing_fields": "Required PAN details are missing.",
    "pan_format": "The PAN format is invalid.",
    "dob_format": "The date of birth format is invalid.",
    "no_consent": "The owner needs to give PAN consent on the portal.",
    "no_otp": "The Aadhaar OTP is not verified yet. The owner types it on the portal first.",
    "other": "Validation failed.",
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
        if event.get("type") in ("transcript", "error") and "id" not in event:
            event = {**event, "id": msg_id}
        await send(event)

    return tagged_send


def pan_validated_note(message: dict) -> str:
    ok = message.get("ok")
    if not isinstance(ok, bool):
        raise BadMessage("PAN validation event is missing ok.")
    if ok:
        return "[PAN was validated on the portal.]"
    code = message.get("code")
    reason = PAN_FAILURES.get(code, PAN_FAILURES["other"]) if isinstance(code, str) else PAN_FAILURES["other"]
    return f"[PAN validation failed on the portal: {reason}]"


def media(message: dict) -> tuple[bytes, str]:
    mime = required_text(message, "mime")
    data = required_text(message, "b64")
    message.pop("b64")
    try:
        return base64.b64decode(data, validate=True), mime
    except ValueError:
        raise BadMessage("The upload could not be read.") from None


async def handle(session: Session, send: Send, agent: Agent, sarvam: SarvamClient | None, message: dict):
    event = message["type"]
    if event == "set_lang":
        session.lang = session.selected_lang = normalize_lang(message.get("lang"))
        session.lang_lock = None
        return
    if event == "demo":
        if session.demo:
            raise BadMessage("Reset to replay Demo mode.")
        await run_demo(session, send)
        return
    if event == "portal_event":
        if message.get("event") == "otp_sent":
            return
        if message.get("event") == "submitted":
            # The iframe sends the certificate details directly to the chat page.
            await cancel_card(session, send)
            return
    if session.demo:
        if event == "readback_yes":
            await confirm_card(session, send, card_id=required_text(message, "card"), fill=True)
        elif event == "user_text":
            text = required_text(message, "text")
            await send({"type": "transcript", "text": text})
            await send(assistant_event("नया फ़ॉर्म शुरू करने के लिए रीसेट दबाइए।", "hi"))
        elif event in ("audio", "document"):  # Never dropped silently: the demo is a script and does not listen.
            raise BadMessage("Demo mode plays a script and does not listen. Tap New conversation to talk.")
        return
    if event in ("audio", "document") and sarvam is None:
        await send({"type": "error", "message": "Sarvam key not set"})
        return

    owner_text = event in ("user_text", "audio", "live_text")
    language_code = ""
    await send({"type": "thinking", "on": True})
    try:
        if event == "user_text":
            text = required_text(message, "text")
        elif event == "live_text":  # A finished hands-free utterance (app/live.py), already transcribed.
            text = required_text(message, "text")
            language_code = str(message.get("language_code") or "")
        elif event == "audio":
            audio, mime = media(message)
            text, language_code = await sarvam.stt(
                audio, mime, session.lang_lock, keyterms=session.keyterms(),
            )
            del audio
            if not text.strip():
                raise BadMessage("No speech was detected. Try recording again.")
        elif event == "secure_value":
            kind = required_text(message, "kind")
            value = required_text(message, "value")
            message.pop("value")
            session.secure_open = False
            await cancel_card(session, send)
            try:
                await send(session.store_vault(kind, value))
            except ValueError:
                raise BadMessage("Check the secure value and try again.") from None
            del value
            await send({"type": "transcript", "text": f"[{LABELS[kind]} ✓]"})
            text = f"[Owner typed {LABELS[kind]} in the secure box ✓]"
        elif event == "document":
            kind = required_text(message, "kind")
            if kind not in DOCUMENT_KINDS:
                raise BadMessage("Choose Aadhaar, PAN or passbook.")
            image, mime = media(message)
            fields = await sarvam.ocr(image, mime, kind)
            del image
            text = await document_note(session, send, kind, fields)
            del fields
        elif event == "input_value":
            box = session.input_box
            if box is None or message.get("box") != box.id:
                if stale := message_id({"id": message.get("box")}):
                    await send({"type": "input_closed", "id": stale})
                raise BadMessage("That question has closed. Answer in the chat instead.")
            try:
                shown, text = await apply_input(session, send, box, message.get("value"))
            except Refused as exc:
                await send({"type": "input_error", "id": box.id, "message": str(exc)})
                return
            await send({"type": "transcript", "text": shown, "input": box.name})
        elif event == "readback_yes":
            card_id = required_text(message, "card")
            confirmed = await confirm_card(session, send, card_id=card_id, fill=True)
            if not confirmed or agent.client is None:
                return
            text = f"[Owner tapped Correct on read-back; confirmed and filled: {', '.join(confirmed)}]"
        elif event == "portal_event":
            portal_event = required_text(message, "event")
            if portal_event not in PORTAL_EVENTS:
                raise BadMessage("Unrecognized portal event.")
            if portal_event == "pan_validated":
                text = pan_validated_note(message)
            else:
                text = PORTAL_EVENTS[portal_event]
        else:
            raise BadMessage("Unrecognized message type.")

        voice = Voice(send, session, sarvam, live=agent.client is not None)
        reply, lang = await agent.turn(
            session, send, text, owner_text=owner_text, language_code=language_code,
            card_id=message.get("card") if owner_text else None, voice=voice,
        )
        if not voice.used:
            await voice.say(reply, lang)
            session.note_sent("assistant")
        await voice.drain()
    finally:
        await send({"type": "thinking", "on": False})
