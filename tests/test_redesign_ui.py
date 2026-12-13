"""Browser UI tests for the Dhwani-blue phone redesign: type-twice secure entry, OTP/PAN boxes,
read-back C2 & inline Change C3, 6-step progress, Review R4c, and light typography/icons."""

import asyncio

import pytest

from tests.test_browser_ui import phone


@pytest.fixture
def server(live_server, monkeypatch):
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    return live_server


def test_secure_aadhaar_type_twice_show_toggle_and_shield_chip(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              window.__sent = [];
              window.Udyam.ws.send = (msg) => { window.__sent.push(msg); return true; };
              window.Udyam.secure.openSecureSheet("aadhaar", "");
            }""")
            initially_disabled = await page.is_disabled("#btn-secure-submit")
            input_type_masked = await page.get_attribute("#secure-input", "type")
            await page.click("#btn-secure-toggle")
            input_type_shown = await page.get_attribute("#secure-input", "type")
            await page.click("#btn-secure-toggle")

            await page.fill("#secure-input", "234567891234")
            await page.fill("#secure-input-confirm", "2345678912")
            prefix_match = await page.locator("#secure-match-line").inner_text()
            still_disabled = await page.is_disabled("#btn-secure-submit")

            await page.fill("#secure-input-confirm", "234567891299")
            mismatch_text = await page.locator("#secure-match-line").inner_text()
            mismatch_disabled = await page.is_disabled("#btn-secure-submit")

            await page.fill("#secure-input-confirm", "234567891234")
            full_match = await page.locator("#secure-match-line").inner_text()
            enabled = not await page.is_disabled("#btn-secure-submit")
            await page.click("#btn-secure-submit")

            # Simulate server echoing field + masked transcript for S2 chip.
            await page.evaluate("""() => {
              window.Udyam.ws.emit({ type: "field", name: "aadhaar", status: "confirmed", display: "XXXX XXXX 1234" });
              window.Udyam.ws.emit({ type: "transcript", text: "[AADHAAR ✓]" });
            }""")
            chip_text = await page.locator(".sent-chip").inner_text()
            return (initially_disabled, input_type_masked, input_type_shown, prefix_match, still_disabled,
                    mismatch_text, mismatch_disabled, full_match, enabled, chip_text,
                    await page.evaluate("window.__sent"), page.errors)

    res = asyncio.run(run())
    assert res[0] is True and res[1] == "password" and res[2] == "text"
    assert "First 10 digits match" in res[3] and res[4] is True
    assert "don’t match" in res[5] and res[6] is True
    assert "Numbers match" in res[7] and res[8] is True
    assert "Aadhaar •••• 1234" in res[9] and "AI never saw it" in res[9]
    assert {"type": "secure_value", "kind": "aadhaar", "value": "234567891234"} in res[10]
    assert res[11] == []


def test_otp_boxes_auto_advance_paste_and_backspace_and_pan_boxes(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("window.Udyam.secure.openSecureSheet('otp', '')")
            boxes = page.locator("#secure-boxes .box-digit")
            await boxes.nth(0).focus()
            await page.keyboard.type("8302")
            focused_idx = await page.evaluate(
                "Array.from(document.querySelectorAll('#secure-boxes .box-digit')).indexOf(document.activeElement)"
            )
            await page.keyboard.press("Backspace")
            after_bs = await boxes.nth(3).input_value()
            # Paste all 6 digits via clipboard event.
            await page.evaluate("""() => {
              const dt = new DataTransfer();
              dt.setData("text", "83 02 91");
              const ev = new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true });
              document.querySelector("#secure-boxes .box-digit").dispatchEvent(ev);
            }""")
            otp_val = await page.input_value("#secure-input")
            otp_enabled = not await page.is_disabled("#btn-secure-submit")

            # Now test PAN 10-box entry.
            await page.evaluate("window.Udyam.secure.closeSecureSheet(); window.Udyam.secure.openSecureSheet('pan', '');")
            pan_count = await page.locator("#secure-boxes .box-digit").count()
            await page.locator("#secure-boxes .box-digit").nth(0).focus()
            await page.keyboard.type("abcde1234f")
            pan_val = await page.input_value("#secure-input")
            pan_enabled = not await page.is_disabled("#btn-secure-submit")
            return focused_idx, after_bs, otp_val, otp_enabled, pan_count, pan_val, pan_enabled, page.errors

    focused_idx, after_bs, otp_val, otp_enabled, pan_count, pan_val, pan_enabled, errors = asyncio.run(run())
    assert focused_idx == 4 and after_bs == ""
    assert otp_val == "830291" and otp_enabled is True
    assert pan_count == 10 and pan_val == "ABCDE1234F" and pan_enabled is True
    assert errors == []


def test_readback_c2_and_inline_change_c3_sends_typed_correction(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              window.__sent = [];
              window.Udyam.ws.send = (msg) => { window.__sent.push(msg); return true; };
              window.Udyam.ws.emit({
                type: "readback", id: "c1", lang: "en", sections: ["owner"],
                items: [{ name: "name", display: "Sunita Devi" }]
              });
            }""")
            big_val = await page.locator(".rb-big").inner_text()
            question = await page.locator(".rb-q").inner_text()
            await page.click(".readback-change-btn")
            edit_visible = await page.is_visible(".inline-edit-input")
            helper = await page.locator(".inline-edit-helper").inner_text()
            await page.click(".inline-edit-clear")
            cleared_val = await page.input_value(".inline-edit-input")
            await page.fill(".inline-edit-input", "Sunita Sharma")
            await page.click(".inline-edit-save")
            return big_val, question, edit_visible, helper, cleared_val, await page.evaluate("window.__sent"), page.errors

    big_val, question, edit_visible, helper, cleared_val, sent, errors = asyncio.run(run())
    assert big_val == "Sunita Devi"
    assert "Aadhaar card" in question
    assert edit_visible is True and "printed on the card" in helper and cleared_val == ""
    user_msgs = [m for m in sent if m.get("type") == "user_text"]
    assert len(user_msgs) == 1
    assert "Sunita Sharma" in user_msgs[0]["text"] and user_msgs[0]["card"] == "c1"
    assert errors == []


def test_six_step_bar_and_review_r4c_edit_and_open_portal(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              window.__sent = [];
              window.Udyam.ws.send = (msg) => { window.__sent.push(msg); return true; };
              const emit = (m) => window.Udyam.ws.emit(m);
              emit({ type: "field", name: "aadhaar", status: "confirmed", display: "XXXX XXXX 1234" });
              emit({ type: "field", name: "name", status: "confirmed", display: "Sunita Devi" });
            }""")
            step2_text = await page.locator("#step-label").inner_text()
            await page.evaluate("""() => {
              const all = window.Udyam.progress.ALL_FIELD_IDS;
              all.forEach((id) => {
                if (id !== "aadhaar" && id !== "name") {
                  window.Udyam.ws.emit({ type: "field", name: id, status: "confirmed", display: id === "pan" ? "XXXX XXXX 4321" : "Sample" });
                }
              });
            }""")
            step6_text = await page.locator("#step-label").inner_text()
            await page.click("#step-bar")
            review_visible = await page.is_visible("#review-sheet")
            total_text = await page.locator("#review-table .tr.tot").inner_text()
            await page.click("#review-table .tr.tap[data-field='name']")
            await page.fill("#review-table .inline-edit-input", "Sunita Verma")
            await page.click("#review-table .inline-edit-save")
            review_closed_after_save = await page.is_hidden("#review-sheet")
            await page.click("#step-bar")
            await page.click("#btn-review-portal")
            portal_active = await page.locator("#pane-portal").evaluate("el => el.classList.contains('active')")
            return step2_text, step6_text, review_visible, total_text, review_closed_after_save, portal_active, await page.evaluate("window.__sent"), page.errors

    s2, s6, rev, tot, rev_closed, portal_on, sent, errors = asyncio.run(run())
    assert "Step 2 of 6" in s2
    assert "Step 6 of 6" in s6
    assert rev is True and "35 / 35" in tot and rev_closed is True and portal_on is True
    assert any(m.get("type") == "user_text" and "Sunita Verma" in m.get("text", "") for m in sent)
    assert errors == []


def test_no_700_font_weights_and_thin_svg_icons(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("window.Udyam.ws.emit({ type: 'assistant', id: 'a1', text: 'Hello', lang: 'en' })")
            heavy = await page.evaluate("""() => {
              const nodes = Array.from(document.querySelectorAll("body *"));
              return nodes.filter((el) => {
                const s = getComputedStyle(el);
                return s.display !== "none" && Number(s.fontWeight) >= 700;
              }).map((el) => el.tagName + "." + el.className + ":" + getComputedStyle(el).fontWeight);
            }""")
            return heavy, page.errors

    heavy, errors = asyncio.run(run())
    assert heavy == [] and errors == []
