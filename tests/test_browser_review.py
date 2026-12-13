"""The review sheet on the phone in a real Chromium, in each of the 10 languages: the chat card that offers it once
the form is ready, every filled field with its name and value in that language, inline edit on tap, and "Open portal",
which opens the portal at Submit and presses nothing. Skipped like tests/test_browser_ui.py when Playwright or Chromium
is missing (CI installs both and fails on a skip)."""

import asyncio
import json

import pytest

from tests.test_browser_languages import DATES, LANGS, words_only
from tests.test_browser_ui import phone, sent_types, server  # noqa: F401 (server is a fixture)

# Every required field, as the server's "field" message shows it (vault values masked, dates DD/MM/YYYY).
FORM = {
    "aadhaar": "XXXX XXXX 0124", "name": "Sunita Devi", "mobile": "9876543210", "email": "s@example.com",
    "social_category": "OBC", "gender": "Female", "divyang": "No",
    "organisation_type": "Proprietary", "pan": "XXXXXX234F", "pan_name": "SUNITA DEVI", "pan_dob": "23/11/1990",
    "itr_filed": "Yes", "gstin": "Exempted", "investment": "50000", "turnover": "300000",
    "business_name": "Sunita Catering", "incorporation_date": "05/03/2020", "start_date": "05/03/2020",
    "activity": "Services", "nic_code": "56210 Event catering", "workers_male": "0", "workers_female": "2",
    "address_flat": "12", "address_village": "Kalyan", "address_city": "Kalyan", "pin": "421301",
    "state": "Maharashtra", "district": "Thane",
    "bank_name": "State Bank of India", "ifsc": "SBIN0001624", "bank_account": "XXXXXXXX9012",
}
EMIT = "(msg) => window.Udyam.ws.emit(msg)"
RELAY = "(ready) => window.Udyam.portal.relay({ type: 'submit_state', ready })"
NEVER_SENT = {"readback_yes", "user_text", "input_value", "secure_value", "portal_event", "audio"}


async def fill(page, form, status="confirmed"):
    for name, display in form.items():
        await page.evaluate(EMIT, {"type": "field", "name": name, "status": status, "display": display})


async def portal_says(page, ready):
    """The practice portal's word on its Submit button, as portal.js hears it from the iframe."""
    await page.wait_for_function("() => window.Udyam.state.portalReady")
    await asyncio.sleep(0.1)  # Let the iframe's own first report (not ready: nothing typed there) land first.
    await page.evaluate("(ready) => window.Udyam.portal.relay({ type: 'submit_state', ready })", ready)


async def rows(page):
    return await page.evaluate("""() => [...document.querySelectorAll('#review-table .tr.tap')].map((row) => [
      row.dataset.field, row.querySelector('span').textContent, row.querySelector('b').textContent,
      row.classList.contains('is-pending')])""")


@pytest.mark.parametrize("code", LANGS)
def test_the_review_sheet_shows_the_whole_form_in_each_language(server, code):  # noqa: F811
    async def run():
        async with phone(server) as page:
            await page.evaluate("(code) => window.Udyam.config.setLang(code, false)", code)
            words = (await page.evaluate("() => window.Udyam.strings"))[code]
            labels = (await page.evaluate("() => window.Udyam.fieldLabels"))[code]
            await portal_says(page, True)
            await fill(page, {name: value for name, value in FORM.items() if name != "mobile"})
            before = await page.locator(".review-prompt").count()  # One required field is still missing.
            await fill(page, {"mobile": FORM["mobile"]})
            await fill(page, {"address_road": "Station Road"})  # An optional field after: no second card.
            prompt = await page.locator(".review-prompt").all_inner_texts()
            await page.click(".review-open")
            await page.wait_for_selector("#review-sheet:not([hidden])")
            sheet = await page.evaluate("""() => ({
              title: document.querySelector('#review-title').textContent,
              sub: document.querySelector('#review-sub').textContent,
              openPortal: document.querySelector('#btn-review-portal span').textContent,
            })""")
            shown = await rows(page)

            # A field waiting on a check: row is marked pending and review drops back to neutral readiness.
            await fill(page, {"email": "sunita@example.com"}, status="pending")
            waiting = await page.evaluate("""() => [
              window.Udyam.review.isReady(),
              document.querySelector('#review-table .tr.tap[data-field=email]').classList.contains('is-pending')]""")
            await fill(page, {"email": "sunita@example.com"})
            ready_again = await page.evaluate("() => window.Udyam.review.isReady()")

            # Tap a non-vault row: opens inline editor in place (nothing sent until Save).
            await page.click('#review-table .tr.tap[data-field=mobile]')
            editing_val = await page.input_value("#review-table .inline-edit-input")
            await page.click("#review-table .inline-edit-cancel")

            # Open portal: switches to portal and scrolls Submit into view. The owner still presses it.
            await page.wait_for_function("() => window.Udyam.state.portalReady")
            await page.click("#btn-review-portal")
            await page.wait_for_function("""() => document.getElementById('portal-frame').contentDocument
              .getElementById('btn-submit').classList.contains('is-pointed')""")
            portal = await page.evaluate("""() => {
              const doc = document.getElementById('portal-frame').contentDocument;
              return [document.getElementById('pane-portal').classList.contains('active'),
                document.getElementById('review-sheet').hidden, doc.getElementById('confirm').hidden,
                doc.getElementById('final-otp-box').hidden];
            }""")
            await asyncio.sleep(0.2)
            return dict(words=words, labels=labels, before=before, prompt=prompt, sheet=sheet, rows=shown,
                        waiting=waiting, ready_again=ready_again, editing_val=editing_val, portal=portal,
                        sent=sent_types(page), frames=page.sent, errors=page.errors)

    seen = asyncio.run(run())
    words, labels = seen["words"], seen["labels"]
    march, november = DATES[code]

    assert seen["before"] == 0
    assert len(seen["prompt"]) == 1  # Offered once when the form became ready, not again for an optional field.
    assert words["reviewReady"] in seen["prompt"][0] and words["reviewOpen"] in seen["prompt"][0]

    sheet = seen["sheet"]
    assert sheet["title"] == words["reviewTitleReady"]
    assert sheet["sub"] == words["reviewSub"]
    assert sheet["openPortal"] == words["openPortalBtn"]

    shown = {field: (label, value, pending) for field, label, value, pending in seen["rows"]}
    assert set(shown) == set(FORM) | {"address_road"}  # Every filled field, the optional one included.
    for field, (label, _value, pending) in shown.items():
        assert label == labels[field] and not pending, field
    values = {field: value for field, (_label, value, _pending) in shown.items()}
    # What the owner said stays as said; vault fields are bullet-masked; choices and dates are in their language.
    assert values["business_name"] == "Sunita Catering" and values["mobile"] == "9876543210"
    assert values["aadhaar"] == "•••• 0124" and values["bank_account"] == "•••• 9012"
    assert [values[name] for name in ("gender", "divyang", "itr_filed", "gstin")] == [
        words["optFemale"], words["optNo"], words["optYes"], words["optExempted"]]
    assert words_only(values["start_date"]) == words_only(march)
    assert words_only(values["pan_dob"]) == words_only(november)

    assert seen["waiting"] == [False, True]
    assert seen["ready_again"] is True
    assert seen["editing_val"] == FORM["mobile"]

    assert seen["portal"] == [True, True, True, True]  # Portal in front; no confirm and no OTP box opened.
    # The iframe portal gets its scroll by postMessage: the server hears nothing of the sheet.
    assert not set(seen["sent"]) & (NEVER_SENT | {"portal_input"}), seen["sent"]
    assert not any("show_submit" in frame for frame in seen["frames"] if isinstance(frame, str))
    assert seen["errors"] == []


def test_the_open_sheet_follows_a_language_change(server):  # noqa: F811
    async def run():
        async with phone(server) as page:
            await portal_says(page, True)
            await fill(page, FORM)
            await page.click(".review-open")
            await page.wait_for_selector("#review-sheet:not([hidden])")
            english = await rows(page)
            await page.evaluate("() => window.Udyam.config.setLang('kn', false)")
            kannada = await rows(page)
            title = await page.locator("#review-title").inner_text()
            prompt = await page.locator(".review-prompt .rb-label").inner_text()
            strings = await page.evaluate("() => window.Udyam.strings")
            labels = await page.evaluate("() => window.Udyam.fieldLabels")
            return english, kannada, title, prompt, strings, labels, page.errors

    english, kannada, title, prompt, strings, labels, errors = asyncio.run(run())
    en, kn = strings["en"], strings["kn"]
    gender_en = next(row for row in english if row[0] == "gender")
    gender_kn = next(row for row in kannada if row[0] == "gender")
    assert gender_en[1:3] == [labels["en"]["gender"], en["optFemale"]]
    assert gender_kn[1:3] == [labels["kn"]["gender"], kn["optFemale"]]
    assert (title, prompt) == (kn["reviewTitleReady"], kn["reviewReady"])
    assert errors == []


@pytest.mark.parametrize("target", ["practice", "official"])
def test_looks_right_on_the_server_portal_asks_only_for_a_scroll(server, target):  # noqa: F811
    async def run():
        async with phone(server) as page:
            mode = {"type": "portal_mode", "mode": "browser", "target": target}
            if target == "official":
                mode["hostname"] = "udyamregistration.gov.in"
            await page.evaluate(EMIT, mode)
            if target == "practice":  # The server's page says its Submit is unlocked; the real site never says.
                await page.evaluate(RELAY, True)
            await fill(page, FORM)
            await page.click(".review-open")
            page.sent.clear()
            await page.click("#btn-review-portal")
            await asyncio.sleep(0.3)
            active = await page.evaluate("() => document.getElementById('pane-portal').classList.contains('active')")
            frames = [json.loads(frame) for frame in page.sent if isinstance(frame, str) and frame.startswith("{")]
            return frames, active, page.errors

    sent, active, errors = asyncio.run(run())
    asked = [message for message in sent if message.get("type") == "portal_input" and message.get("kind") != "view"
             and message.get("kind") != "resize"]
    # The practice page scrolls to Submit; the real site gets nothing from this sheet.
    assert asked == ([{"type": "portal_input", "kind": "show_submit"}] if target == "practice" else [])
    assert not {message.get("type") for message in sent} & NEVER_SENT
    assert active is True and errors == []


def test_the_sheet_waits_for_the_forms_own_submit_and_says_what_is_left(server):  # noqa: F811
    async def run():
        async with phone(server) as page:
            await portal_says(page, False)  # Every field confirmed, but the portal still wants a plant/unit.
            await fill(page, FORM)
            no_prompt = await page.locator(".review-prompt").count()
            held = await page.evaluate("() => window.Udyam.review.isReady()")
            await portal_says(page, True)  # The plant is added: Submit unlocks, and only now is the form offered.
            prompts = await page.locator(".review-prompt").count()
            ready = await page.evaluate("() => window.Udyam.review.isReady()")
            return no_prompt, held, prompts, ready, page.errors

    no_prompt, held, prompts, ready, errors = asyncio.run(run())
    assert no_prompt == 0 and prompts == 1
    assert held is False and ready is True
    assert errors == []


def test_a_new_check_card_leaves_the_review_button_working(server):  # noqa: F811
    async def run():
        async with phone(server) as page:
            await portal_says(page, True)
            await fill(page, FORM)
            await page.evaluate(EMIT, {"type": "readback", "id": "c9", "lang": "en", "items": [
                {"name": "email", "display": "sunita@example.com"}]})
            await page.evaluate(EMIT, {"type": "readback", "id": "c10", "lang": "en", "items": [
                {"name": "email", "display": "sunita2@example.com"}]})
            state = await page.evaluate("""() => [document.querySelector('.review-open').disabled,
              document.querySelector('.review-prompt').classList.contains('is-cancelled'),
              document.querySelector('.readback-card[data-card-id=c9]').classList.contains('is-cancelled')]""")
            await page.click(".review-open")
            opened = await page.evaluate("() => !document.getElementById('review-sheet').hidden")
            return state, opened, page.errors

    state, opened, errors = asyncio.run(run())
    assert state == [False, False, True]  # Only the older read-back card closed.
    assert opened is True and errors == []


def test_a_closed_portal_closes_the_sheet_until_the_reopened_form_says_submit_is_unlocked(server):  # noqa: F811
    async def run():
        async with phone(server) as page:
            await page.evaluate(EMIT, {"type": "portal_mode", "mode": "browser", "target": "practice"})
            await page.evaluate(RELAY, True)
            await fill(page, FORM)
            await page.click(".review-open")
            await page.wait_for_selector("#review-sheet:not([hidden])")
            before = await page.evaluate("() => [document.getElementById('review-sheet').hidden, window.Udyam.review.isReady()]")
            await page.evaluate(EMIT, {"type": "portal_closed"})
            closed = await page.evaluate("() => [document.getElementById('review-sheet').hidden, window.Udyam.review.isReady()]")
            await page.evaluate(RELAY, True)  # The closed page's last word counts for nothing.
            gone = await page.evaluate("() => window.Udyam.review.isReady()")
            await page.evaluate(EMIT, {"type": "portal_mode", "mode": "browser", "target": "practice"})
            reopened = await page.evaluate("() => window.Udyam.review.isReady()")
            await page.evaluate(RELAY, True)  # The reopened page says it again.
            fresh = await page.evaluate("() => window.Udyam.review.isReady()")
            # The official page leaving its host is the same as closed; back on it, the fields alone decide.
            official = {"type": "portal_mode", "mode": "browser", "target": "official"}
            await page.evaluate(EMIT, official)
            away = await page.evaluate("() => window.Udyam.review.isReady()")
            await page.evaluate(EMIT, {**official, "hostname": "udyamregistration.gov.in"})
            back = await page.evaluate("() => window.Udyam.review.isReady()")
            return before, closed, gone, reopened, fresh, away, back, page.errors

    before, closed, gone, reopened, fresh, away, back, errors = asyncio.run(run())
    assert before == [False, True]
    assert closed == [True, False]  # The sheet closes: "Open portal" can't lead to a dead page.
    assert gone is False
    assert (reopened, fresh) == (False, True)
    assert (away, back) == (False, True)
    assert errors == []


@pytest.mark.parametrize("target", ["practice", "official"])
def test_new_conversation_keeps_the_form_where_it_is(server, target):  # noqa: F811
    async def run():
        async with phone(server) as page:
            mode = {"type": "portal_mode", "mode": "browser", "target": target}
            if target == "official":
                mode["hostname"] = "udyamregistration.gov.in"
            await page.evaluate(EMIT, mode)
            if target == "practice":
                await page.evaluate(RELAY, True)
            await fill(page, FORM)
            before = await page.evaluate("() => window.Udyam.review.isReady()")
            # New conversation on the same connection: the server sends no new portal_mode.
            await page.evaluate("() => window.Udyam.session.clearSessionState()")
            await fill(page, FORM)
            after = await page.evaluate("() => window.Udyam.review.isReady()")
            prompts = await page.locator(".review-prompt").count()
            if target == "practice":
                await page.evaluate(RELAY, True)  # The emptied practice form says so again once refilled.
            fresh = await page.evaluate("() => window.Udyam.review.isReady()")
            # A closed form stays closed through a New conversation.
            await page.evaluate(EMIT, {"type": "portal_closed"})
            await page.evaluate("() => window.Udyam.session.clearSessionState()")
            await fill(page, FORM)
            closed = await page.evaluate("() => window.Udyam.review.isReady()")
            return before, after, prompts, fresh, closed, page.errors

    before, after, prompts, fresh, closed, errors = asyncio.run(run())
    assert before is True and fresh is True and closed is False
    # The official site on its host: the fields alone decide, so it is ready again at once. Practice waits.
    assert after is (target == "official")
    assert prompts >= 1 and errors == []


@pytest.mark.parametrize("field", ["aadhaar", "pan", "bank_account"])
def test_change_on_sensitive_field_opens_secure_entry_not_chat(server, field):  # noqa: F811
    async def run():
        async with phone(server) as page:
            await portal_says(page, True)
            await fill(page, FORM)
            await page.click(".review-open")
            await page.wait_for_selector("#review-sheet:not([hidden])")
            await page.click(f"#review-table .tr.tap[data-field={field}]")
            await page.wait_for_selector("#secure-sheet:not([hidden])")
            return await page.evaluate("""() => ({
              reviewHidden: document.getElementById('review-sheet').hidden,
              secureHidden: document.getElementById('secure-sheet').hidden,
              secureKind: window.Udyam.state.currentSecureKind,
              chatValue: document.getElementById('text-input').value,
              dockMode: document.getElementById('dock').dataset.mode,
            })"""), page.errors

    seen, errors = asyncio.run(run())
    assert seen["reviewHidden"] is True
    assert seen["secureHidden"] is False
    assert seen["secureKind"] == field
    assert seen["chatValue"] == ""
    assert seen["dockMode"] == "voice"
    assert errors == []


def test_keyboard_focus_stays_trapped_inside_the_open_review_sheet(server):  # noqa: F811
    async def run():
        async with phone(server) as page:
            await portal_says(page, True)
            await fill(page, FORM)
            await page.click(".review-open")
            await page.wait_for_selector("#review-sheet:not([hidden])")
            await page.keyboard.press("Tab")
            in_sheet_1 = await page.evaluate("() => document.getElementById('review-sheet').contains(document.activeElement)")
            await page.keyboard.press("Shift+Tab")
            in_sheet_2 = await page.evaluate("() => document.getElementById('review-sheet').contains(document.activeElement)")
            await page.keyboard.press("Escape")
            closed = await page.evaluate("() => document.getElementById('review-sheet').hidden")
            return in_sheet_1, in_sheet_2, closed, page.errors

    in_sheet_1, in_sheet_2, closed, errors = asyncio.run(run())
    assert in_sheet_1 is True and in_sheet_2 is True and closed is True
    assert errors == []
