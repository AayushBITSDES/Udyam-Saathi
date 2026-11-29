# Udyam Saathi

**Udyam registration by voice — free, in 10 Indian languages, no account, nothing saved.**

Udyam Saathi is a mobile-first web app that helps a first-time business owner prepare their own Udyam (MSME) registration by talking. They watch a mock portal fill up live, type the OTPs into the portal themselves, and press Submit themselves. (In the scripted Demo the first OTP is entered automatically; the owner still types the final one.) Registration is free.

Aadhaar, PAN and bank account go in the secure box, and the portal OTPs are typed into the portal itself; none of them reach the AI. Please don't say or type them in chat: chat goes to the AI. ID numbers read from document photos are held back. Nothing is saved, except your language choice in this browser.

<p>
  <img src="docs/screens/01-language-picker.png" width="150" alt="Language picker with 10 Indian languages">
  <img src="docs/screens/02-home.png" width="150" alt="Namaste home screen">
  <img src="docs/screens/03-readback.png" width="150" alt="Read-back card with a सही है button">
</p>

![Demo: chat and mock portal, with a read-back card being confirmed](docs/screens/demo.gif)

## What it does

- **Opens in 10 languages:** English, Hindi, Kannada, Gujarati, Bengali, Marathi, Telugu, Tamil, Punjabi, and Malayalam. Talk on a phone-sized screen with the mic or the keyboard. The scripted Demo is in Hindi.
- **Follows how you talk.** Pick English and speak Hinglish, and the replies come back in Hinglish in a Hinglish voice. Ask "Hindi mein bolo" or "English please" and it switches and stays switched.
- **Hands-free, like a phone call.** With both keys set, just talk: the mic stays open, a pause ends your turn, and the reply starts. Talk over it and it stops to listen. Your words show as you speak. Tap the mic to pause, or turn hands-free off and press the mic to talk instead. The mic pauses by itself while you type a private number or look at the portal.
- **Talks back as it thinks.** Replies stream word by word and the voice starts after the first sentence. Tap the mic or type while it's talking and it stops at once.
- **Asks for what Udyam needs, one thing at a time** — name, address, organisation type, activity, workers, investment, turnover.
- **Answers with a tap, not typing.** Gender, yes/no and category come up as buttons under the question; longer lists open a picker. The mobile number goes in a +91 box that only takes a real 10-digit number, and there are boxes for PIN and email. Don't know your PIN? Say your area and city and pick from the matches (India Post data); the PIN fills the state and district too. For the bank, send a passbook photo or type the IFSC, and the bank name fills itself. A tap or a checked box is your confirmation, so no extra card.
- **Confirms with one card per section.** A "Please check" / "कृपया जाँचें" card lists the staged values and a **Correct ✓** / **सही है ✓** button. Those values are confirmed only when you tap the button, or reply with a plain yes while that card is the last message.
- **Fills a practice Udyam portal while the owner watches.** It copies the real form's layout and wording (radios, the Aadhaar → PAN → rest reveal, District/DIC and NIC dropdowns, Add Unit / Add Plant, the two "Are you sure" confirms) and is clearly marked as practice, with no government branding. Only confirmed values appear in the form.
- **Handles ID details safely.** Aadhaar, PAN and bank account go in the secure box, and the portal OTPs are typed into the portal itself; none of them reach the AI. Please don't say or type them in chat: chat goes to the AI. ID numbers read from document photos are held back. Nothing is saved, except your language choice in this browser. The model only ever sees placeholders like `[AADHAAR ✓]`.
- **Saves nothing.** Everything lives in memory for the session (only your language choice stays in this browser); no database, no saved photos, no stored conversations. (Sarvam and OpenAI handle requests under their own retention policies, so try it with fake documents.)

## Run it in one command

```bash
docker compose up --build
```

Open **http://localhost:3000**. It works with **no keys and no `.env` file** — on the welcome screen press **Demo** to see a full scripted Hindi run (Sunita Devi, who cooks for weddings and parties, Kalyan) with no setup at all.

To use the live experience, copy `.env.example` to `.env` and set the optional keys:

```bash
cp .env.example .env
# OPENAI_API_KEY=sk-...   # the brain
# SARVAM_API_KEY=...      # speech + document reading
```

Then restart the container. `GET /api/config` reports which keys are active.

## What works with and without keys

| Capability | No keys | `OPENAI_API_KEY` only | `SARVAM_API_KEY` only | Both keys |
|---|---|---|---|---|
| Main screen & mock portal | ✅ | ✅ | ✅ | ✅ |
| Demo mode (full scripted Hindi run) | ✅ | ✅ | ✅ | ✅ |
| Live conversation, questions & read-backs | "AI key not set" | ✅ | "AI key not set" | ✅ |
| Tools (secure boxes, field checks, NIC lookup, classification, live portal fill) | — | ✅ | — | ✅ |
| Speech-to-text, Hinglish aware (Sarvam Saaras v4, codemix) | Browser speech API | Browser speech API | ✅ | ✅ |
| Natural voice replies (Sarvam Bulbul v4 Flash, Hinglish voice) | Browser `speechSynthesis` | Browser `speechSynthesis` | Browser `speechSynthesis` (the only reply is "AI key not set") | ✅ |
| Aadhaar / PAN / passbook photo reading (OCR) | Photo button says "key not set"; type in the secure box | Photo button says "key not set"; type in the secure box | ✅ | ✅ |

Either key can be added on its own. With neither, nothing breaks: the app says which feature needs a key and Demo mode still works.

## Privacy, enforced in code

Four hard rules. These are not promises in a policy — code enforces them:

1. **Aadhaar, PAN and bank account go in the secure box, and the portal OTPs are typed into the portal itself; none of them reach the AI. Please don't say or type them in chat: chat goes to the AI. ID numbers read from document photos are held back. Nothing is saved, except your language choice in this browser.** Aadhaar, PAN and bank account go into a session vault via the secure box. In the live flow both OTPs are typed straight into the portal; in the scripted Demo the first OTP is entered automatically. The model only gets labels and placeholders such as `[AADHAAR ✓]`, and any stored vault value is masked if it ever appears in OCR or tool text. Everything else you type or say in chat, and what you put in the mobile, PIN, email and IFSC boxes or tap as an answer, goes to the AI, and the AI sees earlier chat as history. Those boxes say so; a stored secure number typed into one is refused. In hands-free mode the microphone streams to Sarvam for transcription while it is on; it stops while the secure box is open (the server also drops any audio then) and while the portal is in front.
2. **Only confirmed values reach the portal.** Your own tap on an answer button, or a value you submit in a checked box, is your confirmation. Yes/no answers and short choices (ITR, GSTIN, divyang, gender, category) are confirmed as you say them. Any other spoken or typed answer is stored as *pending* first. `read_back` sends one "Please check" / "कृपया जाँचें" card listing the staged values with a **Correct ✓** / **सही है ✓** button. Those exact values become *confirmed* only when you tap that button or reply with a plain yes while the card is the last message and nothing changed. An ID read from a photo also stays pending until checked. The portal fill refuses anything still pending.
3. **Only the owner presses Submit.** There is no tool for it and no automated click. Submit is a real tap by the owner.
4. **Nothing is saved by the app.** State lives in memory for that WebSocket session only. No database. Logs record event names, never text or values. Photos are dropped right after reading. Speech, text and photos sent to Sarvam and OpenAI fall under their retention policies: Sarvam keeps Document AI jobs for a limited window, and OpenAI may keep abuse-monitoring logs even with `store=false`.

**"What the AI sees" toggle:** open it in the chat to see the owner's latest message as the model received it, plus the form state sent with it. Expect placeholders like `[AADHAAR ✓]`, never values entered in the secure box.

## How it works

```
  Browser (phone-sized chat + mock portal iframe)
     ↕  JSON messages
  WebSocket /ws
     ↕
  FastAPI (serves web/, GET /api/config)
     ↕
  FastAPI turn loop (app/agent.py)
     ├──► OpenAI Responses API + tools
     │     ask_secure · save_field · read_back · confirm_fields · fill_portal
     │     portal_action · find_nic · classify
     └──► SarvamClient: STT (saaras:v4 codemix) · TTS (bulbul:v4-flash) · OCR (photo→fields)
     ↕
  session vault ──► portal_fill ──► mock portal iframe
  (secure-box values never reach the AI; nothing is saved)
```

The portal is an iframe in the same page, so the owner sees fields appear as they are confirmed. Speech and photos are only sent when a Sarvam key is set; otherwise the browser's own speech API is used.

## Project layout

```
docker-compose.yml   Dockerfile   requirements.txt   .env.example   README.md
app/
  main.py        FastAPI: serves web/, GET /api/config, WS /ws
  browser_portal.py  optional: the portal in a server-side Chromium, streamed to the owner
  handlers.py    one client message → one turn; documents.py OCR notes; stream.py streamed text and audio
  live.py        hands-free mode: browser audio → Sarvam realtime speech-to-text
  language.py    follows the owner's language; voices.py picks the Sarvam voice
  agent.py       turn loop: OpenAI Responses API + tools; stops when the model replies with text
  fields.py      field definitions, choices, and format validators
  nic.py         NIC-2008 search and exclusion checks
  tools.py       tool schemas + implementations (operate on Session)
  session.py     Session: history, facts{name:{value,status}}, vault{kind:value}, readback_card, lang
  readback.py    confirm_card / cancel_card: atomic confirmation against card id and fingerprint
  redact.py      compact_find() and hidden() for exact-value session.mask_vault() masking
  sarvam.py      SarvamClient: stt(audio,mime,lang,keyterms)->(text,lang), tts(text,lang)->mp3 bytes, ocr(image,mime,kind)->dict
  demo.py        scripted Hindi run that emits the same WS events, no keys needed
  prompts/system.md
  skills/udyam.md   Udyam domain knowledge (fields, classification, NIC, what the owner does)
  inputs.py      input boxes and tap options; pin.py PIN lookup
  data/nic.json     ~40 common micro-business activities: [{code, title, keywords}]
  data/pincodes.json.gz  India Post offices by PIN, from GeoNames (CC BY 4.0, scripts/build_pincodes.py)
  data/banks.json   IFSC bank codes to bank names, from razorpay/ifsc (MIT)
web/
  index.html  app.js  styles.css           chat UI (single page)
  portal/index.html  portal.css  *.js       practice Udyam portal, loaded in an iframe (lists from /api/portal/data)
tests/           pytest: vault never in model input, card read-back confirm, fill refuses pending, no submit tool
deck/            pitch deck source + Udyam-Saathi-deck.pdf
```

## Run without Docker

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --port 3000 --env-file .env   # drop --env-file if you have no .env
```

Open http://localhost:3000. Keys are optional; without Docker, pass `--env-file .env` (as above) or export them in your shell.

## Optional: the portal in a real browser

By default the practice portal runs in an iframe on the owner's phone. With `PORTAL_MODE=browser` it runs in a Chromium on the server instead: the assistant's fills are real keystrokes, the owner watches a live picture of the page and taps and types on it, and only the owner's own taps can press Submit, OK and Final Submit.

```bash
docker compose -f docker-compose.yml -f docker-compose.browser.yml up --build
```

Without Docker: `pip install -r requirements-browser.txt && playwright install chromium`, then start with `PORTAL_MODE=browser`. If Chromium cannot start, the app uses the iframe.

## Tests

```bash
pytest -q
```

The tests cover vault masking, the vault never entering model input, atomic read-back card confirmation, portal fill refusing pending values, and the absence of a submit tool.

## Limits & honesty

- This uses a **mock Udyam portal**, not the government site. Nothing here files a real registration.
- **Real-portal automation is the next step.** It will still stop before Submit — the owner will always make that click.
- **Not affiliated with the Ministry of MSME.** Udyam is a government scheme; this is an independent hackathon prototype. All identities and ID numbers shown are fake.
- Built for the **Scaler × Wispr Flow "India Runs on Voice"** hackathon.

### Practice-portal limits

- **DIC is one option per district** ("DIC THANE"); the real list can hold more than one centre.
- **The assistant fills one NIC activity and one unit.** The owner can add more on the portal (Add Activity, Add Unit / Add Plant).
- **No GSTIN number box** and no EM-II/UAM number box: those choices are radios only here.
- **Browser mode streams JPEG frames.** It needs a steady connection and uses more server memory per session than the iframe. Phone keyboards type through a hidden text box; autocorrect may not reach the page.
- **Final OTP screen is modelled:** the official sample form ends at the first Submit; the practice form models the final OTP step before showing the sample certificate.

## License

MIT.
