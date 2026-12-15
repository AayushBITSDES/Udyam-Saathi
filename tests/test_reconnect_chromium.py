"""A dropped connection in a real Chromium: the phone reconnects to the same conversation and nothing the owner
did is lost. Skipped unless Python Playwright and a Chromium are installed (CI installs both and fails on a skip)."""

import asyncio
import re
from contextlib import suppress
from types import SimpleNamespace

from app import main
from app.agent import Agent
from app.link import LINKS
from tests.conftest import FakeResponses, calls, function_call, say
from tests.test_browser_ui import phone, server  # noqa: F401  (server is a fixture)

ORG = "Proprietary"
BUSINESS = "Sunita Catering"
ASK_NAME = "What is your business called?"
CHECK = "Please check the business name."
SAVED = "Saved. Next, your mobile number."


class SlowResponses(FakeResponses):
    """The scripted model, with one reply held back so it lands while the phone is away."""

    def __init__(self, *replies, slow_call, delay):
        super().__init__(*replies)
        self.slow_call, self.delay = slow_call, delay

    async def create(self, **kwargs):
        if len(self.calls) == self.slow_call:
            await asyncio.sleep(self.delay)
        return await super().create(**kwargs)


CLOSES = []  # Closes the page asked for, held until they finish.


class Pipe:
    """One page socket passed through to the real server, which the test can cut from either side. Once cut,
    what the server sends is lost, as it is when the hall wifi drops and the server has not noticed yet."""

    def __init__(self, ws):
        self.ws, self.server = ws, ws.connect_to_server()
        self.cut, self.up, self.down, self.lost = False, [], [], []
        self.waiting = None  # A list while what the server sends is held back (the wifi is slow to deliver it).
        ws.on_message(self.to_server)
        self.server.on_message(self.to_page)
        # A drop closes neither side for the other: the test decides what each side sees. A close the page asks
        # for goes through, to the server too (unless the test already cut the connection).
        ws.on_close(self.page_closed)
        self.server.on_close(lambda *_: None)

    def page_closed(self, code=None, reason=None):
        async def finish():
            with suppress(Exception):
                await self.ws.close(code=code or 1000, reason=reason or "")
            if not self.cut:
                self.cut = True
                with suppress(Exception):
                    await self.server.close(code=code or 1000, reason=reason or "")

        CLOSES.append(asyncio.ensure_future(finish()))

    def to_server(self, message):
        if not self.cut:
            self.up.append(message)
            self.server.send(message)

    def to_page(self, message):
        if self.cut:
            self.lost.append(message)
        elif self.waiting is not None:
            self.waiting.append(message)
        else:
            self.down.append(message)
            self.ws.send(message)

    async def drop_page_side(self):
        """The page loses the connection; the server's socket stays open and keeps sending into nothing."""
        self.cut = True
        await self.ws.close()

    async def drop_both_sides(self):
        """Both ends see the connection go (1001: going away, as a proxy or a network change closes it)."""
        self.cut = True
        await self.server.close(code=1001)
        await self.ws.close(code=1001)


FORM_VALUE = """(name) => {
  const doc = document.getElementById('portal-frame').contentDocument;
  const el = doc && doc.getElementById('f-' + name);
  return el ? (el.dataset.raw || el.value || '') : null;
}"""


async def form(page, name):
    return await page.evaluate(FORM_VALUE, name)


async def times_said(page, text):
    return await page.evaluate("(text) => document.getElementById('transcript').innerText.split(text).length - 1", text)


async def wait_live(page, pipes, count):
    """Waits for the page's socket number `count` to open and its first message to be handled."""
    for _ in range(300):
        if len(pipes) >= count:
            break
        await asyncio.sleep(0.05)
    await page.wait_for_function(
        "() => window.Udyam.state.wsConnected && window.Udyam.state.portalTarget === 'practice'", timeout=15000,
    )
    await asyncio.sleep(0.5)


def test_a_dropped_connection_keeps_the_form_card_chat_and_language(server, monkeypatch):
    responses = SlowResponses(
        calls(function_call("save_field", name="organisation_type", value=ORG)),
        say(ASK_NAME),
        calls(
            function_call("save_field", name="business_name", value=BUSINESS),
            function_call("read_back", names=["business_name"]),
        ),
        say(CHECK),
        say(SAVED),
        slow_call=2, delay=0.6,
    )
    monkeypatch.setitem(main.app.state._state, "assistant", Agent(SimpleNamespace(responses=responses)))
    pipes, plan = [], ["pipe", "pipe", "refuse", "pipe"]
    at_resume = {}

    async def route(ws):
        step = plan[len(pipes)] if len(pipes) < len(plan) else "pipe"
        if step == "refuse":  # A reconnect attempt that fails before the server ever sees it.
            pipes.append(None)
            await ws.close()
            return
        if len(pipes) == 3:
            at_resume["lost"] = list(pipes[1].lost)
        pipes.append(Pipe(ws))

    async def before(page):
        await page.route_web_socket(re.compile(r"/ws(\?|$)"), route)

    async def run():
        async with phone(server, before=before) as page:
            await page.wait_for_function("() => window.Udyam.state.portalTarget === 'practice'")
            await page.evaluate("window.Udyam.config.setLang('ta', true)")
            lang_label = await page.text_content("#lang-label")

            # Before the drop: a choice the owner gave is on the form.
            await page.evaluate("(text) => window.Udyam.messages.sendUserText(text)", "proprietary")
            await page.wait_for_function("(text) => document.getElementById('transcript').innerText.includes(text)", arg=ASK_NAME)
            await page.wait_for_function(f"() => ({FORM_VALUE})('organisation_type') === {ORG!r}")

            # 1. The connection drops on both sides, and the phone reconnects.
            await pipes[0].drop_both_sides()
            await wait_live(page, pipes, 2)
            after_first = {
                "org": await form(page, "organisation_type"),
                "asked": await times_said(page, ASK_NAME),
                "notes": await page.locator("#transcript .bubble-system").count(),
                "lang": await page.evaluate("window.Udyam.state.lang"),
                "label": await page.text_content("#lang-label"),
            }
            # On main this failed: a reconnect started a new conversation, and the phone cleared all of it.
            assert after_first == {"org": ORG, "asked": 1, "notes": 0, "lang": "ta", "label": lang_label}

            # 2. The owner answers; the page loses the connection before the reply arrives, the server does not
            # notice, the next attempt fails, and the one after gets through.
            await page.evaluate("(text) => window.Udyam.messages.sendUserText(text)", BUSINESS)
            pipe = pipes[1]
            for _ in range(100):  # The server has the message once it says it is thinking.
                if any('"type":"thinking","on":true' in m for m in pipe.down if isinstance(m, str)):
                    break
                await asyncio.sleep(0.05)
            await pipe.drop_page_side()
            await wait_live(page, pipes, 4)
            await page.wait_for_function(
                "(text) => document.getElementById('transcript').innerText.includes(text)", arg=CHECK, timeout=15000,
            )
            await page.wait_for_selector(".readback-card:not(.is-confirmed):not(.is-cancelled) .readback-yes-btn")
            await asyncio.sleep(0.5)
            after_second = {
                "org": await form(page, "organisation_type"),
                "asked": await times_said(page, ASK_NAME),
                "checked": await times_said(page, CHECK),
                "cards": await page.locator(".readback-card").count(),
                "notes": await page.locator("#transcript .bubble-system").count(),
                "lang": await page.evaluate("window.Udyam.state.lang"),
            }

            # 3. The check card kept from before the drop still confirms, and the form fills.
            await page.click(".readback-card:not(.is-confirmed):not(.is-cancelled) .readback-yes-btn")
            await page.wait_for_function(f"() => ({FORM_VALUE})('business_name') === {BUSINESS!r}", timeout=15000)
            await page.wait_for_function(
                "(text) => document.getElementById('transcript').innerText.includes(text)", arg=SAVED,
            )
            for p in pipes:
                if p is not None:
                    p.cut = True
                    await p.server.close()
            return after_second, page.errors

    after_second, errors = asyncio.run(run())
    # The reply, the card and the form update all went to the dead socket, and the phone still got each once.
    assert any('"type":"readback"' in m for m in at_resume["lost"]), "the reply was not lost before the resume"
    assert after_second == {"org": ORG, "asked": 1, "checked": 1, "cards": 1, "notes": 0, "lang": "ta"}
    assert errors == []


def test_reloading_the_page_ends_its_conversation_at_once(server, monkeypatch):
    """A reload says goodbye: the server does not keep the old conversation (and its portal page) for a phone
    that will never come back to it."""
    monkeypatch.setitem(main.app.state._state, "assistant", Agent(SimpleNamespace(responses=FakeResponses())))
    async def run():
        async with phone(server) as page:
            token = await page.evaluate("window.Udyam.state.resumeToken")
            assert token in LINKS
            await page.reload()
            await page.wait_for_function(
                "(old) => window.Udyam && window.Udyam.state.resumeToken && window.Udyam.state.resumeToken !== old",
                arg=token,
            )
            for _ in range(60):
                if token not in LINKS:
                    break
                await asyncio.sleep(0.05)
            return token, await page.evaluate("window.Udyam.state.resumeToken"), page.errors

    old, new, errors = asyncio.run(run())
    assert old not in LINKS  # On close code 1001 it would wait RESUME_SECONDS for a phone that is gone.
    assert errors == []


def test_a_reset_the_server_never_got_starts_a_new_conversation_when_the_phone_comes_back(server, monkeypatch):
    """The owner pressed Reset as the wifi went: the screen cleared, but the server never heard. Coming back, the
    phone must not carry on the old conversation (whose fills it no longer shows); it starts a new one."""
    responses = FakeResponses(calls(function_call("save_field", name="organisation_type", value=ORG)), say(ASK_NAME))
    monkeypatch.setitem(main.app.state._state, "assistant", Agent(SimpleNamespace(responses=responses)))
    pipes = []

    async def route(ws):
        pipes.append(Pipe(ws))

    async def before(page):
        await page.route_web_socket(re.compile(r"/ws(\?|$)"), route)

    async def run():
        async with phone(server, before=before) as page:
            await page.wait_for_function("() => window.Udyam.state.portalTarget === 'practice'")
            await page.evaluate("(text) => window.Udyam.messages.sendUserText(text)", "proprietary")
            await page.wait_for_function(f"() => ({FORM_VALUE})('organisation_type') === {ORG!r}")
            token = await page.evaluate("window.Udyam.state.resumeToken")

            pipes[0].cut = True  # The Reset goes into a connection that is already gone.
            await page.evaluate("document.getElementById('btn-reset').click()")
            await pipes[0].drop_page_side()
            await wait_live(page, pipes, 2)
            for _ in range(60):
                if token not in LINKS:
                    break
                await asyncio.sleep(0.05)
            seen = {
                "new": await page.evaluate("window.Udyam.state.resumeToken") not in (None, token),
                "old kept": token in LINKS,
                "org filled": bool(await form(page, "organisation_type")),
                "asked": await times_said(page, ASK_NAME),
                "notes": await page.locator("#transcript .bubble-system").count(),
            }
            pipes[1].cut = True
            await pipes[1].server.close()
            return seen, page.errors

    seen, errors = asyncio.run(run())
    # Before the fix the phone resumed the old conversation: same token, and the server kept the old fills.
    assert seen == {"new": True, "old kept": False, "org filled": False, "asked": 0, "notes": 0}
    assert errors == []


def test_coming_back_keeps_the_language_the_owner_spoke_in(server, monkeypatch):
    """The owner said "speak English" after picking Tamil: the server keeps that. Coming back must not send the
    Tamil pick again, which would undo it; a pick made while away is sent once back."""
    monkeypatch.setitem(main.app.state._state, "assistant", Agent(SimpleNamespace(responses=FakeResponses())))
    pipes = []

    async def route(ws):
        pipes.append(Pipe(ws))

    async def before(page):
        await page.route_web_socket(re.compile(r"/ws(\?|$)"), route)

    def picks(pipe):
        return [m for m in pipe.up if isinstance(m, str) and '"set_lang"' in m]

    async def run():
        async with phone(server, before=before) as page:
            await page.wait_for_function("() => window.Udyam.state.portalTarget === 'practice'")
            await page.evaluate("window.Udyam.config.setLang('ta', true)")
            await pipes[0].drop_both_sides()
            await wait_live(page, pipes, 2)
            on_return = picks(pipes[1])
            await pipes[1].drop_page_side()
            await page.wait_for_function("() => !window.Udyam.state.wsConnected")
            await page.evaluate("window.Udyam.config.setLang('kn', true)")  # Picked while away.
            await wait_live(page, pipes, 3)
            after_pick = picks(pipes[2])
            pipes[2].cut = True
            await pipes[2].server.close()
            return picks(pipes[0]), on_return, after_pick, page.errors

    first, on_return, after_pick, errors = asyncio.run(run())
    assert len(first) >= 2  # The page's first pick, then Tamil.
    assert on_return == []  # Before the fix every socket sent the pick on open.
    assert [m.replace(" ", "") for m in after_pick] == ['{"type":"set_lang","lang":"kn"}']
    assert errors == []


def test_a_reset_pressed_before_the_server_answers_a_return_shows_nothing_from_before_it(server, monkeypatch):
    """The phone is back on a socket whose first messages (what it missed) are slow to arrive, and the owner presses
    Reset. Nothing from before the Reset may land on the cleared screen or form."""
    responses = SlowResponses(
        calls(function_call("save_field", name="organisation_type", value=ORG)), say(ASK_NAME), slow_call=1, delay=1,
    )
    monkeypatch.setitem(main.app.state._state, "assistant", Agent(SimpleNamespace(responses=responses)))
    pipes = []

    async def route(ws):
        pipe = Pipe(ws)
        if len(pipes) == 1:
            pipe.waiting = []
        pipes.append(pipe)

    async def before(page):
        await page.route_web_socket(re.compile(r"/ws(\?|$)"), route)

    async def run():
        async with phone(server, before=before) as page:
            await page.wait_for_function("() => window.Udyam.state.portalTarget === 'practice'")
            token = await page.evaluate("window.Udyam.state.resumeToken")
            await page.evaluate("(text) => window.Udyam.messages.sendUserText(text)", "proprietary")
            for _ in range(100):
                if any('"type":"thinking","on":true' in m for m in pipes[0].down if isinstance(m, str)):
                    break
                await asyncio.sleep(0.05)
            await pipes[0].drop_page_side()  # The reply goes into nothing.
            for _ in range(200):
                if len(pipes) >= 2:
                    break
                await asyncio.sleep(0.05)
            await page.wait_for_function("() => window.Udyam.state.wsConnected")
            await asyncio.sleep(1.5)  # The server has resumed and sent what was missed; it has not arrived.
            await page.evaluate("document.getElementById('btn-reset').click()")
            held, pipes[1].waiting = pipes[1].waiting, None
            for message in held:  # Now it arrives, on a socket the page may still be listening to.
                with suppress(Exception):
                    pipes[1].to_page(message)
            await wait_live(page, pipes, 3)
            await asyncio.sleep(0.5)
            seen = {
                "held": any(ASK_NAME in m for m in held if isinstance(m, str)),  # The reply the phone missed.
                "new": await page.evaluate("window.Udyam.state.resumeToken") not in (None, token),
                "old kept": token in LINKS,
                "org filled": bool(await form(page, "organisation_type")),
                "asked": await times_said(page, ASK_NAME),
            }
            for pipe in pipes:
                pipe.cut = True
                await pipe.server.close()
            return seen, page.errors

    seen, errors = asyncio.run(run())
    # Before the fix the Reset went on that socket after the replay, and the old fill and question were drawn.
    assert seen == {"held": True, "new": True, "old kept": False, "org filled": False, "asked": 0}
    assert errors == []


def test_a_fill_the_form_finishes_while_the_phone_is_away_is_answered_when_it_comes_back(server, monkeypatch):
    """The form took a value while the socket was down. Its answer (an id and ok, never the value) reaches the
    server once the phone is back, or that field stays unconfirmed for the rest of the conversation."""
    import json

    monkeypatch.setitem(main.app.state._state, "assistant", Agent(SimpleNamespace(responses=FakeResponses())))
    pipes = []

    async def route(ws):
        pipes.append(Pipe(ws))

    async def before(page):
        await page.route_web_socket(re.compile(r"/ws(\?|$)"), route)

    async def run():
        async with phone(server, before=before) as page:
            await page.wait_for_function("() => window.Udyam.state.portalTarget === 'practice'")
            await pipes[0].drop_both_sides()
            await page.wait_for_function("() => !window.Udyam.state.wsConnected")
            await page.evaluate("""() => window.Udyam.ws.emit(
                {type: 'portal_fill', name: 'business_name', value: 'Sunita Catering', fill: 'away'})""")
            await page.wait_for_function(f"() => ({FORM_VALUE})('business_name') === 'Sunita Catering'")
            await wait_live(page, pipes, 2)
            for _ in range(100):
                acks = [json.loads(m) for m in pipes[1].up if isinstance(m, str) and "portal_fill_ack" in m]
                if acks:
                    break
                await asyncio.sleep(0.05)
            for p in pipes:
                p.cut = True
                await p.server.close()
            return acks, page.errors

    acks, errors = asyncio.run(run())
    assert acks == [{"type": "portal_fill_ack", "fill": "away", "name": "business_name", "ok": True}]
    assert errors == []


def test_an_otp_the_form_verifies_while_the_phone_is_away_still_counts_when_it_comes_back(server, monkeypatch):
    """The owner sent the code, the socket dropped, and the form verified it. Its result (the identity revision,
    never the code) reaches the server once the phone is back: the form will not ask for another OTP."""
    import json

    monkeypatch.setitem(main.app.state._state, "assistant", Agent(SimpleNamespace(responses=FakeResponses())))
    pipes = []

    async def route(ws):
        pipes.append(Pipe(ws))

    async def before(page):
        await page.route_web_socket(re.compile(r"/ws(\?|$)"), route)

    async def run():
        async with phone(server, before=before) as page:
            await page.wait_for_function("() => window.Udyam.state.portalTarget === 'practice'")
            await pipes[0].drop_both_sides()
            await page.wait_for_function("() => !window.Udyam.state.wsConnected")
            form = next(f for f in page.frames if f.url.endswith("/portal/") or "/portal/" in f.url)
            await form.evaluate("() => parent.postMessage({type: 'otp_verified', revision: {aadhaar: 'r1'}}, '*')")
            await wait_live(page, pipes, 2)
            for _ in range(100):
                results = [json.loads(m) for m in pipes[1].up if isinstance(m, str) and "otp_verified" in m]
                if results:
                    break
                await asyncio.sleep(0.05)
            for p in pipes:
                p.cut = True
                await p.server.close()
            return results, page.errors

    results, errors = asyncio.run(run())
    assert results == [{"type": "portal_event", "event": "otp_verified", "revision": {"aadhaar": "r1"}}]
    assert errors == []


def test_a_pan_answer_the_form_gives_while_the_phone_is_away_is_sent_when_it_comes_back(server, monkeypatch):
    """The form answered a validation ask while the socket was down. Its answer, with the ask's id, reaches the
    server once the phone is back, so the ask is not left waiting forever."""
    import json

    monkeypatch.setitem(main.app.state._state, "assistant", Agent(SimpleNamespace(responses=FakeResponses())))
    pipes = []

    async def route(ws):
        pipes.append(Pipe(ws))

    async def before(page):
        await page.route_web_socket(re.compile(r"/ws(\?|$)"), route)

    async def run():
        async with phone(server, before=before) as page:
            await page.wait_for_function("() => window.Udyam.state.portalTarget === 'practice'")
            await pipes[0].drop_both_sides()
            await page.wait_for_function("() => !window.Udyam.state.wsConnected")
            form = next(f for f in page.frames if "/portal/" in f.url)
            await form.evaluate("() => parent.postMessage({type: 'pan_validated', ok: true, attempt: 'a1'}, '*')")
            await wait_live(page, pipes, 2)
            for _ in range(100):
                answers = [json.loads(m) for m in pipes[1].up if isinstance(m, str) and "pan_validated" in m]
                if answers:
                    break
                await asyncio.sleep(0.05)
            for p in pipes:
                p.cut = True
                await p.server.close()
            return answers, page.errors

    answers, errors = asyncio.run(run())
    assert answers == [{"type": "portal_event", "event": "pan_validated", "ok": True, "attempt": "a1"}]
    assert errors == []
