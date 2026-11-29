# AGENTS.md

Udyam Saathi: a voice assistant (Hindi/English) that helps a first-time business owner prepare their Udyam registration on a mock portal. Python FastAPI + plain JS, no build step.

- `SPEC.md` is the contract: fields, tools, WebSocket messages, and the hard rules.
- The model decides wording and order. Code enforces only these: Aadhaar, PAN, bank account and OTP never reach the model; only confirmed values reach the portal; only the owner presses Submit; nothing is stored.
- Never say "agent" or "on your behalf" in user-facing copy.
- Run it: `docker compose up --build` and open http://localhost:3000. With no keys, press Demo.
- Tests: `python -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pytest -q`.
- Keep every source file at 500 lines or fewer, ideally 300 or fewer. When a change would push a file past 500, split it into modules by responsibility first (for the browser, extra `<script>` files loaded in order; no build step). This covers code, CSS, tests and HTML; generated files such as the deck PDF and the data under `app/data/` are exempt.
- Domain knowledge lives in `app/skills/udyam.md` and the prompt in `app/prompts/system.md`. Restart the server after editing them.
