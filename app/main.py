"""HTTP and WebSocket entry points: config, the portal's data, and one socket per conversation."""

import asyncio
import base64
import ipaddress
import json
import logging
import secrets
from collections import Counter
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI, OpenAIError

from . import partners, results
from .agent import Agent, env, fallback_config, llm_config, switches_enabled
from .browser_portal import BrowserHost, PortalDriver, PortalJob, open_driver, portal_mode, portal_window
from .fields import cancel_card, confirmed_values, document_note, send_fill
from .link import LINKS, Link, Resumed, give_up_oldest
from .lookup import portal_data, prewarm_pin_book
from .headers import SecurityHeaders
from .official_portal import OfficialDriver, official_configured, official_url, portal_target
from .sarvam import SarvamClient, SarvamError
from .session import VAULT_KINDS, AadhaarLocked, Send, Session, masked
from .duplex import duplex_enabled
from .speech import Listener, live_enabled
from .demo import prewarm, run_demo
from .turns import BadMessage, handle, message_id, with_message_id

__all__ = ["app", "document_note", "handle"]

WEB = Path(__file__).resolve().parents[1] / "web"
LOG = logging.getLogger(__name__)
CLIENT_EVENTS = {
    "user_text", "audio", "secure_value", "document", "readback_yes", "portal_event", "set_lang", "demo", "reset",
    "interrupt", "input_value", "live_start", "live_audio", "live_stop", "secure_open", "secure_cancel", "portal_input",
    "portal_ready", "portal_reopen", "portal_fill_ack", "live_played",
    "demo_resume", "demo_spoken", "demo_audio", "test_switch", "privacy_receipt",
}
TEST_PARTS = ("model", "voice")
# Hands-free audio and its controls are handled as they arrive, never queued behind a turn.
LIVE_EVENTS = {"live_start", "live_audio", "live_stop", "secure_open", "secure_cancel", "live_played"}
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
            llm = speech = fallback = None
            settings = llm_config()
            if settings.ready:
                llm = await stack.enter_async_context(
                    AsyncOpenAI(api_key=settings.api_key, base_url=settings.base_url, timeout=45),
                )
            if (backup := fallback_config(settings)) is not None:  # LLM_FALLBACK=1: the other provider stands by.
                fallback = (await stack.enter_async_context(
                    AsyncOpenAI(api_key=backup.api_key, base_url=backup.base_url, timeout=45),
                ), backup)
            if sarvam_key := env("SARVAM_API_KEY"):
                http = await stack.enter_async_context(httpx.AsyncClient(timeout=30))
                speech = SarvamClient(sarvam_key, http)
                if demo_enabled():  # The Demo's lines in Sarvam's voice, made once so they play with no wait.
                    warming = asyncio.create_task(prewarm(speech))
                    stack.callback(warming.cancel)
            app.state.assistant = Agent(llm, config=settings, fallback=fallback)
            if search := app.state.assistant.nic_search:
                nic_warming = asyncio.create_task(search.warm())

                async def stop_nic_warming() -> None:  # Before the client closes: stopped and awaited.
                    nic_warming.cancel()
                    with suppress(asyncio.CancelledError):
                        await nic_warming

                stack.push_async_callback(stop_nic_warming)
            app.state.sarvam = speech
            app.state.browser = BrowserHost()
            app.state.connections = 0
            stack.push_async_callback(app.state.browser.close)
            stack.push_async_callback(results.stop)
            await prewarm_pin_book()  # Build the local index off-loop before the first owner lookup.
            if partners.enabled() and partners.book() is None:
                raise RuntimeError("PARTNERS_FILE cannot be used. Fix it, or unset it to run without partners.")
            if (llm or speech) and not env("ACCESS_CODE") and not partners.enabled():
                LOG.warning("access_code_unset: anyone who can reach /ws can use the configured keys")
            yield
    finally:
        uvicorn_log.removeFilter(is_server_event)


# No /docs, /redoc or /openapi.json: they describe the server to anyone who asks.
app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SecurityHeaders, web=WEB)


def limit(name: str, default: int) -> int:
    try:
        return max(1, int(env(name) or default))
    except ValueError:
        return default


LIMIT_MESSAGE = "This conversation has reached its limit. Reload to start again."


def listening_over(usage: dict) -> bool:
    """Hands-free sends speech to Sarvam for as long as it is on, silence included, so it has a budget too."""
    return turns_exhausted(usage) or usage["voice_s"] >= usage["voice_limit"]


def turns_exhausted(usage: dict) -> bool:
    """Queued turns and immediate Resets share one budget. Live audio frames are not turns."""
    return usage["turns"] >= usage["limit"]


def access_ok(code: object) -> bool:
    """Legacy query-code gate. Unset ACCESS_CODE means open local use."""
    expected = env("ACCESS_CODE")
    return not expected or (isinstance(code, str) and secrets.compare_digest(code.encode(), expected.encode()))


def _netloc(host: str) -> str:
    """A host as a browser writes it in Origin: lower case, without the default ports."""
    return host.strip().lower().removesuffix(":443").removesuffix(":80")


def origin_ok(socket: WebSocket) -> bool:
    """Only this app's own pages, and any in ALLOWED_ORIGINS, may open the socket.

    A browser lets any website open a WebSocket to any server, but always says which site asked and gives that
    site no way to change it, or the host headers it is compared with. A client that is not a browser sends no
    Origin and could send any; ACCESS_CODE is what stops those.
    """
    origin = socket.headers.get("origin")
    if origin is None:
        return True
    origin = origin.strip().lower().rstrip("/")
    if origin in {o.strip().lower().rstrip("/") for o in env("ALLOWED_ORIGINS").split(",") if o.strip()}:
        return True
    scheme, _, asked_from = origin.partition("://")
    # A proxy may put its own name in Host and the public one in X-Forwarded-Host.
    hosts = [socket.headers.get("host", ""), socket.headers.get("x-forwarded-host", "").split(",")[0]]
    return scheme in ("http", "https") and bool(asked_from) and _netloc(asked_from) in map(_netloc, hosts)


QUEUE_MAX_MESSAGES = 8
# Per socket, in decoded bytes. Fits two 1.4 MB photos from the browser, not eight.
QUEUE_MAX_MEDIA_BYTES = 4 * 1024 * 1024
MEDIA_TYPES = {"audio", "document"}


def media_message_bytes(message: dict) -> int:
    """Count base64 bytes without decoding a second copy. The turn still validates the payload."""
    if message.get("type") not in MEDIA_TYPES:
        return 0
    b64 = message.get("b64", "")
    if not isinstance(b64, str) or not b64.isascii():
        raise BadMessage("The upload could not be read.")
    # The last quartet encodes only one or two bytes when padded.
    padding = 2 if b64.endswith("==") else 1 if b64.endswith("=") else 0
    return ((len(b64) + 3) // 4) * 3 - padding


class TurnQueue(asyncio.Queue):
    """Budget media waiting for the worker. Reset replaces the whole queue, including its charge."""

    def __init__(self, max_messages: int = QUEUE_MAX_MESSAGES, max_media_bytes: int | None = None):
        super().__init__(maxsize=max_messages)
        self.max_media_bytes = QUEUE_MAX_MEDIA_BYTES if max_media_bytes is None else max_media_bytes
        self.media_bytes = 0

    def put_nowait(self, message: dict) -> None:
        cost = media_message_bytes(message)
        if cost > self.max_media_bytes:
            raise BadMessage("That upload is too large. Please send a smaller one.")
        if self.media_bytes + cost > self.max_media_bytes:
            raise asyncio.QueueFull
        super().put_nowait(message)
        self.media_bytes += cost

    def put_trusted(self, message: dict) -> None:
        """A result the server read off its own page: the only copy, so never refused for want of room."""
        maxsize, self._maxsize = self._maxsize, 0
        try:
            super().put_nowait(message)
        finally:
            self._maxsize = maxsize

    def get_nowait(self) -> dict:
        # asyncio.Queue.get() also uses get_nowait once an item is available.
        message = super().get_nowait()
        self.media_bytes -= media_message_bytes(message)
        return message


@app.get("/api/config")
def config() -> dict:
    sarvam = bool(env("SARVAM_API_KEY"))
    settings = llm_config()
    backup = fallback_config(settings)
    return {
        "llm": settings.ready, "provider": settings.provider, "sarvam": sarvam, "live": sarvam and live_enabled(),
        "model": settings.model, "fallback": backup.provider if backup else "", "portal": portal_mode(),
        "official": official_configured(), "demo": demo_enabled(), "switches": switches_enabled(),
        "live_engine": "sarvam", "live_duplex": sarvam and live_enabled() and duplex_enabled(),
    }


@app.get("/api/portal/data")
def portal_lists() -> JSONResponse:
    """Districts per state and NIC titles for the practice portal's dropdowns (public reference data)."""
    return JSONResponse(portal_data(), headers={"Cache-Control": "public, max-age=3600"})


async def small_body(request: Request, most: int = 2000) -> bytes:
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > most:
            raise ValueError("too long")
    return body


@app.post("/api/partner/token")
async def partner_token(request: Request) -> JSONResponse:
    """For a partner's server, never its page: its secret for a token that opens one conversation. A `reference` in
    the JSON body, the partner's own name for the conversation, comes back with its result."""
    partner = partners.check_secret(request.headers.get("authorization"))
    reference = ""
    if partner is not None:  # Nothing is read from anyone else.
        try:
            body = await small_body(request)
            reference = json.loads(body).get("reference", "") if body else ""
        except (ValueError, AttributeError):
            reference = None
        if not isinstance(reference, str) or not partners.REFERENCE.fullmatch(reference):
            return JSONResponse({"error": "reference takes up to 100 letters, digits and . : _ -"}, status_code=422)
    token = partners.make_token(partner, reference) if partner else None
    if token is None:
        return JSONResponse({"error": "Send a valid partner secret as a bearer token."}, status_code=401)
    return JSONResponse({"token": token, "expires_in": partners.TOKEN_SECONDS}, headers={"Cache-Control": "no-store"})


async def run_messages(
    queue: asyncio.Queue, session: Session, send: Send, agent: Agent, sarvam: SarvamClient | None, usage: dict,
    reopen_portal, reset_portal,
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
            if not reopen:
                if turns_exhausted(usage):
                    await turn_send({"type": "error", "message": LIMIT_MESSAGE})
                    message.clear()
                    continue
                usage["turns"] += 1
                if turns_exhausted(usage):
                    # Close before handling the final turn: it can be slow or trigger a language restart.
                    await usage["listener"].stop(reason="limit")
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
                    reset_portal()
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
            except (httpx.HTTPError, TimeoutError, ValueError, OSError) as exc:
                # Speech and photo failures are named at their own boundary in turns.py. Whatever reaches
                # here came from some other step (a lookup, the form, a malformed reply): name no
                # component for it. The exception type only, never its text.
                LOG.info("turn_failed %s", type(exc).__name__)
                await turn_send({"type": "error", "message": "That didn't go through. Please try again."})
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


CLIENTS: Counter = Counter()  # Conversations now held per client address (client_key).


def client_key(socket: WebSocket) -> str | None:
    """Who is connecting, to limit how many conversations one of them holds. None when the network cannot tell: a
    private or local address is a proxy that did not say (or a machine at home), and counting everyone behind it as
    one would lock them all out."""
    try:
        address = ipaddress.ip_address(socket.client.host if socket.client else "")
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is None:  # One IPv6 customer holds a whole /64.
            return str(ipaddress.ip_network((address, 64), strict=False)) if address.is_global else None
        address = address.ipv4_mapped
    return str(address) if address.is_global else None


def make_room(state, client: str | None, partner: partners.Partner | None = None) -> bool:
    """Whether a new conversation may start. A full server, or a client or partner at its own limit, first gives up
    the one whose phone has been gone longest."""
    if partner is not None:
        if partners.spent_today(partner):
            LOG.warning("partner_day_limit %s", partner.name)
            return False
        if not partners.has_room(partner):
            return give_up_oldest(partner=partner.name)
    if client is not None and CLIENTS[client] >= limit("MAX_CONNECTIONS_PER_CLIENT", 20):
        return give_up_oldest(client)
    return state.connections < limit("MAX_CONNECTIONS", 50) or give_up_oldest()


def socket_access(socket: WebSocket) -> tuple[bool, str | None]:
    """Only negotiate the public protocol. The credential is an offer, never echoed or logged.

    Compare the canonical base64url spelling so malformed or duplicate offers fail closed, even
    alongside a correct legacy query code. TLS is still required to protect the handshake.
    """
    offered = socket.scope.get("subprotocols") or []
    selected = "udyam1" if "udyam1" in offered else None
    tokens = [p for p in offered if p.startswith("udyam-auth.")]
    if not tokens:
        return access_ok(socket.query_params.get("code")), selected
    expected = env("ACCESS_CODE")
    if not expected:
        return True, selected
    token = b"udyam-auth." + base64.urlsafe_b64encode(expected.encode()).rstrip(b"=")
    return len(tokens) == 1 and secrets.compare_digest(tokens[0].encode(), token), selected


def offered_token(socket: WebSocket, prefix: str) -> str:
    """A token the phone offers as a subprotocol, like the access code. In the URL it would sit in proxy logs."""
    offered = socket.scope.get("subprotocols") or []
    tokens = [p.removeprefix(prefix) for p in offered if p.startswith(prefix)]
    return tokens[0] if len(tokens) == 1 else ""


def resume_token(socket: WebSocket) -> str:
    """The conversation a phone asks to come back to. Whoever has this can take the conversation over."""
    return offered_token(socket, "udyam-resume.")


@app.websocket("/ws")
async def ws(socket: WebSocket):
    if not origin_ok(socket):
        LOG.warning("origin_refused: another site tried to open /ws. If it is yours, add it to ALLOWED_ORIGINS")
        await socket.close(code=4403)  # Before accept, so the handshake itself fails with 403.
        return
    allowed, subprotocol = socket_access(socket)
    await socket.accept(subprotocol=subprotocol)
    state = socket.app.state
    link, partner = LINKS.get(resume_token(socket)), None
    if link is not None and link.partner is not None:
        allowed = True  # A partner's token let this conversation in. It opens once, so it is not asked for again.
    elif partner_offer := offered_token(socket, "udyam-partner."):
        partner = partners.redeem(partner_offer)
        allowed = partner is not None
    elif partners.enabled() and not env("ACCESS_CODE"):
        allowed = False  # With partners, nobody else gets in unless there is a code to give them.
    if not allowed:
        await turn_away(socket)
        return
    if link is not None:
        # The phone is back after a drop: the conversation it had carries on here (counted once, where it began).
        # fresh=1: the phone cleared its screen for a Reset the server may never have had, so it ends that
        # conversation and starts a new one. Otherwise seen is how many messages it got.
        seen = socket.query_params.get("seen") or ""
        fresh = socket.query_params.get("fresh") == "1"
        if (fresh or (seen.isascii() and seen.isdigit())) and await link.offer(socket, None if fresh else int(seen)):
            return
        if link.left:  # Its new conversation takes the place of that one, for the same partner, once.
            partner, link.partner = link.partner, None
        elif link.partner is not None:  # Not this phone's conversation to come back to, so not its partner either.
            await turn_away(socket)
            return
    client = client_key(socket)
    if not make_room(state, client, partner):
        await socket.send_json({"type": "error", "message": "Too many people are using this right now. Try again soon."})
        await socket.close(code=4429)
        return
    state.connections += 1
    if partner is not None:
        partners.started(partner)
    if client is not None:
        CLIENTS[client] += 1
    try:
        await serve(socket, client, partner)
    finally:
        if partner is not None:
            partners.ended(partner)
        state.connections -= 1
        if client is not None:
            CLIENTS[client] -= 1
            if not CLIENTS[client]:
                del CLIENTS[client]


async def turn_away(socket: WebSocket) -> None:
    await socket.send_json({"type": "error", "message": "This link needs a valid access code."})
    await socket.close(code=4401)


async def serve(socket: WebSocket, client: str | None = None, partner: partners.Partner | None = None):
    photos = socket.app.state.sarvam is not None
    audio = "opus" if socket.query_params.get("audio") == "opus" else "mp3"
    session = Session(photos=photos, audio=audio)
    # PORTAL_MODE=browser: fills and actions also go to this session's server-side portal page.
    # "page": the official page generation results must come from (the driver bumps its own on each reset).
    portal: dict = {"driver": None, "pending": [] if portal_mode() == "browser" else None, "closed": False, "page": 0}

    destination_ready = not official_configured()
    effective_target: str | None = None
    hostname: str | None = None
    reopen_wanted = False  # Reopen form was pressed and that reopen has not started yet.
    # The official page's own results (each relayed once) are settled here as the driver reports them, never
    # through the phone's echo, which a drop can lose. One that comes while the form is not acknowledged (after
    # a drop, say) waits for that acknowledgement.
    held_results: list[dict] = []

    def settle_result(message: dict) -> None:
        if destination_ready:
            queue.put_trusted(message)
        else:
            held_results.append(message)

    # The socket can drop and the phone come back on another: the conversation talks through its link.
    link = Link(socket, lambda: {"type": "hello", "config": config()})
    link.client, link.partner = client, partner

    told: bool | None = None  # Whether the partner has heard of this submission, and as verified or not.

    def tell_partner(*, form: str, verified: bool) -> None:
        nonlocal told
        if partner is None or session.demo or (told is not None and told >= verified):
            return  # Once each, unless the server now saw for itself what the phone had only said.
        told = verified
        results.submitted(partner, form=form, verified=verified)

    async def send(event: dict) -> None:
        page = event.pop("page", None)  # Which page a result came from: for the server only.
        if event["type"] == "error":
            session.note_sent("error")
        if event["type"] == "portal_action" and event.get("action") == "review_form":
            request = secrets.token_hex(16)
            event = {**event, "request": request}
            # The phone needs the request ID before any answer can reach it.
            await link.send(event)
            if (driver := portal["driver"]) is not None:
                driver.enqueue(event)
            else:
                await link.send({"type": "review_images", "request": request,
                                 "ok": False, "reason": "manual", "sections": []})
            return
        if event["type"] in PORTAL_JOBS:
            if portal["driver"] is not None:
                portal["driver"].enqueue(event)
            elif portal["pending"] is not None:
                if isinstance(event, PortalJob):
                    event.queued = True
                portal["pending"].append(event)
        if event["type"] == "portal_mode":
            portal["mode"] = event  # Sent again when the phone comes back, so it acknowledges the form again.
        # Only from the page on screen now: anything read off a page a Reset or reopen has since replaced (the
        # driver may still be finishing it) is dropped, neither settled nor shown in the new conversation.
        if page is not None and (page[0] is not portal["driver"] or page[1] < portal["page"]):
            return
        if event["type"] == "portal_relay" and page is not None:
            data = event.get("data") or {}
            if data.get("type") == "otp_verified":
                settle_result({"type": "portal_event", "event": "otp_verified", "revision": data.get("revision")})
            elif data.get("type") == "pan_validated" and data.get("ok") is True:
                settle_result({"type": "portal_event", "event": "pan_validated", "ok": True})
        if event["type"] == "portal_relay" and (event.get("data") or {}).get("type") == "submitted":
            official = event["data"].get("official") is True
            tell_partner(form="official" if official else "practice", verified=not official)
        if (event["type"] == "portal_fill" and event.get("name") in VAULT_KINDS and portal["driver"] is not None):
            # The server types this one itself. The phone only notes that it happened, so it never gets the number.
            event = {**event, "value": masked(str(event.get("value") or ""))}
        await link.send(event)

    async def send_frame(frame: bytes) -> None:  # Browser portal screencast: binary, see browser_portal.
        await link.send_bytes(frame)

    hello = {"type": "hello", "config": config()}
    if link.token:
        hello["resume"] = link.token
    await send(hello)
    agent = socket.app.state.assistant

    def placed(name: str, ok: bool) -> None:  # The official form took this field, or the owner fills it there.
        if ok:
            session.on_screen.discard(name)
        else:
            session.on_screen.add(name)

    def fill_acked(fill_id: str, ok: bool) -> None:  # A browser-mode driver finished one fill attempt.
        session.apply_fill_ack(fill_id, ok)

    def portal_closed() -> None:
        portal["driver"] = None
        portal["closed"] = True
        session.browser_review = False
        session.filled.clear()
        session.clear_pending_fills()
        session.clear_portal_approvals()

    async def start_portal(*, reopen: bool = False) -> None:
        nonlocal effective_target, hostname, destination_ready, reopen_wanted
        started_session = session
        confirmed_on_official = started_session.official
        portal["closed"] = False
        if reopen:
            started_session.browser_review = False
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
            held_results.clear()  # They belong to the page going away.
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
            portal["page"] = getattr(driver, "generation", 0)
            driver.fill_done = fill_acked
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
        session.browser_review = driver is not None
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
                if not turns_exhausted(usage):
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
                session.clear_pending_fills()
                session.on_screen.clear()
                for name, value in confirmed_values(session):
                    await send_fill(session, send, name, value)
                if driver is not None:
                    for event in pending:
                        if event.get("type") != "portal_fill":
                            driver.enqueue(event)
            if isinstance(driver, PortalDriver) and not isinstance(driver, OfficialDriver):
                await driver.announce_submit_state()  # For the review sheet: is the form's Submit unlocked?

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

    # Per conversation, shared across Reset workers.
    usage = {"turns": 0, "limit": limit("MAX_TURNS", 300),
             "voice_s": 0.0, "voice_limit": limit("MAX_LIVE_MINUTES", 60) * 60}

    def reset_portal() -> None:
        """Both Demo and New conversation start with a fresh browser form."""
        held_results.clear()
        if portal["pending"] is not None:
            portal["pending"].clear()  # Still opening: those fills belong to the conversation just left.
        if portal["driver"] is not None:
            # The reset job carries the page generation it installs: resets the driver merges (a newer one
            # replaces one still queued) still land on the generation expected here.
            portal["page"] += 1
            portal["driver"].enqueue({"type": "portal_reset", "generation": portal["page"]})

    def worker(wait_for: asyncio.Task | None = None):
        queue = TurnQueue()

        async def run() -> None:
            if wait_for is not None:  # A form still opening finishes first: no new turn overlaps the switch.
                with suppress(Exception):
                    await asyncio.shield(wait_for)
            await run_messages(queue, session, send, agent, socket.app.state.sarvam, usage, reopen_portal,
                               reset_portal)

        return queue, asyncio.create_task(run())

    queue, task = worker()

    async def submit(message: dict) -> None:
        """A finished hands-free utterance joins the queue like a typed message, and is refused like one while
        the destination is locked."""
        if not destination_ready:
            await send({"type": "error", "message": LOCKED, "id": message["id"]})
            return
        if turns_exhausted(usage):  # Already transcribed (paid), but no doomed turn joins the queue.
            await send({"type": "error", "message": LIMIT_MESSAGE, "id": message["id"]})
            return
        try:
            queue.put_nowait(message)
        except asyncio.QueueFull:
            await send({"type": "error", "message": "Wait for the current reply and try again.", "id": message["id"]})

    def listener_for(current: Session) -> Listener:
        usage["listener"] = Listener(current, send, submit, socket.app.state.sarvam)
        return usage["listener"]

    listener = listener_for(session)

    async def phone_back() -> None:
        """The phone is on a new socket and has had what it missed. Its old mic stream is gone; a form it has to
        acknowledge (the official site always, as the phone shows no destination until it does) is shown again."""
        nonlocal destination_ready
        with suppress(Exception):
            await listener.stop(notify=False)
        driver, mode = portal["driver"], portal.get("mode")
        if mode is None or portal["pending"] is not None or reopen_wanted:
            return  # No form yet, or one opening or about to: its own mode is coming, and input stays locked.
        # The phone dropped its destination and switched its portal picture off when the socket closed, so the
        # mode always goes again: it shows the form again and acknowledges it, and a form that closed is shown
        # closed, with its Reopen button.
        if isinstance(driver, OfficialDriver):
            destination_ready = False
            listener.destination_changed()
            await send({**mode, "hostname": hostname if driver.on_origin() else None})
        else:
            await send(mode)
            if driver is None and portal["closed"]:
                await send({"type": "portal_closed"})
        if driver is not None:
            await driver.repaint()  # After the mode, which turns the picture back on: an earlier frame is dropped.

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
                    while held_results:
                        queue.put_trusted(held_results.pop(0))
                continue
            if (event == "portal_event" and message.get("event") in ("otp_verified", "pan_validated")
                    and isinstance(portal["driver"], OfficialDriver)):
                continue  # The phone's echo of a result the server already settled from the page itself.
            if (event == "portal_event" and message.get("event") == "submitted" and destination_ready
                    and portal["driver"] is None):  # The form is in the phone's iframe: only its word for it.
                tell_partner(form="practice", verified=False)
            if event == "portal_reopen":
                if portal_mode() != "browser":  # Only the browser portal closes and reopens.
                    continue
            if event == "portal_fill_ack":
                link.acknowledge(message.get("fill"))
                # The iframe portal answered one fill attempt. Handled as it arrives, never queued behind a
                # turn: it only settles that attempt in the session (stale ids are ignored there).
                if destination_ready and portal["driver"] is None and portal["pending"] is None:
                    session.apply_fill_ack(message.get("fill"), message.get("ok") is True)
                continue
            if not destination_ready and event == "live_audio":
                continue  # Not even to speech-to-text: nothing heard while locked becomes a turn.
            if not destination_ready and event not in (
                "set_lang", "demo", "portal_reopen", "reset", "test_switch", "privacy_receipt", *LIVE_EVENTS
            ):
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
            if event == "test_switch":  # Handled as it arrives: the next turn already runs with it.
                part = message.get("part")
                if not switches_enabled() or part not in TEST_PARTS or not isinstance(message.get("on"), bool):
                    await send({"type": "error", "message": "Test switches are off on this server."})
                    continue
                if message["on"]:
                    session.faults.add(part)
                else:
                    session.faults.discard(part)
                # The phone hears the switch first, so it notes hands-free was on (to restore it) before listening stops.
                await send({"type": "test_switches", **{name: name in session.faults for name in TEST_PARTS}})
                if part == "voice" and message["on"] and listener.on:
                    await listener.stop()
                continue
            if event == "privacy_receipt":  # The menu's receipt: counts only, answered as it arrives.
                await send(session.receipt())
                continue
            if event == "portal_input":  # The owner's own tap or key on the browser portal's picture.
                if portal["driver"] is not None:
                    with suppress(Exception):
                        await portal["driver"].owner_input(message)
                continue
            if event in LIVE_EVENTS:
                if event in ("live_start", "live_audio") and listening_over(usage):
                    # Paid listening is over for this connection (a Reset does not restore it); the owner's
                    # own controls below (live_stop, secure box) still work. Frames are dropped, never charged.
                    if event == "live_start":
                        await send({"type": "live_state", "on": False, "reason": "limit"})
                    continue
                if event == "live_audio":
                    usage["voice_s"] += await listener.audio(message.get("b64"), message.get("card"))
                    if listening_over(usage):
                        await listener.stop(reason="limit")
                elif event == "live_start":
                    await listener.start()
                    if turns_exhausted(usage):  # The budget ran out while connecting: close what just opened.
                        await listener.stop(reason="limit")
                elif event == "live_stop":
                    await listener.stop()
                elif event == "live_played":
                    listener.played(message.get("id"), message.get("ms"))
                elif event == "secure_open":
                    session.secure_open = True
                else:  # The owner closed the secure box without entering a value.
                    session.secure_open = False
                    if session.demo_ctl is not None:
                        session.demo_ctl.wait_secure = False
                continue
            if event == "reset":
                # Reset bypasses the queue but still consumes a turn. Always allow clearing personal data.
                if not turns_exhausted(usage):
                    usage["turns"] += 1
                await listener.stop(notify=False)
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                picked, told = session.selected_lang, None
                link.forget()  # Nothing from before the Reset is sent again.
                session = Session(photos=photos, audio=audio, official=session.official, faults=session.faults,
                                  browser_review=session.browser_review)
                if picked:  # New conversation keeps the language picked on the start screen.
                    session.lang = session.selected_lang = picked
                queue, task = worker(reopen_task)
                if reopen_wanted:  # The old queue held that reopen, and the destination stays locked for it.
                    queue.put_nowait({"type": "portal_reopen"})
                listener = listener_for(session)
                reset_portal()
                await send({"type": "reset_done"})  # The phone, which cleared its screen, now knows this one did.
            else:
                try:
                    queue.put_nowait(message)
                except BadMessage as exc:
                    await with_message_id(send, message_id(message))({"type": "error", "message": str(exc)})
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
                        if not turns_exhausted(usage):
                            listener.destination_changed()
    except WebSocketDisconnect:
        pass
    finally:
        link.finish()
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
