"""Resend OTP on the practice form against its other moving parts: the Demo typing the Aadhaar code, and a
Generate pressed while a Resend is still being sent. Real Chromium only, like tests/test_otp_retry.py."""

import asyncio

from tests.test_browser_portal_chromium import PAN_FIELDS, REST, centre, tap
from tests.test_otp_retry import RIGHT, chromium, open_form, relayed, server, start_aadhaar_otp, until  # noqa: F401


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


def test_browser_mode_otp_rejects_stale_and_missing_tickets_on_both_challenges(server):
    """In practice browser mode, `PortalDriver.owner_input` routes through `placeOtp` with the active ticket:
    after Resend rotates either the Aadhaar or final challenge, a stale or missing ticket relays `otp_unplaced`
    and never verifies Aadhaar or issues the certificate, while the fresh ticket succeeds."""

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        def unplaced():
            return [data for data in relayed(sent) if data["type"] == "otp_unplaced"]

        async with chromium() as browser:
            driver = await open_form(browser, server, send)
            page = driver.page
            # 1. Aadhaar OTP: rotate challenge via Resend, then try stale & missing tickets.
            await start_aadhaar_otp(driver)
            stale_aadhaar = sent_codes(sent)[-1]["ticket"]
            await driver.owner_input({"kind": "otp_resend", "box": "aadhaar"})
            await until(lambda: len(sent_codes(sent)) == 2)
            fresh_aadhaar = sent_codes(sent)[-1]["ticket"]
            assert fresh_aadhaar != stale_aadhaar

            await driver.owner_input({"kind": "otp", "box": "aadhaar", "ticket": stale_aadhaar, "value": RIGHT})
            await until(lambda: len(unplaced()) == 1)
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "value": RIGHT})  # Missing ticket.
            await until(lambda: len(unplaced()) == 2)
            await asyncio.sleep(0.5)  # Past postback wait: still not verified.
            verified_on_stale = await page.is_visible("#aadhaar-ok")
            verified_events_on_stale = [d for d in relayed(sent) if d["type"] == "otp_verified"]

            # Fresh Aadhaar ticket succeeds.
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "ticket": fresh_aadhaar, "value": RIGHT})
            await page.wait_for_selector("#sec-pan:not([hidden])")

            # 2. Complete form to final OTP, rotate via Resend, then try stale & missing tickets.
            for name, value in PAN_FIELDS:
                await driver.fill(name, value)
            await driver.action("validate_pan", demo=False)
            await page.wait_for_selector("#sec-rest:not([hidden])")
            for name, value in REST:
                await driver.fill(name, value)
            await driver.action("add_plant", demo=False)
            await page.wait_for_function("() => !document.getElementById('btn-submit').disabled", timeout=60000)
            await tap(driver, page, "#btn-submit")
            await page.wait_for_selector("#confirm:not([hidden])")
            await driver.owner_input({"kind": "click", **await centre(page, "#confirm-ok")})
            await page.wait_for_function("() => document.getElementById('confirm-text').textContent.includes('final OTP')")
            await driver.owner_input({"kind": "click", **await centre(page, "#confirm-ok")})
            await page.wait_for_selector("#final-otp-box:not([hidden])")
            await until(lambda: len(sent_codes(sent)) == 3)
            stale_final = sent_codes(sent)[-1]["ticket"]

            await driver.owner_input({"kind": "otp_resend", "box": "final"})
            await until(lambda: len(sent_codes(sent)) == 4)
            fresh_final = sent_codes(sent)[-1]["ticket"]
            assert fresh_final != stale_final

            await driver.owner_input({"kind": "otp", "box": "final", "ticket": stale_final, "value": RIGHT})
            await until(lambda: len(unplaced()) == 3)
            await driver.owner_input({"kind": "otp", "box": "final", "value": RIGHT})  # Missing ticket.
            await until(lambda: len(unplaced()) == 4)
            await asyncio.sleep(0.5)  # Past postback wait: certificate still not issued.
            cert_on_stale = await page.is_visible("#certificate")
            submitted_on_stale = [d for d in relayed(sent) if d["type"] == "submitted"]

            # Fresh final ticket succeeds and issues the certificate.
            await driver.owner_input({"kind": "otp", "box": "final", "ticket": fresh_final, "value": RIGHT})
            await page.wait_for_selector("#certificate:not([hidden])")
            await until(lambda: any(d["type"] == "submitted" for d in relayed(sent)))
            await driver.close()
        return verified_on_stale, verified_events_on_stale, cert_on_stale, submitted_on_stale, len(unplaced())

    verified_on_stale, verified_events_on_stale, cert_on_stale, submitted_on_stale, unplaced_count = asyncio.run(run())
    assert verified_on_stale is False and verified_events_on_stale == []
    assert cert_on_stale is False and submitted_on_stale == []
    assert unplaced_count == 4
