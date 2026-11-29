"""HTTP and WebSocket entry points for Udyam Saathi."""

import asyncio
import base64
import logging
import os
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from datetime import datetime
from pathlib import Path

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI, OpenAIError

from .agent import Agent, model_name
from .demo import run_demo
from .readback import cancel_card, confirm_card
from .redact import LABELS
from .sarvam import DOCUMENT_KINDS, IFSC_CODE, SarvamClient, SarvamError, normalize_lang, shield_ids
from .session import Send, Session, assistant_event

WEB = Path(__file__).resolve().parents[1] / "web"
LOG = logging.getLogger(__name__)
CLIENT_EVENTS = {
    "user_text", "audio", "secure_value", "document", "readback_yes", "portal_event", "set_lang", "demo", "reset",
}
PORTAL_EVENTS = {
    "otp_verified": "[The owner entered the OTP in the portal and it was verified.]",
    "pan_validated": None,  # Formatted below from ok and the optional code.
}
PAN_FAILURES = {
    "missing_fields": "Required PAN details are missing.",
    "pan_format": "The PAN format is invalid.",
    "dob_format": "The date of birth format is invalid.",
    "no_consent": "The owner needs to give PAN consent on the portal.",
    "other": "Validation failed.",
}
DOC_VAULT_KIND = {"aadhaar": "aadhaar", "pan": "pan", "passbook": "bank_account"}


def key(name: str) -> str:
    return os.getenv(name, "").strip()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Server access logs can include query strings. Provider URLs can contain job IDs.
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel(logging.WARNING)
    uvicorn_log = logging.getLogger("uvicorn.error")

    def is_server_event(record: logging.LogRecord) -> bool:
        return '"WebSocket %s"' not in str(record.msg)

    uvicorn_log.addFilter(is_server_event)
    try:
        async with AsyncExitStack() as stack:
            llm = speech = None
            if openai_key := key("OPENAI_API_KEY"):
                llm = await stack.enter_async_context(AsyncOpenAI(api_key=openai_key, timeout=45))
            if sarvam_key := key("SARVAM_API_KEY"):
                http = await stack.enter_async_context(httpx.AsyncClient(timeout=30))
                speech = SarvamClient(sarvam_key, http)
            app.state.assistant = Agent(llm)
            app.state.sarvam = speech
            yield
    finally:
        uvicorn_log.removeFilter(is_server_event)


app = FastAPI(lifespan=lifespan)


@app.get("/api/config")
def config() -> dict:
    return {"llm": bool(key("OPENAI_API_KEY")), "sarvam": bool(key("SARVAM_API_KEY")), "model": model_name()}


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


async def send_assistant(send: Send, sarvam: SarvamClient | None, agent: Agent, reply: str, lang: str) -> None:
    audio_b64 = None
    if sarvam is not None and agent.client is not None:
        try:
            audio = await sarvam.tts(reply, lang)
            audio_b64 = base64.b64encode(audio).decode("ascii") if audio else None
        except (httpx.HTTPError, ValueError):
            LOG.info("tts_failed")
    await send(assistant_event(reply, lang, audio_b64))


async def handle(session: Session, send: Send, agent: Agent, sarvam: SarvamClient | None, message: dict):
    event = message["type"]
    if event == "set_lang":
        session.lang = session.selected_lang = normalize_lang(message.get("lang"))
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
        return
    if event in ("audio", "document") and sarvam is None:
        await send({"type": "error", "message": "Sarvam key not set"})
        return

    owner_text = event in ("user_text", "audio")
    language_code = ""
    await send({"type": "thinking", "on": True})
    try:
        if event == "user_text":
            text = required_text(message, "text")
        elif event == "audio":
            audio, mime = media(message)
            text, language_code = await sarvam.stt(audio, mime, session.lang)
            del audio
            if not text.strip():
                raise BadMessage("No speech was detected. Try recording again.")
        elif event == "secure_value":
            kind = required_text(message, "kind")
            value = required_text(message, "value")
            message.pop("value")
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

        sent_reply = False

        async def emit_reply(reply: str, lang: str) -> None:
            nonlocal sent_reply
            sent_reply = True
            await send_assistant(send, sarvam, agent, reply, lang)

        reply, lang = await agent.turn(
            session, send, text, owner_text=owner_text, language_code=language_code,
            card_id=message.get("card") if owner_text else None, emit_reply=emit_reply,
        )
        if not sent_reply:
            await send_assistant(send, sarvam, agent, reply, lang)
            session.note_sent("assistant")
    finally:
        await send({"type": "thinking", "on": False})


def photo_field(name: str, value: str) -> str | None:
    value = value.strip()
    if name == "name" and any(char.isalpha() for char in value) and all(
        char.isalpha() or char in " ." for char in value
    ):
        return value
    if name == "ifsc" and IFSC_CODE.fullmatch(value):
        return value.upper()
    if name == "dob":
        for date_format in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y"):
            try:
                return datetime.strptime(value, date_format).strftime("%d/%m/%Y")
            except ValueError:
                continue
    return None


async def document_note(session: Session, send: Send, kind: str, fields: dict) -> str:
    vault_kind = DOC_VAULT_KIND[kind]
    note = [f"[Owner uploaded a {kind} photo. Read back the extracted details.]"]
    await cancel_card(session, send)

    details = {}
    for name in ("name", "dob", "ifsc"):
        if isinstance(raw := fields.get(name), str) and (value := photo_field(name, raw)):
            details[name] = value
    candidates: dict[str, set[str]] = {"aadhaar": set(), "pan": set()}
    bank_accounts = (session.vault.get("bank_account"), fields.get("bank_account"))
    if isinstance(address := fields.get("address"), str) and address.strip():
        safe_address, found = shield_ids(address.strip())
        if safe_address is None:
            note.append("[address from photo withheld — ask the owner]")
        else:
            details["address"] = safe_address
        for id_kind, secret in found:
            if id_kind in candidates and secret not in bank_accounts:
                candidates[id_kind].add(secret)

    pending = {vault_kind: fields.get(vault_kind)}
    for id_kind, values in candidates.items():
        if len(values) == 1 and not pending.get(id_kind) and (id_kind == vault_kind or id_kind not in session.vault):
            pending[id_kind] = next(iter(values))

    for id_kind, value in pending.items():
        if not value:
            continue
        try:
            field = session.store_vault(id_kind, value, confirmed=False)
        except ValueError:
            pending[id_kind] = None
            continue
        await send(field)
        note.append(f"[{LABELS[id_kind]} ✓ read from photo. The owner sees it masked on screen; "
                    "call read_back for it and ask them to check it before confirming.]")

    if not pending[vault_kind]:
        if vault_kind in session.vault_pending:  # An earlier photo's value is dropped, not silently reused.
            session.vault_pending.discard(vault_kind)
            session.vault.pop(vault_kind, None)
        note.append(f"[No {LABELS[vault_kind]} found in the photo. Ask the owner to type it in the secure box.]")
    note.extend(f"{name}: {session.mask_vault(value)}" for name, value in details.items())
    return "\n".join(note)


async def run_messages(
    queue: asyncio.Queue, session: Session, send: Send, agent: Agent, sarvam: SarvamClient | None,
):
    demo_task: asyncio.Task | None = None

    async def run_demo_task(turn_send: Send) -> None:
        try:
            await run_demo(session, turn_send)
        except (BadMessage, SarvamError) as exc:
            await turn_send({"type": "error", "message": str(exc)})
        except (httpx.HTTPError, TimeoutError, ValueError, OSError):
            LOG.info("demo_failed")
            await turn_send({"type": "error", "message": "Demo couldn't finish. Please try again."})

    try:
        while True:
            message = await queue.get()
            turn_send = with_message_id(send, message_id(message))
            try:
                if message.get("type") == "demo" and not session.demo and (demo_task is None or demo_task.done()):
                    session.demo = True
                    demo_task = asyncio.create_task(run_demo_task(turn_send))
                else:
                    await handle(session, turn_send, agent, sarvam, message)
            except (BadMessage, SarvamError) as exc:
                await turn_send({"type": "error", "message": str(exc)})
            except OpenAIError:
                LOG.info("ai_failed")
                await turn_send({"type": "error", "message": "The AI couldn't reply. Please try again."})
            except (httpx.HTTPError, TimeoutError, ValueError, OSError):
                LOG.info("sarvam_failed")
                await turn_send({"type": "error", "message": "Sarvam couldn't process that. Please try again."})
            finally:
                message.clear()
    finally:
        if demo_task is not None and not demo_task.done():
            demo_task.cancel()
            with suppress(asyncio.CancelledError):
                await demo_task


@app.websocket("/ws")
async def ws(socket: WebSocket):
    await socket.accept()
    session = Session()

    async def send(event: dict) -> None:
        if event["type"] == "error":
            session.note_sent("error")
        await socket.send_json(event)

    await send({"type": "hello", "config": config()})

    def worker():
        queue: asyncio.Queue = asyncio.Queue(maxsize=8)
        return queue, asyncio.create_task(
            run_messages(queue, session, send, socket.app.state.assistant, socket.app.state.sarvam)
        )

    queue, task = worker()
    try:
        while True:
            try:
                message = await socket.receive_json()
            except (ValueError, KeyError):
                await send({"type": "error", "message": "Send a JSON message."})
                continue
            event = message.get("type") if isinstance(message, dict) else None
            if not isinstance(event, str) or event not in CLIENT_EVENTS:
                await send({"type": "error", "message": "Unrecognized message type."})
                continue
            if event == "reset":
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                session = Session()
                queue, task = worker()
            else:
                try:
                    queue.put_nowait(message)
                except asyncio.QueueFull:
                    err = {"type": "error", "message": "Wait for the current reply and try again."}
                    if msg_id := message_id(message):
                        err["id"] = msg_id
                    await send(err)
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError, WebSocketDisconnect, OSError, RuntimeError):
            await task


app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
