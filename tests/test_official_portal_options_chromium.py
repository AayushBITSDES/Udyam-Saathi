"""F032: choosing an option in the official form's radio groups and lists (LOCATE_JS's pick).

Local HTML only, in a real Chromium: no server, no external access, nothing submitted. An option may be
picked only on its exact visible text (numbering, case and a bilingual tail aside) or the one "Other"/
"Others" alias; a prefix of a different option, or text two options share, picks nothing, so the fill
fails and the owner picks it on screen. Locating the field itself is #88's ground, not this file's."""

import asyncio
import os

import pytest

from app.official_portal import LOCATE_JS


def radios(*labels):
    return "".join(
        f'<input type="radio" id="r{i}" name="g" value="v{i}"><label for="r{i}">{text}</label>'
        for i, text in enumerate(labels)
    )


def radio_form(*labels):
    return f'<form><div class="form-group"><b>Question</b><span>{radios(*labels)}</span></div></form>'


def select_form(*options):
    opts = "".join(f'<option value="{v}">{text}</option>' for v, text in options)
    return f'<form><div class="form-group"><b>Question</b><select id="sel">{opts}</select></div></form>'


# (name, html, value, expected LOCATE_JS result, id tagged data-saathi)
EXACT = [
    ("numbered bilingual select option",
     select_form(("0", "Type of Organisation"), ("1", "1. Proprietary / एकल स्वामित्व"),
                 ("10", "10. Private Limited Company / प्राइवेट लिमिटेड कंपनी")),
     "Proprietary", {"kind": "select", "option": "1"}, "sel"),
    ("second numbered bilingual select option",
     select_form(("0", "Type of Organisation"), ("1", "1. Proprietary / एकल स्वामित्व"),
                 ("10", "10. Private Limited Company / प्राइवेट लिमिटेड कंपनी")),
     "Private Limited Company", {"kind": "select", "option": "10"}, "sel"),
    ("bilingual tail with no spaces around the slash",
     select_form(("1", "1. Proprietary/एकल स्वामित्व")), "Proprietary",
     {"kind": "select", "option": "1"}, "sel"),
    ("hyphen is punctuation, not a different option",
     select_form(("c", "Cooperative")), "Co-Operative", {"kind": "select", "option": "c"}, "sel"),
    ("exact radio option after its neighbours",
     radio_form("General", "SC", "ST", "OBC"), "OBC", {"kind": "radio", "found": True}, "r3"),
    ("exact radio option, case aside",
     radio_form("General", "SC", "ST", "OBC"), "obc", {"kind": "radio", "found": True}, "r3"),
    ("the GSTIN fixture's Exempted",
     radio_form("Yes", "No", "Exempted"), "Exempted", {"kind": "radio", "found": True}, "r2"),
    ("Others takes the sole Other option",
     radio_form("Male", "Female", "Other"), "Others", {"kind": "radio", "found": True}, "r2"),
    ("an exact Others beats an earlier Other",
     radio_form("Other", "Others"), "Others", {"kind": "radio", "found": True}, "r1"),
]

NOTHING = [
    ("No does not take None", radio_form("None", "Yes"), "No", {"kind": "radio", "found": False}, None),
    ("Male does not take Female", radio_form("Female", "Others"), "Male",
     {"kind": "radio", "found": False}, None),
    ("a state prefix takes neither state",
     select_form(("up", "Uttar Pradesh"), ("uk", "Uttarakhand")), "Uttar",
     {"kind": "select", "option": ""}, "sel"),
    ("a longer value does not take its prefix option",
     select_form(("pl", "Private Limited")), "Private Limited Company",
     {"kind": "select", "option": ""}, "sel"),
    ("a short value does not take the option it prefixes",
     select_form(("10", "Private Limited Company"), ("11", "Public Limited Company")),
     "Private Limited", {"kind": "select", "option": ""}, "sel"),
    ("Partnership does not take Partnership Firm",
     select_form(("pf", "Partnership Firm"), ("llp", "Limited Liability Partnership")), "Partnership",
     {"kind": "select", "option": ""}, "sel"),
    ("two options with the same text pick neither",
     select_form(("y1", "Yes"), ("y2", "Yes")), "Yes", {"kind": "select", "option": ""}, "sel"),
    ("a slash is not always a translation", radio_form("No / Not applicable", "Yes"), "No",
     {"kind": "radio", "found": False}, None),
    ("do not trim the owner's slash suffix", radio_form("No", "Yes"), "No/Yes",
     {"kind": "radio", "found": False}, None),
    ("do not use a radio's internal value as its label",
     '<input id="r0" type="radio" value="Yes">', "Yes", {"kind": "radio", "found": False}, None),
    ("two labels sharing one submission value pick neither",
     select_form(("1", "Yes"), ("1", "No")), "No", {"kind": "select", "option": ""}, "sel"),
    ("the rendered label overrides text content",
     '<select id="sel"><option value="y" label="Yes">No</option></select>', "No",
     {"kind": "select", "option": ""}, "sel"),
    ("an unavailable option is not selected",
     '<select id="sel"><optgroup disabled><option value="y">Yes</option></optgroup></select>', "Yes",
     {"kind": "select", "option": ""}, "sel"),
    ("two Other options are not Others' alias", radio_form("Other", "Other"), "Others",
     {"kind": "radio", "found": False}, None),
]


async def picks(cases):
    playwright = pytest.importorskip("playwright.async_api")
    found = {}
    async with playwright.async_playwright() as p:
        try:
            browser = await p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
        except Exception as exc:
            pytest.skip(f"No Chromium: {type(exc).__name__}")
        page = await browser.new_page()
        for name, html, value, _result, _tagged in cases:
            await page.set_content(html)
            args = {"id": "sel" if "<select" in html else "r0", "label": "Question",
                    "value": value, "tag": "t"}
            result = await page.evaluate(LOCATE_JS, args)
            tagged = await page.evaluate(
                "() => (document.querySelector('[data-saathi=t]') || {}).id || null")
            found[name] = (result, tagged)
        await browser.close()
    return found


def test_exact_or_alias_option_text_picks_that_option():
    found = asyncio.run(picks(EXACT))
    for name, _html, _value, result, tagged in EXACT:
        assert found[name] == (result, tagged), name


def test_prefix_or_ambiguous_option_text_picks_nothing():
    found = asyncio.run(picks(NOTHING))
    for name, _html, _value, result, tagged in NOTHING:
        assert found[name] == (result, tagged), name
