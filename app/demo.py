"""The scripted Demo, run so anyone watching can cut in. A mic tap or typing parks the script at its next wait;
the AI answers (and may change the form) in one normal turn, then the script carries on from the form as it now
is (demo_script.py). Lines speak in Sarvam's voice when its key is set."""

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from contextlib import suppress

from .demo_script import MOVE_ON, NOT_READY, SHARED_LINES, Interrupted, ScriptSteps, line_audio
from .fields import cancel_card
from .sarvam import voice_gender
from .session import Send, Session
from .speech import Voice
from .tools import ToolRunner

LOG = logging.getLogger("uvicorn.error")

AUTO_RESUME = 3.0  # Seconds of quiet after an answered interruption before the script carries on by itself.
FIRST_WORDS = 8.0  # The AI must start answering within this, or the script moves on.
TURN_LIMIT = 30.0  # The whole interruption turn, once it has started.
PARK_LIMIT = 3.0  # How long an interruption waits for the script to reach a stopping point.
POLL = 0.2
DONE_LINE = "नया फ़ॉर्म शुरू करने के लिए रीसेट दबाइए।"

__all__ = ["DONE_LINE", "MOVE_ON", "NOT_READY", "DemoControl", "prewarm", "run_demo", "script_lines"]


async def script_lines() -> list[tuple[str, str]]:
    """Every line of an uninterrupted run, in the configured voice's gender: what prewarm synthesizes."""
    lines: list[tuple[str, str]] = []
    session = Session()

    async def collect(event: dict) -> None:
        if event.get("type") == "assistant":
            lines.append((event["text"], event["lang"]))
        elif event.get("type") == "portal_fill":  # Stands in for the portal taking the value.
            session.apply_fill_ack(event.get("fill"), True)
        elif event.get("action") == "validate_pan":  # Stands in for the portal approving it.
            assert session.demo_ctl is not None  # run_demo installs it before the script starts.
            asyncio.get_running_loop().call_soon(session.demo_ctl.pan_result, True)

    async def instant(_seconds: float) -> None:
        return None

    await run_demo(session, collect, sleep=instant, gender=voice_gender())
    extra = [(text, lang) for fixed in (MOVE_ON, NOT_READY) for lang, text in fixed.items()]
    return list(dict.fromkeys([*lines, *extra]))


async def prewarm(speech) -> None:
    """Synthesize the script once at startup, so lines play with no wait."""
    limit = asyncio.Semaphore(3)

    async def one(text: str, lang: str) -> None:
        async with limit:
            await line_audio(speech, text, lang)

    try:
        lines = await script_lines()
        SHARED_LINES.update(lines)
        await asyncio.gather(*(one(text, lang) for text, lang in lines))
    except Exception as exc:
        LOG.info("demo_prewarm_failed %s", type(exc).__name__)


# ------------------------------------------------------------------------------------------------------------
# Pausing, resuming and the interruption turn.

class DemoControl(ScriptSteps):
    def __init__(self, session: Session, send: Send, *, sleep: Callable[[float], Awaitable[None]],
                 speech=None, gender: str | None = None):
        self.session = session
        self.send = send
        self.sleep = sleep
        self.speech = speech
        self.female = (gender or (voice_gender() if speech is not None else "female")) == "female"
        self.runner = ToolRunner(session, send)
        self.lang = "hi"
        self.paused = self.done = False
        self.auto = False  # Resume by itself once an answered interruption has gone quiet.
        self.turn_running = False
        self.resume_now = False  # ▶ pressed while the AI was still answering.
        self.playing = False
        self.wait_secure = False  # The AI offered the secure box; the owner has not used it yet.
        self.quiet_since: float | None = None
        self.shown = ""
        self.last_line = ""
        self.actions: set[str] = set()
        self.skipped: set[str] = set()  # Portal steps that were refused: the form is not ready.
        self.pan_requests: deque[int] = deque()  # PAN revisions sent for validation, not yet answered.
        self.pan_asked: int | None = None  # The PAN revision last sent for validation.
        self.pan_approved: int | None = None  # The PAN revision the portal last approved.
        self.pan_rejected = False
        self.pan_failed: int | None = None  # The PAN revision the portal last rejected.
        self.pan_failed_code: str | None = None  # Why it rejected it (name_mismatch, dob_mismatch, temporary).
        self.pan_retried = False  # The script's one scripted recovery retry is used.
        self._pan_answer = asyncio.Event()
        self._otp_answer = asyncio.Event()
        self.scripted: dict[str, str] = {}  # Values the script itself saved (fictional), which it may confirm.
        self.offered: set[tuple[str, str]] = set()  # Values someone watching gave, already put on a card.
        self.parked = asyncio.Event()
        self._wake = asyncio.Event()
        self._resumed = asyncio.Event()
        self._acks: dict[str, asyncio.Event] = {}

    async def state(self, state: str) -> None:
        if state != self.shown:
            self.shown = state
            await self.send({"type": "demo_state", "state": state})

    async def pause(self) -> None:
        if self.done:
            return
        self.paused = True
        self.auto = self.resume_now = False
        self.quiet_since = None
        self._wake.set()
        await self.state("paused")

    async def resume(self) -> None:
        """▶: close whatever is still open and carry on now."""
        if not self.paused:
            return
        if self.turn_running:
            self.resume_now = True
            return
        await self.close_widgets()
        self.paused = False
        self._resumed.set()

    async def close_widgets(self) -> None:
        await cancel_card(self.session, self.send)
        if (box := self.session.input_box) is not None:
            self.session.input_box = None
            await self.send({"type": "input_closed", "id": box.id})
        self.wait_secure = self.session.secure_open = False

    def reset_portal_approvals(self) -> None:
        """A reopened page has no PAN approval yet; clear prior approvals so check_pan validates again."""
        self.pan_requests.clear()
        self.pan_asked = None
        self.pan_approved = None
        self.pan_rejected = False
        self.pan_failed = self.pan_failed_code = None
        self.pan_retried = False

    def ack(self, line_id: object) -> None:
        if isinstance(line_id, str) and (event := self._acks.get(line_id)) is not None:
            event.set()

    def set_playing(self, on: object) -> None:
        self.playing = on is True
        if self.playing:
            self.quiet_since = None

    def open_widget(self) -> bool:
        s = self.session
        return s.readback_card is not None or s.input_box is not None or s.secure_open or self.wait_secure

    async def _wait(self, seconds: float, *also: Awaitable, real: bool = False) -> None:
        """The only place a step stops: a wait that ends early, with Interrupted, when someone cuts in.
        real: a network wait (line audio), timed by the clock rather than the script's pacing."""
        if self.paused:
            for item in also:  # Never started: close it rather than leave it unawaited.
                if asyncio.iscoroutine(item):
                    item.close()
                else:
                    asyncio.ensure_future(item).cancel()
            raise Interrupted
        self._wake.clear()
        sleep = asyncio.sleep if real else self.sleep
        tasks = [asyncio.ensure_future(sleep(seconds)), asyncio.ensure_future(self._wake.wait()),
                 *(asyncio.ensure_future(item) for item in also)]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
        if self.paused:
            raise Interrupted

    async def until_resumed(self) -> None:
        self.parked.set()
        try:
            while self.paused:
                state = "paused"
                if self.auto and not self.turn_running:
                    if self.resume_now:  # ▶ was pressed during the answer: honour it now, whatever it opened.
                        await self.close_widgets()
                        self.paused = False
                        break
                    if self.open_widget():
                        state, self.quiet_since = "waiting", None
                    elif self.playing:
                        self.quiet_since = None
                    elif self.quiet_since is None:
                        self.quiet_since = time.monotonic()
                    elif time.monotonic() - self.quiet_since >= AUTO_RESUME:
                        self.paused = False
                        break
                await self.state(state)
                self._resumed.clear()
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._resumed.wait(), POLL)
        finally:
            self.parked.clear()
        self.auto = self.resume_now = False
        await self.state("running")

    def note(self) -> str:
        if self.done:
            problems = self.problems()
            status = ("her form is ready for her to submit" if not problems else
                      "her form is NOT ready to submit (" + "; ".join(problems) + "); a new run needs Reset")
            return (f"\n[Demo walkthrough: a scripted demo with a made-up owner, Sunita Devi, has finished and "
                    f"{status}. Someone watching asked this. Answer in one to three short sentences, in the "
                    "language they used.]")
        return (
            "\n[Demo walkthrough: a scripted demo with a made-up owner, Sunita Devi (she cooks for weddings and "
            "parties in Kalyan), is running, and someone watching cut in. It had just said: "
            f"\"{self.last_line}\". Reply in one to three short sentences, in the language they used. If they gave "
            "a new or corrected detail, save it with the tools under the usual rules (read_back for names and "
            "numbers). Do not ask the next form question and do not run portal actions: the walkthrough carries "
            "on by itself.]"
        )

    async def interrupt(self, agent, sarvam, text: str, *, language_code: str = "", card_id=None) -> None:
        """One AI turn for someone who cut in, then the script carries on from the form as it now is."""
        await self.pause()
        if not self.done:
            with suppress(TimeoutError):
                await asyncio.wait_for(self.parked.wait(), PARK_LIMIT)
            if (box := self.session.input_box) is not None:  # The script's own tap question.
                self.session.input_box = None
                await self.send({"type": "input_closed", "id": box.id})
        opened: set[str] = set()

        async def watch(event: dict) -> None:
            opened.add(event.get("type", ""))
            await self.send(event)

        voice = Voice(watch, self.session, sarvam, live=True)
        self.turn_running = True
        task = asyncio.create_task(agent.turn(
            self.session, watch, text, owner_text=True, language_code=language_code,
            card_id=card_id, voice=voice, note=self.note(),
        ))
        try:
            await self._first_words(task, voice)
            await asyncio.wait_for(task, TURN_LIMIT)
            await voice.drain()
        except asyncio.CancelledError:
            task.cancel()
            await voice.abort()
            raise
        except Exception as exc:  # A slow or failed answer: the script moves on regardless.
            LOG.info("demo_turn_failed %s", type(exc).__name__)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await voice.abort()
            await cancel_card(self.session, self.send)
        finally:
            self.turn_running = False
            if not self.done:
                self.session.lang = self.lang
                self.wait_secure = self.wait_secure or "secure_box" in opened
                self.auto = True
                self.quiet_since = None
                self._resumed.set()

    async def _first_words(self, task: asyncio.Task, voice: Voice) -> None:
        started = time.monotonic()
        while not task.done() and not any(reply.started for reply in voice.replies):
            if time.monotonic() - started >= FIRST_WORDS:
                raise TimeoutError
            await asyncio.wait({task}, timeout=0.05)


async def run_demo(
    session: Session, send: Send, *, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    speech=None, gender: str | None = None,
) -> None:
    """Start the walkthrough on a fresh form. The control is on the session at once, before any wait."""
    session.history.clear()
    session.facts.clear()
    session.nic_suggested.clear()
    session.vault.clear()
    session.vault_pending.clear()
    session.clear_portal_approvals()
    session.otp_revisions.clear()
    session.otp_details.clear()
    session.otp_requested = session.otp_verified = session.otp_cleared = False
    session.clear_pending_fills()
    session.retired.clear()
    session.readback_card = None
    session.last_sent = ""
    # The Demo starts on a fresh form: no widget from the old conversation stays open, and the old page's
    # PAN approval and fill counts mean nothing here (the browser drops the chat and form on demo_state).
    session.input_box = None
    session.secure_open = False
    session.reverify_otp = session.reverify_pan = False
    session.filled.clear()
    session.fill_counts.clear()
    session.on_screen.clear()
    session.lang_lock = None
    session.lang = "hi"
    session.demo = True
    control = session.demo_ctl = DemoControl(session, send, sleep=sleep, speech=speech, gender=gender)
    await send({"type": "show_tab", "tab": "chat"})
    await control.state("running")
    await control.run()
