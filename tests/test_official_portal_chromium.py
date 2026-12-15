"""PORTAL_TARGET=official against a real Chromium and tests/fixtures/official.html, a stand-in with the official
IDs and markup. Skipped unless Python Playwright and a Chromium are installed (CI installs both)."""

import asyncio
import functools
import os
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from app.official_portal import CONTROLS, LOCATE_JS, OfficialDriver

FIXTURES = Path(__file__).parent / "fixtures"


# ------------------------------------------------------------------------------------------------------------
# Against a real Chromium and the stand-in form.

class FixtureHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        return None

    def do_GET(self):  # noqa: N802 (http.server's name)
        if self.path == "/elsewhere":  # A redirect to another host, which route checks never see.
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/official.html")
            self.end_headers()
            return
        path = FIXTURES / self.path.lstrip("/").split("?")[0]
        if not path.is_file():
            self.send_error(404)
            return
        self.serve(path)

    def do_POST(self):  # noqa: N802 (http.server's name)
        """The form's Submit postback, answered the way ASP.NET's Response.Redirect does: on to the next page."""
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path.split("?")[0] != "/official.html":
            self.send_error(404)
            return
        self.send_response(302)
        self.send_header("Location", "processing.html")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def serve(self, path):
        body = path.read_bytes().replace(b"__PORT__", str(self.server.server_port).encode())
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if path.suffix == ".html" else "text/javascript")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def official_form(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(FixtureHandler, directory=str(FIXTURES)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("PORTAL_OFFICIAL_URL", f"http://127.0.0.1:{server.server_port}/official.html")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.delenv("HTTP_PROXY", raising=False)
    yield
    server.shutdown()


def test_real_chromium_acknowledges_an_official_fill_only_when_the_form_takes_it(official_form):
    """F008: a fill for a step the form has not reached stays merely sent (no acknowledgement, no
    on-screen report) while held, and is acknowledged when the step arrives and the form takes it;
    fills the form takes at once are acknowledged then. No acknowledgement carries a value."""
    playwright = pytest.importorskip("playwright.async_api")
    P = "#ctl00_ContentPlaceHolder1_"

    async def run():
        acks, report = [], []

        async def send(_event):
            return None

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await OfficialDriver.open(browser, "", send)
            driver.fill_done = lambda fill_id, ok: acks.append((fill_id, ok))
            driver.report = lambda name, ok: report.append((name, ok))
            driver.acknowledged = True
            page = driver.page

            async def fill(name, value, fill_id, revision=None):
                driver.enqueue({"type": "portal_fill", "name": name, "value": value,
                                "revision": revision, "fill": fill_id})
                await driver.jobs.join()

            await fill("aadhaar", "2345 6789 0124", "a-1", "number-v1")
            await fill("name", "Sunita Devi", "n-1", "name-v1")
            await fill("organisation_type", "Proprietary", "o-1")  # Step 2 only: held, unacknowledged.
            assert acks == [("a-1", True), ("n-1", True)]
            assert ("organisation_type", True) not in report and ("organisation_type", False) not in report
            await tap(driver, P + "chkDecarationA")
            await tap(driver, P + "btnValidateAadhaar")
            await driver.owner_input({"kind": "otp", "box": "aadhaar", "value": "123456"})
            await until(lambda: ("o-1", True) in acks)
            await driver.close()
            await browser.close()
        return acks

    assert asyncio.run(run()) == [("a-1", True), ("n-1", True), ("o-1", True)]


async def tap(driver, selector, wait=True):
    """The owner's tap on the picture, at the control's centre."""
    page = driver.page
    await page.locator(selector).scroll_into_view_if_needed()
    box = await page.locator(selector).bounding_box()
    await driver.owner_input({"kind": "click", "x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2})
    if wait:
        await driver.inputs.join()


async def until(check, timeout=5.0):
    for _ in range(int(timeout / 0.1)):
        result = check()
        if asyncio.iscoroutine(result):
            result = await result
        if result:
            return
        await asyncio.sleep(0.1)
    raise AssertionError("timed out")


def test_real_chromium_fills_the_official_form_and_leaves_every_button_to_the_owner(official_form, monkeypatch):
    playwright = pytest.importorskip("playwright.async_api")
    P = "#ctl00_ContentPlaceHolder1_"

    async def run():
        sent, report = [], []

        async def send(event):
            sent.append(event)

        relayed = lambda: [e["data"]["type"] for e in sent if e["type"] == "portal_relay"]  # noqa: E731
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await OfficialDriver.open(browser, "", send)

            async def fill(name, value, revision=None):  # Through the driver's queue, the way the server sends fills.
                driver.enqueue({"type": "portal_fill", "name": name, "value": value, "revision": revision})
                await driver.jobs.join()

            driver.report = lambda name, ok: report.append((name, ok))
            driver.acknowledged = True
            page = driver.page
            value = page.input_value
            assert await page.evaluate("window.tracked === undefined")  # Other hosts are blocked.

            await fill("aadhaar", "2345 6789 0124", "number-v1")
            await fill("name", "Sunita Devi", "name-v1")
            await fill("organisation_type", "Proprietary")  # Not shown yet: held, not reported.
            assert await value(P + "txtadharno") == "234567890124"
            assert await value(P + "txtownername") == "Sunita Devi"
            assert report == [("aadhaar", True), ("name", True)]

            driver.enqueue({"type": "portal_action", "action": "generate_otp"})
            await driver.jobs.join()  # Brought into view, never pressed.
            await asyncio.sleep(0.3)
            assert await page.is_hidden(P + "otpBlock")
            await tap(driver, P + "chkDecarationA")
            await tap(driver, P + "btnValidateAadhaar")
            await until(lambda: "otp_sent" in relayed())
            await fill("aadhaar", "345678901235", "number-v2")  # The old challenge is already outstanding.
            await tap(driver, P + "txtOtp1")
            await driver.owner_input({"kind": "text", "text": "123456"})
            await driver.inputs.join()
            await tap(driver, P + "btnValidate")
            await until(lambda: "otp_verified" in relayed())
            result = next(e["data"] for e in sent if e.get("data", {}).get("type") == "otp_verified")
            assert result["revision"] == {"aadhaar": "number-v1", "name": "name-v1"}
            await fill("aadhaar", "456789012346")
            assert await value(P + "txtadharno") == "345678901235"
            # The held type of organisation goes in by itself, and its postback redraws the PAN block.
            await until(lambda: _is(value(P + "ddlTypeofOrg"), "1"))
            await fill("pan", "abcde1234f")
            await fill("pan_name", "SUNITA DEVI")  # No known ID: found by its label.
            await fill("pan_dob", "12/08/1986")  # A read-only calendar box.
            assert await value(P + "txtPan") == "ABCDE1234F"
            assert await value(P + "txtPanName") == "SUNITA DEVI"
            assert await value(P + "txtdob") == "12/08/1986"
            await fill("business_name", "Sunita Catering")  # After PAN: held.

            await tap(driver, P + "chkDecarationP")
            await tap(driver, P + "btnValidatePan")
            await until(lambda: "pan_validated" in relayed())
            await until(lambda: _is(value(P + "txtEnterprisename"), "Sunita Catering"))
            await fill("gstin", "Exempted")
            await fill("social_category", "OBC")
            await fill("investment", "5,00,000")
            await fill("email", "s@example.com")  # No such box here: the owner fills it.
            await fill("nic_code", "56210 Event catering")
            # Its label is there but its box is not, and the row it shares with IFSC starts with its label.
            await fill("bank_account", "1234567890")
            assert await value(P + "txtifsc") == ""
            await fill("ifsc", "sbin0001624")
            assert await value(P + "txtifsc") == "SBIN0001624"
            assert ("bank_account", False) in report
            assert await page.is_checked(P + "rblWhetherGstn_2")
            assert await page.is_checked("#cat3")
            assert await value(P + "txtDepCost") == "500000"
            assert ("email", False) in report and ("nic_code", False) in report
            assert not any(name in ("organisation_type", "business_name") and not ok for name, ok in report)
            assert not await page.is_checked(P + "chkDecaration")  # Declarations are the owner's.

            # No official-site pixels may be captured, including overlays that overlap verified fields.
            captures = []
            original = playwright.Locator.screenshot

            async def screenshot(locator, **kwargs):
                captures.append(locator.page)
                return await original(locator, **kwargs)

            monkeypatch.setattr(playwright.Locator, "screenshot", screenshot)
            await page.evaluate("""() => {
                const overlay = document.createElement('div');
                overlay.style = 'position: fixed; inset: 0; visibility: visible !important; background: red; '
                    + 'pointer-events: none; z-index: 99999;';
                overlay.textContent = 'Fictional sensitive notice';
                document.body.append(overlay);
            }""")
            await driver.apply({"type": "portal_action", "action": "review_form", "request": "review-1"})
            review = sent[-1]
            assert review["type"] == "review_images" and review["ok"] and review["request"] == "review-1"
            assert captures and all(p.context is not page.context for p in captures)
            assert {s["id"] for s in review["sections"]} == {"business_name", "investment", "ifsc"}
            assert all(s["image"].startswith("/9j/") for s in review["sections"])
            assert await value(P + "txtPan") == "ABCDE1234F"
            assert not await page.is_checked(P + "chkDecaration")
            driver.acknowledged = False
            await driver.action("review_form", False)
            assert not sent[-1]["sections"]
            driver.acknowledged = True

            # A number in the form's own text (an "already registered" notice, say) is not a submission.
            await page.evaluate("n => { document.getElementById(n).textContent = 'Already registered: "
                                "UDYAM-MH-21-0099999'; }", P[1:] + "lblmsg")
            await asyncio.sleep(2.5)  # The watcher reads the page every second.
            assert "submitted" not in relayed()
            with pytest.raises(PermissionError):
                await driver.click(P + "btnsubmit")
            # The site asks "are you sure?": the question goes to the owner.
            await tap(driver, P + "btnsubmit", wait=False)
            await until(lambda: "dialog" in relayed())
            dialog = next(e["data"] for e in sent if e["type"] == "portal_relay" and e["data"]["type"] == "dialog")
            assert dialog == {"type": "dialog", "kind": "confirm", "text": "Are you sure you want to submit?"}
            await driver.owner_input({"kind": "dialog", "ok": True})
            await until(lambda: "submitted" in relayed())
            await driver.close()
            await browser.close()
        return sent

    sent = asyncio.run(run())
    data = [event["data"] for event in sent if event["type"] == "portal_relay"]
    assert [d["type"] for d in data] == ["otp_sent", "otp_verified", "pan_validated", "dialog", "submitted"]
    assert data[-1]["urn"] == "UDYAM-MH-21-0012345"


async def _is(pending, expected):
    return await pending == expected


def test_real_chromium_a_udyam_number_off_the_form_is_a_submission_only_after_the_owners_submit(official_form):
    """Past PAN validation, a same-origin verification page shows a Udyam number, opened from the header and again
    after the owner declined "are you sure?", and other pages show new numbers after the site refused Submit with an
    inline message or an alert: none is announced. The receipt the site's answer to the owner's Submit leads to,
    through a processing page, is."""
    playwright = pytest.importorskip("playwright.async_api")
    P = "#ctl00_ContentPlaceHolder1_"

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        relayed = lambda: [e["data"]["type"] for e in sent if e["type"] == "portal_relay"]  # noqa: E731
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await OfficialDriver.open(browser, "", send)
            driver.acknowledged, driver.step = True, 3  # Past PAN validation.
            page = driver.page

            await tap(driver, "#verifyLink")  # The owner opens the verification page from the header.
            await page.wait_for_url("**/verify.html")
            await asyncio.sleep(2.5)  # The watcher reads the page every second.
            dialogs = lambda: relayed().count("dialog")  # noqa: E731

            async def submit(ok):  # Back on the form, the owner taps Submit and answers "are you sure?".
                await page.goto(page.url.rsplit("/", 1)[0] + "/official.html")
                driver.acknowledged = True  # The phone acknowledges the form again.
                await page.evaluate("p => { document.getElementById(p + 'restBlock').hidden = false; }", P[1:])
                before = dialogs()
                await tap(driver, P + "btnsubmit", wait=False)
                await until(lambda: dialogs() > before)
                await driver.owner_input({"kind": "dialog", "ok": ok})

            await submit(False)  # Declined; then the site moves to the verification page by itself.
            await page.evaluate("() => { location.href = 'verify.html'; }")
            await page.wait_for_url("**/verify.html")
            await asyncio.sleep(2.5)
            assert "submitted" not in relayed()

            # The site refuses Submit with an inline message (no dialog, no postback), then moves to a page with a
            # number never seen.
            await page.goto(page.url.rsplit("/", 1)[0] + "/official.html")
            driver.acknowledged = True
            await page.evaluate("p => { window.inlineRefuse = true; "
                                "document.getElementById(p + 'restBlock').hidden = false; }", P[1:])
            await tap(driver, P + "btnsubmit", wait=False)
            await page.wait_for_function("p => document.getElementById(p + 'lblmsg').textContent !== ''", arg=P[1:])
            await page.evaluate("() => { location.href = 'notice.html'; }")
            await page.wait_for_url("**/notice.html")
            await asyncio.sleep(2.5)
            assert "submitted" not in relayed()

            # The site refuses Submit with an alert the owner OKs, then moves to a page with a number never seen.
            await page.goto(page.url.rsplit("/", 1)[0] + "/official.html")
            driver.acknowledged = True
            await page.evaluate("p => { window.refuse = true; "
                                "document.getElementById(p + 'restBlock').hidden = false; }", P[1:])
            before = dialogs()
            await tap(driver, P + "btnsubmit", wait=False)
            await until(lambda: dialogs() > before)
            await driver.owner_input({"kind": "dialog", "ok": True})
            await page.evaluate("() => { location.href = 'other.html'; }")
            await page.wait_for_url("**/other.html")
            await asyncio.sleep(2.5)
            assert "submitted" not in relayed()

            await submit(True)  # Through the processing page to the receipt.
            await page.wait_for_url("**/processing.html")
            await until(lambda: "submitted" in relayed())
            await driver.close()
            await browser.close()
        return sent

    sent = asyncio.run(run())
    submitted = [e["data"] for e in sent if e["type"] == "portal_relay" and e["data"]["type"] == "submitted"]
    assert submitted == [{"type": "submitted", "official": True, "urn": "UDYAM-MH-21-0012345"}]


@pytest.mark.parametrize("corrected", [False, True])
def test_real_chromium_a_retry_after_a_refused_press_counts_only_for_unchanged_details(official_form, corrected):
    playwright = pytest.importorskip("playwright.async_api")
    P = "#ctl00_ContentPlaceHolder1_"

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        relayed = lambda: [e["data"]["type"] for e in sent if e["type"] == "portal_relay"]  # noqa: E731
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await OfficialDriver.open(browser, "", send)
            driver.acknowledged = True  # The phone acknowledged the official form.

            async def fill(name, value, revision):
                driver.enqueue({"type": "portal_fill", "name": name, "value": value, "revision": revision})
                await driver.jobs.join()

            await fill("aadhaar", "234567890124", "number-v1")
            await fill("name", "Sunita Devi", "name-v1")
            await tap(driver, P + "btnValidateAadhaar", wait=False)  # Declaration unticked: refused, nothing sent.
            await until(lambda: "dialog" in relayed())
            await driver.owner_input({"kind": "dialog", "ok": True})
            await driver.inputs.join()
            assert await driver.page.is_hidden(P + "otpBlock")
            await tap(driver, P + "chkDecarationA")
            if corrected:
                await fill("aadhaar", "345678901235", "number-v2")
            await tap(driver, P + "btnValidateAadhaar")
            await until(lambda: "otp_sent" in relayed())
            await tap(driver, P + "txtOtp1")
            await driver.owner_input({"kind": "text", "text": "123456"})
            await driver.inputs.join()
            await tap(driver, P + "btnValidate")
            await until(lambda: "otp_verified" in relayed())
            await driver.close()
            await browser.close()
        return next(e["data"] for e in sent if e.get("data", {}).get("type") == "otp_verified")

    # The refused press can't be ruled out, so after a correction the success is ambiguous: the conversation
    # asks for a New conversation. The same details pressed again still verify.
    expected = {} if corrected else {"aadhaar": "number-v1", "name": "name-v1"}
    assert asyncio.run(run())["revision"] == expected


def test_real_chromium_types_nothing_on_a_host_the_owner_did_not_acknowledge(official_form):
    playwright = pytest.importorskip("playwright.async_api")
    P = "#ctl00_ContentPlaceHolder1_"

    async def run():
        moved, report = [], []

        async def send(_event):
            return None

        async def on_moved(host):
            moved.append(host)

        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await OfficialDriver.open(browser, "", send)
            driver.report = lambda name, ok: report.append((name, ok))
            driver.moved = on_moved
            driver.acknowledged = True
            form = driver.url
            driver.url = driver.url.replace("/official.html", "/elsewhere")
            driver.enqueue({"type": "portal_reset"})
            await driver.jobs.join()
            await until(lambda: moved == [False])
            assert not driver.acknowledged

            driver.enqueue({"type": "portal_fill", "name": "aadhaar", "value": "2345 6789 0124"})
            await driver.jobs.join()
            await tap(driver, P + "txtownername")
            await driver.owner_input({"kind": "text", "text": "Sunita"})
            await driver.inputs.join()
            await asyncio.sleep(1.5)  # The watcher must not release the held fill either.
            assert await driver.page.input_value(P + "txtadharno") == ""
            assert await driver.page.input_value(P + "txtownername") == ""
            assert report == [] and [job["value"] for job in driver.held.values()] == ["2345 6789 0124"]

            await driver.page.goto(form)  # Back on the form: still nothing until the phone acknowledges it.
            await until(lambda: moved == [False, True])
            await asyncio.sleep(1.5)
            assert await driver.page.input_value(P + "txtadharno") == "" and driver.held
            driver.acknowledged = True
            await until(lambda: _is(driver.page.input_value(P + "txtadharno"), "234567890124"))
            await driver.close()
            await browser.close()

    asyncio.run(run())


def test_the_otp_from_the_phone_sheet_goes_into_the_official_form(official_form):
    playwright = pytest.importorskip("playwright.async_api")
    P = "#ctl00_ContentPlaceHolder1_"
    # What the phone's OTP sheet sends on Send (the official watcher's otp_sent carries no box: "aadhaar").
    otp = {"kind": "otp", "box": "aadhaar", "value": "123456"}

    async def run():
        sent = []

        async def send(event):
            sent.append(event)

        relayed = lambda: [e["data"]["type"] for e in sent if e["type"] == "portal_relay"]  # noqa: E731
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await OfficialDriver.open(browser, "", send)
            driver.acknowledged = True  # The phone acknowledged the official form.
            page = driver.page
            await driver.owner_input(otp)  # No OTP box on the form yet: nothing typed, the phone is told.
            await driver.inputs.join()
            early = relayed()
            await tap(driver, P + "chkDecarationA")
            await tap(driver, P + "btnValidateAadhaar")
            await until(lambda: "otp_sent" in relayed())
            # A form whose Validate lost its official ID: a "Validate" button is there, but nothing is guessed.
            rename = "([from, to]) => { document.getElementById(from).id = to; }"
            await page.evaluate(rename, [P[1:] + "btnValidate", "renamed"])
            await driver.owner_input(otp)
            await driver.inputs.join()
            guessed = await page.input_value(P + "txtOtp1")
            await page.evaluate(rename, ["renamed", P[1:] + "btnValidate"])
            await driver.owner_input(otp)
            await driver.inputs.join()
            await until(lambda: "otp_verified" in relayed())
            typed = await page.input_value(P + "txtOtp1")
            await driver.close()
            await browser.close()
        return early, guessed, typed, relayed(), sent

    early, guessed, typed, relayed, sent = asyncio.run(run())
    assert early == ["otp_unplaced"]
    assert guessed == ""
    assert typed == "123456"
    assert relayed == ["otp_unplaced", "otp_sent", "otp_unplaced", "otp_verified"]
    assert "123456" not in str(sent)  # The code goes to the form only, never back to the phone.


def test_real_chromium_a_fill_held_off_the_form_keeps_its_otp_revision(official_form):
    """#47 holds fills while the page is off the form; #55 tags Aadhaar and name with their OTP revision. A held
    fill must keep its revision, or the OTP verified afterwards could never match the conversation."""
    playwright = pytest.importorskip("playwright.async_api")
    P = "#ctl00_ContentPlaceHolder1_"

    async def run():
        sent, moved = [], []

        async def send(event):
            sent.append(event)

        async def on_moved(back):
            moved.append(back)

        relayed = lambda: [e["data"]["type"] for e in sent if e["type"] == "portal_relay"]  # noqa: E731
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            driver = await OfficialDriver.open(browser, "", send)
            driver.moved, driver.acknowledged = on_moved, True
            form = driver.url
            await driver.page.goto(form.replace("/official.html", "/elsewhere"))  # A redirect off the form.
            await until(lambda: moved == [False])
            for name, value, revision in (("aadhaar", "234567890124", "number-v1"), ("name", "Sunita Devi", "name-v1")):
                driver.enqueue({"type": "portal_fill", "name": name, "value": value, "revision": revision})
            await driver.jobs.join()
            assert set(driver.held) == {"aadhaar", "name"}

            await driver.page.goto(form)
            await until(lambda: moved == [False, True])
            driver.acknowledged = True  # The phone acknowledged the form again: the held fills go in.
            await until(lambda: _is(driver.page.input_value(P + "txtownername"), "Sunita Devi"))
            await driver.jobs.join()
            assert await driver.page.input_value(P + "txtadharno") == "234567890124"

            await tap(driver, P + "chkDecarationA")
            await tap(driver, P + "btnValidateAadhaar")
            await until(lambda: "otp_sent" in relayed())
            await tap(driver, P + "txtOtp1")
            await driver.owner_input({"kind": "text", "text": "123456"})
            await driver.inputs.join()
            await tap(driver, P + "btnValidate")
            await until(lambda: "otp_verified" in relayed())
            await driver.close()
            await browser.close()
        return next(e["data"] for e in sent if e.get("data", {}).get("type") == "otp_verified")

    assert asyncio.run(run())["revision"] == {"aadhaar": "number-v1", "name": "name-v1"}


BANK_NEXT_TO_IFSC = {  # Bank Account Number has no box of its own; another field's box is near it in each of these.
    "row of two groups": '<div class="row"><div class="form-group"><b>Bank Account Number</b></div>'
                         '<div class="form-group"><b>IFS Code</b><input id="x"></div></div>',
    "IFSC label wraps its box": '<div class="row"><div class="form-group"><b>Bank Account Number</b></div>'
                                '<div class="form-group"><label>IFS Code <input id="x"></label></div></div>',
    "IFSC heading is a span": '<div class="row"><div class="form-group"><b>Bank Account Number</b></div>'
                              '<div class="form-group"><span>IFS Code</span><input id="x"></div></div>',
    "one group, two labels": '<div class="form-group"><b>Bank Account Number</b><b>IFS Code</b><input id="x"></div>',
    "IFSC heading is a p in the group": '<div class="form-group"><b>Bank Account Number</b><p>IFS Code</p>'
                                        '<input id="x"></div>',
    "IFSC heading is a td in the group": '<div class="form-group"><table><tr><td><b>Bank Account Number</b></td>'
                                         '<td>IFS Code</td><td><input id="x"></td></tr></table></div>',
    "no group at all": '<div><b>Bank Account Number</b><input id="x"></div>',
    "only a confirmation field": '<div class="form-group"><b>Bank Account Number Confirmation</b><input id="x"></div>',
    "confirmation next to a boxless label": '<div class="form-group"><b>Bank Account Number</b></div>'
                                            '<div class="form-group"><label>Re-enter Bank Account Number <input id="x">'
                                            '</label></div><div class="form-group"><b>Bank Account Number Confirmation'
                                            '</b><input id="y"></div>',
    "confirmation in brackets": '<div class="form-group"><b>Bank Account Number (Confirmation)</b><input id="x"></div>',
    "re-entry after a dash": '<div class="form-group"><b>Bank Account Number - Re-enter</b><input id="x"></div>',
    "a note in brackets": '<div class="form-group"><b>Bank Account Number (as per passbook)</b><input id="x"></div>',
    "re-entry in Hindi in brackets": '<div class="form-group"><b>Bank Account Number (दोबारा दर्ज करें)</b>'
                                     '<input id="x"></div>',
    "re-entry in Hindi after a slash": '<div class="form-group"><b>Bank Account Number / दोबारा दर्ज करें</b>'
                                       '<input id="x"></div>',
}
BANK_LABEL = "Bank Account Number / बैंक खाता संख्या"  # As a field names its bilingual label in CONTROLS.
BANK_OWN_BOX = {  # The box really is the bank account's.
    "bold label in its group": '<div class="form-group"><b>Bank Account Number</b><input id="x"></div>',
    "label wraps the box": '<label>Bank Account Number <input id="x"></label>',
    "label for the box": '<label for="x">Bank Account Number</label><div><input id="x"></div>',
    "starred label in its group": '<div class="form-group"><b>Bank Account Number</b><span>*</span>'
                                  '<input id="x"></div>',
    "bilingual label": '<div class="form-group"><b>18. Bank Account Number / बैंक खाता संख्या</b><input id="x"></div>',
    "label and box in their own cells": '<div class="form-group"><table><tr><td><b>Bank Account Number</b></td>'
                                        '<td><input id="x"></td></tr></table></div>',
}


def test_real_chromium_the_label_fallback_fills_only_a_box_tied_to_that_label():
    playwright = pytest.importorskip("playwright.async_api")

    async def run():
        found = {}
        async with playwright.async_playwright() as p:
            try:
                browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
            except Exception as exc:
                pytest.skip(f"No Chromium: {type(exc).__name__}")
            page = await browser.new_page()
            for name, html in {**BANK_NEXT_TO_IFSC, **BANK_OWN_BOX}.items():
                await page.set_content(f"<form>{html}</form>")
                result = await page.evaluate(LOCATE_JS, {"id": "", "label": BANK_LABEL, "value": "1",
                                                         "tag": "t"})
                tagged = await page.evaluate("() => (document.querySelector('[data-saathi=t]') || {}).id || null")
                found[name] = tagged if result.get("kind") == "text" else None
            await page.set_content('<div class="form-group"><b>11. Social Category</b><span id="c">'
                                   '<input type="radio" id="r0" name="cat"><label for="r0">General</label>'
                                   '<input type="radio" id="r1" name="cat"><label for="r1">OBC</label></span></div>')
            found["radio group"] = await page.evaluate(LOCATE_JS, {"id": "", "label": CONTROLS["social_category"][1],
                                                                   "value": "OBC", "tag": "t"})
            await browser.close()
        return found

    found = asyncio.run(run())
    assert {name: found[name] for name in BANK_NEXT_TO_IFSC} == dict.fromkeys(BANK_NEXT_TO_IFSC)  # Nothing tagged.
    assert {name: found[name] for name in BANK_OWN_BOX} == dict.fromkeys(BANK_OWN_BOX, "x")
    assert found["radio group"] == {"kind": "radio", "found": True}
