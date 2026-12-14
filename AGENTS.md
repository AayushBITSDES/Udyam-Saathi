# AGENTS.md

Udyam Saathi: a voice assistant (Hindi/English) that helps a first-time business owner prepare their Udyam registration on a mock portal. Python FastAPI + plain JS, no build step.

- `SPEC.md` is the contract: fields, tools, WebSocket messages, and the hard rules.
- The model decides wording and order. Only confirmed values reach the portal, only the owner presses Submit, and this app does not persist applications.
- The secure box keeps Aadhaar, PAN and bank account numbers out of chat model requests. The OTP box sends codes only to the portal. Never promise the same protection for ordinary chat or speech: the app masks known vault values, but new private numbers can reach the model.
- Never say "agent" or "on your behalf" in user-facing copy.
- Run it: `python -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/uvicorn app.main:app --port 3000` and open http://localhost:3000. With no keys, press Demo.
- Tests: `python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/pytest -q`.
- Aim for source files of 400 to 500 lines. This is a guide, not a hard limit: readable code comes first, so never cram lines to fit. Group code by responsibility rather than making many small files. When a file grows well past 500, split it by responsibility (for the browser, another `<script>` file loaded in order; no build step). This covers code, CSS, tests and HTML; generated files such as the deck PDF and the data under `app/data/` are exempt.
- Domain knowledge lives in `app/skills/udyam.md` and the prompt in `app/prompts/system.md`. Restart the server after editing them.
