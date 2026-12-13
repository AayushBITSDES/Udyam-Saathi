"""Browser UI tests for the Dhwani-blue phone redesign: type-twice secure entry, OTP boxes, one-field PAN,
read-back C2 & inline Change C3, 6-step progress, Review R4c, and light typography/icons."""

import asyncio

import pytest

from tests.conftest import calls, function_call, make_agent, say, send_turn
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


def test_otp_boxes_auto_advance_paste_and_backspace_and_pan_single_field(server):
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

            # PAN is one large field, not boxes.
            await page.evaluate("window.Udyam.secure.closeSecureSheet(); window.Udyam.secure.openSecureSheet('pan', '');")
            pan_count = await page.locator("#secure-boxes .box-digit:visible").count()
            await page.click("#secure-input")
            await page.keyboard.type("abcde1234f")
            pan_val = await page.input_value("#secure-input")
            pan_enabled = not await page.is_disabled("#btn-secure-submit")
            return focused_idx, after_bs, otp_val, otp_enabled, pan_count, pan_val, pan_enabled, page.errors

    focused_idx, after_bs, otp_val, otp_enabled, pan_count, pan_val, pan_enabled, errors = asyncio.run(run())
    assert focused_idx == 4 and after_bs == ""
    assert otp_val == "830291" and otp_enabled is True
    assert pan_count == 0 and pan_val == "ABCDE1234F" and pan_enabled is True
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
            active_during_edit = await page.evaluate("window.Udyam.readback.activeId()")
            helper = await page.locator(".inline-edit-helper").inner_text()
            await page.click(".inline-edit-clear")
            cleared_val = await page.input_value(".inline-edit-input")
            await page.fill(".inline-edit-input", "Sunita Sharma")
            await page.click(".inline-edit-save")
            active_after_save = await page.evaluate("window.Udyam.readback.activeId()")
            yes_disabled_after_save = await page.is_disabled(".readback-yes-btn")
            return (big_val, question, edit_visible, active_during_edit, helper, cleared_val,
                    active_after_save, yes_disabled_after_save,
                    await page.evaluate("window.__sent"), page.errors)

    (big_val, question, edit_visible, active_during_edit, helper, cleared_val,
     active_after_save, yes_disabled_after_save, sent, errors) = asyncio.run(run())
    assert big_val == "Sunita Devi"
    assert "Aadhaar card" in question
    assert edit_visible is True and "printed on the card" in helper and cleared_val == ""
    assert active_during_edit is None and active_after_save is None and yes_disabled_after_save is True
    user_msgs = [m for m in sent if m.get("type") == "user_text"]
    assert len(user_msgs) == 1
    assert "Sunita Sharma" in user_msgs[0]["text"] and user_msgs[0]["card"] is None
    assert errors == []


def test_change_save_replay_does_not_confirm_old_value_or_fill_portal(ws_client):
    # Turn 1 sets pending read-back card ("Sunita Devi"); Turn 2 replays Change/Save with card=None
    # while a stub returning confirm_fields tries to confirm the old card. The server must cancel
    # the card first, refuse confirm_fields, and never emit portal_fill with the old value.
    agent, responses = make_agent(
        calls(
            function_call("save_field", name="name", value="Sunita Devi"),
            function_call("read_back", names=["name"]),
        ),
        say("I have Sunita Devi as your name. Does this match your Aadhaar card?"),
        calls(function_call("confirm_fields", names=["name"])),
        say("Okay, what name should I use instead?"),
    )

    with ws_client(agent) as client, client.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "hello"
        turn1 = send_turn(socket, "user_text", text="My name is Sunita Devi")
        card_events = [m for m in turn1 if m.get("type") == "readback"]
        assert len(card_events) == 1
        card_id = card_events[0]["id"]
        assert card_id

        # Replay the exact Change -> Save payload emitted by cards.js (card: None).
        turn2 = send_turn(socket, "user_text", text="Name: Sunita Sharma", card=None)

    assert any(m.get("type") == "readback_cancelled" and m.get("id") == card_id for m in turn2)
    assert not any(m.get("type") == "portal_fill" for m in turn2)
    assert len(responses.calls) == 4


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


def test_stale_otp_verified_relay_does_not_block_aadhaar_edit_in_review(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              window.Udyam.ws.emit({ type: "field", name: "aadhaar", status: "confirmed", display: "XXXX XXXX 1234" });
              window.dispatchEvent(new MessageEvent("message", {
                data: { type: "otp_verified", revision: 99 },
                origin: window.location.origin
              }));
            }""")
            await page.click("#step-bar")
            await page.click("#review-table .tr.tap[data-field='aadhaar']")
            secure_open = await page.is_visible("#secure-sheet")
            secure_title = await page.locator("#secure-title").inner_text()
            return secure_open, secure_title, page.errors

    secure_open, secure_title, errors = asyncio.run(run())
    assert secure_open is True and "Aadhaar" in secure_title and errors == []


def test_empty_review_is_neutral_and_not_step6(server):
    async def run():
        async with phone(server) as page:
            await page.click("#btn-menu")
            await page.click("#btn-review")
            review_open = await page.is_visible("#review-sheet")
            title = await page.locator("#review-title").inner_text()
            sub = await page.locator("#review-sub").inner_text()
            step_text = await page.locator("#review-step-label").inner_text()
            tot_text = await page.locator("#review-table .tr.tot").inner_text()
            return review_open, title, sub, step_text, tot_text, page.errors

    review_open, title, sub, step_text, tot_text, errors = asyncio.run(run())
    assert review_open is True
    assert title == "Review your details" and "Ready for the portal" not in title
    assert "Details entered in this chat" in sub
    assert step_text.startswith("Step 1 of 6")
    assert "Confirmed in this chat" in tot_text and "0 / 35" in tot_text
    assert errors == []


def test_pending_optional_field_keeps_review_neutral_and_marked(server):
    """All 31 required fields confirmed but one optional value still pending: not portal-ready."""
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              const required = window.Udyam.progress.STEPS.flatMap((s) => s.required);
              required.forEach((id) => window.Udyam.ws.emit({ type: "field", name: id, status: "confirmed", display: "Sample" }));
              window.Udyam.ws.emit({ type: "field", name: "address_premises", status: "pending", display: "Shop 4" });
            }""")
            await page.click("#step-bar")
            title = await page.locator("#review-title").inner_text()
            step_text = await page.locator("#review-step-label").inner_text()
            pending_marked = await page.locator("#review-table .tr.is-pending[data-field='address_premises']").count()
            ready = await page.evaluate("window.Udyam.progress.isReadyForPortal()")
            await page.evaluate("""() => window.Udyam.ws.emit(
              { type: "field", name: "address_premises", status: "confirmed", display: "Shop 4" })""")
            done_title = await page.locator("#review-title").inner_text()
            return title, step_text, pending_marked, ready, done_title, page.errors

    title, step_text, pending_marked, ready, done_title, errors = asyncio.run(run())
    assert title == "Review your details" and ready is False
    assert step_text.startswith("Step 4 of 6")
    assert pending_marked == 1 and errors == []
    # Confirmed in chat is not the same as accepted by the portal, so the title says only the former.
    assert done_title == "All details confirmed" and "portal" not in done_title.lower()


def test_turns_name_the_speaker_for_screen_readers_only(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              window.Udyam.ws.emit({ type: "transcript", id: "t1", text: "I run a tiffin service" });
              window.Udyam.ws.emit({ type: "assistant", id: "a1", text: "Nice. What is your name?", lang: "en" });
            }""")
            labels = await page.evaluate("""() => Array.from(document.querySelectorAll("#transcript .msg-row .sr-only"))
              .map((n) => [n.closest(".msg-row").classList.contains("owner") ? "owner" : "assistant", n.textContent,
                           n.getBoundingClientRect().width])""")
            return labels, page.errors

    labels, errors = asyncio.run(run())
    assert ["owner", "You:", 1] in labels and ["assistant", "Saathi:", 1] in labels
    assert errors == []


def test_back_to_chat_takes_focus_out_of_the_form(server):
    """After typing the OTP in the form, returning to chat must not leave hands-free stuck on "Mic paused"."""
    async def run():
        async with phone(server) as page:
            await page.evaluate("window.Udyam.portal.switchTab('portal')")
            frame = page.frame_locator("#portal-frame")
            await frame.locator("input:visible").first.click()
            in_form = await page.evaluate("document.activeElement === document.getElementById('portal-frame')")
            await page.evaluate("window.Udyam.portal.switchTab('chat')")
            still_in_form = await page.evaluate("document.activeElement === document.getElementById('portal-frame')")
            return in_form, still_in_form, page.errors

    in_form, still_in_form, errors = asyncio.run(run())
    assert in_form is True and still_in_form is False and errors == []


def test_review_language_button_shows_a_usable_picker_and_keeps_the_draft(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => window.Udyam.ws.emit(
              { type: "field", name: "name", status: "confirmed", display: "Sunita Devi" })""")
            await page.click("#step-bar")
            await page.click("#review-table .tr.tap[data-field='name']")
            await page.fill("#review-table .inline-edit-input", "Sunita Verma")
            await page.click("#btn-review-lang")
            await page.click(".lang-card[data-code='hi']", timeout=3000)  # Fails if Review still covers it.
            await page.click("#btn-lang-proceed")
            back = await page.is_visible("#review-sheet")
            draft = await page.input_value("#review-table .inline-edit-input")
            return back, draft, page.errors

    back, draft, errors = asyncio.run(run())
    assert back is True and draft == "Sunita Verma" and errors == []


def test_sheets_are_modal_and_return_focus(server):
    async def run():
        async with phone(server) as page:
            await page.focus("#btn-type")
            await page.evaluate("window.Udyam.secure.openSecureSheet('otp', '')")
            form_inert = await page.evaluate("Boolean(document.getElementById('tab-portal').closest('[inert]'))")
            portal_inert = await page.evaluate("document.getElementById('pane-portal').inert")
            await page.keyboard.press("Shift+Tab")
            await page.keyboard.press("Shift+Tab")
            inside = await page.evaluate("document.getElementById('secure-sheet').contains(document.activeElement)")
            await page.evaluate("window.Udyam.secure.closeSecureSheet()")
            focus_back = await page.evaluate("document.activeElement.id")
            chat_inert = await page.evaluate("document.getElementById('pane-chat').inert")
            return form_inert, portal_inert, inside, focus_back, chat_inert, page.errors

    form_inert, portal_inert, inside, focus_back, chat_inert, errors = asyncio.run(run())
    assert form_inert is True and portal_inert is True and inside is True
    assert focus_back == "btn-type" and chat_inert is False and errors == []


def test_otp_sheet_copy_paste_in_indian_digits_and_next_label(server):
    async def run():
        async with phone(server) as page:
            await page.wait_for_function("window.Udyam.state.portalTarget === 'practice'")
            await page.evaluate("window.Udyam.secure.openSecureSheet('otp', '')")
            sub = await page.locator("#secure-subtitle").inner_text()
            await page.evaluate("""() => {
              const dt = new DataTransfer();
              dt.setData("text", "\u0ae7\u0ae8\u0ae9\u0aea\u0aeb\u0aec");
              document.querySelector("#secure-boxes .box-digit").dispatchEvent(
                new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
            }""")
            otp = await page.input_value("#secure-input")
            await page.evaluate("window.Udyam.secure.closeSecureSheet()")
            await page.evaluate("window.Udyam.inputSheet.open({ id: 'p1', kind: 'pin', name: 'pin', prompt: 'PIN?', options: [], lang: 'en' })")
            label = await page.locator("#secure-label-1").text_content()
            return sub, otp, label, page.errors

    sub, otp, label, errors = asyncio.run(run())
    assert "any 6 digits" in sub and "Aadhaar" not in sub
    assert otp == "123456"
    assert "OTP" not in label and label.strip() and errors == []


def test_form_button_side_by_side_keeps_the_chat_active(server):
    async def run():
        async with phone(server) as page:
            await page.set_viewport_size({"width": 1280, "height": 900})
            await page.click("#tab-portal")
            tab = await page.evaluate("window.Udyam.state.activeTab")
            chat_visible = await page.is_visible("#transcript")
            return tab, chat_visible, page.errors

    tab, chat_visible, errors = asyncio.run(run())
    assert tab == "chat" and chat_visible is True and errors == []


def test_side_by_side_typing_in_the_form_pauses_listening_until_focus_leaves(server):
    async def run():
        async with phone(server) as page:
            await page.set_viewport_size({"width": 1280, "height": 900})
            await page.frame_locator("#portal-frame").locator("input:visible").first.click()
            in_iframe = await page.evaluate("window.Udyam.live.formFocused()")
            # Browser mode types through a focusable catcher inside the form pane, not the iframe.
            await page.evaluate("""() => {
              const keys = document.createElement("div");
              keys.className = "portal-keys"; keys.tabIndex = 0;
              document.getElementById("pane-portal").appendChild(keys);
              keys.focus();
            }""")
            in_keys = await page.evaluate("window.Udyam.live.formFocused()")
            await page.focus("#btn-type")
            after = await page.evaluate("window.Udyam.live.formFocused()")
            return in_iframe, in_keys, after, page.errors

    in_iframe, in_keys, after, errors = asyncio.run(run())
    assert in_iframe is True and in_keys is True and after is False and errors == []


def test_box_over_review_keeps_review_modal_and_focus_returns_to_menu(server):
    async def run():
        async with phone(server) as page:
            await page.click("#btn-menu")
            await page.click("#btn-review")
            # A late input box (say a PIN retry) opens over Review, then is dismissed.
            await page.evaluate("""() => window.Udyam.inputSheet.open(
              { id: 'p1', kind: 'pin', name: 'pin', prompt: 'PIN?', options: [], lang: 'en' })""")
            await page.evaluate("window.Udyam.secure.closeSecureSheet()")
            review_up = await page.is_visible("#review-sheet")
            review_live = await page.evaluate("!document.getElementById('review-sheet').inert")
            chat_inert = await page.evaluate("document.getElementById('pane-chat').inert")
            # Language picker over Review and back, then close: focus lands on the menu button, not body.
            await page.click("#btn-review-lang")
            await page.click("#btn-lang-proceed")
            await page.click("#btn-review-wordmark")
            focused = await page.evaluate("document.activeElement.id")
            return review_up, review_live, chat_inert, focused, page.errors

    review_up, review_live, chat_inert, focused, errors = asyncio.run(run())
    assert review_up is True and review_live is True and chat_inert is True
    assert focused == "btn-menu" and errors == []


def test_shift_tab_leaves_the_browser_form_for_the_chat(server):
    async def run():
        async with phone(server) as page:
            await page.set_viewport_size({"width": 1280, "height": 900})
            await page.evaluate("window.Udyam.ws.emit({ type: 'portal_mode', mode: 'browser', target: 'practice' })")
            await page.focus(".portal-keys")
            before = await page.evaluate("window.Udyam.live.formFocused()")
            await page.keyboard.press("Tab")  # Goes to the form, focus stays.
            still = await page.evaluate("document.activeElement.className")
            await page.keyboard.press("Shift+Tab")
            after = await page.evaluate("window.Udyam.live.formFocused()")
            focused = await page.evaluate("document.activeElement.id")
            return before, still, after, focused, page.errors

    before, still, after, focused, errors = asyncio.run(run())
    assert before is True and still == "portal-keys"
    assert after is False and focused == "btn-mic" and errors == []


def test_shift_tab_from_the_form_in_type_mode_lands_in_the_text_box(server):
    async def run():
        async with phone(server) as page:
            await page.set_viewport_size({"width": 1280, "height": 900})
            await page.evaluate("window.Udyam.ws.emit({ type: 'portal_mode', mode: 'browser', target: 'practice' })")
            await page.click("#btn-type")
            await page.focus(".portal-keys")
            await page.keyboard.press("Shift+Tab")
            return (await page.evaluate("[document.activeElement.id, window.Udyam.live.formFocused()]")), page.errors

    (focused, in_form), errors = asyncio.run(run())
    assert focused == "text-input" and in_form is False and errors == []


def test_indian_script_messages_get_taller_lines_in_any_ui_language(server):
    async def run():
        async with phone(server) as page:  # English UI
            await page.evaluate("""() => {
              window.Udyam.ws.emit({ type: "assistant", id: "a1", text: "नमस्ते, आपका business क्या है?", lang: "hi" });
              window.Udyam.ws.emit({ type: "transcript", id: "t1", text: "मैं टिफ़िन बनाती हूँ" });
              window.Udyam.ws.emit({ type: "transcript", id: "t2", text: "Kalyan" });
              window.Udyam.ws.emit({ type: "transcript", id: "t3", text: "हाँ" });
            }""")
            return await page.evaluate("""() => Array.from(document.querySelectorAll("#transcript .msg-row .msg-text"))
              .map((n) => [n.textContent, parseFloat(getComputedStyle(n).lineHeight) / parseFloat(getComputedStyle(n).fontSize)])"""), page.errors

    rows, errors = asyncio.run(run())
    ratio = {text: round(lh, 2) for text, lh in rows}
    assert ratio["नमस्ते, आपका business क्या है?"] >= 1.5   # older Saathi line, Hindi
    assert ratio["मैं टिफ़िन बनाती हूँ"] >= 1.55             # older owner bubble, Hindi
    assert ratio["Kalyan"] < 1.5 and errors == []


def test_closing_a_box_over_review_keeps_focus_in_review(server):
    async def run():
        async with phone(server) as page:
            await page.click("#btn-menu")
            await page.click("#btn-review")
            await page.evaluate("""() => window.Udyam.inputSheet.open(
              { id: 'p1', kind: 'pin', name: 'pin', prompt: 'PIN?', options: [], lang: 'en' })""")
            await page.evaluate("window.Udyam.secure.closeSecureSheet()")
            return await page.evaluate("document.getElementById('review-sheet').contains(document.activeElement)"), page.errors

    in_review, errors = asyncio.run(run())
    assert in_review is True and errors == []


def test_listening_block_never_shows_partial_words(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              window.Udyam.chat.partial("live-1", "My I have a kitch", false);
              window.Udyam.chat.updateListening("final words", "interim words");
            }""")
            text = await page.locator("#listen-live").inner_text()
            return text, page.errors

    text, errors = asyncio.run(run())
    assert "kitch" not in text and "words" not in text and "Listening" in text
    assert errors == []


def test_language_switch_relabels_open_cards_choices_and_review_preserving_edit(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              window.Udyam.ws.emit({ type: "field", name: "name", status: "confirmed", display: "Asha Devi" });
              window.Udyam.ws.emit({
                type: "readback", id: "c0", lang: "en", sections: ["owner"],
                items: [{ name: "pan_name", display: "ASHA DEVI" }]
              });
              window.Udyam.ws.emit({ type: "readback_confirmed", id: "c0" });
              window.Udyam.ws.emit({
                type: "readback", id: "c1", lang: "en", sections: ["owner"],
                items: [{ name: "name", display: "Sunita Devi" }]
              });
            }""")
            # Switch language to Hindi while c1 is open.
            await page.click("#btn-lang-pill")
            await page.click(".lang-card[data-code='hi']")
            await page.click("#btn-lang-proceed")

            settled_yes = await page.locator(".readback-card[data-card-id='c0'] .readback-yes-btn").inner_text()
            open_yes_hi = await page.locator(".readback-card[data-card-id='c1'] .readback-yes-btn").inner_text()
            open_label_hi = await page.locator(".readback-card[data-card-id='c1'] .rb-label").inner_text()

            # Start an in-progress edit, switch back to English, and confirm typed text is preserved.
            await page.click(".readback-card[data-card-id='c1'] .readback-change-btn")
            await page.fill(".readback-card[data-card-id='c1'] .inline-edit-input", "Draft Name")
            await page.click("#btn-lang-pill")
            await page.click(".lang-card[data-code='en']")
            await page.click("#btn-lang-proceed")
            preserved_draft = await page.input_value(".readback-card[data-card-id='c1'] .inline-edit-input")
            save_label_en = await page.locator(".readback-card[data-card-id='c1'] .inline-edit-save").inner_text()

            # Open choice widget and switch to Hindi; Review row labels must also localize.
            await page.evaluate("""() => {
              window.Udyam.ws.emit({
                type: "input_box", id: "b1", kind: "choice", name: "gender",
                options: [{ value: "Male", label: "Male" }, { value: "Female", label: "Female" }]
              });
            }""")
            await page.click("#btn-lang-pill")
            await page.click(".lang-card[data-code='hi']")
            await page.click("#btn-lang-proceed")
            choice_hi = await page.locator(".choice-row[data-box='b1'] .choice-btn").first.inner_text()

            await page.click("#btn-menu")
            await page.click("#btn-review")
            review_name_hi = await page.locator("#review-table .tr.tap[data-field='name'] span").inner_text()
            return settled_yes, open_yes_hi, open_label_hi, preserved_draft, save_label_en, choice_hi, review_name_hi, page.errors

    settled_yes, open_yes_hi, open_label_hi, preserved_draft, save_label_en, choice_hi, review_name_hi, errors = asyncio.run(run())
    assert settled_yes == "Confirmed"
    assert open_yes_hi == "हाँ, सही है"
    assert "आधार" in open_label_hi
    assert preserved_draft == "Draft Name" and save_label_en == "Save"
    assert choice_hi == "पुरुष"
    assert review_name_hi == "नाम"
    assert errors == []


def test_box_grid_single_cell_replace_skips_hidden_input_tab_and_localizes_aria(server):
    async def run():
        async with phone(server) as page:
            await page.click("#btn-lang-pill")
            await page.click(".lang-card[data-code='hi']")
            await page.click("#btn-lang-proceed")

            await page.evaluate("window.Udyam.secure.openSecureSheet('otp', '')")
            boxes = page.locator("#secure-boxes .box-digit")
            aria_hi = await boxes.nth(0).get_attribute("aria-label")
            await boxes.nth(0).focus()
            await page.keyboard.type("123456")

            # Clicking filled box 3 (index 2) and typing '9' replaces only index 2 (129456, not 123956).
            await boxes.nth(2).click()
            await page.keyboard.type("9")
            otp_after_replace = await page.input_value("#secure-input")
            box3_val = await boxes.nth(3).input_value()

            # Tab from the last box skips hidden #secure-input and lands directly on the Submit button.
            hidden_tab = await page.get_attribute("#secure-input", "tabindex")
            hidden_aria = await page.get_attribute("#secure-input", "aria-hidden")
            await boxes.nth(5).focus()
            await page.keyboard.press("Tab")
            active_after_tab = await page.evaluate("document.activeElement && document.activeElement.id")
            return aria_hi, otp_after_replace, box3_val, hidden_tab, hidden_aria, active_after_tab, page.errors

    aria_hi, otp_after_replace, box3_val, hidden_tab, hidden_aria, active_after_tab, errors = asyncio.run(run())
    assert aria_hi != "OTP 1 of 6" and "1" in aria_hi and "6" in aria_hi
    assert otp_after_replace == "129456" and box3_val == "4"
    assert hidden_tab == "-1" and hidden_aria == "true"
    assert active_after_tab == "btn-secure-submit"
    assert errors == []
