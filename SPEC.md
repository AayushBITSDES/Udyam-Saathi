# Udyam Saathi: build spec (hackathon v1)

This spec is the contract that every builder works to. Keep it short, and change it only on the lead's say-so.

## What it is

Udyam Saathi is a mobile-first web app. A first-time business owner talks, in Hindi, English or a mix of both, to an assistant that helps prepare *their* Udyam (MSME) registration on a **mock** Udyam portal. The owner sees the portal filling up live. The owner types the OTP and presses Submit; the assistant never does either. The app stores nothing. Registration is free.

Hackathon rules (Scaler × Wispr "India Runs on Voice"):
- `docker compose up` starts the app on **port 3000**. The main screen must show with **no API keys and no `.env` file**.
- Any feature that needs a key shows a friendly "key not set" message. **Demo mode** works with no keys at all.

## Hard rules (code enforces these, nothing more)

1. **The model never sees Aadhaar, PAN, bank account or OTP.** The owner types them into a secure box, or they come from a document photo, and they go into `session.vault`. The model only sees placeholders such as `[AADHAAR ✓]`. All user text (typed or transcribed) passes through `redact()` before the model sees it.
2. **Only confirmed values reach the portal.** `save_field` stores a value as *pending*. `read_back` marks the fields the assistant is reading back in this reply. `confirm_fields` marks only those fields *confirmed*, and only when the owner's next message is a plain yes (yes/filler words only, so "Yes, Sunita Mehta" is a correction, not a yes). `fill_portal` refuses anything still pending, including a secure value read from a photo that the owner has not checked.
3. **Only the owner presses Submit.** There is no submit tool. The portal's Submit button is a real click by the owner.
4. **Nothing is stored by this app.** Everything lives in memory per WebSocket session, with no database. Logs record event names only, never text or values. Photos are dropped after OCR. Sarvam and OpenAI process requests under their own retention policies (Sarvam keeps Document AI jobs for a limited window; OpenAI may keep abuse-monitoring logs even with `store=false`), so the demo uses fake documents.

Everything else (wording, question order, language, when to read back) is the model's call, guided by `app/prompts/system.md` and `app/skills/udyam.md`.

Never use the words "agent" or "on your behalf" in user-facing copy. The app helps prepare *their* application.

## Layout

```
docker-compose.yml   Dockerfile   requirements.txt   .env.example   README.md
app/
  main.py        FastAPI: serves web/, GET /api/config, WS /ws
  agent.py       turn loop: OpenAI Responses API + tools; stops when the model replies with text
  tools.py       tool schemas + implementations (operate on Session)
  session.py     Session: history, facts{name:{value,status}}, vault{kind:value}, lang
  redact.py      redact(text) -> (masked_text, found_kinds)
  sarvam.py      SarvamClient: stt(audio,mime)->(text,lang), tts(text,lang)->mp3 bytes, ocr(image,mime,kind)->dict
  demo.py        scripted Hindi run that emits the same WS events, no keys needed
  prompts/system.md
  skills/udyam.md   Udyam domain knowledge (fields, classification, NIC, what the owner does)
  data/nic.json     ~40 common micro-business activities: [{code, title, keywords}]
web/
  index.html  app.js  styles.css           chat UI (single page); app.js wires state, ws, messages,
                                           progress, secure-sheet, recorder, speech, chat-bubbles,
                                           documents, portal-bridge and ai-view (each its own <script>)
  portal/index.html  portal.css            mock Udyam portal, loaded in an iframe; scripts data.js,
                                           fields.js, fill.js, otp.js, demo.js
tests/           pytest: redact, vault never in model input, fill refuses pending, no submit tool
deck/            pitch deck source + Udyam-Saathi-deck.pdf
```

## Env (`.env.example`, every variable optional)

```
OPENAI_API_KEY=        # brain; without it: "AI key not set" + Demo mode only
OPENAI_MODEL=gpt-6.2-sol
OPENAI_REASONING=low
SARVAM_API_KEY=        # speech-to-text, text-to-speech, document OCR; without it the browser speech API is used and the photo button says "key not set"
SARVAM_STT_MODEL=saaras:v3
SARVAM_TTS_MODEL=bulbul:v3
PORT=3000
```

`GET /api/config` returns `{"llm": bool, "sarvam": bool, "model": str}`.

## Fields

These ids are used everywhere: tools, WS messages, portal DOM `id="f-<id>"`.

| id | label | kind |
|---|---|---|
| aadhaar | Aadhaar number | **vault** |
| name | Name as per Aadhaar | text |
| mobile | Mobile number | text |
| organisation_type | Type of organisation | choice (real portal list): Proprietary, Hindu Undivided Family, Partnership, Co-Operative, Private Limited Company, Public Limited Company, Self Help Group, Limited Liability Partnership, Society, Trust, Others |
| pan | PAN | **vault** |
| business_name | Name of enterprise | text |
| address | Office address (house, street, village/town) | text |
| district | District | text |
| state | State | text |
| pin | PIN code | text (6 digits) |
| start_date | Date of commencement | date DD/MM/YYYY |
| activity | Major activity | choice: Manufacturing, Services, Trading |
| nic_code | NIC code + description | text (from find_nic) |
| workers_male | Employees (male) | int |
| workers_female | Employees (female) | int |
| investment | Investment in plant & machinery (₹) | int |
| turnover | Turnover last year (₹) | int |
| bank_account | Bank account number | **vault** |
| ifsc | IFSC | text (ABCD0XXXXXX) |

OTP is not a field. The owner types it straight into the portal's OTP box (the mock OTP is `123456`).

## Model tools (`tools.py`)

| tool | args | effect |
|---|---|---|
| `ask_secure` | kind: aadhaar\|pan\|bank_account, prompt | sends `secure_box`; the result tells the model to wait for the owner |
| `save_field` | name, value | validates the format and stores it as pending; vault kinds are refused |
| `read_back` | names[] | records the pending fields being read back in this reply (photo secrets included) |
| `confirm_fields` | names[] | pending → confirmed, only for fields read back in the previous reply and after the owner's yes |
| `fill_portal` | names[] | sends `portal_fill` for confirmed fields and vault kinds; refuses pending or unknown fields |
| `portal_action` | action: generate_otp\|show_portal\|show_chat | sends `portal_action` / `show_tab` |
| `find_nic` | query | top 5 matches from data/nic.json |
| `classify` | investment, turnover | Micro / Small / Medium (₹2.5cr/₹10cr, ₹25cr/₹100cr, ₹125cr/₹500cr; whichever limit is crossed decides) |

Tool errors come back as text (`"refused: ..."`) so the model can recover. The turn loop runs until the model answers with text (a safety cap of 12 tool rounds).

## WebSocket `/ws` (JSON messages)

**Client → server**
- `{"type":"user_text","text":str}`
- `{"type":"audio","b64":str,"mime":str}` → server runs STT → redacts → echoes `transcript` → runs the turn
- `{"type":"secure_value","kind":str,"value":str}` → vault. The model is told `[Owner typed AADHAAR in the secure box ✓]` and a turn runs.
- `{"type":"document","kind":"aadhaar|pan|passbook","b64":str,"mime":str}` → Sarvam OCR. ID numbers go to the vault; name, DOB, address and IFSC go to the model as text to read back.
- `{"type":"portal_event","event":"otp_sent|otp_verified|submitted"}` → `otp_sent` only marks an OTP as due (no turn); for the others the model is told, and a turn runs
- `{"type":"set_lang","lang":"hi|en"}`
- `{"type":"demo"}` → start the scripted demo
- `{"type":"reset"}` → wipe the session

**Server → client**
- `{"type":"hello","config":{...}}`
- `{"type":"assistant","text":str,"lang":"hi|en","audio_b64":str|null}`: the browser plays the mp3 if present, otherwise uses `speechSynthesis`
- `{"type":"transcript","text":str}`: the owner's words after redaction (shown as their bubble)
- `{"type":"ai_view","text":str}`: the owner's latest message as the model received it, after redaction, plus the form state (for the "What the AI sees" toggle). In Demo mode it shows the scripted turn.
- `{"type":"readback","lang":"hi|en","items":[{"name":str,"display":str}]}`: sent by `read_back`; the chat shows these values as a "Please check" card so the owner sees exactly what a yes approves (secure values masked)
- `{"type":"field","name":str,"status":"pending|confirmed","display":str}`: the progress card. Vault values display masked as `XXXX XXXX 1234`.
- `{"type":"secure_box","kind":str,"prompt":str}`: opens the secure keypad
- `{"type":"portal_fill","name":str,"value":str}`
- `{"type":"portal_action","action":"generate_otp"}`
- `{"type":"show_tab","tab":"chat|portal"}`
- `{"type":"thinking","on":bool}`
- `{"type":"error","message":str}`

## Chat page ↔ portal iframe (`postMessage`, same origin)

- parent → portal: `{"type":"fill","name","value"}`, `{"type":"action","action":"generate_otp","demo":bool}` (`demo:true` only in Demo mode, where the portal types the mock OTP itself), `{"type":"reset"}`
- portal → parent: `{"type":"otp_sent"}` (Generate/Resend pressed), `{"type":"otp_verified"}`, `{"type":"submitted","urn":str}`

The parent forwards these to the server as `portal_event`.

## Demo mode

The demo plays a scripted Hindi tiffin-service run through the same events: owner bubbles, assistant bubbles, field ticks, secure box filled with fake masked values, the portal filling, the OTP typed `123456`, then a pause for the viewer to tap Submit. It needs no keys, and speaks through `speechSynthesis`. Test identity: Sunita Devi, home tiffin service, Kalyan, Maharashtra 421301, Proprietary, Services, NIC 56210 (event catering / outdoor food), 2 female workers, investment ₹50,000, turnover ₹3,00,000. All IDs are fake.
