"""The pre-stage check's server checks: the pages the phone loads, the server's settings, and one session over
its WebSocket as the phone opens it (browser portal, hands-free, a conversation). scripts/preflight.py runs them."""

import asyncio
import base64
import ipaddress
import json
import os
import time
from contextlib import suppress
from urllib.parse import urlencode, urlsplit

import httpx
from websockets.exceptions import ConnectionClosed

from app.agent import NO_REPLY, llm_config
from app.browser_portal import portal_mode
from app.official_portal import official_configured, official_url, portal_target
from app.speech import live_enabled
from preflight_checks import FAIL, PASS, SAMPLES, SKIP, WARN, CheckFailed, CheckWarning, Result, short

# The conversation check's message in English. The server follows the language of what the owner says, so other
# languages send the start screen's welcome line in their own script (SAMPLES).
TURN_TEXT = "Hello! I want to register my small business on Udyam."
# How long the server may take to start Chromium and open the form (app/browser_portal.py: up to 30s + 45s).
PORTAL_WAIT = 80
# How long hands-free must stay open through the server before the check stops it.
HANDS_FREE_WAIT = 2.0


def turn_text(lang: str) -> str:
    return TURN_TEXT if lang == "en" else SAMPLES[lang]


def is_local(url: str) -> bool:
    """This machine or the local network (a LAN or Tailscale address, a bare or .local name): reached directly,
    never through an HTTP(S)_PROXY."""
    host = urlsplit(url).hostname or ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith(".local")
    return (address.is_private or address.is_loopback or address.is_link_local or address.is_unspecified
            or address in ipaddress.ip_network("100.64.0.0/10"))


async def check_server(http: httpx.AsyncClient, url: str, config: dict) -> str:
    """The pages the phone loads, and the server's settings (into config)."""
    try:
        response = await http.get(f"{url}/api/config")
    except httpx.HTTPError:
        raise CheckFailed(f"nothing answers at {url}: start it with `.venv/bin/uvicorn app.main:app --port 3000 --env-file .env`") from None
    if response.status_code != 200:
        raise CheckFailed(f"/api/config answered HTTP {response.status_code}")
    config.update(response.json())
    for path, what in (("/", "the app page"), ("/portal/index.html", "the practice form"),
                       ("/api/portal/data", "the form's lists")):
        page = await http.get(f"{url}{path}")
        if page.status_code != 200:
            raise CheckFailed(f"{what} ({path}) answered HTTP {page.status_code}")
    return "app page, practice form and its lists load"


async def compare_config(config: dict) -> str:
    """The server must have the keys this check has, and the same model. Only whether a key is set can be compared:
    a changed key value shows in the conversation check."""
    llm = llm_config()
    problems = []
    if llm.ready and not config.get("llm"):
        problems.append("it has no model key")
    if os.getenv("SARVAM_API_KEY", "").strip() and not config.get("sarvam"):
        problems.append("it has no Sarvam key")
    if live_enabled() and os.getenv("SARVAM_API_KEY", "").strip() and not config.get("live"):
        problems.append("hands-free is off")
    # Browser mode set here but not on the server would skip the Chromium check, so that fails. The other way round
    # only warns: PORTAL_MODE=browser uvicorn sets browser mode in the server's own
    # environment over an .env that says iframe, and the checks below follow the server. The target must match both
    # ways: a server still on the real government site after .env went back to practice is the risky one.
    server_portal, server_official = config.get("portal"), bool(config.get("official"))
    portal_note = ""
    if server_portal != portal_mode():
        mismatch = f"the portal runs in {server_portal!r} mode (here {portal_mode()!r})"
        if portal_mode() == "browser":
            problems.append(mismatch)
        else:
            portal_note = f"{mismatch}: the server's own environment sets that, as PORTAL_MODE=browser uvicorn does, " \
                "or it was not restarted after .env changed"
    # With the server in browser mode, PORTAL_TARGET=official here asks for the real form even over PORTAL_MODE=iframe.
    wants_official = portal_target() == "official" and "browser" in (portal_mode(), server_portal)
    if wants_official and not server_official:
        problems.append("it fills the practice form (here the official site)")
    if server_official and portal_target() != "official":
        problems.append("it fills the official site (here PORTAL_TARGET is practice)")
    official_note = f"it fills the official site at {urlsplit(official_url()).hostname}, and Demo is off"
    if problems:
        notes = [note for note in (portal_note, official_note if server_official else "") if note]
        raise CheckFailed("the server is not running with these settings: " + ", ".join(problems)
                          + ". Restart it after editing .env" + "".join(f". Also, {note}" for note in notes))
    differs = [
        f"{name} {config.get(key)!r} (here {mine!r})"
        for name, key, mine in (("provider", "provider", llm.provider), ("model", "model", llm.model))
        if config.get(key) != mine
    ]
    warnings = ["the server runs with " + ", ".join(differs) + ". Restart it after editing .env"] if differs else []
    if portal_note:
        warnings.append(f"{portal_note}. The checks below follow the server")
    if server_official:  # Always said, so a mode warning cannot hide that the real form is what gets typed into.
        warnings.append(official_note)
    if warnings and (differs or portal_note):
        raise CheckWarning(". Also, ".join(warnings))
    return f"model {config.get('model')}, Sarvam {'on' if config.get('sarvam') else 'off'}, " \
           f"hands-free {'on' if config.get('live') else 'off'}, portal {config.get('portal')}" \
           + (", the official site (Demo off)" if server_official else "")


def access_code() -> str:
    """The code the phone's link carries (?code=), when the server is gated by one."""
    return os.getenv("ACCESS_CODE", "").strip()


class Conversation:
    """One WebSocket session, as the phone opens it."""

    def __init__(self, socket):
        self.socket = socket

    async def next(self, timeout: float):
        return await asyncio.wait_for(self.socket.recv(), timeout)

    async def wait_for(self, want, timeout: float, *, binary: bool = False, what: str = ""):
        """The first JSON message for which want(message) is true (or a binary frame, if binary). Errors raise.
        Past the timeout: CheckFailed naming what was awaited, or TimeoutError if what is empty."""
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            try:
                raw = await self.next(left)
            except TimeoutError:
                break
            if isinstance(raw, bytes):
                if binary:
                    return raw
                continue
            message = json.loads(raw)
            if message.get("type") == "error":
                raise CheckFailed(f"the server sent an error: {short(message.get('message', ''), 120)}")
            if want(message):
                return message
        if what:
            raise CheckFailed(f"no {what} from the server in {timeout:.0f}s")
        raise TimeoutError

    async def send(self, message: dict) -> None:
        await self.socket.send(json.dumps(message))


async def check_websocket(url: str, lang: str, *, turn: bool, timeout: float, code: str | None = None) -> list[Result]:
    """code: the access code from the pasted link, if it had one; else ACCESS_CODE."""
    from websockets.asyncio.client import connect

    query = {"audio": "opus"}
    if code := (code if code else access_code()):
        query["code"] = code
    ws_url = url.replace("http", "ws", 1) + "/ws?" + urlencode(query)
    results: list[Result] = []

    async def step(name: str, run, limit: float = timeout) -> bool:
        started = time.monotonic()
        try:
            detail = await asyncio.wait_for(run(), limit)
        except CheckWarning as exc:
            results.append(Result(name, WARN, str(exc), time.monotonic() - started))
        except CheckFailed as exc:
            results.append(Result(name, FAIL, str(exc), time.monotonic() - started))
            return False
        except TimeoutError:
            results.append(Result(name, FAIL, f"no answer in {limit:.0f}s", time.monotonic() - started))
            return False
        except ConnectionClosed:
            results.append(Result(name, FAIL, "the server closed the connection", time.monotonic() - started))
            return False
        except Exception as exc:  # One step's surprise must not hide the others' results.
            results.append(Result(name, FAIL, f"{type(exc).__name__}: {short(exc, 120)}",
                                  time.monotonic() - started))
            return False
        else:
            results.append(Result(name, PASS, detail, time.monotonic() - started))
        return True

    try:
        socket = await connect(ws_url, proxy=None if is_local(url) else True, open_timeout=10, max_size=2**23)
    except Exception as exc:
        return [Result("WebSocket", FAIL, f"could not connect: {type(exc).__name__}")]
    chat = Conversation(socket)
    try:
        config: dict = {}

        async def hello():
            nonlocal config
            message = await chat.wait_for(lambda m: m.get("type") == "hello", 10, what="hello")
            config = message.get("config") or {}
            return "connected" + (" with the access code" if code else "")

        if not await step("WebSocket", hello):
            return results

        if config.get("portal") == "browser":
            async def browser_portal():
                mode = await chat.wait_for(lambda m: m.get("type") == "portal_mode", PORTAL_WAIT,
                                           what="word on the browser portal")
                if mode.get("mode") != "browser":
                    raise CheckFailed("Chromium did not start on the server, or all PORTAL_MAX_SESSIONS browser "
                                      "sessions are in use: sessions fall back to the in-page form")
                if mode.get("window"):
                    return "Chromium opened the form in its own window"
                frame = await chat.wait_for(lambda m: False, 30, binary=True, what="picture of the form")
                width, height = int.from_bytes(frame[:4], "big"), int.from_bytes(frame[4:8], "big")
                if not (width > 0 and height > 0 and frame[12:14] == b"\xff\xd8"):
                    raise CheckFailed("the portal's first picture is not a JPEG")
                return f"Chromium is showing the form ({width}x{height})"

            await step("Browser portal", browser_portal, max(timeout, PORTAL_WAIT + 35))

        if config.get("live"):
            async def hands_free():
                await chat.send({"type": "live_start"})
                state = await chat.wait_for(lambda m: m.get("type") == "live_state", 15, what="hands-free answer")
                if not state.get("on"):
                    raise CheckFailed(f"the server could not open hands-free ({state.get('reason', 'no reason')})")
                with suppress(TimeoutError):  # Sarvam can accept the socket, then close it on a bad key.
                    ended = await chat.wait_for(lambda m: m.get("type") == "live_state", HANDS_FREE_WAIT)
                    if not ended.get("on"):
                        raise CheckFailed(f"hands-free opened, then stopped ({ended.get('reason', 'no reason')})")
                await chat.send({"type": "live_stop"})
                stopped = await chat.wait_for(lambda m: m.get("type") == "live_state" and not m.get("on"), 5,
                                              what="answer to stopping hands-free")
                if stopped.get("reason") != "stopped":  # Sarvam dropped it before the stop: "ended".
                    raise CheckFailed(f"hands-free opened, then stopped ({stopped.get('reason', 'no reason')})")
                return "the server's speech socket opened"

            await step("Server hands-free", hands_free)

        if not turn:
            results.append(Result("Server conversation", SKIP, "--no-turn"))
        elif not config.get("llm"):
            results.append(Result("Server conversation", FAIL, "the server has no model key"))
        elif config.get("official"):
            results.append(Result("Server conversation", SKIP, "PORTAL_TARGET=official"))
        else:
            async def conversation():
                await chat.send({"type": "set_lang", "lang": lang})
                started = time.monotonic()
                await chat.send({"type": "user_text", "text": turn_text(lang), "id": "preflight"})
                reply, replied_in, chunks, first_audio = "", "", 0, None
                while True:
                    message = await chat.wait_for(lambda m: True, timeout, what="reply")
                    kind = message.get("type")
                    if kind == "assistant":
                        reply += " " + (message.get("text") or "")
                        replied_in = message.get("lang") or replied_in
                    elif kind == "audio_chunk":
                        chunks += 1
                        first_audio = first_audio or time.monotonic() - started
                        if not base64.b64decode(message.get("b64") or ""):
                            raise CheckFailed("a reply audio clip was empty")
                    elif kind == "thinking" and message.get("on") is False:
                        break
                # A turn that fails ends with thinking off and only then the error (app/main.py run_messages):
                # wait_for raises CheckFailed with the server's own message if one comes.
                with suppress(TimeoutError):
                    await chat.wait_for(lambda m: False, 1.5)
                if not reply.strip():
                    raise CheckFailed("the server's reply had no text")
                if any(line in reply for line in NO_REPLY.values()):  # Agent._run's line for a model with no answer.
                    raise CheckFailed("the server's model gave no answer: the app said it couldn't finish the reply")
                if config.get("sarvam") and not chunks:
                    raise CheckFailed("the reply came with no Sarvam audio")
                audio = f", first audio {first_audio:.1f}s" if first_audio else ""
                detail = f'replied in {replied_in} in {time.monotonic() - started:.1f}s{audio}: "{short(reply, 40)}"'
                if replied_in != lang:  # Then the voice the owner hears in lang was not checked.
                    raise CheckWarning(f"{detail}, not in {lang}")
                return detail

            await step("Server conversation", conversation, timeout + 5)  # Its own waits name what never came.
    finally:
        with suppress(Exception):
            await socket.close()
    return results

