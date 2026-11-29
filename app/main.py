"""HTTP and WebSocket entry points for Udyam Saathi."""

import asyncio
import logging
import os
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from pathlib import Path

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI, OpenAIError

from .agent import Agent, model_name
from .demo import run_demo
from .documents import document_note
from .handlers import BadMessage, handle, message_id, with_message_id
from .sarvam import SarvamClient, SarvamError
from .session import Send, Session

__all__ = ["app", "document_note", "handle"]

WEB = Path(__file__).resolve().parents[1] / "web"
LOG = logging.getLogger(__name__)
CLIENT_EVENTS = {
    "user_text", "audio", "secure_value", "document", "readback_yes", "portal_event", "set_lang", "demo", "reset",
    "interrupt", "input_value",
}
# The owner talking, tapping an answer, or pressing the mic (interrupt) cuts off the reply being spoken.
BARGE_IN = {"user_text", "audio", "interrupt", "input_value"}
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
            if event in BARGE_IN and session.reply is not None:
                session.reply.cancel()
            if event == "interrupt":
                continue
            if event == "reset":
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                picked = session.selected_lang
                session = Session()
                if picked:  # New conversation keeps the language picked on the start screen.
                    session.lang = session.selected_lang = picked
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
