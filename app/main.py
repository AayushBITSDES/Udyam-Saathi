"""HTTP and WebSocket entry points for Udyam Saathi."""

import asyncio
import logging
import os
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from pathlib import Path

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI, OpenAIError

from .agent import Agent
from .llm import llm_config
from .browser_portal import BrowserHost, open_driver, portal_mode
from .demo import run_demo
from .documents import document_note
from .handlers import BadMessage, handle, message_id, with_message_id
from .live import Listener, live_enabled
from .portal_data import portal_data
from .sarvam import SarvamClient, SarvamError
from .session import Send, Session

__all__ = ["app", "document_note", "handle"]

WEB = Path(__file__).resolve().parents[1] / "web"
LOG = logging.getLogger(__name__)
CLIENT_EVENTS = {
    "user_text", "audio", "secure_value", "document", "readback_yes", "portal_event", "set_lang", "demo", "reset",
    "interrupt", "input_value", "live_start", "live_audio", "live_stop", "secure_cancel", "portal_input",
}
# Hands-free audio and its controls are handled as they arrive, never queued behind a turn.
LIVE_EVENTS = {"live_start", "live_audio", "live_stop", "secure_cancel"}
# The owner talking, tapping an answer, or pressing the mic (interrupt) cuts off the reply being spoken.
BARGE_IN = {"user_text", "audio", "interrupt", "input_value"}
PORTAL_JOBS = {"portal_fill", "portal_action"}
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
            settings = llm_config()
            if settings.ready:
                llm = await stack.enter_async_context(
                    AsyncOpenAI(api_key=settings.api_key, base_url=settings.base_url, timeout=45),
                )
            if sarvam_key := key("SARVAM_API_KEY"):
                http = await stack.enter_async_context(httpx.AsyncClient(timeout=30))
                speech = SarvamClient(sarvam_key, http)
            app.state.assistant = Agent(llm, config=settings)
            app.state.sarvam = speech
            app.state.browser = BrowserHost()
            stack.push_async_callback(app.state.browser.close)
            yield
    finally:
        uvicorn_log.removeFilter(is_server_event)


app = FastAPI(lifespan=lifespan)


@app.get("/api/config")
def config() -> dict:
    sarvam = bool(key("SARVAM_API_KEY"))
    settings = llm_config()
    return {
        "llm": settings.ready, "provider": settings.provider, "sarvam": sarvam, "live": sarvam and live_enabled(),
        "model": settings.model, "portal": portal_mode(),
    }


@app.get("/api/portal/data")
def portal_lists() -> JSONResponse:
    """Districts per state and NIC titles for the practice portal's dropdowns (public reference data)."""
    return JSONResponse(portal_data(), headers={"Cache-Control": "public, max-age=3600"})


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
    session = Session()
    # PORTAL_MODE=browser: fills and actions also go to this session's server-side portal page.
    portal: dict = {"driver": None, "pending": [] if portal_mode() == "browser" else None}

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

    async def start_portal() -> None:
        port = (socket.scope.get("server") or ("", 3000))[1]
        base = os.getenv("PORTAL_BASE_URL", "").strip().rstrip("/") or f"http://127.0.0.1:{port}"
        driver = await open_driver(getattr(socket.app.state, "browser", None), base, send, send_frame)
        pending, portal["pending"] = portal["pending"] or [], None
        if driver is not None:
            portal["driver"] = driver
            for event in pending:
                driver.enqueue(event)
        with suppress(Exception):
            await send({"type": "portal_mode", "mode": "browser" if driver else "iframe"})
            if driver is not None:
                await driver.start_screencast()

    portal_task = asyncio.create_task(start_portal()) if portal["pending"] is not None else None

    def worker():
        queue: asyncio.Queue = asyncio.Queue(maxsize=8)
        return queue, asyncio.create_task(
            run_messages(queue, session, send, socket.app.state.assistant, socket.app.state.sarvam)
        )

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
            if event in BARGE_IN and session.reply is not None:
                session.reply.cancel()
            if event == "interrupt":
                continue
            if event == "portal_input":  # The owner's own tap or key on the browser portal's picture.
                if portal["driver"] is not None:
                    with suppress(Exception):
                        await portal["driver"].owner_input(message)
                continue
            if event in LIVE_EVENTS:
                if event == "live_audio":
                    await listener.audio(message.get("b64"))
                elif event == "live_start":
                    await listener.start()
                elif event == "live_stop":
                    await listener.stop()
                else:  # The owner closed the secure box without entering a value.
                    session.secure_open = False
                continue
            if event == "reset":
                await listener.stop(notify=False)
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                picked = session.selected_lang
                session = Session()
                if picked:  # New conversation keeps the language picked on the start screen.
                    session.lang = session.selected_lang = picked
                queue, task = worker()
                listener = listener_for(session)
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
