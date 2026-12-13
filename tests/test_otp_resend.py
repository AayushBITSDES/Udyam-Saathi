"""Resend OTP on the practice form against its other moving parts: the Demo typing the Aadhaar code, and a
Generate pressed while a Resend is still being sent. Real Chromium only, like tests/test_otp_retry.py."""

import asyncio

from tests.test_otp_retry import chromium, open_form, relayed, server, start_aadhaar_otp, until  # noqa: F401


def sent_codes(sent):
    return [data for data in relayed(sent) if data["type"] == "otp_sent"]


def test_the_demo_stops_typing_a_code_once_the_owner_resends(server):
    """The Demo types 123456 into the Aadhaar box and presses Validate. Once the owner asks for a new code the
    box is theirs: the Demo neither finishes typing the old code nor validates it."""

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        async with chromium() as browser:
            driver = await open_form(browser, server, send)
            page = driver.page
            await page.emulate_media(reduced_motion="no-preference")  # Typed key by key, as the Demo shows it.
            # Stopped part way: the Demo's typing asks before each digit whether to go on.
            await start_aadhaar_otp(driver)
            partial = await page.evaluate("""async () => {
              const el = document.getElementById("otp");
              await typeValue(el, "123456", epoch, () => el.value.length >= 2);
              return el.value;
            }""")
            await page.evaluate("() => { document.getElementById('otp').value = ''; }")
            await page.evaluate("() => { generateOtp(true); }")  # As the Demo presses Generate; not awaited.
            await until(lambda: len(sent_codes(sent)) == 2)
            await page.click("#btn-resend-otp")
            await until(lambda: len(sent_codes(sent)) == 3)
            await page.clock.fast_forward(5000)  # Past the Demo's pauses before and after typing.
            await asyncio.sleep(0.5)
            box = await page.input_value("#otp")
            verified = [data for data in relayed(sent) if data["type"] in ("otp_verified", "otp_rejected")]
            await driver.close()
        return partial, box, verified, sent_codes(sent)[-1]

    partial, box, verified, last = asyncio.run(run())
    assert partial == "12"
    assert box == "" and verified == []
    assert {k: v for k, v in last.items() if k != "ticket"} == {"type": "otp_sent", "box": "aadhaar", "resent": True}
    assert last.get("ticket")


def test_generate_pressed_while_a_resend_is_sent_still_sends_a_code(server):
    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        async with chromium() as browser:
            driver = await open_form(browser, server, send)
            page = driver.page
            await start_aadhaar_otp(driver)
            await until(lambda: len(sent_codes(sent)) == 1)
            await page.click("#btn-resend-otp")
            await driver.action("generate_otp", demo=False)  # Before the Resend's postback is back.
            await until(lambda: len(sent_codes(sent)) == 3)
            codes = sent_codes(sent)
            await driver.close()
        return codes

    codes = asyncio.run(run())
    assert [{k: v for k, v in code.items() if k != "ticket"} for code in codes] == [
        {"type": "otp_sent", "box": "aadhaar"},
        {"type": "otp_sent", "box": "aadhaar", "resent": True},
        {"type": "otp_sent", "box": "aadhaar"},
    ]
    assert len({code.get("ticket") for code in codes}) == 3 and all(code.get("ticket") for code in codes)
