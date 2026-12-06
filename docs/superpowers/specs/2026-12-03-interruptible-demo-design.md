# Interruptible Demo with Sarvam voice: design

## Why

The scripted Demo is shown live to senior visitors. Today it speaks with the browser's voice and ignores the room: the mic is blocked and typed text gets "press Reset". Either the presenter or the visitor should be able to cut in, get a real answer, change a detail, and watch the script carry on with that change, with no way to leave the demo stuck.

## Goals

- Script lines speak in Sarvam's voice (same voice as live mode) when `SARVAM_API_KEY` is set. Fixed lines are synthesized once at startup; lines built from current values are synthesized when reached and cached.
- Anyone can cut in during Demo: mic tap (press-to-talk) or typing. The voice stops at once.
- With an AI key, the AI answers what was said and may change the form with its normal tools and rules. It does not ask the next form question.
- The script then carries on from where it was cut off, using the AI's values: it never overwrites a field the AI set, skips questions already answered, and builds card, NIC and category lines from current values.
- The script waits while the AI left something open (card, tap question, secure box), resumes on its own about 3 s after the answer otherwise, and resumes at once on a ▶ tap.
- If the AI fails or has not started answering within about 8 s, the script says "चलिए, आगे बढ़ते हैं" and carries on.
- Without an AI key, cutting in only pauses; ▶ resumes.
- A scripted language switch: midway Sunita says "English please" and the rest of the script is in English.

## Non-goals

- Hands-free listening during Demo (room noise). Hands-free stays off, as today.
- Returning the script to a step it has already passed.
- Changing live (non-demo) behaviour.

## Anti-goals

- A demo that can hang waiting for something nobody will do. ▶ always moves it on.
- The AI pressing portal buttons (OTP, PAN validation, Add Plant) during Demo: the script owns those, so `portal_action` is refused in a demo interruption.
- Weakening any hard rule: secure values still never reach the model, cards still gate names and numbers.

## Approaches considered

1. Pause and resume only: safe, but the app cannot answer the visitor.
2. Hand over to live for the rest of the form: real, but 2 to 4 more minutes and no way back.
3. Answer, then resume, with the AI barred from changing the form: safe, but changes are impossible.
4. **Picked:** answer and change, then resume, with an adaptive script. The script is a list of idempotent steps that read the current form, so whatever the AI changed is respected.

## Design

- `app/demo.py` (new; the demo moves out of `tools.py`): the script as a list of steps. Each step is idempotent against the session: a question step asks only for fields still missing and saves only those; a card step reads back every pending field; tap, secure and portal-action steps skip when already done. A step can be cut off only at its waits (speech or pause), so a step is never half-applied; on resume the interrupted step runs again from its start.
- `DemoControl` on the session: `pause()` (parks the script at its next wait and stops its line), `resume()`, an auto-resume loop (waits while a card, input box or secure box is open; then 3 s of quiet), and the AI-turn timeout.
- Speech: each line goes out as one `assistant` event with `audio_b64` (Sarvam MP3, from an in-memory cache of fictional script lines) and `ack: true`. The browser sends `demo_spoken` when that clip ends naturally; the server waits for it, with a text-length timeout as fallback. No Sarvam key or a TTS failure: no audio, browser voice as today.
- First-person Hindi verbs in script lines follow the configured voice's gender.
- Interruption turn: `agent.turn` with a developer note saying a scripted walkthrough with fictional Sunita is running, what it last asked, to answer or apply the change in a few sentences, and not to ask the next question. Demo-mode `ToolRunner` refuses `portal_action`.
- WebSocket: client `demo_resume`, `demo_spoken`; server `demo_state` `{state: "running"|"paused"|"waiting"|"done"}`. During Demo, `user_text` and `audio` become interruptions (with an AI key), `input_value` and `secure_value` are applied without a model turn, and `interrupt` pauses.
- Browser: mic works during Demo as press-to-talk (pauses on press), a ▶ Continue chip shows while paused.

## Left to the builder

Exact line wording, the ▶ chip's look, the auto-resume and timeout constants.
