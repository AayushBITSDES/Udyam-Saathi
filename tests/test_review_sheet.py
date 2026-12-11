"""The review sheet (web/review.js) outside a browser: its words in all 10 languages, that it only ever sends the
portal a scroll, and that the server-side portal scrolls to Submit without pressing anything, and only on the
practice page. tests/test_browser_review.py shows the sheet itself in a real Chromium."""

import asyncio
import re
from pathlib import Path

import pytest

from app.browser_portal import OWNER_ONLY
from app.official_portal import OfficialDriver
from tests.test_browser_portal import FakeCdp, FakePage, driver_for
from tests.test_i18n_strings import UI_LANGS, string_tables

WEB = Path(__file__).resolve().parent.parent / "web"
REVIEW_KEYS = {"reviewReady", "reviewReadyText", "reviewOpen", "reviewTitle", "reviewSub", "reviewChange",
               "reviewChangeText", "reviewNotReady", "reviewPortalStep", "reviewPortalGone", "reviewSubmitNote", "reviewLooksRight"}


def review_table():
    return dict(string_tables())["i18n-review.js"]


@pytest.mark.parametrize("code", UI_LANGS)
def test_every_review_word_is_written_in_each_language(code):
    words, english = review_table()[code], review_table()["en"]
    assert set(words) == REVIEW_KEYS == set(english)
    assert all(text.strip() for text in words.values())
    if code != "en":
        assert all(words[key] != english[key] for key in REVIEW_KEYS)  # Nothing falls back to English.
    # The line Change puts in the chat box names the field once.
    assert words["reviewChangeText"].count("{field}") == 1
    # "Submit" is the word on the portal's own button, so the owner can find it on the English form.
    for key in ("reviewReadyText", "reviewSubmitNote", "reviewLooksRight"):
        assert "Submit" in words[key], (code, key)


def test_the_review_strings_load_before_the_code_that_uses_them():
    scripts = re.findall(r'<script src="([^"]+)"></script>', (WEB / "index.html").read_text())
    assert scripts.index("i18n-review.js") < scripts.index("base.js")
    for name in ("cards.js", "portal.js", "screens.js"):  # U.progress, U.portal and U.ui exist when review.js runs.
        assert scripts.index(name) < scripts.index("review.js")
    assert scripts.index("review.js") < scripts.index("app.js")


def test_the_sheet_sends_nothing_but_a_scroll():
    """Display only: no value, confirmation, chat message or OTP leaves review.js. It may ask the portal to show
    Submit, and nothing else."""
    source = (WEB / "review.js").read_text()
    sent = re.findall(r"(?:U\.ws\.send|postToPortal)\(\{([^}]*)\}", source)
    assert [" ".join(message.split()) for message in sent] == [
        'type: "show_submit"', 'type: "portal_input", kind: "show_submit"']
    assert ".click()" not in source and "readback_yes" not in source and "user_text" not in source


def test_the_practice_portal_only_scrolls_submit_into_view():
    portal = (WEB / "portal" / "submit.js").read_text()
    show = portal.split("function showSubmit()", 1)[1].split("\n}\n", 1)[0]
    assert "scrollIntoView" in show and ".click(" not in show and "confirmThenSubmit" not in show
    assert 'data.type === "show_submit") showSubmit();' in portal


def test_the_server_portal_scrolls_to_submit_and_presses_nothing():
    async def go():
        page = FakePage()
        driver = driver_for(page)
        await driver.owner_input({"kind": "show_submit"})
        await driver.close()
        return page.log, driver.cdp.sent

    log, cdp = asyncio.run(go())
    assert ("post", {"type": "show_submit"}) in log
    assert not [entry for entry in log if entry[0] in ("click", "check", "fill", "type", "press")]
    assert not [params for method, params in cdp if method.startswith("Input.")]
    assert not {entry[1] for entry in log if entry[0] == "click"} & OWNER_ONLY


def test_the_official_site_gets_no_message_from_the_review_sheet():
    async def send(_event):
        return None

    async def go():
        page = FakePage()
        driver = OfficialDriver(page, FakeCdp(), send)
        for task in (driver.watcher, driver.worker, driver.typist):
            task.cancel()
        await driver.owner_input({"kind": "show_submit"})
        await asyncio.sleep(0.05)
        await driver.close()
        return page.log

    log = asyncio.run(go())
    assert not [entry for entry in log if entry[0] == "post"]
