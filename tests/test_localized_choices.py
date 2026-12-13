"""Exercise the real choice widget and all fixed portal values in Chromium."""

import asyncio

from app.fields import CHOICES
from app.session import LANG_NAMES
from tests.test_browser_ui import phone


def test_fixed_choices_localize_without_changing_portal_values(live_server):
    async def run():
        async with phone(live_server) as page:
            labels = await page.evaluate("""choices => {
              const U = window.Udyam;
              return Object.fromEntries(U.i18n.LANGS.map(lang => [lang,
                Object.entries(choices).flatMap(([name, values]) =>
                  values.map(value => U.progress.displayValue(name, value, lang)))
              ]));
            }""", CHOICES)
            assert set(labels) == set(LANG_NAMES)
            assert labels["en"] == [value for options in CHOICES.values() for value in options]
            for lang, translated in labels.items():
                if lang != "en":
                    assert all(label and label != raw for label, raw in zip(translated, labels["en"])), lang

            await page.evaluate("""values => {
              const U = window.Udyam;
              U.ws.emit({type: "input_box", id: "org", name: "organisation_type", lang: "en",
                         kind: "choice", options: values.map(value => ({value, label: value}))});
            }""", CHOICES["organisation_type"])
            await page.click("#btn-lang-pill")
            await page.click(".lang-card[data-code='hi']")
            await page.click("#btn-lang-proceed")
            options = page.locator(".choice-row[data-box='org'] .choice-item")
            assert await options.all_text_contents() == labels["hi"][:11]
            assert await options.first.inner_text() == "एकल स्वामित्व"
            await page.evaluate("window.Udyam.ws.send = msg => { window.lastSent = msg; return true; }")
            await options.first.click()
            assert await page.evaluate("window.lastSent") == {
                "type": "input_value", "box": "org", "value": "Proprietary"
            }
            await page.evaluate("""() => {
              const U = window.Udyam;
              U.ws.emit({type: "field", name: "organisation_type", status: "confirmed", display: "Proprietary"});
              U.ws.emit({type: "transcript", input: "organisation_type", text: "Proprietary"});
              U.ws.emit({type: "transcript", text: "Services"});
            }""")
            assert (await page.locator(".msg-row.owner .msg-text").all_text_contents())[-2:] == [
                "एकल स्वामित्व", "Services"
            ]
            await page.click("#btn-menu")
            await page.click("#btn-review")
            row = page.locator("#review-table [data-field='organisation_type']")
            assert "एकल स्वामित्व" in await row.inner_text()
            assert not page.errors

    asyncio.run(run())
