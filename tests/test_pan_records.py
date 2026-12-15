"""The practice portal's made-up PAN records: only the demo PANs are checked, and a temporary failure retries.

Real Chromium test: skipped unless Playwright and a Chromium are installed (CI installs both and fails on a skip).
"""

import asyncio
import os
from contextlib import asynccontextmanager

import pytest

SETUP = """
async ({pan, name, dob}) => {
  resetAll();
  window.__sent.length = 0;
  otpVerified = true;
  showStage(1);
  await fillField({ name: "organisation_type", value: "Proprietary" });
  await fillField({ name: "pan", value: pan });
  await fillField({ name: "pan_name", value: name });
  await fillField({ name: "pan_dob", value: dob });
  document.getElementById("pan-consent").checked = true;
  await validatePan(false);
  return window.__sent.filter(function (msg) { return msg.type === "pan_validated"; });
}
"""

RETRY = """
async ({name}) => {
  window.__sent.length = 0;
  await fillField({ name: "pan_name", value: name });
  await validatePan(false);
  return window.__sent.filter(function (msg) { return msg.type === "pan_validated"; });
}
"""


@asynccontextmanager
async def portal_page(server):
    playwright = pytest.importorskip("playwright.async_api")
    async with playwright.async_playwright() as p:
        try:
            browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
        except Exception as exc:
            pytest.skip(f"No Chromium: {type(exc).__name__}")
        # Reduced motion turns the portal's own typing and postback waits into resolved promises.
        page = await (await browser.new_context(reduced_motion="reduce")).new_page()
        page.errors = []
        page.on("pageerror", lambda exc: page.errors.append(str(exc)))
        await page.goto(f"{server}/portal/index.html")
        await page.wait_for_function("() => typeof validatePan === 'function' && typeof panRecordFailure === 'function'")
        await page.evaluate("window.__sent = []; window.udyamPortal = msg => window.__sent.push(msg)")
        try:
            yield page
        finally:
            await browser.close()


@pytest.fixture
def server(live_server):
    return live_server


def test_only_the_fictional_pan_records_are_checked(server):
    async def run():
        async with portal_page(server) as page:
            # Any other valid PAN still validates exactly as before.
            other = await page.evaluate(SETUP, {"pan": "ABCDE1234F", "name": "ANY NAME", "dob": "01/01/1990"})
            # The demo PAN's record: the brief Aadhaar name is rejected, its printed full name passes.
            wrong_name = await page.evaluate(
                SETUP, {"pan": "DEMOX0042Z", "name": "Sunita Devi", "dob": "12/08/1986"})
            right = await page.evaluate(RETRY, {"name": "Sunita  Kumari Devi."})
            wrong_dob = await page.evaluate(
                SETUP, {"pan": "DEMOX0042Z", "name": "SUNITA KUMARI DEVI", "dob": "13/08/1986"})
            # The temporary record fails once, then validates on the retry with the same details.
            temporary = await page.evaluate(
                SETUP, {"pan": "DEMOX0043T", "name": "Arjun Kumar", "dob": "05/02/1991"})
            temporary_again = await page.evaluate(RETRY, {"name": "Arjun Kumar"})
            return other, wrong_name, right, wrong_dob, temporary, temporary_again, page.errors

    other, wrong_name, right, wrong_dob, temporary, temporary_again, errors = asyncio.run(run())
    assert other == [{"type": "pan_validated", "ok": True}]
    assert wrong_name == [{"type": "pan_validated", "ok": False, "code": "name_mismatch"}]
    assert "SUNITA KUMARI DEVI" not in str(wrong_name) and "12/08/1986" not in str(wrong_name)
    assert right == [{"type": "pan_validated", "ok": True}]
    assert wrong_dob == [{"type": "pan_validated", "ok": False, "code": "dob_mismatch"}]
    assert temporary == [{"type": "pan_validated", "ok": False, "code": "temporary"}]
    assert temporary_again == [{"type": "pan_validated", "ok": True}]
    assert errors == []
