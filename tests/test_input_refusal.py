"""Chromium: a checked box reopens with the localized reason, not arbitrary server text."""

import asyncio

from tests.test_browser_ui import phone, server  # noqa: F401 (server is a fixture)


def test_checked_input_explains_a_secure_number_in_the_owners_language(server):
    async def run():
        async with phone(server) as page:
            await page.evaluate("""() => {
                Udyam.state.lang = 'hi';
                Udyam.ws.emit({type: 'input_box', id: 'mobile-1', name: 'mobile', kind: 'mobile',
                               prompt: '', options: [], lang: 'hi'});
            }""")
            hint = await page.evaluate("Udyam.tr('mobileErr')")
            secure = await page.evaluate("Udyam.tr('inputSecureErr')")
            assert secure != hint and 'सुरक्षित' in secure
            for code in ('secure_value', 'format', None, 'unexpected'):
                event = {'type': 'input_error', 'id': 'mobile-1', 'message': '<img src=x>9876543210'}
                if code is not None:
                    event['code'] = code
                await page.evaluate('(event) => Udyam.ws.emit(event)', event)
                error = page.locator('#secure-error')
                assert await error.is_visible()
                assert await error.text_content() == (secure if code == 'secure_value' else hint)
                assert await page.input_value('#secure-input') == ''
                assert not await error.locator('img').count()
                await page.evaluate('Udyam.secure.closeSecureSheet()')
            assert not page.errors

    asyncio.run(run())
