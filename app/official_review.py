"""Read selected official form controls without capturing any official page pixels."""

import asyncio
import base64
from contextlib import suppress
from urllib.parse import urlsplit


# Only ordinary, non-secret text controls previously filled by this driver. No matching by
# proximity during review. ASP.NET may have replaced a control, in which case skip it.
PREVIEW = {
    "business_name": "Name of enterprise", "address_city": "City", "pin": "Postal PIN",
    "bank_name": "Bank name", "ifsc": "IFSC", "investment": "Investment", "turnover": "Turnover",
}

PREVIEW_HTML = """<!doctype html><meta charset=utf-8><meta http-equiv=Content-Security-Policy
content="default-src 'none'; style-src 'unsafe-inline'"><style>
body { margin: 0; font: 16px sans-serif; color: #17223b; background: white; }
section { background: #f0f4fa; margin: 8px; padding: 12px; overflow-wrap: anywhere; }
h2 { font-size: 14px; margin: 0 0 8px; }
</style><main></main>"""


def manual_review() -> dict:
    return {"ok": False, "reason": "manual", "sections": []}


async def official_review(driver, typed) -> dict:
    loads, generation = driver.navigations, driver._review_generation

    def current():
        return (not driver.closed and driver.step == 3 and driver.dialog is None
                and loads == driver.navigations and generation == driver._review_generation
                and driver.on_acknowledged_host() and urlsplit(driver.page.url).path.lower() == driver.form)

    context = None
    try:
        async with asyncio.timeout(8):
            fields = []
            for name, title in PREVIEW.items():
                if not current():
                    return manual_review()
                expected = typed(name, driver.latest.get(name, ""))
                if not expected or len(expected) > 300 or name in driver.held:
                    continue
                box = driver.page.locator(
                    f'input[data-saathi^="{name}-"]:is([type=text], [type=number], [type=tel], :not([type]))'
                )
                if await box.count() != 1 or not await box.is_visible() or await box.input_value() != expected:
                    continue
                fields.append((name, title, expected, box))
            if not fields or not current():
                return manual_review()

            # The official page's content, overlays, scripts and styling are never captured or copied.
            # Build the preview with textContent in a fresh, network-free browser context.
            browser = driver.page.context.browser
            context = await browser.new_context(viewport={"width": 420, "height": 720}, offline=True)
            preview = await context.new_page()
            await preview.set_content(PREVIEW_HTML)
            await preview.evaluate("""(fields) => {
                for (const [name, title, value] of fields) {
                    const section = document.createElement('section');
                    section.id = name;
                    const heading = document.createElement('h2');
                    const content = document.createElement('div');
                    heading.textContent = title;
                    content.textContent = value;
                    section.append(heading, content);
                    document.querySelector('main').append(section);
                }
            }""", [(name, title, value) for name, title, value, _ in fields])
            sections = []
            for name, title, expected, box in fields:
                if not current() or await box.input_value() != expected:
                    return manual_review()
                image = await preview.locator(f"#{name}").screenshot(type="jpeg", quality=85, timeout=1500)
                if len(image) > 150_000 or not image.startswith(b"\xff\xd8\xff"):
                    return manual_review()
                sections.append({"id": name, "title": title, "mime": "image/jpeg",
                                 "image": base64.b64encode(image).decode("ascii")})
            for _, _, expected, box in fields:
                if not current() or await box.input_value() != expected:
                    return manual_review()
    except Exception:  # A disappearing control or a navigation invalidates the whole review.
        return manual_review()
    finally:
        if context is not None:
            with suppress(Exception):
                await asyncio.wait_for(context.close(), timeout=2)
    return {"ok": True, "reason": "", "sections": sections} if current() else manual_review()
