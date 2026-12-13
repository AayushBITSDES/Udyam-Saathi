"""Private screenshots of the practice portal. Never edit the form to redact it.

Playwright applies opaque masks for each screenshot. This avoids racing the owner's
edits or leaving dummy values in live controls if a review is cancelled or interrupted.
"""

import asyncio
import base64
import logging
from collections.abc import Callable
from urllib.parse import urlsplit

LOG = logging.getLogger(__name__)

SECTIONS = (
    ("aadhaar", "Aadhaar Verification", "#sec-aadhaar"),
    ("pan", "PAN Verification", "#sec-pan"),
    ("money", "Investment and turnover", "#sec-money"),
    ("basic", "Basic details", "#sec-basic"),
    ("address", "Official address", "#sec-address"),
    ("plant", "Plant / unit", "#sec-plant"),
    ("other", "Bank, activity and workers", "#sec-other"),
)
SENSITIVE = ("#f-aadhaar", "#f-pan", "#f-bank_account", "#otp", "#final-otp")
MAX_IMAGE_BYTES = 600_000


def unavailable(reason="manual") -> dict:
    return {"ok": False, "reason": reason, "sections": []}


async def capture_review(page, stale: Callable[[], bool]) -> dict:
    """Only return a complete review of the same practice page and form generation."""
    url = page.url
    if urlsplit(url).path != "/portal/index.html" or page.is_closed():
        return unavailable()
    sections = []
    try:
        async with asyncio.timeout(15):
            await page.wait_for_function("() => !running && queue.length === 0", timeout=10000)
            # All five controls exist even when their sections are hidden. Refuse a changed template.
            masks = [page.locator(selector) for selector in SENSITIVE]
            for box in masks:
                if await box.count() != 1:
                    return unavailable("masked")
            masks.append(page.locator('input[type="password"]'))
            for section_id, title, selector in SECTIONS:
                if stale() or page.url != url:
                    return unavailable("changed")
                if not await page.is_visible(selector):
                    continue
                shot = await page.locator(selector).screenshot(
                    type="jpeg", quality=85, mask=masks, mask_color="#334155", timeout=3000,
                )
                if len(shot) > MAX_IMAGE_BYTES or not shot.startswith(b"\xff\xd8\xff"):
                    return unavailable()
                sections.append({"id": section_id, "title": title, "mime": "image/jpeg",
                                 "image": base64.b64encode(shot).decode("ascii")})
    except Exception as exc:
        LOG.info("review_capture_failed %s", type(exc).__name__)
        return unavailable()
    if stale() or page.url != url:
        return unavailable("changed")
    return {"ok": True, "reason": "", "sections": sections} if sections else unavailable()
