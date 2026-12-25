"""F031 on the phone UI in a real Chromium: a previous form's screencast frame must not stay visible
or tappable across a reset, a close, a dropped socket, a reopen or a destination change, in the gap
before the new page's first frame arrives. Frames are fakes fed straight to the phone's portal view;
the server is the local test server (iframe mode) and nothing reaches a provider or a real form.
Skipped unless Playwright and a Chromium are installed (CI installs both and fails on a skip)."""

import asyncio

from tests.test_browser_portal import FakePage, driver_for, jpeg
from tests.test_browser_ui import phone, server


def test_driver_waits_for_reset_and_ignores_pre_reset_captures():
    async def run():
        started, finish = asyncio.Event(), asyncio.Event()

        class SlowReset(FakePage):
            async def evaluate(self, script, arg=None):
                if arg == {"type": "reset"}:
                    started.set()
                    await finish.wait()
                return await super().evaluate(script, arg)

        sent, frames = [], []
        driver = driver_for(SlowReset(), sent, frames)
        old_epoch = driver.frame_epoch
        driver.pump.latest = b"old page"
        driver.enqueue({"type": "portal_reset"})
        await asyncio.wait_for(started.wait(), 2)
        await driver.owner_input({"kind": "view", "on": False, "sync": 1})
        await driver._frame(jpeg(b"during reset"))
        assert not sent and not frames and driver.pump.latest is None
        finish.set()
        await asyncio.wait_for(driver.jobs.join(), 2)
        assert sent == [{"type": "portal_frame_ready", "sync": 1}]
        await driver._frame(jpeg(b"old page"), old_epoch)
        assert not frames
        # The other order: the form was already cleared when the phone's request arrived.
        driver.enqueue({"type": "portal_reset"})
        await asyncio.wait_for(driver.jobs.join(), 2)
        await driver.owner_input({"kind": "view", "on": False, "sync": 2})
        assert sent[-1] == {"type": "portal_frame_ready", "sync": 2}
        await driver._frame(jpeg(b"new page"))
        assert len(frames) == 1 and frames[0].endswith(b"new page")
        await driver.close()

    asyncio.run(run())


def test_failed_reset_closes_the_page_without_releasing_old_frames():
    class FailedReset(FakePage):
        async def evaluate(self, script, arg=None):
            raise RuntimeError("could not clear the page")

    async def run():
        sent = []
        driver = driver_for(FailedReset(), sent)
        driver.enqueue({"type": "portal_reset"})
        await driver.owner_input({"kind": "view", "on": False, "sync": 1})
        await asyncio.wait_for(driver.jobs.join(), 2)
        await asyncio.wait_for(driver._closing_task, 2)
        assert driver.closed and sent == [{"type": "portal_closed"}]

    asyncio.run(run())


async def _frame(page, color, w=400, h=800, close=False):
    """One fake screencast frame (12-byte header + a canvas JPEG) into the phone's portal view."""
    await page.evaluate("""async ({color, w, h, close}) => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 8;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = color;
      ctx.fillRect(0, 0, 8, 8);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.9));
      const bytes = new Uint8Array(await blob.arrayBuffer());
      const buf = new ArrayBuffer(12 + bytes.byteLength);
      const head = new DataView(buf);
      head.setUint32(0, w);
      head.setUint32(4, h);
      new Uint8Array(buf, 12).set(bytes);
      window.Udyam.portalView.frame(buf);
      if (close) window.Udyam.ws.emit({ type: "portal_closed" });
    }""", {"color": color, "w": w, "h": h, "close": close})


async def _drawn(page):
    await page.wait_for_function("""() => {
      const img = document.querySelector(".portal-view img");
      return img && img.src.startsWith("blob:") && img.complete && img.naturalWidth > 0;
    }""")


async def _count(page, kind):
    return await page.evaluate("(kind) => window.__sent.filter((m) => m.kind === kind).length", kind)


async def _src(page):
    return await page.evaluate("document.querySelector('.portal-view img')?.getAttribute('src') ?? null")


async def _browser_page(page):
    """Capture what the phone sends, open the portal tab and put it in browser mode (practice)."""
    await page.evaluate("""() => {
      window.__sent = [];
      window.Udyam.ws.send = (msg) => { window.__sent.push(msg); return true; };
      window.Udyam.portal.switchTab('portal');
    }""")
    await page.evaluate("(msg) => window.Udyam.ws.emit(msg)",
                        {"type": "portal_mode", "mode": "browser", "target": "practice"})


def test_closed_or_reopened_form_never_shows_its_previous_frame(server):
    async def run():
        async with phone(server) as page:
            emit = "(msg) => window.Udyam.ws.emit(msg)"
            await _browser_page(page)
            await _frame(page, "red")
            await _drawn(page)
            box = await page.locator(".portal-view img").bounding_box()
            await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            await page.wait_for_function("() => window.__sent.some((m) => m.kind === 'click')")
            acks = await _count(page, "ack")
            await page.evaluate("document.querySelector('.portal-keys').value = 'typed text'")

            # Closed: the picture and the typed text go at once, and a late frame cannot bring it back.
            await page.evaluate(emit, {"type": "portal_closed"})
            closed = await page.evaluate("""() => ({src: document.querySelector('.portal-view img').getAttribute('src'),
              keys: document.querySelector('.portal-keys').value})""")
            await _frame(page, "blue", 300, 600)
            await asyncio.sleep(0.3)
            late = await _src(page)

            # Reopened but no fresh frame yet: a tap on the blank view sends nothing.
            await page.evaluate(emit, {"type": "portal_mode", "mode": "browser", "target": "practice"})
            blank = await page.evaluate("""() => {
              const rect = document.querySelector('.portal-view img').getBoundingClientRect();
              return [rect.left + 5, rect.top + 5];
            }""")
            await page.mouse.click(*blank)
            await asyncio.sleep(0.2)
            clicks = await _count(page, "click")

            # A frame still loading when the close lands must neither draw nor ack.
            await page.evaluate("window.Udyam.portal.switchTab('portal')")
            await asyncio.sleep(0.5)
            await _frame(page, "yellow", close=True)
            await asyncio.sleep(0.4)
            loading_closed = await _src(page), await _count(page, "ack")

            # The reopened page's own frame draws, acks and taps again; a dropped socket clears it too.
            await page.evaluate(emit, {"type": "portal_mode", "mode": "browser", "target": "practice"})
            await page.evaluate("window.Udyam.portal.switchTab('portal')")
            await asyncio.sleep(0.3)
            await _frame(page, "green")
            await _drawn(page)
            box = await page.locator(".portal-view img").bounding_box()
            await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            await page.wait_for_function("() => window.__sent.filter((m) => m.kind === 'click').length >= 2")
            await page.evaluate("window.Udyam.state.ws.close()")
            await page.wait_for_function(
                "() => document.querySelector('.portal-view img')?.getAttribute('src') === null")
            return closed, late, clicks, loading_closed, acks, await _count(page, "click"), page.errors

    closed, late, clicks, loading_closed, acks, clicks_after, errors = asyncio.run(run())
    assert closed == {"src": None, "keys": ""}
    assert late is None
    assert clicks == 1
    assert loading_closed == (None, acks)
    assert clicks_after == 2
    assert errors == []


def test_only_the_owners_own_taps_and_keys_reach_the_form(server):
    """A tap or key made by a script never goes to the server, where it could press Submit."""
    async def run():
        async with phone(server) as page:
            await _browser_page(page)
            await _frame(page, "red")
            await _drawn(page)
            await page.evaluate("""() => {
              const img = document.querySelector('.portal-view img');
              const keys = document.querySelector('.portal-keys');
              const rect = img.getBoundingClientRect();
              const at = {bubbles: true, clientX: rect.left + 5, clientY: rect.top + 5, pointerId: 9};
              img.dispatchEvent(new PointerEvent('pointerdown', at));
              img.dispatchEvent(new PointerEvent('pointerup', at));
              keys.value = '123456';
              keys.dispatchEvent(new InputEvent('input'));
              keys.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter'}));
            }""")
            scripted = [await _count(page, kind) for kind in ("click", "text", "key")]
            box = await page.locator(".portal-view img").bounding_box()
            await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            await page.keyboard.type("7")
            await page.keyboard.press("Enter")
            await page.wait_for_function("() => window.__sent.some((m) => m.kind === 'key')")
            return scripted, [await _count(page, kind) for kind in ("click", "text", "key")]

    assert asyncio.run(run()) == ([0, 0, 0], [1, 1, 1])


def test_reset_and_destination_change_clear_the_frame_and_a_held_one(server):
    async def run():
        async with phone(server) as page:
            emit = "(msg) => window.Udyam.ws.emit(msg)"
            await _browser_page(page)
            await _frame(page, "red")
            await _drawn(page)
            await page.evaluate("document.querySelector('.portal-keys').value = 'typed text'")
            await page.evaluate("document.getElementById('btn-reset').click()")
            reset_sent = await page.evaluate("window.__sent.findIndex(m => m.type === 'reset')")
            sync_sent = await page.evaluate("window.__sent.findIndex(m => m.kind === 'view' && m.sync)")
            assert 0 <= reset_sent < sync_sent
            await page.evaluate("window.Udyam.portal.switchTab('portal')")
            after_reset = await page.evaluate("""() => ({src: document.querySelector('.portal-view img').getAttribute('src'),
              keys: document.querySelector('.portal-keys').value})""")

            # A JPEG already in transit must not bring back the old form before the driver clears it.
            sync = await page.evaluate("window.__sent.filter(m => m.sync).at(-1).sync")
            await _frame(page, "red")
            assert await _src(page) is None
            await page.evaluate(emit, {"type": "portal_frame_ready", "sync": sync})
            # A frame held while the portal is out of sight is dropped by a reset, not drawn when it returns.
            await _frame(page, "green")
            await _drawn(page)
            await page.evaluate("window.Udyam.portal.switchTab('chat')")
            await asyncio.sleep(0.5)
            acks = await _count(page, "ack")
            await _frame(page, "blue", 300, 600)
            await asyncio.sleep(0.3)
            held_acks = await _count(page, "ack")
            await page.evaluate("window.Udyam.portal.resetPortal()")
            await page.evaluate("window.Udyam.portal.switchTab('portal')")
            await asyncio.sleep(0.4)
            held = await _src(page), await _count(page, "ack")
            await page.evaluate(emit, {"type": "portal_frame_ready", "sync": sync})  # Previous reset.
            await _frame(page, "blue")
            assert await _src(page) is None
            latest = await page.evaluate("window.__sent.filter(m => m.sync).at(-1).sync")
            assert latest != sync
            await page.evaluate(emit, {"type": "portal_frame_ready", "sync": latest})
            await _frame(page, "red")
            await _drawn(page)
            # A destination change, and a fallback to the iframe and back, never resurrect the old picture.
            await page.evaluate(emit, {"type": "portal_mode", "mode": "browser", "target": "official",
                                       "hostname": "example.test"})
            destination = await _src(page)
            await page.evaluate(emit, {"type": "portal_mode", "mode": "iframe", "target": "practice"})
            hidden = await page.is_hidden(".portal-view")
            await page.evaluate(emit, {"type": "portal_mode", "mode": "browser", "target": "practice"})
            back = await _src(page)
            await _frame(page, "green")
            await _drawn(page)
            return after_reset, held_acks, held, acks, destination, hidden, back, page.errors

    after_reset, held_acks, held, acks, destination, hidden, back, errors = asyncio.run(run())
    assert after_reset == {"src": None, "keys": ""}
    assert held_acks == acks
    assert held == (None, acks)
    assert destination is None
    assert hidden
    assert back is None
    assert errors == []
