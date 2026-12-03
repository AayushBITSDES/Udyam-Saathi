# Interruptible Demo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The scripted Demo speaks in Sarvam's voice, can be cut into by voice or text, lets the AI answer and change the form, and then carries on adapting to what changed.

**Architecture:** The script moves from `tools.py` into a new `app/demo.py` as a list of idempotent steps run by a `DemoControl` that can be paused only at its waits. An interruption parks the script, runs one normal `agent.turn` with a demo note, then the script re-runs the interrupted step, which reads the current form. Script lines go out as one `assistant` event each with a cached Sarvam MP3 and an `ack` the browser answers when the clip ends.

**Tech Stack:** Python 3 / FastAPI / asyncio, plain browser JS (no build), pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-interruptible-demo-design.md`

## Global Constraints

- Never say "agent" or "on your behalf" in user-facing copy.
- Aadhaar, PAN, bank account and OTP never reach the model; only confirmed values reach the portal; only the owner presses Submit; nothing is stored (script audio is fictional and in memory only).
- Hands-free stays off during Demo. Demo stays refused while `PORTAL_TARGET=official`.
- Constants: auto-resume after `AUTO_RESUME = 3.0` s of quiet; first words within `FIRST_WORDS = 8.0` s; whole interruption turn capped at `TURN_LIMIT = 30.0` s.
- Move-on line: hi "चलिए, आगे बढ़ते हैं।", en "Let's carry on."

## Review Focus

1. Someone cuts in while a script card is open and asks a question: the card is dropped, then shown again with the same pending values.
2. The AI opens a secure box or tap question and nobody answers: ▶ closes it and the script moves on.
3. Two interruptions in a row (a follow-up inside the 3 s): the second is answered and the countdown restarts.
4. Reset during an interruption turn: the turn and the script both stop, nothing keeps talking.
5. No AI key: typing during Demo shows the words, pauses, and ▶ resumes; no "AI key not set" reply mid-script.

---

### Task 1: Adaptive script and DemoControl (`app/demo.py`)

**Files:**
- Create: `app/demo.py`
- Modify: `app/tools.py` (remove `run_demo`; `ToolRunner(..., allow_portal: bool = True)`), `app/session.py` (`Session.demo_ctl: object | None = None`)
- Test: `tests/test_demo.py`

**Interfaces:**
- Produces: `run_demo(session, send, *, sleep=asyncio.sleep, speech=None, ai=False) -> None`; `DemoControl` with `pause()`, `resume(force: bool = False) -> Awaitable[None]`, `ack(line_id: str)`, `set_playing(on: bool)`, `interrupt(agent, sarvam, send, text, *, language_code="", card_id=None) -> Awaitable[None]`, attributes `paused`, `done`, `parked: asyncio.Event`, `lang`; `script_lines() -> list[tuple[str, str]]`; `prewarm(speech) -> Awaitable[None]`.

- [ ] Tests: `test_demo_keeps_a_value_the_ai_changed` (a pending `workers_female=3` set mid-run ends up filled as `3`, the workers question omits women), `test_interrupted_step_runs_again` (pause during the name question: name not saved, question asked again after the move-on line), `test_auto_resume_waits_for_an_open_card`, `test_resume_button_closes_open_widgets`, `test_script_switches_to_english` (lines after "English please." have `lang == "en"`), `test_hindi_verbs_follow_voice_gender`, `test_portal_action_is_refused_in_a_demo_turn`.
- [ ] Implement; run `pytest tests/test_demo.py`; keep the existing keyless demo test green (`fast_demo` passes `**kwargs`).

### Task 2: Interruption turn and wiring (`app/main.py`, `app/agent.py`)

**Files:** Modify `app/main.py`, `app/agent.py` (`turn(..., note: str = "")`, `ToolRunner(allow_portal=not session.demo)`); Test `tests/test_demo.py`.

- [ ] Tests: `test_ai_answers_an_interruption_and_the_script_resumes` (model sees the demo note; reply streamed; script resumes), `test_slow_ai_moves_on` (no first words in time → move-on line), `test_keyless_typing_pauses_the_demo` (transcript, `demo_state paused`, no assistant reply), `test_demo_controls_are_not_queued` (`demo_resume`, `demo_spoken`, `demo_audio` handled inline).
- [ ] During Demo: `user_text`/`audio` → `ctl.interrupt` (AI) or pause (no AI); `input_value`, `secure_value` applied without a turn; `interrupt` pauses; `demo_resume`, `demo_spoken`, `demo_audio` inline in `serve`.

### Task 3: Sarvam voice for script lines

**Files:** Modify `app/demo.py`, `app/main.py` (prewarm task in lifespan); Test `tests/test_demo.py`.

- [ ] Test `test_script_lines_carry_sarvam_audio_and_ack`: with a speech fake returning MP3 bytes, each line's `assistant` event has base64 `audio_b64`, an `id` and `ack: true`; with TTS failing, `audio_b64` is null.
- [ ] Cache keyed by text, language and voice; on-demand synthesis for lines not prewarmed.

### Task 4: Browser

**Files:** Modify `web/speech.js` (`enqueue(text, lang, audioB64, onDone)`; `isBusy()`), `web/app.js` (ack, `demo_state`, playing signal, ▶), `web/recorder.js` (mic records during Demo with an AI key; else pauses), `web/index.html`, `web/i18n-strings.js`, CSS; Test `tests/test_privacy.py`, `tests/test_demo.py` (static checks).

- [ ] Tests: the mic no longer refuses during Demo when the AI is on; `#btn-demo-continue` exists and sends `demo_resume`; `onDone` fires only on a natural end.

### Task 5: Docs

- [ ] Update `SPEC.md` (layout, Demo mode, WebSocket messages), `deck/demo-script.md`, `README.md` where it describes Demo.
