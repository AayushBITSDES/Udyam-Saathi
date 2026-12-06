"""HTTP and WebSocket entry points, and the handler that turns one client message into one turn's events."""

import asyncio
import base64
import logging
import secrets
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI, OpenAIError

from .agent import Agent, env, llm_config
from .browser_portal import BrowserHost, PortalDriver, open_driver, portal_mode, portal_window
from .fields import Refused, apply_input, cancel_card, confirm_card, confirmed_values, document_note, send_fill
from .lookup import portal_data
from .official_portal import OfficialDriver, official_configured, official_url, portal_target
from .sarvam import DOCUMENT_KINDS, SarvamClient, SarvamError, normalize_lang
from .session import LABELS, AadhaarLocked, Send, Session, assistant_event
from .speech import Listener, Voice, live_enabled
from .tools import ToolRunner
from .demo import DONE_LINE, prewarm, run_demo

# ------------------------------------------------------------------------------------------------------------
# One client message in, the events for one turn out.

PORTAL_EVENTS = {
    "otp_verified": "[The owner entered the OTP and it was verified.]",
    "pan_validated": None,  # Formatted below from ok and the optional code.
}
PAN_FAILURES = {
    "missing_fields": "Required PAN details are missing.",
    "pan_format": "The PAN format is invalid.",
    "dob_format": "The date of birth format is invalid.",
    "no_consent": "The owner needs to give PAN consent on the portal.",
    "no_otp": "The Aadhaar OTP is not verified yet. The owner types it in the OTP box first.",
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
        if event.get("type") in ("transcript", "error", "document_read") and "id" not in event:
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


DEMO_DEAF = "Demo mode plays a script and does not listen. Tap New conversation to talk."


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
            await send({"type": "input_error", "id": box.id, "message": str(exc)})
            return
        await send({"type": "transcript", "text": shown, "input": box.name})
    elif event == "secure_value":
        kind, value = required_text(message, "kind"), required_text(message, "value")
        message.pop("value")
        session.secure_open = False
        if control is not None:
            control.wait_secure = False
        on_portal = kind in session.filled
        try:
            await send(session.store_vault(kind, value))
        except ValueError:
            raise BadMessage("Check the secure value and try again.") from None
        del value
        await send({"type": "transcript", "text": f"[{LABELS[kind]} ✓]"})
        if on_portal:  # A correction to a number already on the portal replaces it there too.
            await ToolRunner(session, send).fill_portal([kind])
    elif event in ("user_text", "audio"):
        ai = agent.client is not None and control is not None
        language_code = ""
        if event == "audio":
            if not ai or sarvam is None:
                raise BadMessage(DEMO_DEAF)
            audio, mime = media(message)
            text, language_code = await sarvam.stt(audio, mime, session.lang_lock, keyterms=session.keyterms())
            del audio
            if not text.strip():
                raise BadMessage("No speech was detected. Try recording again.")
        else:
            text = required_text(message, "text")
        if ai:
            await send({"type": "thinking", "on": True})
            try:
                await control.interrupt(agent, sarvam, text, language_code=language_code, card_id=message.get("card"))
            finally:
                await send({"type": "thinking", "on": False})
            return
        await send({"type": "transcript", "text": session.mask_vault(text)})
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
                control.pan_result(message["ok"])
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
    if event == "set_lang":
        session.lang = session.selected_lang = normalize_lang(message.get("lang"))
        session.lang_lock = None
        return
    if event == "demo":
        if session.demo:
            raise BadMessage("Reset to replay Demo mode.")
        if session.otp_verified:
            raise AadhaarLocked()
        await run_demo(session, send)
        return
    if event == "portal_event":
        if message.get("event") == "otp_sent":
            return
        if message.get("event") == "otp_cleared":  # The fill that caused it already told the model.
            if session.matches_otp_revision(message.get("revision")):
                session.clear_otp()
            return
        if message.get("event") == "submitted":
            # The iframe sends the certificate details directly to the chat page.
            await cancel_card(session, send)
            return
    if session.demo:
        await demo_message(session, send, agent, sarvam, message)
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
        elif event == "live_text":  # A finished hands-free utterance (speech.Listener), already transcribed.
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
            if getattr(session.input_box, "kind", "") == "photo":  # The photo answers the photo request.
                await send({"type": "input_closed", "id": session.input_box.id})
                session.input_box = None
            fields = await sarvam.ocr(image, mime, kind)
            del image
            await send({"type": "document_read"})  # Tagged with this upload's id: the photo was read.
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
            notes: list[str] = []
            confirmed = await confirm_card(session, send, card_id=card_id, fill=True, notes=notes)
            if not confirmed or agent.client is None:
                return
            lines = [f"[Owner tapped Correct on read-back; confirmed and filled: {', '.join(confirmed)}]", *notes]
            text = "\n".join(lines)
        elif event == "portal_event":
            portal_event = required_text(message, "event")
            if portal_event not in PORTAL_EVENTS:
                raise BadMessage("Unrecognized portal event.")
            if portal_event == "pan_validated":
                text = pan_validated_note(message)
                session.validate_pan(message["ok"])
            else:
                if not session.verify_otp(message.get("revision")):
                    if session.official:
                        await send({"type": "error", "message": "The verified form details do not match this conversation. Start a New conversation to verify your current details."})
                    return
                text = PORTAL_EVENTS[portal_event]
        else:
            raise BadMessage("Unrecognized message type.")

        voice = Voice(send, session, sarvam, live=agent.client is not None)
        try:
            reply, lang = await agent.turn(
                session, send, text, owner_text=owner_text, language_code=language_code,
                card_id=message.get("card") if owner_text else None, voice=voice,
            )
            if not voice.used:
                await voice.say(reply, lang)
                session.note_sent("assistant")
            await voice.drain()
        except BaseException:  # A model error, Reset or a disconnect: nothing of this reply may keep running.
            await voice.abort()
            raise
    finally:
        await send({"type": "thinking", "on": False})


# ------------------------------------------------------------------------------------------------------------
# HTTP and WebSocket entry points for Udyam Saathi.

__all__ = ["app", "document_note", "handle"]

WEB = Path(__file__).resolve().parents[1] / "web"
LOG = logging.getLogger(__name__)
CLIENT_EVENTS = {
    "user_text", "audio", "secure_value", "document", "readback_yes", "portal_event", "set_lang", "demo", "reset",
    "interrupt", "input_value", "live_start", "live_audio", "live_stop", "secure_open", "secure_cancel", "portal_input",
    "portal_ready", "portal_reopen",
    "demo_resume", "demo_spoken", "demo_audio",
}
# Hands-free audio and its controls are handled as they arrive, never queued behind a turn.
LIVE_EVENTS = {"live_start", "live_audio", "live_stop", "secure_open", "secure_cancel"}
# The owner talking, tapping an answer, or pressing the mic (interrupt) cuts off the reply being spoken.
BARGE_IN = {"user_text", "audio", "interrupt", "input_value"}
# The scripted Demo's controls: handled as they arrive, never queued behind an answer to someone who cut in.
DEMO_EVENTS = {"demo_resume", "demo_spoken", "demo_audio"}
# Talking, typing or pressing the mic during the Demo stops its line and parks the script.
DEMO_CUT_IN = {"user_text", "audio", "interrupt"}
PORTAL_JOBS = {"portal_fill", "portal_action"}


def demo_enabled() -> bool:
    """DEMO=0 turns the scripted Demo off (for a product built on this code): no button, no script audio."""
    return env("DEMO") != "0"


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
            settings = llm_config()
            if settings.ready:
                llm = await stack.enter_async_context(
                    AsyncOpenAI(api_key=settings.api_key, base_url=settings.base_url, timeout=45),
                )
            if sarvam_key := env("SARVAM_API_KEY"):
                http = await stack.enter_async_context(httpx.AsyncClient(timeout=30))
                speech = SarvamClient(sarvam_key, http)
                if demo_enabled():  # The Demo's lines in Sarvam's voice, made once so they play with no wait.
                    warming = asyncio.create_task(prewarm(speech))
                    stack.callback(warming.cancel)
            app.state.assistant = Agent(llm, config=settings)
            app.state.sarvam = speech
            app.state.browser = BrowserHost()
            app.state.connections = 0
            stack.push_async_callback(app.state.browser.close)
            if (llm or speech) and not env("ACCESS_CODE"):
                LOG.warning("access_code_unset: anyone who can reach /ws can use the configured keys")
            yield
    finally:
        uvicorn_log.removeFilter(is_server_event)


app = FastAPI(lifespan=lifespan)


def limit(name: str, default: int) -> int:
    try:
        return max(1, int(env(name) or default))
    except ValueError:
        return default


def access_ok(code: object) -> bool:
    """ACCESS_CODE, when set, gates /ws: the shared link carries ?code=. Unset means open (local use)."""
    expected = env("ACCESS_CODE")
    return not expected or (isinstance(code, str) and secrets.compare_digest(code.encode(), expected.encode()))


@app.get("/api/config")
def config() -> dict:
    sarvam = bool(env("SARVAM_API_KEY"))
    settings = llm_config()
    return {
        "llm": settings.ready, "provider": settings.provider, "sarvam": sarvam, "live": sarvam and live_enabled(),
        "model": settings.model, "portal": portal_mode(), "official": official_configured(),
        "demo": demo_enabled(),
    }


@app.get("/api/portal/data")
def portal_lists() -> JSONResponse:
    """Districts per state and NIC titles for the practice portal's dropdowns (public reference data)."""
    return JSONResponse(portal_data(), headers={"Cache-Control": "public, max-age=3600"})


async def run_messages(
    queue: asyncio.Queue, session: Session, send: Send, agent: Agent, sarvam: SarvamClient | None, usage: dict,
    reopen_portal=None,
):
    demo_task: asyncio.Task | None = None

    async def run_demo_task(turn_send: Send) -> None:
        try:
            await run_demo(session, turn_send, speech=sarvam)
        except (BadMessage, SarvamError) as exc:
            await turn_send({"type": "error", "message": str(exc)})
        except (httpx.HTTPError, TimeoutError, ValueError, OSError):
            LOG.info("demo_failed")
            await turn_send({"type": "error", "message": "Demo couldn't finish. Please try again."})

    try:
        while True:
            message = await queue.get()
            turn_send = with_message_id(send, message_id(message))
            usage["turns"] += 1
            if usage["turns"] > limit("MAX_TURNS", 300):  # Per connection, across Resets: caps provider spend.
                await turn_send({"type": "error", "message": "This conversation has reached its limit. Reload to start again."})
                message.clear()
                continue
            try:
                # Checked on the setting, so it holds while Chromium is still starting, before any Demo fill.
                if message.get("type") == "demo" and not demo_enabled():
                    raise BadMessage("Demo is off on this server.")
                if message.get("type") == "demo" and official_configured():
                    raise BadMessage("Demo uses made-up details, so it is off while the official Udyam site is connected.")
                if message.get("type") == "demo" and not session.demo and (demo_task is None or demo_task.done()):
                    if session.otp_verified:
                        raise AadhaarLocked()
                    session.demo = True
                    demo_task = asyncio.create_task(run_demo_task(turn_send))
                elif message.get("type") == "portal_reopen":
                    if reopen_portal is not None:
                        await reopen_portal()
                else:
                    await handle(session, turn_send, agent, sarvam, message)
            except (AadhaarLocked, BadMessage, SarvamError) as exc:
                await turn_send({"type": "error", "message": str(exc)})
            except OpenAIError:
                LOG.info("ai_failed")
                await turn_send({"type": "error", "message": "The AI couldn't reply. Please try again."})
            except (httpx.HTTPError, TimeoutError, ValueError, OSError):
                LOG.info("sarvam_failed")
                await turn_send({"type": "error", "message": "Sarvam couldn't process that. Please try again."})
            except WebSocketDisconnect:
                raise
            except Exception as exc:  # Anything unexpected ends this turn, never the socket's worker.
                LOG.error("turn_crashed %s", type(exc).__name__)  # The type only: never message text.
                await turn_send({"type": "error", "message": "Something went wrong. Please try again."})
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
    state = socket.app.state
    if not access_ok(socket.query_params.get("code")):
        await socket.send_json({"type": "error", "message": "This link needs a valid access code."})
        await socket.close(code=4401)
        return
    if state.connections >= limit("MAX_CONNECTIONS", 50):
        await socket.send_json({"type": "error", "message": "Too many people are using this right now. Try again soon."})
        await socket.close(code=4429)
        return
    state.connections += 1
    try:
        await serve(socket)
    finally:
        state.connections -= 1


async def serve(socket: WebSocket):
    photos = socket.app.state.sarvam is not None
    audio = "opus" if socket.query_params.get("audio") == "opus" else "mp3"
    session = Session(photos=photos, audio=audio)
    # PORTAL_MODE=browser: fills and actions also go to this session's server-side portal page.
    portal: dict = {"driver": None, "pending": [] if portal_mode() == "browser" else None}

    destination_ready = not official_configured()
    effective_target: str | None = None
    hostname: str | None = None

    async def send(event: dict) -> None:
        if event["type"] == "error":
            session.note_sent("error")
        if event["type"] in PORTAL_JOBS:
            if portal["driver"] is not None:
                portal["driver"].enqueue(event)
            elif portal["pending"] is not None:
                portal["pending"].append(event)
        await socket.send_json(event)

    async def send_frame(frame: bytes) -> None:  # Browser portal screencast: binary, see browser_portal.
        await socket.send_bytes(frame)

    await send({"type": "hello", "config": config()})
    agent = socket.app.state.assistant
    warm_task = asyncio.create_task(agent.warm()) if agent.client is not None else None

    def placed(name: str, ok: bool) -> None:  # The official form took this field, or the owner fills it there.
        if ok:
            session.on_screen.discard(name)
        else:
            session.on_screen.add(name)

    def portal_closed() -> None:
        portal["driver"] = None
        session.clear_portal_approvals()

    async def start_portal(*, reopen: bool = False) -> None:
        nonlocal effective_target, hostname, destination_ready
        started_session = session
        confirmed_on_official = started_session.official
        if reopen:
            if portal["driver"] is not None:
                await portal["driver"].close()
                portal["driver"] = None
            portal["pending"] = []
            # A fresh page is a new destination: the phone acknowledges it again before details go in.
            destination_ready = not official_configured()
            effective_target = hostname = None
            started_session.clear_portal_approvals(reopened=True)
            if (ctl := started_session.demo_ctl) is not None:
                ctl.reset_portal_approvals()
        port = (socket.scope.get("server") or ("", 3000))[1]
        base = env("PORTAL_BASE_URL").rstrip("/") or f"http://127.0.0.1:{port}"
        official = portal_target() == "official"
        kind = OfficialDriver if official else PortalDriver
        try:
            driver = await open_driver(getattr(socket.app.state, "browser", None), base, send, send_frame, kind)
        except Exception as exc:  # The phone must still hear which portal it has.
            LOG.info("portal_open_failed %s", type(exc).__name__)
            driver = None
        pending, portal["pending"] = portal["pending"] or [], None
        if driver is not None:
            portal["driver"] = driver
            driver.on_unexpected_close = portal_closed
            if isinstance(driver, OfficialDriver):
                session.official = True
                driver.report = placed
            else:
                session.official = False
            if not reopen:
                for event in pending:
                    driver.enqueue(event)
        elif reopen:
            session.official = False
        same_session = session is started_session
        switched = reopen and same_session and session.official != confirmed_on_official  # Confirmed for the other kind of form.
        if switched:  # Before any await below, so no fill in between can reach the new form unchecked.
            session.recheck_all()
        mode = {"type": "portal_mode", "mode": "browser" if driver else "iframe"}
        if isinstance(driver, OfficialDriver):
            mode["target"] = "official"
            # The configured form's host, shown only while the page is on exactly its origin.
            hostname = urlsplit(official_url()).hostname
            mode["hostname"] = hostname if driver.on_origin() else None
        if driver is not None and portal_window():
            mode["window"] = True  # The form fills in its own Chromium window; the phone keeps to the chat.
        if isinstance(driver, OfficialDriver):
            async def moved(back: bool) -> None:
                """The page changed origin. Away from the form, input stays locked and the phone shows no
                destination: another origin is never acknowledged. Back on it, the phone acknowledges it afresh."""
                nonlocal destination_ready
                destination_ready = False
                with suppress(Exception):
                    await send({**mode, "hostname": hostname if back else None})
            driver.moved = moved
        effective_target = mode.get("target", "practice")
        with suppress(Exception):
            await send(mode)
            if switched:  # A card or box shown for the old form must not confirm anything for the new one.
                await cancel_card(session, send)
                if (box := session.input_box) is not None:
                    session.input_box = None
                    await send({"type": "input_closed", "id": box.id})
            if driver is not None and not mode.get("window"):
                await driver.start_screencast()
            if reopen and session is started_session:
                session.filled.clear()
                session.on_screen.clear()
                for name, value in confirmed_values(session):
                    await send_fill(session, send, name, value)
                if driver is not None:
                    for event in pending:
                        if event.get("type") != "portal_fill":
                            driver.enqueue(event)

    portal_task = asyncio.create_task(start_portal()) if portal["pending"] is not None else None
    reopen_task: asyncio.Task | None = None

    async def reopen_portal() -> None:  # Runs on the turn worker: no turn is halfway through a confirmation.
        nonlocal portal_task, reopen_task
        if portal_mode() == "browser" and (portal_task is None or portal_task.done()):
            portal_task = reopen_task = asyncio.create_task(start_portal(reopen=True))
            await asyncio.shield(reopen_task)  # A Reset cancels the worker, never a half-opened form.

    usage = {"turns": 0}

    def worker(wait_for: asyncio.Task | None = None):
        queue: asyncio.Queue = asyncio.Queue(maxsize=8)

        async def run() -> None:
            if wait_for is not None:  # A form still opening finishes first: no new turn overlaps the switch.
                with suppress(Exception):
                    await asyncio.shield(wait_for)
            await run_messages(queue, session, send, agent, socket.app.state.sarvam, usage, reopen_portal)

        return queue, asyncio.create_task(run())

    queue, task = worker()

    async def submit(message: dict) -> None:
        """A finished hands-free utterance joins the queue like a typed message."""
        try:
            queue.put_nowait(message)
        except asyncio.QueueFull:
            await send({"type": "error", "message": "Wait for the current reply and try again.", "id": message["id"]})

    def listener_for(current: Session) -> Listener:
        return Listener(current, send, submit, socket.app.state.sarvam)

    listener = listener_for(session)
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
            if event == "portal_ready":
                if (effective_target is not None and message.get("target") == effective_target
                        and message.get("hostname") == hostname and (effective_target != "official" or hostname)
                        and (not isinstance(portal["driver"], OfficialDriver) or portal["driver"].on_origin())):
                    destination_ready = True
                    if isinstance(portal["driver"], OfficialDriver):
                        portal["driver"].acknowledged = True
                continue
            if not destination_ready and event not in ("set_lang", "demo", "portal_reopen", "reset"):
                await with_message_id(send, message_id(message))({
                    "type": "error", "message": "Wait for the portal destination before entering details.",
                })
                continue
            if event in BARGE_IN and session.reply is not None:
                session.reply.cancel()
            control = session.demo_ctl if session.demo else None
            if control is not None and event in DEMO_CUT_IN:
                await control.pause()
            if event in DEMO_EVENTS:
                if control is not None:
                    if event == "demo_resume":
                        await control.resume()
                    elif event == "demo_spoken":
                        control.ack(message.get("id"))
                    else:
                        control.set_playing(message.get("playing"))
                continue
            if event == "interrupt":
                continue
            if event == "portal_input":  # The owner's own tap or key on the browser portal's picture.
                if portal["driver"] is not None:
                    with suppress(Exception):
                        await portal["driver"].owner_input(message)
                continue
            if event in LIVE_EVENTS:
                if event == "live_audio":
                    await listener.audio(message.get("b64"), message.get("card"))
                elif event == "live_start":
                    await listener.start()
                elif event == "live_stop":
                    await listener.stop()
                elif event == "secure_open":
                    session.secure_open = True
                else:  # The owner closed the secure box without entering a value.
                    session.secure_open = False
                    if session.demo_ctl is not None:
                        session.demo_ctl.wait_secure = False
                continue
            if event == "reset":
                await listener.stop(notify=False)
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                picked = session.selected_lang
                session = Session(photos=photos, audio=audio, official=session.official)
                if picked:  # New conversation keeps the language picked on the start screen.
                    session.lang = session.selected_lang = picked
                queue, task = worker(reopen_task)
                listener = listener_for(session)
                if portal["pending"] is not None:  # Fills waiting for the browser portal belong to the old session.
                    portal["pending"].clear()
                if portal["driver"] is not None:
                    portal["driver"].enqueue({"type": "portal_reset"})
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
        if warm_task is not None:
            warm_task.cancel()
            with suppress(asyncio.CancelledError):
                await warm_task
        with suppress(Exception):
            await listener.stop(notify=False)
        if portal_task is not None:
            portal_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await portal_task
        if portal["driver"] is not None:
            await portal["driver"].close()
        task.cancel()
        with suppress(asyncio.CancelledError, WebSocketDisconnect, OSError, RuntimeError):
            await task


app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
