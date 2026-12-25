"""A Demo starts on a fresh practice form. A fresh connection must not inherit Demo controls."""

import asyncio

import pytest

from app import main
from tests.test_browser_portal import FakeDriver
from tests.test_browser_ui import phone, server  # noqa: F401 (server is a fixture)


@pytest.mark.parametrize('enabled', [False, True])
def test_browser_form_resets_only_for_an_accepted_demo(ws_client, monkeypatch, enabled):
    driver = FakeDriver()
    fill = {'type': 'portal_fill', 'name': 'name', 'value': 'Sunita Devi'}

    async def opened(*args, **kwargs):
        return driver

    async def first_fill(session, send, **kwargs):
        await send(fill)

    monkeypatch.setenv('PORTAL_MODE', 'browser')
    monkeypatch.setenv('DEMO', '1' if enabled else '0')
    monkeypatch.setattr(main, 'open_driver', opened)
    monkeypatch.setattr(main, 'run_demo', first_fill)
    with ws_client() as client, client.websocket_connect('/ws') as socket:
        assert socket.receive_json()['type'] == 'hello'
        assert socket.receive_json()['mode'] == 'browser'
        socket.send_json({'type': 'demo'})
        reply = socket.receive_json()
    reset = {'type': 'portal_reset', 'generation': 1}
    if enabled:
        assert reply == fill and driver.jobs[-2:] == [reset, fill]
    else:
        assert reply['type'] == 'error' and reset not in driver.jobs


def test_only_first_demo_state_clears_the_previous_chat_and_iframe(server):
    async def run():
        async with phone(server) as page:
            await page.wait_for_function('Udyam.state.portalReady')
            name = "document.getElementById('portal-frame').contentDocument.getElementById('f-name')"
            await page.evaluate(f"{name}.value = 'Previous owner'")
            emit = '(msg) => Udyam.ws.emit(msg)'
            chat = page.locator('#transcript')
            await page.evaluate(emit, {'type': 'transcript', 'text': 'Old question'})
            await page.evaluate(emit, {'type': 'error', 'message': 'Demo is off on this server.'})
            assert 'Old question' in await chat.text_content()
            assert await page.evaluate(f'{name}.value') == 'Previous owner'
            await page.evaluate(emit, {'type': 'demo_state', 'state': 'running'})
            await page.wait_for_function(f"() => {name}.value === ''", timeout=5000)
            assert 'Old question' not in await chat.text_content()
            await page.evaluate(f"{name}.value = 'Demo owner'")
            await page.evaluate(emit, {'type': 'transcript', 'text': 'Demo question'})
            for state in ('paused', 'running'):
                await page.evaluate(emit, {'type': 'demo_state', 'state': state})
            assert 'Demo question' in await chat.text_content()
            assert await page.evaluate(f'{name}.value') == 'Demo owner'
            assert not page.errors

    asyncio.run(run())


def test_fresh_socket_after_demo_restores_keyless_mic(server):
    async def run():
        async with phone(server) as page:
            await page.wait_for_function("() => Udyam.state.portalTarget === 'practice'")
            await page.evaluate("Udyam.ws.emit({type:'demo_state', state:'paused'})")
            resume = page.locator('#btn-demo-continue')
            assert await resume.is_visible()
            # No resume token: the server starts a new conversation (a plain drop would resume this one).
            await page.evaluate('Udyam.state.resumeToken = null; window.previousSocket = Udyam.state.ws; previousSocket.close()')
            await page.wait_for_function("() => Udyam.state.ws !== previousSocket && Udyam.state.portalTarget === 'practice'")
            assert await resume.is_hidden()
            assert not await page.evaluate('Udyam.state.demo')
            # A stale Demo flag makes a keyless mic pause the old script instead of starting recognition.
            await page.evaluate("""() => {
                Object.assign(Udyam.state.config, {llm: false, sarvam: false});
                window.SpeechRecognition = class extends EventTarget {
                    start() { window.micStarted = true; }
                    abort() {}
                };
            }""")
            await page.click('#btn-mic')
            assert await page.evaluate('window.micStarted')
            assert not page.errors

    asyncio.run(run())
