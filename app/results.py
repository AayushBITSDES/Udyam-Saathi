"""Tells a partner's server that its user submitted the form, in a signed message a browser cannot fake.

The message says what happened and who saw it, never what is on the form. `verified` is true only when this server saw
the submission itself, on the practice form in its own Chromium. With the form in the phone's iframe there is only
the phone's word for it, and on the official site the server cannot tell whose number it read.
"""

import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import time
from contextlib import suppress

import httpx

from .partners import Partner

LOG = logging.getLogger(__name__)
WAITS = (0, 2, 15, 60, 300)  # Seconds before each try. After the last one the result is given up.
TIMEOUT = 10
SENDING: set[asyncio.Task] = set()


def signature(secret: str, at: int, body: bytes) -> str:
    """The Udyam-Signature header: the time, and an HMAC-SHA256 over the time, a dot and the exact body."""
    signed = hmac.new(secret.encode(), f"{at}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={at},v1={signed}"


async def _deliver(partner: Partner, body: bytes) -> bool:
    # The answer is never read, and a redirect is not followed: the result goes to the partner's own address only.
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as http:
        for wait in WAITS:
            await asyncio.sleep(wait)
            headers = {"Content-Type": "application/json",
                       "Udyam-Signature": signature(partner.signing_secret, int(time.time()), body)}
            with suppress(httpx.HTTPError):
                async with http.stream("POST", partner.result_url, content=body, headers=headers) as answer:
                    if answer.is_success:
                        return True
    LOG.warning("result_undelivered partner=%s", partner.name)
    return False


def submitted(partner: Partner, *, form: str, verified: bool) -> None:
    """Sends the result in the background, so the conversation never waits for the partner's server."""
    if not partner.result_url:
        return
    body = json.dumps({
        "id": f"res_{secrets.token_urlsafe(12)}", "event": "submitted", "partner": partner.name,
        "reference": partner.reference, "form": form, "verified": verified, "at": int(time.time()),
    }, separators=(",", ":")).encode()
    task = asyncio.create_task(_deliver(partner, body))
    SENDING.add(task)
    task.add_done_callback(SENDING.discard)


async def stop() -> None:
    """The server is closing: whatever is still waiting for another try is dropped."""
    tasks = list(SENDING)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
