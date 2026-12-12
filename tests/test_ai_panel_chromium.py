"""The "What the AI sees" panel in Chromium: the line naming the model that answered, and the one it took over
from, in the owner's language, cleared by New conversation."""

import asyncio

from tests.test_browser_ui import phone, server  # noqa: F401  (server is a fixture)

EMIT = "(msg) => window.Udyam.ws.emit(msg)"
STATS = "() => { const n = document.getElementById('ai-view-stats'); return [n.hidden, n.textContent, n.className]; }"


def test_the_panel_names_who_answered_and_who_it_took_over_from(server):  # noqa: F811
    async def run():
        async with phone(server) as page:
            before = await page.evaluate(STATS)
            await page.evaluate("window.Udyam.aiView.toggle()")
            await page.evaluate(EMIT, {"type": "ai_stats", "provider": "openai", "model": "gpt-6-luna"})
            plain = await page.evaluate(STATS)
            await page.evaluate(EMIT, {"type": "ai_stats", "provider": "sarvam", "model": "glm5.3-flash",
                                       "failover": {"from": "openai", "reason": "stall"}})
            over = await page.evaluate(STATS)
            await page.evaluate("window.Udyam.config.setLang('hi', false)")
            hindi = await page.evaluate(STATS)
            await page.evaluate("window.Udyam.session.clearTranscript()")
            return before, plain, over, hindi, await page.evaluate(STATS), page.errors

    before, plain, over, hindi, cleared, errors = asyncio.run(run())
    assert before[0] is True
    assert plain[:2] == [False, "Answered by OpenAI · gpt-6-luna"] and "is-failover" not in plain[2]
    assert over[1] == "Answered by Sarvam · glm5.3-flash\nOpenAI took too long, so Sarvam took over."
    assert "is-failover" in over[2]
    assert hindi[1] == "जवाब दिया: Sarvam · glm5.3-flash\nOpenAI ने बहुत देर लगाई, इसलिए Sarvam ने जवाब दिया।"
    assert cleared[0] is True and cleared[1] == ""
    assert errors == []
