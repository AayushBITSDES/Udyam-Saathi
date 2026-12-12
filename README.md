# Udyam Saathi

A voice assistant that helps a first-time business owner prepare their Udyam (MSME) registration, in 10 Indian languages, with nothing saved.

The owner talks or types on a phone-sized screen. The assistant asks for what Udyam needs, one thing at a time, reads values back for confirmation, and fills a practice Udyam portal while the owner watches. The owner types the OTPs into the portal and presses Submit themselves.

<p>
  <img src="docs/screens/01-language-picker.png" width="150" alt="Language picker with 10 Indian languages">
  <img src="docs/screens/02-home.png" width="150" alt="Home screen">
  <img src="docs/screens/03-readback.png" width="150" alt="Read-back card with a confirm button">
  <img src="docs/screens/05-portal.png" width="150" alt="Practice portal filling up">
</p>

![Demo: the chat and the practice portal, with a read-back card being confirmed](docs/screens/demo.gif)

## Features

- **10 languages.** English, Hindi, Bengali, Gujarati, Kannada, Malayalam, Marathi, Punjabi, Tamil and Telugu. Replies follow how the owner speaks, including Hinglish, and switch when asked ("Hindi mein bolo").
- **Hands-free voice.** The mic stays open and turns red while it listens, your words appear as you speak, a pause ends the turn, and talking over a reply stops it. Switch Hands-free off in the menu for press-to-talk. Replies stream and the voice starts after the first sentence.
- **Taps instead of typing.** Short choices are buttons. Mobile, PIN, email and IFSC have checked input boxes; a PIN fills the state and district, and an IFSC fills the bank name.
- **Confirmation before anything is filled.** Names, the address and numbers, which speech-to-text can mishear, are checked on a read-back card: three or four in a full form. A choice fills as soon as the owner gives it as a plain answer ("mahila", "it's proprietary", "I did not file"); a question or a mixed answer gets tap buttons, and a tap on an answer button or a checked box is its own confirmation. A plain yes on a check card can include a few words ("yeah, they look correct").
- **Photos where they help.** Aadhaar, PAN and a bank passbook or cheque can be sent as a photo instead of typed: from the secure box, the IFSC question, or when the assistant offers one. ID numbers read from a photo stay out of the model and come back masked for the owner to check.
- **A practice portal that follows the real form.** Same sections, wording and reveal order, clearly marked as practice and carrying no government branding.
- **Runs with no keys.** Demo mode plays a full scripted registration (Hindi, then English). With keys it speaks in Sarvam's voice, and anyone watching can cut in by voice or text: the AI answers, may change a detail, and the script carries on with the change.

## Quick start

```bash
docker compose up --build
```

Open http://localhost:3000 and press **Demo**. No `.env` file or keys are needed. Needs Docker Compose 2.24 or newer (`docker compose version`), which treats a missing `.env` as optional.

For live conversations, copy `.env.example` to `.env`, set a key, and restart:

```bash
cp .env.example .env
```

| Capability | No keys | `OPENAI_API_KEY` | `SARVAM_API_KEY` | Both |
| --- | --- | --- | --- | --- |
| Demo mode and practice portal | Yes | Yes | Yes | Yes |
| Conversation | No | OpenAI | Sarvam Token Factory | OpenAI (or Token Factory with `LLM_PROVIDER=sarvam`) |
| Speech in and out | Browser speech API | Browser speech API | Sarvam | Sarvam |
| Hands-free mode | No | No | Yes | Yes |
| Reading document photos | No | No | Yes | Yes |

`GET /api/config` shows which features are active.

### Before a live demo

With the server running, one command checks that everything a live demo needs answers:

```bash
docker compose exec app python scripts/preflight.py      # in the running container
.venv/bin/python scripts/preflight.py                    # or with the dev setup; reads .env
```

It prints one `PASS`, `WARN` or `FAIL` line per check and exits with 1 if anything failed:

- **Keys and settings:** a model key and `SARVAM_API_KEY` are set, hands-free is on, the portal is the practice form.
- **Model:** the app's own request (prompt, tools, reasoning, output limit) gets a whole reply, with the time to the first word.
- **Voice and speech-to-text:** for each language, Sarvam reads a sentence aloud in the app's voice for that language, in both formats phones get (Ogg Opus and MP3), and speech-to-text hears it back in that language's script (the name may come back in Latin letters). A transcript mostly in another script, a different sentence, or a voice that falls back to `bulbul:v3` is a warning; one with no words fails.
- **Hands-free:** Sarvam's realtime speech socket opens and stays open.
- **The server:** the app page, the practice form and its lists load; the server has the keys and model this check has, and the same portal (browser mode or the official site set here but not on the server fails; a server on the official site always says so, and fails if `.env` here says practice); with `PORTAL_MODE=browser`, Chromium shows the form; hands-free opens through the server; and one message in the first language gets a reply in that language, with audio. A key the server has but Sarvam or the model refuses shows up in that conversation.

After editing `.env`, restart the server before the check (`docker compose up -d`, which recreates the container): a running server, and `docker compose exec`, still have the old values.

Options: `--langs kn,ta` (or `all`; default `en,hi,kn,ta`, the first is also the conversation's language), `--url http://192.168.1.5:3000` for another machine (the shared link with `?code=` works too; the key checks read the `.env` where the check runs, so keep a copy of the server's there), `--no-turn` to skip the conversation, `--no-server` for the providers only. It reads `ACCESS_CODE` and connects with it. It never prints a key or the access code. It spends a little provider credit: three model calls (one direct, and the server's warm-up and reply), two Sarvam voice calls and one speech-to-text call per language, the server's voice for its reply, and two short hands-free sockets.

## Open-weight models on Sarvam Token Factory

The conversation runs on OpenAI or on open-weight models served by [Sarvam Token Factory](https://docs.sarvam.ai/api/token-factory). Both use the Responses API with function tools, so the turn loop is the same; one Sarvam key then covers the model, speech and document reading.

```bash
SARVAM_API_KEY=...
LLM_PROVIDER=sarvam
LLM_MODEL=glm5.3-flash      # or glm5.3, deepseekv4.1-flash-1017, deepseekv4.1-flash-1017-interactive, sarvam-105b
LLM_REASONING=low           # GLM accepts low or high; DeepSeek also none and max
```

The app handles the differences: requests are stateless (`store: false`), tools are flat, reasoning effort is mapped to what each model accepts, output is capped at 4096 tokens by default (Token Factory sets no cap of its own), and GLM's nested stream events are paired by item ID. See the [Responses API guide](https://docs.sarvam.ai/api/token-factory/responses-api) and [model list](https://docs.sarvam.ai/api/getting-started/models).

## Privacy rules

Four rules are enforced in code and covered by tests:

1. **Aadhaar, PAN and bank account numbers entered in the secure box or read from a photo, and the portal OTPs, never reach the model.** They go to a server-side vault; the model sees placeholders such as `[AADHAAR ✓]`, and a vault value that shows up in OCR, tool output or later chat is masked. OTPs are typed on the portal itself. Everything else the owner says or types, including the other input boxes, does go to the model, and the screen says so.
2. **Only confirmed values reach the portal.** The fill tool refuses anything still pending.
3. **Only the owner presses Submit.** There is no submit tool, and in browser mode a scripted click on Submit, OK or Final Submit raises an error.
4. **Nothing is stored.** Sessions live in memory for one WebSocket connection. There is no database (only the language choice stays in the browser), photos are dropped after reading, and logs hold event names and timings, never text or values. Sarvam and OpenAI apply their own retention policies, so use fake documents when testing.

The "What the AI sees" panel shows the owner's last message exactly as the model received it.

## Architecture

```
Phone browser: chat UI + practice portal (iframe, or frames from a server Chromium)
        |  WebSocket /ws  (JSON messages; binary JPEG frames in browser mode)
FastAPI app (one session per connection, in memory)
        |-- turn loop with tools ------> OpenAI or Sarvam Token Factory (Responses API)
        |-- speech and documents ------> Sarvam STT (saaras:v4), TTS (bulbul:v4-flash), Document AI
        '-- confirmed values only -----> portal fill
```

| Module | Responsibility |
| --- | --- |
| `app/main.py` | HTTP and WebSocket entry points |
| `app/turns.py` | One client message to one turn |
| `app/agent.py` | Model choice and the Responses API turn loop |
| `app/tools.py` | Tool schemas and implementations |
| `app/demo.py`, `app/demo_script.py` | The scripted Demo: pause and resume, the AI cutting in; the adaptive steps and their audio |
| `app/fields.py` | Field rules, read-back confirmation, input boxes, document notes |
| `app/session.py` | Session state, the vault and redaction, language detection |
| `app/speech.py` | Streamed replies with per-sentence TTS; hands-free speech-to-text relay |
| `app/sarvam.py` | Sarvam client and voice selection |
| `app/lookup.py` | PIN, state and NIC lookups |
| `app/browser_portal.py` | Browser mode: the portal in a server-side Chromium |
| `web/` | Chat UI and practice portal, plain JavaScript with no build step |

`SPEC.md` is the full contract: fields, tools, WebSocket messages and the rules above. Domain knowledge lives in `app/skills/udyam.md` and the system prompt in `app/prompts/system.md`.

## Browser mode

By default the practice portal runs in an iframe on the phone. With `PORTAL_MODE=browser` it runs in a Chromium on the server: fills are real keystrokes, the owner sees a live picture of the page and taps and types on it, and only those taps can submit.

```bash
docker compose -f docker-compose.yml -f docker-compose.browser.yml up --build
```

It is built to be light on a phone connection:

- Frames are binary JPEGs (quality 45) behind a 12-byte header, not base64 JSON.
- One frame is in flight at a time. The phone acknowledges each frame after drawing it, the server keeps only the latest, and the rate is capped at 10 fps.
- The stream stops while the portal is out of view and resumes with a fresh frame.
- The page can only reach its own server, and Chromium runs with background features off.
- `PORTAL_MAX_SESSIONS` (default 4) caps pages per server; further sessions use the iframe.

To show the form in its own window instead, for a demo on one screen, run outside Docker with `PORTAL_MODE=browser PORTAL_WINDOW=1`. Chromium opens as a separate window and fills there as you talk; the phone keeps to the chat, and you press Submit in that window. In a window at least 420px wide the app sits in an Android phone frame.

```bash
pip install -r requirements-browser.txt && playwright install chromium
PORTAL_MODE=browser PORTAL_WINDOW=1 uvicorn app.main:app --port 3000 --env-file .env
```

A full Demo sends about 17 frames, roughly 650 KB. The pacing approach follows [vercel-labs/agent-browser](https://github.com/vercel-labs/agent-browser).

### The official Udyam site

Add `PORTAL_TARGET=official` to browser mode and the server's Chromium opens the real form at udyamregistration.gov.in instead of the practice one. Udyam Saathi is not part of the government; it types into the public form the way a helper at the owner's side would.

- Fields are found by the form's own control IDs, or by their label text where the ID is not known, and typed key by key. Each fill waits for the site's postback to finish.
- The driver never ticks a declaration and never presses a button. Validate & Generate OTP, PAN Validate, Add Unit, Add Activity and Submit are the owner's own taps on the live picture; the assistant asks for each one. The one exception is the Aadhaar OTP: the owner types it in the app's OTP sheet, and Send puts it in the form's OTP box and presses Validate.
- A field the form has not shown yet waits until the owner gets past the OTP or PAN step. A field the form shows but has no box for (or the NIC code, which the site picks from its own lists) is passed to the model, which asks the owner to fill it on screen.
- The site's own alerts and "are you sure?" questions appear on the owner's phone, and the owner answers them.
- Only udyamregistration.gov.in loads; analytics and other hosts are blocked.
- Demo is off in this mode, so its made-up details never reach the real site.

Steps after the Aadhaar OTP need a real Aadhaar, so they are tested against `tests/fixtures/official.html`, a stand-in with the official IDs and markup. If the site changes its form, a missed field falls back to the owner typing it, never to a wrong box. Leave it off for demos: the practice portal stays the default.

## Deployment

Each WebSocket connection carries its own session and nothing is written to disk, so the app needs no database, cache or sticky sessions.

- **HTTPS is required.** Browsers open the microphone only on HTTPS or localhost. Terminate TLS in front of the app and allow WebSocket upgrades on `/ws`, with an idle timeout of 30 minutes or more.
- **Scaling.** Run several workers or instances behind any load balancer that supports WebSockets. A dropped connection starts a new session.
- **Region.** Host in India (for example AWS `ap-south-1`) to keep speech round trips to Sarvam short.
- **Access.** With keys set, anyone who can open `/ws` can spend your provider credit. Set `ACCESS_CODE` and share the link as `https://your-host/?code=...`; the server logs a warning at startup when keys are set without one. `MAX_CONNECTIONS` (default 50) and `MAX_TURNS` (300 messages per connection) cap use, and a rate limit at your proxy (for example Cloudflare) adds a per-visitor cap.
- **Secrets.** Pass keys as environment variables from a secret store. Without keys the app still starts in Demo mode.
- **No Demo.** Set `DEMO=0` in a product built on this code: no Demo button, no script audio made at startup.
- **Sizing.** The server process uses about 130 MB; most work happens in the model and Sarvam calls. Browser mode adds about 110 MB for Chromium and under 100 MB per open portal page, and its image is about 1.4 GB.
- **Health check.** `GET /api/config` returns 200 without calling a model.

A reference setup for a pilot:

1. One `t3a.medium` (2 vCPU, 4 GB) in `ap-south-1` with Docker; a `t3a.large` for browser mode.
2. `docker compose up -d`, with `.env` filled from AWS Secrets Manager or Parameter Store.
3. A Cloudflare Tunnel for HTTPS, so the instance has no inbound ports; admin access through SSM Session Manager.
4. To update, pull and run `docker compose up -d --build` at a quiet hour; sessions in progress end when the container restarts.

Container platforms with WebSocket support, such as Cloud Run, ECS Fargate or Azure Container Apps, also work for iframe mode. Set the request timeout to the platform maximum.

## Using this code in your product

Udyam is one form. The same pieces suit any guided form where a first-time user needs help and their IDs must stay private: KYC, loan applications, scheme enrolment, insurance claims.

| Piece | Where | What it provides |
| --- | --- | --- |
| Secure vault and redaction | `app/session.py`, `web/sheets.js` | IDs stay on the server; the model sees placeholders; exact-value masking for OCR and tool text |
| Pending, then confirmed | `app/fields.py`, `app/tools.py` | Nothing is written until the user confirms a read-back card |
| Provider-neutral turn loop | `app/agent.py` | Responses API with tools and streaming, on OpenAI or Sarvam Token Factory |
| Voice in 10 languages | `app/speech.py`, `app/sarvam.py`, `web/speech.js`, `web/live.js` | Streamed TTS, hands-free STT with barge-in, Hinglish detection |
| Checked inputs | `app/fields.py`, `app/lookup.py` | +91 mobile, PIN to district, IFSC to bank, tap options |
| Browser portal driver | `app/browser_portal.py`, `web/portal.js` | Fill a web form in a server Chromium, stream paced frames, user-only Submit |

To adapt it to another form:

1. Define the fields, choices and validators in `app/fields.py`, and the tool descriptions in `app/tools.py`.
2. Replace `app/skills/udyam.md` with your domain knowledge and adjust `app/prompts/system.md`.
3. List the IDs that must never reach the model in `VAULT_KINDS` and `LABELS` in `app/session.py`.
4. Replace `web/portal/` with your form (inputs use the ID `f-<field>`), or change the URL and selectors in `app/browser_portal.py` to drive your own page.
5. Embed the app in a WebView or iframe, or build your own front end on the WebSocket protocol in `SPEC.md`.

## Development

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --port 3000 --env-file .env   # omit --env-file without a .env
.venv/bin/pytest -q
```

For browser mode without Docker, also run `pip install -r requirements-browser.txt && playwright install chromium` and start with `PORTAL_MODE=browser`. The real-browser tests run when Playwright and a Chromium are available (`PORTAL_CHROMIUM` can point to one). CI installs both and sets `REQUIRE_BROWSER=1`, so a browser test that skips fails the build.

Source files aim for 400 to 500 lines, grouped by responsibility.

## Limits

- The portal is a practice copy. Nothing here files a real registration, and the project is not affiliated with the Ministry of MSME. All identities shown are fictional.
- The practice portal has one DIC per district and no GSTIN or EM-II/UAM number boxes. The assistant fills one NIC activity and one unit; the owner can add more.
- The official sample form ends at the first Submit; the final OTP step here is modelled.
- Browser mode needs a steady connection, and phone autocorrect may not reach the page.

Built for the Scaler x Wispr Flow "India Runs on Voice" hackathon.

## License

MIT
