"""HTTP and WebSocket entry points: config, the portal's data, and one socket per conversation."""

import asyncio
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
from .fields import cancel_card, confirmed_values, document_note, send_fill
from .link import LINKS, Link, Resumed
from .lookup import portal_data
from .official_portal import OfficialDriver, official_configured, official_url, portal_target
from .sarvam import SarvamClient, SarvamError
from .session import AadhaarLocked, Send, Session
from .speech import Listener, live_enabled
from .demo import prewarm, run_demo
from .turns import BadMessage, handle, message_id, with_message_id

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
LOCKED = "Wait for the portal destination before entering details."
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
    reopen_portal,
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
            reopen = message.get("type") == "portal_reopen"  # A browser step, not a model turn: never capped.
            usage["turns"] += not reopen
            if not reopen and usage["turns"] > limit("MAX_TURNS", 300):  # Per conversation, across Resets: caps provider spend.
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
                elif reopen:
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
    if (link := LINKS.get(socket.query_params.get("resume") or "")) is not None:
        # The phone is back after a drop: the conversation it had carries on here (counted once, where it began).
        # fresh=1: the phone cleared its screen for a Reset the server may never have had, so it ends that
        # conversation and starts a new one. Otherwise seen is how many messages it got.
        seen = socket.query_params.get("seen") or ""
        fresh = socket.query_params.get("fresh") == "1"
        if (fresh or (seen.isascii() and seen.isdigit())) and await link.offer(socket, None if fresh else int(seen)):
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
    portal: dict = {"driver": None, "pending": [] if portal_mode() == "browser" else None, "closed": False}

    destination_ready = not official_configured()
    effective_target: str | None = None
    hostname: str | None = None
    reopen_wanted = False  # Reopen form was pressed and that reopen has not started yet.

    # The socket can drop and the phone come back on another: the conversation talks through its link.
    link = Link(socket, lambda: {"type": "hello", "config": config()})

    async def send(event: dict) -> None:
        if event["type"] == "error":
            session.note_sent("error")
        if event["type"] in PORTAL_JOBS:
            if portal["driver"] is not None:
                portal["driver"].enqueue(event)
            elif portal["pending"] is not None:
                portal["pending"].append(event)
        if event["type"] == "portal_mode":
            portal["mode"] = event  # Sent again when the phone comes back, so it acknowledges the form again.
        await link.send(event)

    async def send_frame(frame: bytes) -> None:  # Browser portal screencast: binary, see browser_portal.
        await link.send_bytes(frame)

    hello = {"type": "hello", "config": config()}
    if link.token:
        hello["resume"] = link.token
    await send(hello)
    agent = socket.app.state.assistant
    warm_task = asyncio.create_task(agent.warm()) if agent.client is not None else None

    def placed(name: str, ok: bool) -> None:  # The official form took this field, or the owner fills it there.
        if ok:
            session.on_screen.discard(name)
        else:
            session.on_screen.add(name)

    def portal_closed() -> None:
        portal["driver"] = None
        portal["closed"] = True
        session.clear_portal_approvals()

    async def start_portal(*, reopen: bool = False) -> None:
        nonlocal effective_target, hostname, destination_ready, reopen_wanted
        started_session = session
        confirmed_on_official = started_session.official
        portal["closed"] = False
        if reopen:
            reopen_wanted = False
            if portal["driver"] is not None:
                await portal["driver"].close()
                portal["driver"] = None
            portal["pending"] = []
            # A fresh page is a new destination: the phone acknowledges it before details go in, on the practice
            # form too, so nothing is applied to a form that is still opening.
            destination_ready = False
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
                listener.destination_changed()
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
        if not reopen_wanted:  # Pressed twice: one reopen already answered both.
            return
        if portal_task is not None and not portal_task.done():
            await asyncio.wait({portal_task})  # A form still opening finishes first; this replaces it.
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
        """A finished hands-free utterance joins the queue like a typed message, and is refused like one while
        the destination is locked."""
        if not destination_ready:
            await send({"type": "error", "message": LOCKED, "id": message["id"]})
            return
        try:
            queue.put_nowait(message)
        except asyncio.QueueFull:
            await send({"type": "error", "message": "Wait for the current reply and try again.", "id": message["id"]})

    def listener_for(current: Session) -> Listener:
        return Listener(current, send, submit, socket.app.state.sarvam)

    listener = listener_for(session)

    async def phone_back() -> None:
        """The phone is on a new socket and has had what it missed. Its old mic stream is gone; a form it has to
        acknowledge (the official site always, as the phone shows no destination until it does) is shown again."""
        nonlocal destination_ready
        with suppress(Exception):
            await listener.stop(notify=False)
        driver, mode = portal["driver"], portal.get("mode")
        if driver is not None:
            await driver.repaint()  # A picture sent while the phone was away never reached it.
        if mode is None or portal["pending"] is not None or reopen_wanted:
            return  # No form yet, or one opening or about to: its own mode is coming, and input stays locked.
        if isinstance(driver, OfficialDriver):
            destination_ready = False
            listener.destination_changed()
            await send({**mode, "hostname": hostname if driver.on_origin() else None})
        elif driver is None or not destination_ready:
            # The phone shows its form again (a resumed hello leaves the official one unset), and acknowledges it
            # if it had not; a form that closed is shown closed, with its Reopen button.
            await send(mode)
            if driver is None and portal["closed"]:
                await send({"type": "portal_closed"})

    try:
        while True:
            try:
                message = await link.receive()
            except (ValueError, KeyError):
                await send({"type": "error", "message": "Send a JSON message."})
                continue
            except Resumed:
                await phone_back()
                continue
            except WebSocketDisconnect as closed:
                with suppress(Exception):
                    await listener.stop(notify=False)
                # 1000 is a phone that said goodbye (the page closed or reloaded). Anything else, a
                # dropped network included, waits for the phone to come back.
                if closed.code == 1000 or not await link.wait_back():
                    break
                await phone_back()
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
            if event == "portal_reopen":
                if portal_mode() != "browser":  # Only the browser portal closes and reopens.
                    continue
            if not destination_ready and event == "live_audio":
                continue  # Not even to speech-to-text: nothing heard while locked becomes a turn.
            if not destination_ready and event not in ("set_lang", "demo", "portal_reopen", "reset", *LIVE_EVENTS):
                await with_message_id(send, message_id(message))({"type": "error", "message": LOCKED})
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
                link.forget()  # Nothing from before the Reset is sent again.
                session = Session(photos=photos, audio=audio, official=session.official)
                if picked:  # New conversation keeps the language picked on the start screen.
                    session.lang = session.selected_lang = picked
                queue, task = worker(reopen_task)
                if reopen_wanted:  # The old queue held that reopen, and the destination stays locked for it.
                    queue.put_nowait({"type": "portal_reopen"})
                listener = listener_for(session)
                if portal["pending"] is not None:  # Fills waiting for the browser portal belong to the old session.
                    portal["pending"].clear()
                if portal["driver"] is not None:
                    portal["driver"].enqueue({"type": "portal_reset"})
                await send({"type": "reset_done"})  # The phone, which cleared its screen, now knows this one did.
            else:
                try:
                    queue.put_nowait(message)
                except asyncio.QueueFull:
                    err = {"type": "error", "message": "Wait for the current reply and try again."}
                    if msg_id := message_id(message):
                        err["id"] = msg_id
                    await send(err)
                    if event == "portal_reopen" and portal["driver"] is None:
                        await send({"type": "portal_closed"})  # Still closed: the owner can press again.
                else:
                    if event == "portal_reopen":
                        # The form on screen is going away. Nothing more goes in until the phone acknowledges the
                        # new one, so a message or speech sent now never reaches a form the owner did not see.
                        destination_ready, effective_target, reopen_wanted = False, None, True
                        listener.destination_changed()
    except WebSocketDisconnect:
        pass
    finally:
        link.finish()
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
