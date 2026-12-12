"""The privacy receipt card in Chromium: from the menu (a real server answer) and after Submit, in the owner's
language."""

import asyncio

from tests.test_browser_ui import phone, server  # noqa: F401  (server is a fixture)

EMIT = "(msg) => window.Udyam.ws.emit(msg)"
CARDS = """() => Array.from(document.querySelectorAll('.receipt-card')).map((card) => ({
  title: card.querySelector('.readback-title').textContent,
  tiles: Array.from(card.querySelectorAll('.readback-item')).map((t) =>
    [t.querySelector('dt').textContent, t.querySelector('dd').textContent]),
  lines: Array.from(card.querySelectorAll('.receipt-lines li')).map((li) => li.textContent),
}))"""


def test_the_menu_shows_the_receipt_and_submit_brings_it_in_hindi(server):  # noqa: F811
    async def run():
        async with phone(server) as page:
            label = await page.text_content("#btn-receipt .menu-label")
            await page.click("#btn-menu")
            await page.click("#btn-receipt")
            await page.wait_for_selector(".receipt-card")
            first = await page.evaluate(CARDS)
            await page.evaluate("window.Udyam.config.setLang('hi', false)")
            hindi_label = await page.text_content("#btn-receipt .menu-label")
            await page.evaluate(EMIT, {"type": "privacy_receipt", "model_messages": 14, "ids_hidden": 2,
                                       "vault": ["aadhaar", "pan", "bank_account"], "photos": 1})
            return label, first, hindi_label, await page.evaluate(CARDS), page.errors

    label, first, hindi_label, cards, errors = asyncio.run(run())
    assert label == "Privacy receipt" and hindi_label == "प्राइवेसी रसीद"
    assert first == [{
        "title": "Privacy receipt",
        "tiles": [["Times the AI was asked", "0"], ["IDs masked before reaching the AI", "0"],
                  ["Photos read (this app kept no copy)", "0"]],
        "lines": ["Nothing in the secure box yet.",
                  "What you type or say in the chat can be sent to the AI. Give Aadhaar, PAN and bank account only in the "
                  "secure box.",
                  "Enter OTPs only on the portal form, not in the chat.",
                  "This app keeps nothing from this conversation once it ends. The AI, speech and photo-reading "
                  "services keep data under their own policies, and your own photos stay on your device."],
    }]
    hindi = cards[1]
    assert hindi["title"] == "प्राइवेसी रसीद"
    assert [value for _, value in hindi["tiles"]] == ["14", "2", "1"]
    assert hindi["lines"][0] == "सुरक्षित बॉक्स में रखे गए, जो इन्हें कभी AI को नहीं भेजता: आधार, पैन, बैंक खाता"
    assert errors == []
