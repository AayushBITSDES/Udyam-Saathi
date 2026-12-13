"""Private previews on a form we don't control: only individual positively identified fields.

Never take a page or section screenshot here. Unknown markup, notices, ID boxes, OTPs and
neighbouring controls must not be in a chat image, even if a postback changes the layout.
"""

import asyncio
import base64
from urllib.parse import urlsplit


# Only ordinary, non-secret text controls previously filled by this driver. No matching by
# proximity during review. ASP.NET may have replaced a control, in which case skip it.
PREVIEW = {
    'business_name': 'Name of enterprise', 'address_city': 'City', 'pin': 'Postal PIN',
    'bank_name': 'Bank name', 'ifsc': 'IFSC', 'investment': 'Investment', 'turnover': 'Turnover',
}


def manual_review() -> dict:
    return {'type': 'review_images', 'ok': False, 'reason': 'manual', 'sections': []}


async def official_review(driver, typed) -> dict:
    loads, generation = driver.navigations, driver._review_generation

    def current():
        return (not driver.closed and driver.step == 3 and driver.dialog is None
                and loads == driver.navigations and generation == driver._review_generation
                and driver.on_acknowledged_host() and urlsplit(driver.page.url).path.lower() == driver.form)

    sections = []
    try:
        async with asyncio.timeout(8):
            for name, title in PREVIEW.items():
                if not current():
                    return manual_review()
                expected = typed(name, driver.latest.get(name, ''))
                if not expected or name in driver.held:
                    continue
                selector = f'input[data-saathi^="{name}-"]:is([type=text], [type=number], [type=tel], :not([type]))'
                box = driver.page.locator(selector)
                if await box.count() != 1 or not await box.is_visible():
                    continue
                if await box.input_value() != expected or not current():
                    continue
                # Hide everything except this one control, including other elements overlapping it.
                style = ('* { visibility: hidden !important; } *::before, *::after { content: none !important; } '
                         + selector + ' { visibility: visible !important; background: white !important; }')
                image = await box.screenshot(type='jpeg', quality=85, style=style, timeout=1500)
                if not current() or await box.input_value() != expected or len(image) > 150_000:
                    return manual_review()
                sections.append({'id': name, 'title': title, 'mime': 'image/jpeg',
                                 'image': base64.b64encode(image).decode('ascii')})
    except Exception:  # A disappearing control or a navigation invalidates the whole review.
        return manual_review()
    if not current() or not sections:
        return manual_review()
    return {'type': 'review_images', 'ok': True, 'reason': '', 'sections': sections}
