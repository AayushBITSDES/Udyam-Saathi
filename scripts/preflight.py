"""Pre-stage check: one command that confirms everything a live demo needs answers, before you go on stage.

    .venv/bin/python scripts/preflight.py                      # Reads .env, checks the server on localhost:3000
    docker compose exec app python scripts/preflight.py        # Inside the running container
    python scripts/preflight.py --langs kn,ta --url http://192.168.1.5:3000

It checks, in order: the keys and settings, the model (the app's own request: prompt, tools, reasoning), Sarvam's
voice in each language and speech-to-text on that audio, the hands-free speech socket, and then the running
server: its pages, its settings (started with the same keys?), and one real conversation over its WebSocket
(the browser portal's picture when PORTAL_MODE=browser, hands-free on, a reply with audio). Each check prints one
PASS, WARN or FAIL line. The exit code is 1 if any check failed, else 0. No key, access code or other secret is
ever printed: every line is scrubbed of them.

It spends a little provider credit: three model calls (one direct, and the server's warm-up and reply), two
voice calls and one speech-to-text call per language, the server's voice for its reply, and two short
hands-free sockets.
"""

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

sys.path.insert(0, str(Path(__file__).resolve().parent))  # preflight_checks and preflight_server, beside this.

import httpx  # noqa: E402

from app.agent import llm_config  # noqa: E402
from app.browser_portal import portal_mode  # noqa: E402
from app.official_portal import official_configured  # noqa: E402
from app.sarvam import SUPPORTED_LANGS, SarvamClient  # noqa: E402
from app.speech import live_enabled  # noqa: E402
from preflight_checks import (  # noqa: E402,F401  (re-exported for tests and other scripts)
    FAIL, PASS, SAMPLES, SECRETS, SKIP, WARN, CheckFailed, CheckWarning, Result, check_model, check_realtime,
    check_voice, heard_ratio, own_script_share, scrub, sounds_like_sample, short,
)
from preflight_server import (  # noqa: E402,F401
    TURN_TEXT, check_server, check_websocket, compare_config, is_local,
)

DEFAULT_LANGS = "en,hi,kn,ta"
# Variables whose value is a secret: OPENAI_API_KEY, SARVAM_API_KEY, ACCESS_CODE and the like. By the end of the
# name, so LLM_MAX_OUTPUT_TOKENS=4096 is not one (every 4096 printed would turn into ***).
SECRET_ENDINGS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CODE")

# ------------------------------------------------------------------------------------------------------------
# Settings: .env read the way `uvicorn --env-file .env` reads it (variables already set win), and every secret
# value kept so no printed line can carry one.

def load_env(path: Path) -> bool:
    """Fill os.environ from the .env file without overriding what is already set. True if the file was read."""
    if not path.is_file():
        return False
    try:
        from dotenv import dotenv_values
    except ImportError:  # uvicorn[standard] brings python-dotenv; this is only a fallback.
        values = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                name, value = line.removeprefix("export ").split("=", 1)
                values[name.strip()] = value.strip().strip("'\"")
    else:
        values = dotenv_values(path)
    for name, value in values.items():
        if value is not None and name not in os.environ:
            os.environ[name] = value
    return True


def secret_values() -> list[str]:
    secrets = {
        value.strip() for name, value in os.environ.items()
        if name.upper().endswith(SECRET_ENDINGS) and len(value.strip()) >= 4
    }
    return sorted(secrets, key=len, reverse=True)


# ------------------------------------------------------------------------------------------------------------
# Keys and settings, from the environment the server would start with.

def check_settings(env_read: bool, env_path: Path) -> list[Result]:
    source = f"read {env_path.name}" if env_read else "no .env file, using the environment"
    llm = llm_config()
    results = []
    if llm.ready:
        results.append(Result("Model key", PASS, f"{llm.provider}, model {llm.model} ({source})"))
    else:
        asked = os.getenv("LLM_PROVIDER", "").strip().lower() or "auto"
        needs = {"openai": "OPENAI_API_KEY", "sarvam": "SARVAM_API_KEY"}.get(asked, "OPENAI_API_KEY or SARVAM_API_KEY")
        results.append(Result("Model key", FAIL, f"no key for LLM_PROVIDER={asked}: set {needs} ({source})"))
    if os.getenv("SARVAM_API_KEY", "").strip():
        results.append(Result("Sarvam key", PASS, "set"))
    else:
        results.append(Result("Sarvam key", FAIL, "SARVAM_API_KEY is not set: no Sarvam voice or hands-free"))
    if not live_enabled():
        results.append(Result("Hands-free", WARN, "LIVE_MODE=0: press-to-talk only"))
    if official_configured():
        results.append(Result("Portal", WARN, "PORTAL_TARGET=official: the real government site, not the practice "
                                              "form, and Demo is off; the conversation check is skipped"))
    else:
        results.append(Result("Portal", PASS, f"practice form, {portal_mode()} mode"))
    return results


# ------------------------------------------------------------------------------------------------------------
# Running the checks and printing the report.

async def timed(name: str, run, timeout: float) -> Result:
    started = time.monotonic()
    try:
        detail = await asyncio.wait_for(run(), timeout)
    except CheckWarning as exc:
        return Result(name, WARN, str(exc), time.monotonic() - started)
    except CheckFailed as exc:
        return Result(name, FAIL, str(exc), time.monotonic() - started)
    except TimeoutError:
        return Result(name, FAIL, f"no answer in {timeout:.0f}s", time.monotonic() - started)
    except Exception as exc:  # A check must never stop the others.
        return Result(name, FAIL, f"{type(exc).__name__}: {short(exc, 120)}", time.monotonic() - started)
    return Result(name, PASS, detail, time.monotonic() - started)


def server_url(value: str) -> tuple[str, str]:
    """The server's address and the access code, from --url as typed or as the shared link (…/?code=…)."""
    value = value.strip()
    if "://" not in value:  # localhost:3000 or 192.168.1.5:3000, as people copy them.
        value = "http://" + value
    parts = urlsplit(value)
    code = (parse_qs(parts.query).get("code") or [""])[0].strip()
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", "")), code


def parse_langs(value: str) -> list[str]:
    langs = list(SUPPORTED_LANGS) if value.strip() == "all" else [
        code.strip().lower() for code in value.split(",") if code.strip()
    ]
    unknown = [code for code in langs if code not in SAMPLES]
    if unknown or not langs:
        raise argparse.ArgumentTypeError(f"languages are {', '.join(SUPPORTED_LANGS)} or all; got {value!r}")
    return list(dict.fromkeys(langs))


async def run(args, out=print) -> int:
    env_read = load_env(args.env_file)
    secrets = secret_values()
    if len(code := getattr(args, "code", "")) >= 4:  # From a pasted link: as secret as ACCESS_CODE.
        secrets = sorted({*secrets, code}, key=len, reverse=True)
    SECRETS[:] = secrets  # short() scrubs with these before it cuts a text.
    failed: list[str] = []

    def show(result: Result) -> None:
        if result.status == FAIL:
            failed.append(result.name)
        seconds = f" ({result.seconds:.1f}s)" if result.seconds >= 0.05 else ""
        out(scrub(f"{result.status:<4}  {result.name}: {result.detail}{seconds}", secrets))

    out(scrub(f"Udyam Saathi pre-stage check · server {args.url}", secrets))
    for result in check_settings(env_read, args.env_file):
        show(result)
    if llm_config().ready:
        show(await timed("Model", check_model, args.timeout))
    if sarvam_key := os.getenv("SARVAM_API_KEY", "").strip():
        async with httpx.AsyncClient(timeout=30) as http:
            sarvam = SarvamClient(sarvam_key, http)
            for lang in args.langs:
                show(await timed(f"Voice + speech-to-text ({lang})", lambda: check_voice(sarvam, lang), args.timeout))
            show(await timed("Hands-free socket", lambda: check_realtime(sarvam), args.timeout))
    if args.no_server:
        out("SKIP  Server: --no-server")
    else:
        config: dict = {}
        async with httpx.AsyncClient(timeout=10, trust_env=not is_local(args.url)) as http:
            server = await timed("Server", lambda: check_server(http, args.url, config), args.timeout)
        show(server)
        if server.status == PASS:
            show(await timed("Server settings", lambda: compare_config(config), 5))
            for result in await check_websocket(args.url, args.langs[0], turn=not args.no_turn,
                                                timeout=args.timeout, code=getattr(args, "code", "")):
                show(result)
    if failed:
        out(f"\n{len(failed)} failed: {', '.join(failed)}. Fix these before going on stage.")
        return 1
    out("\nAll checks passed. Ready for the stage.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default=None, help="the running server, or the shared link with ?code= (default http://localhost:$PORT or 3000)")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env", help="default: .env in the repo")
    parser.add_argument("--langs", type=parse_langs, default=parse_langs(DEFAULT_LANGS),
                        help=f"voices to check, comma-separated, or all (default {DEFAULT_LANGS}); the first is "
                             "also the conversation's language")
    parser.add_argument("--timeout", type=float, default=60, help="seconds each check may take (default 60)")
    parser.add_argument("--no-server", action="store_true", help="check the providers only")
    parser.add_argument("--no-turn", action="store_true", help="skip the conversation through the server")
    args = parser.parse_args(argv)
    if args.url is None:
        load_env(args.env_file)  # PORT may be set in .env.
        args.url = f"http://localhost:{os.getenv('PORT', '').strip() or 3000}"
    args.url, args.code = server_url(args.url)
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
