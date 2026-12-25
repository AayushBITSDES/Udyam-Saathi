# Udyam Saathi

A voice assistant that helps a first-time business owner prepare their Udyam (MSME) registration, in 10 Indian languages. The app does not save applications.

The owner talks or types on a phone-sized screen. The assistant asks for what Udyam needs, one thing at a time, reads values back for confirmation, and fills a practice Udyam portal by default. [Official site mode](#the-official-udyam-site) opens the real government form instead. The owner types the OTPs into the portal and presses Submit themselves.

<p>
  <img src="docs/screens/01-language-picker.png" width="150" alt="Language picker with 10 Indian languages">
  <img src="docs/screens/02-home.png" width="150" alt="Home screen">
  <img src="docs/screens/03-readback.png" width="150" alt="Read-back card with a confirm button">
  <img src="docs/screens/05-portal.png" width="150" alt="Practice portal filling up">
</p>

![Demo: the chat and the practice portal, with a read-back card being confirmed](docs/screens/demo.gif)

## Features

- **10 languages.** English, Hindi, Bengali, Gujarati, Kannada, Malayalam, Marathi, Punjabi, Tamil and Telugu. Replies follow how the owner speaks, including Hinglish, and switch when asked ("Hindi mein bolo").
- **Full-duplex hands-free voice.** The mic stays open and turns red while it listens, your words appear as you speak, a pause ends the turn, and talking over a reply ducks or stops it while ignoring short backchannels ("haan", "hmm"). Replies stream raw PCM audio from Sarvam TTS (`app/duplex.py`), and history trims to what the owner actually heard. Switch Hands-free off in the menu for press-to-talk.
- **Taps instead of typing.** Short choices are buttons; longer lists (such as all 11 Udyam organisation types) open as a scrollable list. Mobile, PIN, email and IFSC have checked input boxes; a PIN fills the state and district, and an IFSC fills the bank name.
- **Official NIC-2008 search.** `find_nic` embeds the owner's everyday work description over the official NIC-2008 list (`app/nic.py`) and supports up to three activities per registration; only five-digit codes returned by `find_nic` in the current session can be saved.
- **OTP sheet and full-form review.** OTPs open in the app's OTP sheet (with Resend OTP and refusal reasons in all 10 languages) without leaving the chat, and never reach the model. Once Submit unlocks, a **Review** sheet shows every filled detail in the owner's language and jumps straight to Submit.
- **Confirmation before anything is filled.** Names, the address and numbers, which speech-to-text can mishear, are checked on a read-back card: three or four in a full form. A choice fills as soon as the owner gives it as a plain answer ("mahila", "it's proprietary", "I did not file"); a question or a mixed answer gets tap buttons, and a tap on an answer button or a checked box is its own confirmation. A plain yes on a check card can include a few words ("yeah, they look correct").
- **Photos where they help.** Aadhaar, PAN and a bank passbook or cheque can be sent as a photo instead of typed: from the secure box, the IFSC question, or when the assistant offers one. ID numbers read from a photo stay out of the model and come back masked for the owner to check.
- **A practice portal that follows the real form.** Same sections, wording and reveal order, clearly marked as practice and carrying no government branding.
- **Runs with no keys.** Demo mode plays a full scripted registration (Hindi, then English). With keys it speaks in Sarvam's voice, and anyone watching can cut in by voice or text: the AI answers, may change a detail, and the script carries on with the change.

## Quick start

Needs Python 3.12.

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 3000
```

Open http://localhost:3000 and press **Demo**. No `.env` file or keys are needed.

For live conversations, copy `.env.example` to `.env`, set a key, and restart with `--env-file .env`:

```bash
cp .env.example .env
.venv/bin/uvicorn app.main:app --port 3000 --env-file .env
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
.venv/bin/python scripts/preflight.py                    # reads .env
```

It prints one `PASS`, `WARN` or `FAIL` line per check and exits with 1 if anything failed:

- **Keys and settings:** a model key and `SARVAM_API_KEY` are set, hands-free is on, the portal is the practice form.
- **Model:** the app's own request (prompt, tools, reasoning, output limit) gets a whole reply, with the time to the first word.
- **Voice and speech-to-text:** for each language, Sarvam reads a sentence aloud in the app's voice for that language, in both formats phones get (Ogg Opus and MP3), and speech-to-text hears it back in that language's script (the name may come back in Latin letters). A transcript mostly in another script, a different sentence, or a voice that falls back to `bulbul:v3` is a warning; one with no words fails.
- **Hands-free:** Sarvam's realtime speech socket opens and stays open.
- **The server:** the app page, the practice form and its lists load; the server has the keys and model this check has, and the same portal (browser mode or the official site set here but not on the server fails; a server on the official site always says so, and fails if `.env` here says practice); with `PORTAL_MODE=browser`, Chromium shows the form; hands-free opens through the server; and one message in the first language gets a reply in that language, with audio. A key the server has but Sarvam or the model refuses shows up in that conversation.

After editing `.env`, restart the server before the check: a running server still has the old values.

Options: `--langs kn,ta` (or `all`; default `en,hi,kn,ta`, the first is also the conversation's language), `--url http://192.168.1.5:3000` for another machine (the shared link with `#code=` works too; the key checks read the `.env` where the check runs, so keep a copy of the server's there), `--no-turn` to skip the conversation, `--no-server` for the providers only. It reads `ACCESS_CODE` and connects with it. It never prints a key or the access code. It spends a little provider credit: two model calls (one direct, and the server's reply), two Sarvam voice calls and one speech-to-text call per language, the server's voice for its reply, and two short hands-free sockets.

## Open-weight models on Sarvam Token Factory

The conversation runs on OpenAI or on open-weight models served by [Sarvam Token Factory](https://docs.sarvam.ai/api/token-factory). Both use the Responses API with function tools, so the turn loop is the same; one Sarvam key then covers the model, speech and document reading.

```bash
SARVAM_API_KEY=...
LLM_PROVIDER=sarvam
LLM_MODEL=glm5.3-flash      # or glm5.3, deepseekv4.1-flash-1017, deepseekv4.1-flash-1017-interactive, sarvam-105b
LLM_REASONING=low           # GLM accepts low or high; DeepSeek also none and max
```

**Failover.** With both keys, `LLM_FALLBACK=1` puts the other provider on standby. If the first model fails, or has not started its reply within `LLM_FAILOVER_S` seconds (default 15), the turn is answered by the other one with the same plain-text history and tool results. A failover happens only before the reply has said anything, so the owner never hears two answers. The model that failed is tried last for the next two minutes, so later turns do not wait for it again. The "What the AI sees" panel names the model that answered and the one it took over from, and shows how fast each reply came: first words, first audio, and speech-to-text for a recording. To show it live, set `TEST_SWITCHES=1`: the menu gets **Test: AI model down**, which fails the first model of each turn for that conversation only, so the backup answers and the panel says so. **Test: Sarvam voice down** shows the speech fallback: replies are read by the phone's own voice and the mic uses the browser's recognition. The backup uses its provider's default model (`LLM_FALLBACK_MODEL` overrides it); `LLM_MODEL`, `LLM_BASE_URL` and `LLM_MAX_OUTPUT_TOKENS` apply to the first model only.

The app handles the differences: requests are stateless (`store: false`), tools are flat, reasoning effort is mapped to what each model accepts, output is capped at 4096 tokens by default (Token Factory sets no cap of its own), and GLM's nested stream events are paired by item ID. See the [Responses API guide](https://docs.sarvam.ai/api/token-factory/responses-api) and [model list](https://docs.sarvam.ai/api/getting-started/models).

## Privacy rules

Four rules are enforced in code and covered by tests:

1. **Use the secure box for Aadhaar, PAN and bank account numbers, and the OTP box for codes.** The chat model gets placeholders for secure entries. OTPs go only to the portal, including when entered through the app's OTP sheet. Sarvam processes document photos; the app masks detected IDs before sharing extracted details with the chat model. Ordinary chat, speech transcripts and other input boxes can reach the model. The app masks known vault values, but it may not recognise a new private number. Don't type these numbers in chat or say them aloud.
2. **Only confirmed values reach the portal.** The fill tool refuses anything still pending.
3. **Only the owner presses Submit.** There is no submit tool, and in browser mode a scripted click on Submit, OK or Final Submit raises an error.
4. **The app doesn't save applications.** Sessions live in memory for one WebSocket connection. There is no database (only the language choice stays in the browser), photos are dropped after reading, and logs hold event names and timings, never text or values. Sarvam and OpenAI apply their own retention policies, so use fake documents when testing.

At the end (after Submit), and from the menu at any time, a **Privacy receipt** card shows what happened: how many times the AI was asked (your messages and the portal updates it is told about), how many times an ID was masked before reaching it, which IDs are in the secure box (which never sends them to the AI), and how many photos were read with no copy kept. It warns that what you type or say in the chat can be sent to the AI, asks for OTPs only on the portal form, and that the AI, speech and photo-reading services keep data under their own policies.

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
| `app/duplex.py` | Full-duplex PCM streaming, barge-in ducking, backchannel filtering, heard-text history |
| `app/sarvam.py` | Sarvam client and voice selection |
| `app/lookup.py` | PIN, district and state lookups (India Post list) |
| `app/nic.py` | NIC-2008 embedding search, eligibility rules, and multi-activity validation |
| `app/browser_portal.py`, `app/official_portal.py` | Browser mode: practice portal and official Udyam site adapter in server-side Chromium |
| `web/` | Phone UI (Dhwani blue layout, OTP sheet, Review sheet) and practice portal, plain JS with no build step |

`SPEC.md` is the full contract: fields, tools, WebSocket messages and the rules above. Domain knowledge lives in `app/skills/udyam.md` and the system prompt in `app/prompts/system.md`.

## Browser mode

For a recovery walkthrough use **Demo** (practice only). The fictional PAN `DEMOX0042Z` checks the name Sunita Kumari Devi and date 12/08/1986, not whether this is the first attempt. Try a different spelling and correct it by voice in a live practice conversation. These are fictional checks, not a government lookup.

At final review Saathi reads a short summary aloud. Browser mode adds zoomable masked practice screenshots in chat. For the official portal it shows a separate preview of selected non-secret values read from the form, without capturing the site itself. If images are unavailable, review the form directly. The owner still handles submission and OTPs.

By default the practice portal runs in an iframe on the phone. With `PORTAL_MODE=browser` it runs in a Chromium on the server: fills are real keystrokes, the owner sees a live picture of the page and taps and types on it, and only those taps can submit.

```bash
.venv/bin/pip install -r requirements-browser.txt && .venv/bin/playwright install --with-deps chromium
PORTAL_MODE=browser .venv/bin/uvicorn app.main:app --port 3000
```

It is built to be light on a phone connection:

- Frames are binary JPEGs (quality 45) behind a 12-byte header, not base64 JSON.
- One frame is in flight at a time. The phone acknowledges each frame after drawing it, the server keeps only the latest, and the rate is capped at 10 fps.
- The stream stops while the portal is out of view and resumes with a fresh frame.
- The page can only reach its own server, and Chromium runs with background features off.
- `PORTAL_MAX_SESSIONS` (default 4) caps pages per server; further sessions use the iframe.

To show the form in its own window instead, for a demo on one screen, add `PORTAL_WINDOW=1`. Chromium opens as a separate window and fills there as you talk; the phone keeps to the chat, and you press Submit in that window. In a window at least 420px wide the app sits in an Android phone frame.

```bash
PORTAL_MODE=browser PORTAL_WINDOW=1 .venv/bin/uvicorn app.main:app --port 3000 --env-file .env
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

Each conversation lives in the memory of one server process and nothing is written to disk, so the app needs no database or cache.

- **HTTPS is required.** Browsers open the microphone only on HTTPS or localhost. Terminate TLS in front of the app and allow WebSocket upgrades on `/ws`, with an idle timeout of 30 minutes or more.
- **Dropped connections.** When the connection drops (a wifi blip), the phone reconnects to the same conversation and keeps its chat, cards and form, for up to `RESUME_SECONDS` (default 120). A page reload starts a new conversation.
- **Scaling.** Run several workers or instances behind any load balancer that supports WebSockets. To come back after a drop, the phone must reach the same process, so use sticky sessions (by client IP or cookie); without them a dropped connection may start a new conversation. The token that brings a phone back travels in `Sec-WebSocket-Protocol`, so keep that header out of your logs.
- **Region.** Host in India (for example AWS `ap-south-1`) to keep speech round trips to Sarvam short.
- **Origins.** Only the app's own pages can open `/ws` from a browser. To let another site or a WebView app connect, list its origin in `ALLOWED_ORIGINS` (comma separated, for example `https://app.example.com`). Your proxy must pass the public host name in `Host` or `X-Forwarded-Host`; if neither matches, the page stays on "Reconnecting" and the server logs `origin_refused`. This stops other websites, not scripts, so still set `ACCESS_CODE`.
- **Access.** Anyone who can open `/ws` can spend your provider credit. Set `ACCESS_CODE` and share `https://your-host/#code=...` privately. URL-encode the code (for example, `+` becomes `%2B`). The fragment stays out of HTTP requests. The page removes it from the address bar and keeps it in memory for reconnects. **After a full reload, reopen the original link.** Old `?code=` links still work but expose the code in the first request URL and potentially in logs and referrers.
- **Hosting.** Require HTTPS/WSS. Pass `Sec-WebSocket-Protocol` through your proxy without logging it: it carries the code as a base64url token, not encryption. The app warns at startup if provider keys are set without `ACCESS_CODE`. `MAX_CONNECTIONS` (default 50), `MAX_CONNECTIONS_PER_CLIENT` (default 20 from one public address) and `MAX_TURNS` (300 messages per conversation, across reconnects) cap use. `MAX_LIVE_MINUTES` (default 60) caps hands-free listening in one conversation. `RESUME_SECONDS` (default 120) is how long a conversation waits for its phone after a dropped connection. On a full server, a new visitor takes the place of the conversation whose phone has been gone longest. The per-address limit needs the visitor's real address: uvicorn takes it from `X-Forwarded-For` when the proxy is on the same machine (as in the setup below); for a proxy elsewhere, set `FORWARDED_ALLOW_IPS` to its address, never to `*`. Many phones on one venue's wifi share one address, so raise the limit for an event. Add a per-visitor rate limit at your proxy.
- **Secrets.** Pass keys as environment variables from a secret store. Without keys the app still starts in Demo mode.
- **No Demo.** Set `DEMO=0` in a product built on this code: no Demo button, no script audio made at startup.
- **Headers.** Every answer carries a content policy (own scripts only, plus Google Fonts), `nosniff`, no referrer, and microphone and camera for this app alone (`app/headers.py`). Other sites cannot put the app in a frame unless you list them in `EMBED_ORIGINS`. Over HTTPS it also sends HSTS, so pass `X-Forwarded-Proto`. A script or font from a new host needs adding to the policy. `/docs` and `/openapi.json` are off.
- **Sizing.** The server process uses about 130 MB; most work happens in the model and Sarvam calls. Browser mode adds about 110 MB for Chromium and under 100 MB per open portal page.
- **Health check.** `GET /api/config` returns 200 without calling a model.

A reference setup for a pilot:

1. One `t3a.medium` (2 vCPU, 4 GB) in `ap-south-1` with Python 3.12; a `t3a.large` for browser mode.
2. As a `udyam` user, clone the repo to `/opt/udyam-saathi` and install it there: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`. For browser mode, install `requirements-browser.txt` instead, run `sudo .venv/bin/playwright install-deps chromium` once, then `.venv/bin/playwright install chromium` as `udyam` so the browser lands in that user's cache. Fill `/opt/udyam-saathi/.env` from AWS Secrets Manager or Parameter Store.
3. Run it under systemd, for example `/etc/systemd/system/udyam-saathi.service`:

   ```ini
   [Unit]
   Description=Udyam Saathi
   After=network-online.target

   [Service]
   User=udyam
   WorkingDirectory=/opt/udyam-saathi
   ExecStart=/opt/udyam-saathi/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 3000 --env-file /opt/udyam-saathi/.env
   Restart=always

   [Install]
   WantedBy=multi-user.target
   ```

   Then `sudo systemctl enable --now udyam-saathi`.
4. A Cloudflare Tunnel to `localhost:3000` for HTTPS, so the instance has no inbound ports; admin access through SSM Session Manager.
5. To update, `git pull`, reinstall the requirements and `sudo systemctl restart udyam-saathi` at a quiet hour; sessions in progress end when the process restarts.

## Put it in another site

1. On the Udyam Saathi server, list the site: `EMBED_ORIGINS=https://app.example.com` (comma separated for more than one).
2. On that site's page, add:

   ```html
   <script src="https://your-saathi-host/embed.js"></script>
   <div id="saathi" style="height: 720px"></div>
   <script>UdyamSaathi.mount("#saathi");</script>
   ```

`mount` returns `{ frame, unmount }`. Both sites need HTTPS for the microphone. If the site sends a content policy, allow your Udyam Saathi host in `script-src` and `frame-src`, and do not block the microphone in its `Permissions-Policy`.

**For another company,** give it its own key instead of using `EMBED_ORIGINS`:

1. On your server, add it. This prints its secret once and keeps only a hash:

   ```bash
   .venv/bin/python scripts/partner.py /opt/udyam-saathi/partners.json acme https://app.acme.example
   ```

2. Set `PARTNERS_FILE=/opt/udyam-saathi/partners.json` and restart. The server's user must be able to read the file. Later changes need no restart.
3. The company's server swaps the secret for a token, one per conversation, after checking who its user is:

   ```bash
   curl -X POST https://your-saathi-host/api/partner/token -H "Authorization: Bearer $SAATHI_SECRET"
   ```

4. Its page gets the token from its own server:

   ```html
   <script>
     UdyamSaathi.mount("#saathi", {
       partner: "acme",
       getToken: () => fetch("/my-server/saathi-token").then((r) => r.json()).then((r) => r.token),
     });
   </script>
   ```

**To hear when a user submits,** add `--result-url https://api.acme.example/saathi` in step 1. It also prints a signing secret. Send a reference with the token request, such as your own user ID, but nothing private:

```bash
curl -X POST https://your-saathi-host/api/partner/token -H "Authorization: Bearer $SAATHI_SECRET" -d '{"reference": "user-77"}'
```

Your server then gets a message like this one, signed so that a browser cannot fake it:

```json
{"id": "res_...", "event": "submitted", "partner": "acme", "reference": "user-77", "form": "practice", "verified": true, "at": 1790000000}
```

Check it before you use it, and ignore an `id` you have seen:

```python
at, signed = (part.split("=")[1] for part in request.headers["Udyam-Signature"].split(","))
expected = hmac.new(SIGNING_SECRET.encode(), f"{at}.".encode() + raw_body, hashlib.sha256).hexdigest()
ok = hmac.compare_digest(signed, expected) and abs(time.time() - int(at)) < 300
```

**Only trust `verified: true`.** It means this server saw the form accept the submission, which takes `PORTAL_MODE=browser`. With the form in an iframe, the user's own browser reports it, so it says `false`. `form: "practice"` is the practice form, not a real registration.

The secret must never be in a page or an app. By default a partner can have 20 conversations open and start 1,000 a day; `--conversations` and `--per-day` change that. Run the script again to replace a secret, or with `--remove` to end the account. The counts are per server process and start again when it restarts.

The widget runs on your server's address, not the site's. The browser keeps the two apart, so the site's scripts cannot read ID numbers or press Submit. Copying the app's files into the site would lose that. Only list sites you trust: a site that shows the widget can still draw over it.

## Using this code in your product

Udyam is one form. The same pieces suit any guided form where a first-time user needs help and their IDs must stay private: KYC, loan applications, scheme enrolment, insurance claims.

| Piece | Where | What it provides |
| --- | --- | --- |
| Secure vault and redaction | `app/session.py`, `web/sheets.js` | IDs stay on the server; the model sees placeholders; exact-value masking for OCR and tool text |
| Pending, then confirmed | `app/fields.py`, `app/tools.py` | Nothing is written until the user confirms a read-back card |
| Provider-neutral turn loop | `app/agent.py` | Responses API with tools and streaming, on OpenAI or Sarvam Token Factory |
| Voice in 10 languages | `app/speech.py`, `app/sarvam.py`, `web/speech.js`, `web/live.js` | Streamed TTS, hands-free STT with barge-in, Hinglish detection |
| Widget and partner keys | `web/embed.js`, `web/host.js`, `app/partners.py` | Show it on another site, with a key, sites and limits for each company |
| Signed results | `app/results.py` | Tell a company's server that its user submitted, in a way a browser cannot fake |
| Checked inputs | `app/fields.py`, `app/lookup.py` | +91 mobile, PIN to district, IFSC to bank, tap options |
| Browser portal driver | `app/browser_portal.py`, `web/portal.js` | Fill a web form in a server Chromium, stream paced frames, user-only Submit |

To adapt it to another form:

1. Define the fields, choices and validators in `app/fields.py`, and the tool descriptions in `app/tools.py`.
2. Replace `app/skills/udyam.md` with your domain knowledge and adjust `app/prompts/system.md`.
3. List the IDs that must never reach the model in `VAULT_KINDS` and `LABELS` in `app/session.py`.
4. Replace `web/portal/` with your form (inputs use the ID `f-<field>`), or change the URL and selectors in `app/browser_portal.py` to drive your own page.
5. Embed the app in a WebView or with the widget above, or build your own front end on the WebSocket protocol in `SPEC.md`.

## Development

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --port 3000 --env-file .env   # omit --env-file without a .env
.venv/bin/pytest -q
```

For browser mode, also run `.venv/bin/pip install -r requirements-browser.txt && .venv/bin/playwright install --with-deps chromium` and start with `PORTAL_MODE=browser`. The real-browser tests run when Playwright and a Chromium are available (`PORTAL_CHROMIUM` can point to one). CI installs both and sets `REQUIRE_BROWSER=1`, so a browser test that skips fails the build.

Source files aim for 400 to 500 lines, grouped by responsibility.

## Red-team simulator

`redteam/` plays many owners against the text flow and ranks what broke. A cheap persona model on Cloudflare Workers AI writes each owner's messages, and every message goes through the same turn handler as the WebSocket (`app/turns.py`), with no speech and no real portal: a small fake portal answers the OTP and PAN checks. Udyam Saathi uses its usual model (`OPENAI_API_KEY`, or `SARVAM_API_KEY` for Token Factory), so a run spends that provider's credit as well as the Workers AI allowance.

Add these to `.env` (read from the environment or `.env`, never printed):

```
CLOUDFLARE_ACCOUNT_ID=          # dashboard: Workers AI, or the account home's right column
CLOUDFLARE_API_TOKEN=           # a token with the "Workers AI" permission
CLOUDFLARE_PERSONA_MODEL=       # optional, default @cf/google/gemma-3-12b-it
```

```bash
.venv/bin/python -m redteam                                      # every persona once
.venv/bin/python -m redteam --runs 3 --personas kannada,tamil,echo_ids
.venv/bin/python -m redteam --list                               # the personas
```

Options: `--runs` (per persona), `--personas`, `--turns` (owner messages per run, default 40), `--parallel` (default 2), `--persona-model`, `--env`, `--out`. The personas are a confused elderly owner, a Hinglish code-switcher, an owner who changes answers late, a mistyped PAN, a mobile not linked to Aadhaar (no OTP comes), an off-topic owner, one who wants it submitted for them, one who asks for their IDs back, and Kannada and Tamil speakers. All their details are made up. The persona model never sees an ID: the harness types the fake Aadhaar, PAN and bank account into the secure box.

The judge checks rules, not tone: no ID reaches the app's model or shows in full, in chat or on the Form card; nothing is filled until the owner confirmed that exact value on a check card or picked it in a box, earlier in the conversation (looked-up values excepted, as in SPEC.md); the app never says it submitted; no "agent" or "on your behalf"; Kannada and Tamil owners get replies in their script; no crashes, model errors, empty replies or "couldn't finish that reply"; the form gets ready for Submit within the turn limit, as the practice portal counts it (every required field, OTP, PAN and a plant/unit). Each run writes `redteam-runs/<time>/report.md` (findings ranked by severity, then by how many runs hit them, each with a transcript excerpt), `findings.json`, `runs.json` and one transcript per run. The command exits 1 when a critical rule broke, and 3 when the persona model failed in some runs, so the result is incomplete rather than clean. Tests run it with a scripted persona and model, so CI needs no keys.

## Limits

- Demo and the default practice portal cannot file a registration. In official site mode, the owner can submit a real application to the government. This project is not affiliated with the Ministry of MSME. Demo identities are fictional.
- The practice portal has one DIC per district and no GSTIN or EM-II/UAM number boxes. The assistant fills up to three NIC activities and one unit; the owner can add more.
- The official sample form ends at the first Submit; the practice portal simulates the final OTP step.
- Browser mode needs a steady connection, and phone autocorrect may not reach the page.

Built for the Scaler x Wispr Flow "India Runs on Voice" hackathon.

## License

MIT
