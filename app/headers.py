"""Security headers on every HTTP answer: which sites may frame the app, and what its pages may load and use."""

import base64
import hashlib
import os
import re
from pathlib import Path
from urllib.parse import parse_qs

from starlette.datastructures import MutableHeaders

from .partners import ORIGIN, frame_origins

_INLINE_SCRIPT = re.compile(r"<script>(.*?)</script>", re.DOTALL)
_HOST = re.compile(r"[A-Za-z0-9.-]+(?::\d{1,5})?|\[[0-9A-Fa-f:]+\](?::\d{1,5})?")



def embed_origins() -> list[str]:
    """EMBED_ORIGINS: the other sites that may show the app in a frame, each as scheme and host. Anything else in
    the setting is left out, so a slip in it never opens the app to more sites."""
    sites = [site.strip().lower().rstrip("/") for site in os.getenv("EMBED_ORIGINS", "").split(",")]
    return [site for site in sites if ORIGIN.fullmatch(site)]


def inline_script_hashes(web: Path) -> list[str]:
    """The pages' own inline scripts, by hash: they run, and one that got in any other way does not."""
    hashes = set()
    for page in sorted(web.rglob("*.html")):
        for script in _INLINE_SCRIPT.findall(page.read_text(encoding="utf-8")):
            digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
            hashes.add(f"'sha256-{digest}'")
    return sorted(hashes)


def content_policy(script_hashes: list[str], host: str = "", framed_by: list[str] | None = None) -> str:
    # 'self' covers this host's WebSocket in current browsers; older Safari needs it named.
    socket = f" ws://{host} wss://{host}" if _HOST.fullmatch(host) else ""
    return "; ".join([
        "default-src 'none'",
        " ".join(["script-src 'self'", *script_hashes]),
        "style-src 'self' https://fonts.googleapis.com",
        "font-src https://fonts.gstatic.com",
        "img-src 'self' data: blob:",
        "media-src 'self' data: blob:",
        f"connect-src 'self'{socket}",
        "frame-src 'self'",
        " ".join(["frame-ancestors 'self'", *(framed_by or [])]),
        "base-uri 'none'",
        "form-action 'self'",
    ])


class SecurityHeaders:
    """Plain ASGI, so it adds to an answer's headers and never touches its body or the WebSocket."""

    def __init__(self, app, web: Path):
        self.app = app
        self.script_hashes = inline_script_hashes(web)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        host = next((value.decode("latin-1") for name, value in scope["headers"] if name == b"host"), "")

        # A partner's widget asks for /?partner=its-name. Only that partner's own sites are named in the answer.
        partner = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("partner", [])[:1]

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                framed_by = embed_origins() + [site for name in partner for site in frame_origins(name)]
                headers["Content-Security-Policy"] = content_policy(self.script_hashes, host, framed_by)
                if not framed_by:  # It has no way to name other sites. Where the two disagree, some browsers obey it.
                    headers["X-Frame-Options"] = "SAMEORIGIN"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Permissions-Policy"] = "microphone=(self), camera=(self), geolocation=(), payment=(), usb=()"
                if scope.get("scheme") == "https":  # Behind a proxy, from its X-Forwarded-Proto.
                    headers["Strict-Transport-Security"] = "max-age=31536000"
            await send(message)

        await self.app(scope, receive, send_with_headers)
