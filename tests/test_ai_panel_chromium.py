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


def test_the_panel_shows_how_fast_the_reply_came(server):  # noqa: F811
    async def run():
        async with phone(server) as page:
            await page.evaluate(EMIT, {"type": "ai_stats", "provider": "openai", "model": "gpt-6-luna",
                                       "first_words_ms": 1380, "first_audio_ms": 2104, "stt_ms": 612})
            full = await page.evaluate(STATS)
            await page.evaluate(EMIT, {"type": "ai_stats", "provider": "openai", "model": "gpt-6-luna",
                                       "first_words_ms": 940})
            text_only = await page.evaluate(STATS)
            await page.evaluate("window.Udyam.config.setLang('ta', false)")
            return full, text_only, await page.evaluate(STATS), page.errors

    full, text_only, tamil, errors = asyncio.run(run())
    assert full[1] == ("Answered by OpenAI · gpt-6-luna\n"
                       "First words 1.4 s · first audio 2.1 s · speech to text 0.6 s")
    assert text_only[1] == "Answered by OpenAI · gpt-6-luna\nFirst words 0.9 s"
    assert tamil[1].endswith("முதல் சொற்கள் 0.9 விநாடியில்")
    assert errors == []


def test_the_test_switches_show_only_when_the_server_allows_them(server):  # noqa: F811
    buttons = "() => ['model', 'voice'].map((p) => { const b = document.getElementById('btn-switch-' + p); " \
              "return [b.hidden, b.getAttribute('aria-checked'), b.textContent.trim()]; })"

    async def run():
        async with phone(server) as page:
            hidden = await page.evaluate(buttons)
            await page.evaluate("window.Udyam.state.config.switches = true; window.Udyam.switches.render()")
            await page.evaluate("document.getElementById('btn-switch-voice').click()")
            await asyncio.sleep(0.1)
            asked = [m for m in page.sent if '"test_switch"' in m]
            await page.evaluate(EMIT, {"type": "test_switches", "model": False, "voice": True})
            voice_on = await page.evaluate(buttons), await page.evaluate("window.Udyam.state.voiceDown")
            toast = await page.text_content("#toast-bar")
            await page.evaluate(EMIT, {"type": "ai_stats", "provider": "sarvam", "model": "glm5.3-flash",
                                       "failover": {"from": "openai", "reason": "switch"}})
            line = await page.evaluate(STATS)
            await page.evaluate("window.Udyam.config.setLang('hi', false)")
            hindi = await page.evaluate(buttons)
            await page.evaluate(EMIT, {"type": "test_switches", "model": False, "voice": False})
            return hidden, asked, voice_on, toast, line, hindi, await page.evaluate("window.Udyam.state.voiceDown"), \
                page.errors

    hidden, asked, (voice_on, down), toast, line, hindi, down_after, errors = asyncio.run(run())
    assert [state[0] for state in hidden] == [True, True]
    assert asked == ['{"type":"test_switch","part":"voice","on":true}']
    assert voice_on[1][:2] == [False, "true"] and voice_on[0][1] == "false" and down is True
    assert toast == "Sarvam voice switched off. The phone's own voice takes over."
    assert line[1].endswith("OpenAI was switched off for the test, so Sarvam took over.")
    assert hindi[0][2] == "टेस्ट: AI मॉडल बंद" and down_after is False
    assert errors == []


def test_hands_free_comes_back_after_the_voice_switch(server):  # noqa: F811
    from tests.test_browser_ui import SLOW_MIC

    async def run():
        async with phone(server, SLOW_MIC) as page:
            await page.evaluate("Object.assign(window.Udyam.state.config, { live: true, llm: true, switches: true })")
            # This server has no Sarvam and would answer live_start with "off": play the server's part here.
            await page.evaluate("window.Udyam.state.ws.send = () => {}")
            await page.evaluate("void window.Udyam.live.start()")
            await page.evaluate("window.__grant()")
            await asyncio.sleep(0.3)
            await page.evaluate("window.Udyam.live.onState({ on: true })")
            before = await page.evaluate("window.Udyam.live.isWanted()")
            # The server's order: the switch first, then listening stops.
            await page.evaluate(EMIT, {"type": "test_switches", "model": False, "voice": True})
            await page.evaluate(EMIT, {"type": "live_state", "on": False, "reason": "stopped"})
            during = await page.evaluate("window.Udyam.live.isWanted()")
            await page.evaluate(EMIT, {"type": "test_switches", "model": False, "voice": False})
            await asyncio.sleep(0.3)
            return before, during, await page.evaluate("window.Udyam.live.isWanted()"), page.errors

    before, during, after, errors = asyncio.run(run())
    assert (before, during, after) == (True, False, True)
    assert errors == []


def test_a_late_config_answer_keeps_the_switches_the_socket_confirmed(server):  # noqa: F811
    async def run():
        async with phone(server) as page:
            await page.evaluate("window.Udyam.state.config.switches = true; window.Udyam.switches.render()")
            await page.evaluate(EMIT, {"type": "test_switches", "model": True, "voice": True})
            await page.evaluate("window.Udyam.config.fetchConfig()")  # /api/config answering late.
            kept = await page.evaluate("[window.Udyam.state.voiceDown, window.Udyam.switches.isOn('model')]")
            await page.evaluate(EMIT, {"type": "hello", "config": {"llm": False, "sarvam": False, "switches": True}})
            cleared = await page.evaluate("[window.Udyam.state.voiceDown, window.Udyam.switches.isOn('model')]")
            return kept, cleared, page.errors

    kept, cleared, errors = asyncio.run(run())
    assert kept == [True, True]  # The server still has them switched off for this socket.
    assert cleared == [False, False]  # A new socket's hello is a new session.
    assert errors == []
