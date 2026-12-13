"""Each of the 10 languages on the phone in a real Chromium: field names and values, the read-back card, the OTP
box, pop-ups, every server error and the portal's screen-reader label. Skipped like tests/test_browser_ui.py when
Playwright or Chromium is missing (CI installs both and fails on a skip)."""

import asyncio

import pytest

from tests.test_browser_ui import phone, server  # noqa: F401 (server is a fixture)

LANGS = ("en", "hi", "gu", "bn", "mr", "pa", "kn", "te", "ta", "ml")
SAME_AS_ENGLISH = {"f_pan", "f_gstin", "f_ifsc", "kindPan"}  # Official terms, written the same in every language.
# 5 March 2020 and 23 November 1990 as each language writes them, in English digits like a PAN card (CLDR long
# dates; commas aside, so a small punctuation change in Chromium's ICU doesn't fail it, while a wrong month, digit
# or order does). Some Chromium builds have no Punjabi date data, so Punjabi comes from the month names in
# i18n-fields.js, in CLDR's order.
DATES = {
    "en": ("5 March 2020", "23 November 1990"),
    "hi": ("5 मार्च 2020", "23 नवंबर 1990"),
    "gu": ("5 માર્ચ, 2020", "23 નવેમ્બર, 1990"),
    "bn": ("5 মার্চ, 2020", "23 নভেম্বর, 1990"),
    "mr": ("5 मार्च, 2020", "23 नोव्हेंबर, 1990"),
    "pa": ("5 ਮਾਰਚ 2020", "23 ਨਵੰਬਰ 1990"),
    "kn": ("ಮಾರ್ಚ್ 5, 2020", "ನವೆಂಬರ್ 23, 1990"),
    "te": ("5 మార్చి, 2020", "23 నవంబర్, 1990"),
    "ta": ("5 மார்ச், 2020", "23 நவம்பர், 1990"),
    "ml": ("2020 മാർച്ച് 5", "1990 നവംബർ 23"),
}
# What the server sends for the Form card (DD/MM/YYYY dates) and the read-back card ("5 March 2020").
CHIPS = {"business_name": "Ravi Stores", "gender": "Female", "divyang": "No", "itr_filed": "Yes",
         "gstin": "Exempted", "start_date": "05/03/2020", "pan_dob": "23/11/1990"}


def words_only(text):
    return text.replace(",", " ").split()


@pytest.mark.parametrize("code", LANGS)
def test_each_language_shows_its_own_words_on_screen(server, code):  # noqa: F811
    async def run():
        async with phone(server) as page:
            emit = "(msg) => window.Udyam.ws.emit(msg)"
            strings = await page.evaluate("() => window.Udyam.strings")
            # Set while the phone is still in English, so the switch below has to re-label what is already there.
            for name, display in CHIPS.items():
                await page.evaluate(emit, {"type": "field", "name": name, "status": "confirmed", "display": display})
            await page.evaluate(emit, {"type": "portal_mode", "mode": "browser", "target": "practice"})
            # A "Please check" card still open in English when the owner switches: it changes language too.
            await page.evaluate(emit, {"type": "readback", "id": "c1", "lang": "en", "sections": ["owner"], "items": [
                {"name": "business_name", "display": "Ravi Stores"}, {"name": "divyang", "display": "No"},
                {"name": "gender", "display": "Female"}, {"name": "itr_filed", "display": "Yes"},
                {"name": "gstin", "display": "Exempted"}, {"name": "start_date", "display": "5 March 2020"}]})
            portal_before = await page.locator(".portal-keys").get_attribute("aria-label")
            await page.evaluate("(code) => window.Udyam.config.setLang(code, false)", code)
            portal_label = await page.locator(".portal-keys").get_attribute("aria-label")
            form_card = await page.evaluate("""() => [...document.querySelectorAll('#progress-body [data-i18n]')]
              .map((node) => [node.dataset.i18n, node.textContent])""")
            chips = await page.evaluate("""(names) => names.map((name) =>
              document.querySelector(`#chip-${name} .field-value`).textContent)""", list(CHIPS))
            card_title = await page.locator(".readback-title").inner_text()
            card_button = await page.locator(".readback-yes-btn").inner_text()
            card_labels = await page.locator(".readback-label").all_inner_texts()
            no_date_data = await page.evaluate("""() => {  // A browser with no date data for this language.
              const supported = Intl.DateTimeFormat.supportedLocalesOf;
              Intl.DateTimeFormat.supportedLocalesOf = () => [];
              try {
                return window.Udyam.progress.displayValue('start_date', '05/03/2020');
              } finally {
                Intl.DateTimeFormat.supportedLocalesOf = supported;
              }
            }""")
            card_values = await page.locator(".readback-value").all_inner_texts()
            error_keys = sorted(key for key in strings["en"] if key.startswith("err"))
            for key in error_keys:
                await page.evaluate("(message) => window.Udyam.ws.emit({ type: 'error', message })", strings["en"][key])
            await page.evaluate("window.Udyam.ws.emit({ type: 'error', message: 'Some new error' })")
            errors = [text.strip() for text in await page.locator(".bubble-error").all_inner_texts()]
            await page.evaluate("window.Udyam.secure.openOtpSheet('aadhaar')")
            otp_title = await page.locator("#secure-title").inner_text()
            otp_hint = await page.locator("#secure-hint").inner_text()
            await page.fill("#secure-input", "123")
            await page.click("#btn-secure-submit")
            otp_error = await page.locator("#secure-error").inner_text()
            offline = await page.evaluate("""() => {
              const U = window.Udyam, ws = U.state.ws;
              U.state.ws = null;
              U.ws.send({ type: 'noop' });
              U.state.ws = ws;
              return document.getElementById('toast-bar').textContent;
            }""")
            return dict(strings=strings, portal_before=portal_before, portal_label=portal_label, form_card=form_card,
                        chips=chips, card_title=card_title, card_button=card_button, card_labels=card_labels,
                        no_date_data=no_date_data, card_values=card_values,
                        error_keys=error_keys, errors=errors, otp=(otp_title, otp_hint, otp_error), offline=offline,
                        page_errors=page.errors)

    seen = asyncio.run(run())
    words, english = seen["strings"][code], seen["strings"]["en"]
    assert [key for key in english if not words.get(key)] == []  # Nothing missing, so nothing falls back.
    if code != "en":
        assert {key for key in english if words[key] == english[key]} <= SAME_AS_ENGLISH
    march, november = DATES[code]

    # Form card: group and field names, and the values, all in this language after the switch.
    form_card = seen["form_card"]
    assert len(form_card) == 40 and all(text == words[key] for key, text in form_card), form_card
    chips = dict(zip(CHIPS, seen["chips"]))
    assert chips["business_name"] == "Ravi Stores"  # What the owner typed stays as typed.
    assert [chips[name] for name in ("gender", "divyang", "itr_filed", "gstin")] == [
        words["optFemale"], words["optNo"], words["optYes"], words["optExempted"]]
    assert words_only(chips["start_date"]) == words_only(march)
    assert words_only(chips["pan_dob"]) == words_only(november)
    assert all(char.isascii() for char in chips["start_date"] + chips["pan_dob"] if char.isdigit())

    # Read-back card ("Please check"), opened in English before the switch: title, labels, values and button.
    assert (seen["card_title"], seen["card_button"]) == (words["pleaseCheck"], words["correctBtn"])
    assert seen["card_labels"] == [words[f"f_{name}"] for name in
                                   ("business_name", "divyang", "gender", "itr_filed", "gstin", "start_date")]
    values = seen["card_values"]
    assert values[:5] == ["Ravi Stores", words["optNo"], words["optFemale"], words["optYes"], words["optExempted"]]
    assert words_only(values[5]) == words_only(march)
    assert all(char.isascii() for char in values[5] if char.isdigit())
    assert seen["no_date_data"] == f"5 {words['months'].split(', ')[2]} 2020"

    # Every error the server can send (28 of them), and an unknown one shown as it came.
    assert len(seen["error_keys"]) >= 28
    assert seen["errors"] == [words[key] for key in seen["error_keys"]] + ["Some new error"]

    assert seen["otp"] == (words["otpTitle"], words["otpHint"], words["otpErr"])
    assert seen["offline"] == words["toastOffline"]
    assert seen["portal_before"] == english["portalKeysAria"]
    assert seen["portal_label"] == words["portalKeysAria"]  # A screen reader hears the new language too.
    assert seen["page_errors"] == []
