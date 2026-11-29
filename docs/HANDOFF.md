# Handoff: make Udyam Saathi feel like a real voice conversation

**Repo:** https://github.com/AayushBITSDES/Udyam-Saathi (public). Start from `main` at `940dd5d` or later. Every PR so far is merged; main is the only branch that matters.
**Deadline:** Scaler × Wispr Flow "India Runs on Voice" hackathon, **30 Nov 2026, 23:59 IST**. Ship in phases. After each phase main must be green and demo-able, so stopping at any phase still leaves a working submission.

---

## 0. Read first (10 min)

1. `AGENTS.md`: the hard rules, the 500-line file cap, how to run.
2. `SPEC.md`: WebSocket contract, fields, tools. Update it with every protocol change.
3. `app/prompts/system.md` and `app/skills/udyam.md`: the prompt and domain knowledge.
4. `design/figma/README.md`: the UI spec (Figma `lIOsFvtP64dh0IkAL0gBX5`). Copy it, don't redesign.

**Stack:** FastAPI + one WebSocket `/ws` (`app/main.py`), OpenAI Responses API tool loop (`app/agent.py`, `app/tools.py`), Sarvam STT/TTS/OCR (`app/sarvam.py`), plain JS with no build step (ordered `<script>` tags on `window.Udyam`), and a mock Udyam portal in an iframe (`web/portal/*`) driven by `postMessage`.

### Hard rules (never break; tests enforce them)
- Aadhaar, PAN, bank account and OTP are entered **only** in the secure box or the portal. They never reach the model, its tool results, or any text the model sees (photo OCR included).
- Only values the owner confirmed reach the portal (`fill_portal` refuses unconfirmed fields).
- Only the owner presses Submit / Final Submit (trusted clicks only; the model has no submit tool).
- Nothing is stored server-side. Logs hold no transcripts or replies.
- Ordinary chat text goes to the model **unfiltered**. This is the owner's deliberate choice (Bizki model); don't add chat redaction.
- User-facing copy never says "agent" or "on your behalf", and never implies government or RBIH backing. The mock portal must stay visibly marked as a practice form, not the government site.
- Every source file ≤ 500 lines (tests ≤ 300). CI checks this.
- `docker compose up` must start on :3000 with **no keys** (Demo works). CI checks this.

### Working rules
- One PR per phase, CI green (`.github/workflows/ci.yml`: pytest, line cap, docker no-keys boot), then merge to main.
- Tests use fakes only. You have no API keys; don't make paid OpenAI/Sarvam calls. Follow the patterns in `tests/conftest.py` (scripted model plus real WebSocket ingress).
- Keep the scripted Demo (`app/demo.py`, about 2:13, Sunita Catering, NIC 56210) working after every phase.
- When behaviour changes, update README.md and `deck/demo-script.md` in the same PR.

### Run it
```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest -q                       # 239 tests on 940dd5d, all fakes, under 1 s
env -u OPENAI_API_KEY -u SARVAM_API_KEY .venv/bin/uvicorn app.main:app --port 3030   # keyless; press Demo
docker compose up --build                 # :3000, works with no .env
```

---

## 0.5 Codebase map (main @ 940dd5d)

### Backend (`app/`, about 2,000 lines)
| File | Lines | What it does |
|---|---:|---|
| `main.py` | 401 | FastAPI app, `/api/config`, static files, the `/ws` handler: a receive loop puts messages on a queue (size 8), and one worker per socket runs them. Handles `set_lang`, `demo`, `reset`, `user_text`, `audio`, `secure_value`, `document`, `readback_yes`, `portal_event`. Runs TTS after a turn and sends `assistant`. **At the soft cap: split before adding (e.g. `ws_handlers.py`, `speech_out.py`).** |
| `agent.py` | 250 | Turn loop on the OpenAI Responses API (`responses.create`, `store=False`, `reasoning.effort`, `include=["reasoning.encrypted_content"]`, `parallel_tool_calls=False`, up to 12 tool rounds). `plain_yes()` holds the per-language yes list; the card-last rule plus the `card` id check approve a read-back. Default model constant `DEFAULT_MODEL`. |
| `tools.py` | 223 | Tool schemas plus `ToolRunner`. Tools: `ask_secure(kind,prompt)`, `save_field(name,value)`, `read_back(names)`, `confirm_fields(names)`, `fill_portal(names)`, `portal_action(action∈generate_otp/validate_pan/show_portal/show_chat)`, `find_nic(query)`, `classify(investment,turnover)`. Refusals return `refused: …` strings to the model. |
| `session.py` | 163 | `Session` (in-memory, per socket): fields, pending/confirmed, `vault`, `lang`, `selected_lang`, the active `ReadbackCard`; `detect_lang`, `mask_vault`, `assistant_event`. **The language lock lives here (`detect_lang`).** |
| `readback.py` | small | `confirm_card` / `cancel_card` with a fingerprint, so a changed draft kills the card. |
| `fields.py` | 88 | The form contract: `TEXT_FIELDS`, `CHOICES` (organisation_type, itr_filed, social_category, gender, divyang, activity), `COUNTS` (workers_*, investment, turnover), `DATES`, validators (mobile, email, amount, dates, PIN, IFSC). |
| `sarvam.py` | 378 | Sarvam client: `stt` (REST, `mode` currently `transcribe`), `tts` (REST, v3 speakers per language), OCR (Document Intelligence job → ZIP → markdown), `extract_fields`, `shield_ids` (Verhoeff Aadhaar/VID, PAN shape, account-like runs), language maps `SUPPORTED_LANGS`, `SARVAM_LANGS`, `SARVAM_SPEAKERS`. |
| `postal.py` | small | Postal PIN rules for OCR address screening. Reuse it for the PIN lookup. |
| `nic.py` + `data/nic.json` | 196 | NIC 2008 search, about 123 everyday activities, English/Hinglish/Hindi aliases; weak matches return nothing. Tiffin → 56291, events → 56210, contract canteen → 56292. |
| `demo.py` | 165 | Scripted keyless Demo (Sunita Catering), about 133 s of scripted pauses; taps the first two cards via `demo_tap_readback`, the rest by "हाँ". Sends `demo:true` on its portal actions. |
| `redact.py` | 27 | Exact vault-value masking only (chat redaction was removed on purpose). |
| `prompts/system.md`, `skills/udyam.md` | — | The prompt and the domain knowledge (portal order, WDV for 5(A), gross turnover for 6(A), NIC guidance). |

### Browser (`web/`, plain JS on `window.Udyam`, loaded in order by `index.html`)
| File | Lines | What it does |
|---|---:|---|
| `ws.js` | 238 | Socket, reconnect (clears session UI), dispatch of every server message. |
| `recorder.js` | 359 | Press-to-talk: MediaRecorder → `audio`, or browser SpeechRecognition → `user_text`. Per-recording token holds the card id captured at **start**. |
| `messages.js`, `chat-bubbles.js` | 214 / 169 | Bubbles, the thinking dots, secure markers `[AADHAAR ✓]`, the certificate and next-steps cards after `submitted`. |
| `readback-card.js` | 135 | The "कृपया जाँचें / Please check" card plus the "सही है ✓ / Correct ✓" button; tracks the active card id. |
| `secure-sheet.js` | 230 | Full-screen secure box (Figma frames 05/06) for aadhaar/pan/bank_account. Reuse its look for the Phase C mobile/PIN boxes. |
| `speech.js` | 167 | Plays `audio_b64` or falls back to `speechSynthesis`. Phase B replaces this with a chunk queue. |
| `portal-bridge.js` | 125 | `postMessage` to and from the portal iframe; forwards `otp_sent/otp_verified/pan_validated{ok,code}/submitted`. |
| `i18n.js` | 412 | UI strings for 10 languages. Near the cap: split per language group before adding many strings. |
| `lang-picker.js`, `progress.js`, `documents.js`, `ai-view.js`, `app.js`, `state.js`, `ui.js` | — | Picker, form progress header, photo upload, the "What the AI sees" panel, boot and reset, shared state. |
| `portal/*` | — | The mock portal: `index.html` (454, **split before Phase E**), `fields.js`, `derived.js`, `otp.js` (OTP, PAN validate, trusted-click guards, one-shot Final Submit), `cert.js`, `data.js` (Demo sample), `demo.js`, `portal.css`. |
| `css/*` | — | Figma tokens: Anek Latin/Devanagari, `#0066EC`, `#E2EDFF`, bubbles 216 wide radius 16, bottom bar 210, mic 104. |

### WebSocket contract today (full detail in SPEC.md)
- **Client → server:**
  - `user_text{text,id?,card?}`
  - `audio{b64,mime,id?,card?}`
  - `secure_value{kind,value}`
  - `document{kind,b64,mime}`
  - `readback_yes{card}`
  - `portal_event{event,…}`
  - `set_lang{lang}`
  - `demo`
  - `reset`
- **Server → client:**
  - `hello{config}`
  - `assistant{text,lang,audio_b64}`
  - `transcript{text,id?}`
  - `ai_view{text}`
  - `readback{id,lang,items}`
  - `readback_confirmed{id}`
  - `readback_cancelled{id}`
  - `field{name,status,display}`
  - `secure_box{kind,prompt}`
  - `portal_fill{name,value}`
  - `portal_action{action,demo?}`
  - `show_tab{tab}`
  - `thinking{on}`
  - `error{message,id?}`
  - `demo_tap_readback`
- **Rules worth knowing:**
  - A typed or spoken yes approves a card only if its `card` equals the active card id **and** the card is still the last message.
  - A tap sends `readback_yes{card}`.
  - The portal ignores untrusted (scripted) clicks on Submit and Final Submit.

### Tests (`tests/`, 239 on main)
- **Shared fakes** in `tests/conftest.py`:
  - `function_call(name, **args)`, `say(text)`, `calls(*tools)` script the model
  - `FakeResponses` records every request the model received
  - `make_agent(*replies)`, `ScriptedSpeech` (fake Sarvam)
  - `ws_client(monkeypatch)` gives a TestClient plus app
  - `send_turn(socket, type, **msg)` collects events until the turn ends
- **Files:** `test_privacy.py` (scans every model request for vault values), `test_readback.py`, `test_portal.py`, `test_websocket.py`, `test_fields.py`, `test_sarvam.py`, `test_nic.py`, `test_languages.py`.
- **Style:** test hard rules through the real WebSocket path. No regex trivia, no exact prompt prose, no private-state asserts.

### Known traps
- **`.env`** is local only and never committed. CI and Docker must boot without it.
- **Demo mode:**
  - The browser sets the portal's demo OTP behaviour **only** from `portal_action.demo === true` on each message. Don't reintroduce a sticky demo flag.
  - The Demo must not call the model or Sarvam.
- **`readback_cancelled`** is sent when a draft changes or on `submitted`. Keep it when restructuring cards.
- **OCR:** values read from photos pass through `shield_ids`, and ambiguous addresses are withheld. Don't bypass that when adding the passbook-for-IFSC flow.
- **v3 vs v4 voices:** v3 speakers (`priya`) are rejected by v4-flash and vice versa.
- **Prompt contradictions to remove in Phase A:**
  - "Never ask them to switch languages" (reads as "never switch").
  - The `submitted` step tells the model to suggest "MUDRA Shishu loan". The owner decided **no scheme claims**, and the next-steps card already covers next steps, so remove it.
  - "Reply in the owner's chosen language" conflicts with mirroring. Make mirroring the rule.

---

## 0.6 What "a real conversation" should sound like (target)

Picker = English; the owner speaks Hinglish. Assistant lines are as they would be spoken: Devanagari for Hindi words, Latin for English.

> **Owner:** Namaste, mera naam Aayush hai, aap meri kya madad kar sakte ho?
> **Saathi:** नमस्ते Aayush! मैं आपका Udyam registration step by step भरवा दूँगी, और यह बिल्कुल free है, इसके लिए किसी को पैसे मत देना। आप काम क्या करते हो?
> **Owner:** Main ghar se tiffin service chalata hoon, Kalyan mein.
> **Saathi:** अच्छा, tiffin service! बढ़िया। बस दस मिनट लगेंगे, Aadhaar, PAN और bank passbook पास रख लीजिए। पहले Aadhaar, मैं secure box खोल रही हूँ, नंबर वहीं डालना, मुझे दिखेगा नहीं।
> *(secure box opens; owner types; chat shows "🔒 आधार ✓ सुरक्षित भेजा")*
> **Saathi:** मिल गया। Aadhaar पे नाम बिल्कुल ऐसे ही है, "Aayush Khare"?
> **Owner:** haan
> …
> **Saathi:** Gender बता दीजिए। *[ Male ] [ Female ] [ Others ]*
> **Owner:** *(taps Male)*
> **Saathi:** ठीक है। अब mobile number, नीचे box में डाल दीजिए। *(+91 box opens)*
> …
> **Saathi:** IFSC के लिए passbook या cheque की photo भेज दोगे? मैं खुद पढ़ लूँगी। *[ 📷 Photo भेजें ] [ खुद लिखूँगा ]*
> **Owner:** "PIN pata nahi yaar, tum dekh lo"
> **Saathi:** कोई बात नहीं! Shahad, Kalyan के लिए ये दो PIN मिले, आपका कौन सा है? *[ 421103 · Shahad ] [ 421301 · Kalyan ]*

**Hindi verb gender must match the voice.** The lines above are feminine ("भरवा दूँगी", "खोल रही हूँ"). The owner picked the male Hinglish voice `shubh_enhi_ads`, so with that voice use masculine forms ("भरवा दूँगा", "खोल रहा हूँ"). Put the voice's gender in the prompt from config so the model and the voice agree.

What makes it feel real:
1. The first audio starts within about 1.5 s.
2. The owner can talk over it.
3. Short turns, no form-speak, no narrating cards.
4. Taps for choices.
5. The language follows the owner.
6. Names are heard right (keyterms).
7. Numbers are read naturally (preprocessing).

---

## 1. What the owner saw in a live test (30 Nov, 00:35–00:58)

The owner picked **English** on the language screen and then talked naturally. In order:

1. "Namaste, mera naam Ayush hai, aap meri kya madad kar sakte hain?" got an **English** reply. "Can you speak to me in Hindi?" got **no switch** and a long "•••" wait.
2. Every reply took many seconds behind "•••". Model then: `gpt-6.2-sol`, with no streaming of text or audio.
3. STT heard "Aayush's Kitchen" as **"Ayushi's Kitchen"**.
4. TTS read "**10-digit**" as "ten D-I-G-I-T", spelled out.
5. The mobile number was typed into chat. It should be a 10-digit-only box.
6. **Too many "Please check" cards**: email, bank name, a disability "No". The owner wants cards only where they matter.
7. The AI narrates its UI: "The 'Please check' card shows your mobile number as … tap Correct or say yes". That's robotic.
8. Owner said "Okay" to "Male, Female or Others?". The AI repeated the question almost word for word. Wanted: a human reply, and **WhatsApp-style tap options** for choices.
9. The owner didn't know their PIN for "Birla Vanya, Kalyan" and asked the AI to look it up. **Wanted feature.**
10. IFSC: the AI should **offer a passbook/cheque photo upload** (OCR for the passbook already exists). The owner typed "ABCD0123456", then "KKBK012345" (10 chars). The AI answered like a validator: "The IFSC you entered has 10 characters, but it should have 11." Wanted a human tone, and ideally an IFSC lookup.
11. Overall ask: "**I really want this to feel like a real conversation, like those cool voice AI demos.**"

Already changed in the owner's local `.env` (not in the repo): `OPENAI_MODEL=gpt-6-luna`, `SARVAM_STT_MODEL=saaras:v4`. Mirror both in `.env.example` and the code defaults.

---

## 2. Reviews you can rely on (30 Nov)

**Code review (Grok 4.7) of main.** Hard rules hold, keyless start and Demo work, 239 tests pass. Fix-before-submit items, all folded into Phase A below:
- `app/session.py:153`: `detect_lang` returns the picker choice for any Latin text, so romanized Hindi stays English. `app/session.py:128` says "Reply in {language}". `app/prompts/system.md:13` "Never ask them to switch languages" reads to the model as "never switch".
- `app/sarvam.py:251` sends the picker language as STT `language_code`. It should be `unknown` unless known.
- `web/app.js:38`: New conversation sends `reset` but not `set_lang` again, so the picked language is lost.
- `app/agent.py:167`: no streaming; `app/main.py:140` awaits the full TTS file before sending the `assistant` event.

Post-submit items (do in Phase G if time allows):
- Mic during Demo is silently ignored (`app/main.py:164`).
- An unexpected exception stalls the per-socket worker (`app/main.py:332`).
- README overclaims Sarvam voice without an OpenAI key.
- Leftover OTP variant in `web/secure-sheet.js:55` and the `[OTP ✓]` mapping in `web/chat-bubbles.js:18`.
- A recording under 256 bytes is dropped silently (`web/recorder.js:142`).
- SPEC types `assistant.lang` as `hi|en`.
- `app/main.py` is at 401 lines; split it before adding features to it.

**Portal fidelity (Grok 4.7)** against udyamregistration.gov.in and the official sample `https://udyamregistration.gov.in/docs/UdyamApplication.pdf` (Sep 2026): the mock is about **45%** alike. Top differences are in Phase E.

---

## 3. Sarvam facts (from docs.sarvam.ai, checked 30 Nov)

- **STT `saaras:v4`** is the default, recommended and latest model. `POST /speech-to-text` (multipart).
  - `mode`: `transcribe | translate | verbatim | translit | codemix`. Use **`codemix`**, which writes English words in Latin and Indic words in native script, e.g. `मेरा phone number है 9840950950`.
  - `language_code`: use **`unknown`** for auto-detect. The response returns `language_code` and `language_probability`.
  - **`keyterms`** (v4 only): up to 50 terms, each 64 characters or fewer, sent as a JSON array in one multipart field. Use it for names the owner has already said: owner name, business name, locality.
  - Realtime streaming STT exists over WebSocket, with partial transcripts and VAD (`/speech-to-text-realtime/ws`); `mode` applies to finals. Docs: https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming
- **TTS `bulbul:v4-flash`** is the low-latency tier.
  - Endpoints: HTTP streaming `POST /text-to-speech/stream` (chunked audio, playable before it completes), REST `POST /text-to-speech` (base64 in `audios[0]`), and WebSocket `wss://api.sarvam.ai/text-to-speech/ws?model=bulbul:v4-flash`.
  - Params: `text`, `language_code` (**required**: hi-IN, en-IN, bn-IN, gu-IN, kn-IN, ml-IN, mr-IN, od-IN, pa-IN, ta-IN, te-IN), `speaker` (persona id `voice_language_style`), `speech_sample_rate` (streaming max 24 kHz), `output_audio_codec` (wav/mp3/flac/aac), `pace` 0.5–2.0, `pitch`, `loudness`.
  - **`enable_preprocessing: true`** normalises numbers, dates and mixed script. This fixes "10-digit". Don't hand-expand numbers when it's on.
  - Speakers: code-mixed Hinglish → `_enhi_` personas (`simran_enhi_customer`, `ishita_enhi_customer`, `shubh_enhi_banking`; the default when omitted is `shubh_enhi_ads`). Hindi customer care → `aparna_hi_customer` (female) or `shubh_hi_customer` (male). English (en-IN) care → `aparna_en_companion`.
  - **Malayalam has no v4 personas, so fall back to `bulbul:v3`** with a v3 speaker for ml. The mr, kn, pa, ta, te, bn and gu rosters are thin; pick valid ids from the 400 error list or https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/voices, and fall back to v3 if unsure.
  - Text style: write Hindi words in Devanagari and English words in Latin ("आपका order confirm हो गया है"). Romanized Hindi degrades TTS. Chunk at sentence boundaries. `।` ends Devanagari sentences.
- **v3 vs v4 voices:** v3 short names (`priya`, `shubh`) must not be sent with v4-flash, and vice versa (400 error).
- The owner's pick: **`bulbul:v4-flash`, Hinglish voice.** Use `shubh_enhi_ads` / `shubh_enhi_banking` for hi, en and Hinglish, or a female `_enhi_` persona if it sounds better. Keep `SARVAM_TTS_MODEL` and an optional `SARVAM_TTS_SPEAKER` env override.

---

## 4. Phases (do in order; each is one PR)

### Phase A: Language, voice and quick speed wins (about 2h). **Must ship.**
1. **Follow the owner's language.** The picker sets only the first message. After that, reply in the language and register the owner uses:
   - Devanagari Hindi → Hindi
   - romanized Hindi or Hinglish → natural Hinglish, Hindi words in Devanagari and English words in Latin (speakable by v4-flash)
   - English → English
   - any of the 10 languages → that language
   An explicit request ("speak Hindi", "हिंदी में बोलो", "English please") switches immediately and sticks. Rework `detect_lang` and the prompt. Give the model the picker language and the STT language as *hints*, and detect the reply's language from the reply text to pick the TTS voice. Field values for the portal stay in Latin script. `New conversation` must keep the language (re-send `set_lang` after `reset`). Replace `test_romanized_hindi_stt_keeps_the_picker_language`.
2. **STT:** `saaras:v4`, `mode=codemix`, `language_code=unknown`. Add **`keyterms`** built from the session's confirmed names: owner name, business name, city or locality, bank name. Never include vault values.
3. **TTS:** `bulbul:v4-flash`, `enable_preprocessing: true`, an `_enhi_` persona for hi/en/Hinglish, valid personas for the other languages with a v3 fallback (ml always v3). Keep env overrides.
4. **Text first:** send the `assistant` text event before TTS finishes, then send audio when ready (`{"type":"assistant_audio","id","b64","mime"}`), so the bubble appears at once. (Phase B replaces this with streaming.)
5. **Defaults:** `OPENAI_MODEL` default `gpt-6-luna`, `SARVAM_STT_MODEL` default `saaras:v4`, `SARVAM_TTS_MODEL` default `bulbul:v4-flash` in code and `.env.example`. `gpt-6-luna` accepts `reasoning.effort: low` with tools; this was verified.
6. **Prompt rewrite for a human tone** (`app/prompts/system.md`):
   - Talk like a warm, quick helper on a call, not a form. Short turns, one question at a time, contractions, light backchannel ("अच्छा", "बढ़िया", "ठीक है").
   - Never narrate the UI ("The 'Please check' card shows…"). Say "सही है?" or "बस यह check कर लीजिए".
   - When an answer doesn't fit (like "Okay" to a choice question), acknowledge it and re-ask differently, never repeat verbatim.
   - For a bad value, explain like a person: "लगता है एक अक्षर छूट गया, IFSC 11 का होता है, जैसे KKBK0001234". Never say "The X you entered has N characters".
   - Write for speech: no hyphenated number-words, no abbreviations like "e.g.", no markdown.
   - Don't repeat "practice form" every turn. Mention it's a practice form once, at the start.
   - Keep the existing rules: no "agent", no "on your behalf", secure box for the four secrets.

**Accept when** (with fakes):
- picker English plus "mera naam Ayush hai" gives a Hinglish/Hindi reply instruction and a hi TTS voice
- "speak Hindi" switches and stays switched
- Reset keeps the language
- the STT request has `mode=codemix`, `language_code=unknown`, `keyterms`
- the TTS request has `bulbul:v4-flash`, `enable_preprocessing=true`, an `_enhi_` speaker
- the text event arrives before the audio event
- the Demo is unchanged

### Phase B: Streaming replies (about 2–3h). **Must ship.**
Contract, documented in SPEC.md:
- `{"type":"assistant_start","id","lang"}`
- `{"type":"assistant_delta","id","text"}`: append to the bubble
- `{"type":"audio_chunk","id","seq","b64","mime"}`: play in `seq` order
- `{"type":"assistant","id","text","lang","audio_b64":null}`: final text, always sent
- `{"type":"audio_end","id"}`

Server:
- stream the Responses API output (`stream=True`) for the final text turn (tool rounds may stay non-streamed)
- buffer to sentence boundaries (`। . ? !` and newline, at least about 20 characters)
- send each sentence to Sarvam **HTTP streaming TTS** (or the TTS WebSocket) at once, so the first audio goes out after the first sentence
- apply vault masking to deltas
- if a new owner message arrives mid-reply, cancel the old stream and TTS
- the no-key path and the Demo keep the single `assistant` event

Browser:
- append deltas
- queue and play chunks gaplessly (Web Audio or MediaSource)
- on mic press or a sent message, stop playback at once (barge-in for press-to-talk)
- "•••" shows only until the first delta

**Accept when** the event order is tested, cancellation is tested, masking in deltas is tested, and first-audio latency is logged as timing only (no content) behind `DEBUG_TIMING=1`.

### Phase C: Smart inputs instead of chat typing (about 3h). **Should ship.**
New model tool `ask_input(kind, prompt, options?)` and the matching UI. Values from these inputs go to the model as normal chat (they aren't secrets). A submit or tap on a validated input **counts as confirmation**, so no card is needed after it.
1. **Mobile box:** Figma "Mobile No." frame (`design/figma/05-secure-number.png`), `+91` prefix, `inputmode=numeric`, digits only, Send enabled only at exactly 10 digits starting 6–9.
2. **PIN box:** 6 digits. **Email box:** `inputmode=email` with a format check.
3. **WhatsApp-style choices:**
   - Up to 3 options → **reply buttons** under the message (Male · Female · Others; Yes · No).
   - More options → a **list picker**: a "Choose ▾" button opens a bottom sheet with radios and Send (Social Category: General, SC, ST, OBC; Type of Organisation: 11 options; Major Activity).
   - A tap = answer and confirmation. Speaking or typing the answer still works.
4. **Card policy** (the owner thinks cards are excessive):
   - **No card:** values from validated boxes, taps on options, secure-box values, and yes/no answers (disability, ITR, GeM).
   - **Card:** values that came from **speech** and are easy to mishear (owner name, business name, address lines), and eligibility-deciding values (organisation type if spoken, NIC code, investment, turnover, employee counts).
   - Group related fields into **one card per section** ("Business details", "Address", "Money") instead of one card per field. Target 4–6 cards for the whole form, not about 20.
   - The read-back confirm rules stay (tap, or a yes while the card is last; a changed draft kills the card).
5. **PIN lookup:** bundle the India Post all-India pincode directory (public, data.gov.in; post office, PIN, district, state) as compact JSON under `app/data/` (data files are exempt from the line cap).
   - Tool `find_pin(locality, city?, district?, state?)` returns the top 3. The AI offers them as reply buttons ("421301 · Kalyan", "421103 · Shahad").
   - A chosen PIN fills State and District (and the DIC dropdown once Phase E adds it).
   - Test: "Shahad, Kalyan" → candidates include the Shahad and Kalyan PINs.
6. **IFSC:** first ask "पासबुक या cheque की photo भेज देंगे? मैं IFSC और bank name खुद पढ़ लूँगी" and open the existing passbook upload (`document` flow with OCR; the account number goes to the vault and IFSC/bank name are shown for confirmation). If they type instead, validate the shape `^[A-Z]{4}0[A-Z0-9]{6}$`. Optional `find_ifsc(bank, branch_or_city)` from a bundled RBI IFSC list if small enough; otherwise skip the lookup, and never call an external API at runtime without a timeout and offline fallback.

**Accept when**:
- the mobile box rejects 9 or 11 digits and 5xxxxxxxxx
- a tap on "Male" saves gender with no card
- spoken business name and address produce one grouped card
- `find_pin` is tested
- the passbook prompt appears when IFSC is asked (prompt or tool test)

### Phase D: Live hands-free mode, "like the cool voice AI demos" (about 3–4h). **Ship if A–C are done by about 18:00 IST.**
- A toggle (default **on** when keys are present; press-to-talk stays as a fallback).
- Browser streams mic PCM over the existing WebSocket. The server proxies to Sarvam **realtime streaming STT** (`saaras:v4`, codemix, VAD).
- Partial transcripts show live in the owner's bubble. End-of-speech from VAD sends the turn automatically.
- **Barge-in:** if the owner starts speaking while TTS plays, stop playback at once and cancel the reply stream.
- Echo: use `getUserMedia({echoCancellation:true, noiseSuppression:true})`. Pause mic upload while the secure box or the portal is focused, so OTP and Aadhaar typing never goes through STT.
- Visual: the mic orb pulses with input level, and the AI bubble shows a speaking indicator.

**Accept when** a fake streaming STT drives a turn end to end in a test, barge-in cancels playback (JS harness or a manual note), and press-to-talk still works.

### Phase E: Portal fidelity (about 2–3h). **Should ship.**
Match the real form (sources: the sample PDF above plus https://udyamregistration.gov.in/UdyamRegistration.aspx), keeping our own neutral header and a clear "practice form, not the government website" marker. **Do not** use the MSME logo, "Government of India" chrome, or anything that makes it pass as the real site.
1. Layout: one white rounded card, two-column rows, small dark pill buttons. Remove the navy section bars and full-width buttons. Info panel `#2a5f9f`.
2. **Radios, not dropdowns:** ITR (Yes/No), Social Category (General/SC/ST/OBC), Gender (Male/Female/Others), Specially Abled(DIVYANG) (Yes/No), Major Activity (Manufacturing/Services).
3. Flow: show only the Aadhaar block until OTP is verified, then PAN, then the rest (not a greyed-out full form).
4. Exact labels and placeholders from the sample: "1. Aadhaar Number" ("Your Aadhaar No"), "2. Name of Entrepreneur" ("Name as per Aadhaar"), "4.1 PAN" ("ENTER PAN NUMBER"), "4.2 Have you filed the ITR for Previous Year(PY) (2024-25)", the money rows with "Ref. OM dated 06/08/2020" and "as on 31st March of the Previous Year 2024-25", "Example:-200000.00", and IFSC "EXAMPLE:- SBIN0001624". Drop the Hindi we invented on labels where the real form is English-only.
5. District and DIC as dropdowns ("Choose State/UT", "Choose District", "Choose DIC"), filled from the PIN data.
6. NIC block: "Search NIC Code" box, Manufacturing/Services/Trading radios, the three "Choose N Digit NIC Code" dropdowns, **Add Activity**. Remove the free-text NIC box.
7. Plant: "Plant/Unit Name", Add Unit, Choose Unit Name, Add Plant. Don't silently copy the office address.
8. "4.3 Do you have GSTIN ?" Yes/No/Exempted (still in the live page's script).
9. Defaults as on the real form: Aadhaar consent, child-labour declaration and final declaration pre-ticked; "Whether production/business commenced" = Yes; NSIC B2B interest = Yes.
10. The two confirms before submit ("Are you sure that you have entered correct data…"), and the certificate with the print-application fields (URN, enterprise, org type, major activity, gender, social category, dates, enterprise type, plant locations, official address, mobile, email, NIC codes, DIC, MSME-DFO, date of registration), still marked SAMPLE.
Keep `web/portal/*` files ≤ 500 lines (`index.html` is at 454; split it). Keep the Demo and every portal event (`otp_sent`, `otp_verified`, `pan_validated{ok,code}`, `submitted`) working.

### Phase F: Real browser automation of the portal (about 4h). **Owner asked for it; do it last, behind a flag, with an automatic fallback.**
- `PORTAL_MODE=browser|iframe`. Use `browser` when Playwright Chromium launches; otherwise fall back to `iframe` automatically. The no-key docker boot must still pass CI.
- Server-side Playwright (Python) opens the portal page per session and performs `fill_portal` / `portal_action` with visible typing (`page.type` with a small delay).
- Stream it to the owner via CDP screencast frames (`{"type":"portal_frame","b64"}`) into the portal panel.
- Forward the owner's clicks and keys on that panel (`portal_input`) via CDP `Input.dispatch*`, so the owner can type OTPs and press Submit themselves.
- Portal → app events come back through `page.expose_binding` instead of `postMessage`.
- **Rule check:** the server never dispatches a click on Submit / Final Submit on its own. Only forwarded owner input may. Test it.
- Dockerfile: install Chromium for Playwright. Watch image size and CI time.

### Phase G: Post-submit cleanups (if time allows)
The Grok post-submit list in section 2, plus moving the "What the AI sees" panel copy into `i18n.js`.

---

## 4.5 File ownership per phase (to keep PRs small and conflict-free)
| Phase | Backend files | Browser files |
|---|---|---|
| A | `session.py`, `agent.py`, `sarvam.py`, `prompts/system.md`, `main.py` (text-first) | `app.js` (re-send `set_lang` after reset), `speech.js` (`assistant_audio`) |
| B | new `app/stream.py` (sentence splitter + TTS pipeline), `agent.py`, `main.py` → split | new `web/audio-queue.js`, `messages.js`, `ws.js`, `recorder.js` (barge-in) |
| C | `tools.py` (`ask_input`, `find_pin`, maybe `find_ifsc`), `fields.py`, new `app/pin.py` + `data/pincodes.json`, `readback.py` (grouped cards), prompt | new `web/input-sheet.js` (mobile/PIN/email), new `web/choices.js` (buttons + list sheet), `readback-card.js`, `i18n.js` split |
| D | new `app/live_stt.py` (Sarvam realtime proxy), `main.py` | new `web/live-mic.js`, `recorder.js`, `css/composer.css` |
| E | `fields.py` if labels or options change, `demo.py` | `web/portal/*` (split `index.html` first), `portal-bridge.js` |
| F | new `app/browser_portal.py`, `Dockerfile`, `main.py` | new `web/portal-view.js` (screencast + input forwarding) |

## 4.6 Risks and fallbacks
- **Latency is still high after Phase B:** check that tool rounds aren't sequential when they don't need to be (`parallel_tool_calls`), and drop `include=["reasoning.encrypted_content"]` if the model allows. Measure with `DEBUG_TIMING=1` (timings only, never content).
- **The v4-flash speaker is wrong for a language (400):** fall back per language to `bulbul:v3` plus the current v3 speaker, and log the language code only.
- **Realtime STT is unstable:** keep Phase D behind a toggle and default to press-to-talk if the socket to Sarvam fails twice.
- **Playwright is heavy in Docker:** if image build time breaks CI (more than about 10 min) or the image goes over about 1.5 GB, ship Phase F as opt-in (`PORTAL_MODE=browser` plus a separate `Dockerfile.browser`) and keep the default image lean.
- **Anything half-done at about 21:00 IST:** stop, merge only green, demo-able phases, and update the README and demo script to match what shipped.

## 4.7 Per-phase test checklist (all with fakes)
- **A:**
  - `detect_lang` / reply-language table (picker × input script × explicit switch)
  - reset keeps the language
  - STT form fields (`mode`, `language_code`, `keyterms` excludes vault values)
  - TTS JSON (`model`, `speaker`, `enable_preprocessing`, `language_code`)
  - v3 fallback for ml
  - text event before audio event
- **B:**
  - event order
  - cancellation on a new message
  - masking in deltas
  - the no-key/Demo path is unchanged
  - sentence splitter cases (`।`, `?`, abbreviations, numbers like `1.5`)
- **C:**
  - `ask_input` validation (mobile 6–9 start, exactly 10; PIN 6; email)
  - choice tap saves and confirms with no card
  - grouped card approves exactly its fields
  - `find_pin` results
  - a secure value never enters `keyterms`, choices, or inputs
- **D:**
  - fake realtime STT: partials → final → a turn runs
  - barge-in cancels the reply stream
  - mic upload paused while the secure box is open
- **E:**
  - existing portal tests still pass
  - radios post the same values
  - step reveal gates on `otp_verified` / `pan_validated`
  - certificate fields
- **F:**
  - fake browser driver: fills go through it
  - server-initiated Submit is impossible (only forwarded owner input)
  - automatic fallback to iframe when launch fails

## 5. Definition of done (for the owner's video)
- Picker on English or Hindi: the owner speaks Hinglish and the reply is natural Hinglish in the v4-flash Hinglish voice, numbers read correctly.
- First words are heard within about 1.5–2 s of the owner finishing (with Phase D: no button).
- The mobile number goes through the +91 box, gender by a tap, PIN by lookup, IFSC by passbook photo. About 4–6 cards for the whole form.
- The portal looks like the real Udyam form (radios, exact labels, step-by-step reveal) and is clearly marked as practice.
- Secure-box values never reach the model; the owner presses Final Submit.
- `docker compose up` with no keys still runs the Demo. CI is green. README, SPEC and demo-script are updated.

## 6. Report back
Per phase: PR link, what changed, tests added, anything unverified (you can't hear audio or use real keys; say exactly what needs a live check). Don't touch `.env` (local only, never committed).
