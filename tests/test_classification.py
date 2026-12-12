"""The skill and standalone practice form must agree with the classification tool."""

import asyncio
import os
from itertools import product

import pytest

from app.agent import instructions
from app.tools import CLASSIFICATION_BANDS, classify


def test_model_gets_the_april_2025_limits_in_crores():
    prompt = instructions()
    assert "{{classification_limits}}" not in prompt
    assert """`classify` applies these limits (higher one wins if either limit is crossed):
- Micro: investment up to ₹2.5 crore, turnover up to ₹10 crore.
- Small: investment up to ₹25 crore, turnover up to ₹100 crore.
- Medium: investment up to ₹125 crore, turnover up to ₹500 crore.""" in prompt


def test_portal_and_tool_agree_at_every_boundary(live_server):
    playwright = pytest.importorskip("playwright.sync_api")
    # Zero and one rupee below, at and above each limit, including mixed bands.
    investments, turnovers = [0], [0]
    for _, investment, turnover in CLASSIFICATION_BANDS:
        for delta in (-1, 0, 1):
            investments.append(investment + delta)
            turnovers.append(turnover + delta)
    cases = list(product(investments, turnovers))

    async def tool_labels():
        return [await classify(*case) for case in cases]

    labels = asyncio.run(tool_labels())
    with playwright.sync_playwright() as p:
        try:
            browser = p.chromium.launch(executable_path=os.getenv("PORTAL_CHROMIUM") or None)
        except playwright.Error:
            pytest.skip("Chromium not available")
        try:
            page = browser.new_page()
            page.goto(live_server + "/portal/")
            actual = page.evaluate("cases => cases.map(([i, t]) => classify(i, t))", cases)
        finally:
            browser.close()
    for case, label, result in zip(cases, labels, actual, strict=True):
        expected = "Above Medium" if label == "Above the Medium limits." else label
        assert result == expected, case
