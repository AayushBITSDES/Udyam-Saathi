"""The phone's portal is a picture, not a second copy of the form's controls."""

import asyncio

from tests.test_browser_ui import phone, server


def test_screencast_names_focus_and_keyboard_navigation(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
              const u = window.Udyam;
              window.sent = [];
              u.ws.send = msg => { window.sent.push(msg); return true; };
              u.portal.switchTab('portal');
              u.portalView.setMode('browser', 'practice', false);
              // A local focus destination after the typing box, independent of the browser chrome.
              document.querySelector('.portal-view').insertAdjacentHTML('afterend', '<button id="next">Next</button>');
            }""")
            region = page.locator('.portal-view')
            keys = region.locator('textarea')
            image = region.locator('img')
            assert await region.get_attribute('role') == 'group'
            for control in (region, keys):
                assert await control.get_attribute('aria-describedby') == 'portal-view-instructions'
            languages = await page.evaluate('window.Udyam.i18n.LANGS')
            assert len(languages) == 10
            for lang in languages:
                text = await page.evaluate("""lang => {
                  window.Udyam.ui.applyLang(lang);
                  return window.Udyam.strings[lang];
                }""", lang)
                assert await region.get_attribute('aria-label') == text['practicePortalAria']
                assert await keys.get_attribute('aria-label') == text['portalKeysAria']
                assert await image.get_attribute('alt') == text['portalViewImageAlt']
                assert await region.locator('p').text_content() == text['portalViewInstructions']
                if lang == 'en':
                    assert 'not readable text' in text['portalViewInstructions']
            await page.evaluate("""() => {
              window.Udyam.portalView.setMode('browser', 'official', false, 'registration.example');
              window.Udyam.ui.applyLang('hi');
            }""")
            assert await region.get_attribute('aria-label') == 'registration.example'
            await region.focus()
            await page.keyboard.press('PageDown')  # No picture yet: no remote scroll.
            await page.evaluate("""async () => {
              const canvas = document.createElement('canvas');
              canvas.width = canvas.height = 8;
              const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg'));
              const bytes = await blob.arrayBuffer();
              const frame = new ArrayBuffer(bytes.byteLength + 12);
              new DataView(frame).setUint32(0, 400);
              new DataView(frame).setUint32(4, 800);
              new Uint8Array(frame, 12).set(new Uint8Array(bytes));
              window.Udyam.portalView.frame(frame);
            }""")
            await page.wait_for_function("() => window.sent.some(m => m.kind === 'ack')")
            for key in ('ArrowDown', 'PageDown', 'ArrowUp', 'PageUp', 'Enter', 'Tab'):
                await page.keyboard.press(key)
            assert await keys.evaluate('el => el === document.activeElement')
            await page.keyboard.press('ArrowDown')
            await page.keyboard.type('x')
            await page.keyboard.press('Tab')  # Tab stays local: it leaves the typing box forwards.
            assert await page.evaluate("document.activeElement.id === 'next'")
            await keys.focus()
            await page.keyboard.press('Shift+Tab')  # The keyboard way back: the chat, on the mic.
            assert await page.evaluate("window.Udyam.state.activeTab === 'chat'")
            assert await page.evaluate("document.activeElement.id === 'btn-mic'")
            sent = await page.evaluate("window.sent.filter(m => ['key','text','click','scroll'].includes(m.kind))")
            assert sent == [
                *[{'type': 'portal_input', 'kind': 'scroll', 'dy': dy, 'x': 200, 'y': 400}
                  for dy in (260, 800, -260, -800)],
                {'type': 'portal_input', 'kind': 'key', 'key': 'ArrowDown'},
                {'type': 'portal_input', 'kind': 'text', 'text': 'x'},
            ]
            assert not page.errors

    asyncio.run(run())
