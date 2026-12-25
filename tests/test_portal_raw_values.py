"""The practice form keeps ID numbers out of the page itself: masked in the boxes, absent from the markup and from
window, and still whole where the form's own checks and the certificate need them."""

import asyncio
import os

import pytest

IDS = {"aadhaar": "234567890124", "pan": "ABCPE1234F", "bank_account": "123456789012"}
# Everything another script on the site could read off the page: the markup, attributes, and what the boxes show.
PAGE_TEXT = """() => [document.documentElement.outerHTML,
  ...[...document.querySelectorAll('input, select')].map(el => el.value)].join('\\n').replace(/\\s/g, '')"""
# And every function or value on window that would hand one over.
WINDOW_TEXT = """() => ['raw', 'kept', 'aadhaarDigits', 'panChars', 'normalize', 'submissionState', 'queue']
  .filter(name => name in window)"""


def test_id_numbers_stay_out_of_the_page(live_server):
    playwright = pytest.importorskip("playwright.async_api")

    async def run():
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            page = await browser.new_page()
            await page.goto(f"{live_server}/portal/index.html")
            for name, value in IDS.items():  # As the app fills them, in the steps not shown yet too.
                await page.evaluate("([name, value]) => window.postMessage({ type: 'fill', name, value }, location.origin)",
                                    [name, value])
            await page.wait_for_function("() => ['aadhaar', 'pan', 'bank_account'].every(isFilled) && !running")
            text, on_window = await page.evaluate(PAGE_TEXT), await page.evaluate(WINDOW_TEXT)
            shown = await page.input_value("#f-aadhaar")
            whole = await page.evaluate("[aadhaarDigits(), panChars(), raw('bank_account')]")
            await page.focus("#f-aadhaar")
            editing = await page.input_value("#f-aadhaar")  # The owner can still correct the number.
            await page.keyboard.press("End")
            await page.keyboard.press("Backspace")
            await page.keyboard.type("5")
            await page.keyboard.press("Tab")
            corrected = await page.evaluate("aadhaarDigits()")
            after = await page.evaluate(PAGE_TEXT)
            await browser.close()
            return text, on_window, shown, whole, editing, corrected, after

    text, on_window, shown, whole, editing, corrected, after = asyncio.run(run())
    assert [value for value in IDS.values() if value in text] == [] and on_window == []
    assert shown == "XXXX XXXX 0124" and whole == list(IDS.values())
    assert editing == "234567890124" and corrected == "234567890125" and "234567890125" not in after
