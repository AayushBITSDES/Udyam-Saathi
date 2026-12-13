# Udyam Saathi: build spec (hackathon v1)

This spec is the contract that every builder works to. Keep it short, and change it only on the lead's say-so.

## What it is

Udyam Saathi is a mobile-first web app. A first-time business owner talks, in Hindi, English or a mix of both, to an assistant that helps prepare *their* Udyam (MSME) registration on a **practice** Udyam portal (a copy of the real form's layout, clearly marked as practice). The owner sees the portal filling up live. The owner types the OTP and presses Submit; the assistant never does either. The app stores nothing. Registration is free.

Hackathon rules (Scaler × Wispr "India Runs on Voice"):
- The app starts on **port 3000** with `uvicorn app.main:app --port 3000`. (The hackathon asked for `docker compose up`; Docker support has since been removed.) The main screen must show with **no API keys and no `.env` file**.
- Any feature that needs a key shows a friendly "key not set" message. **Demo mode** works with no keys at all.

## Hard rules (code enforces these, nothing more)

1. **Secure entry keeps private values out of model requests.** The owner enters Aadhaar, PAN and bank account in the secure box and enters OTPs in the portal's OTP box (in browser mode, through the app's OTP sheet, which sends them only to the portal). The model receives placeholders such as `[AADHAAR ✓]` for secure-box values. `session.mask_vault()` masks known vault values in text sent to the model. Typed chat and speech transcripts otherwise reach the model as entered or transcribed, and the browser warns the owner against typing IDs or OTPs in chat. The server masks ID-shaped values from photos and withholds ambiguous OCR addresses.
2. **Only confirmed values reach the portal.** `save_field` stores a value as *pending* and invalidates any prior read-back card. `read_back` sends one "Please check" / "कृपया जाँचें" card with a **Correct ✓** / **सही है ✓** button and keeps a server-side snapshot of the values shown. A `readback_yes` tap confirms and fills the active card if its id matches and every value is still pending and unchanged. For a typed or spoken reply, the model decides whether the owner confirmed the open card without changes and calls `confirm_fields` with all fields shown on the card; code enforces that the turn is an owner message, the active card was the server's last message, its id matches the card rendered when the owner replied, and every draft on it is still pending and unchanged. A correction, other chat reply without confirmation, or changed draft cancels the card while drafts stay pending. An intervening error makes a spoken/typed confirmation ineligible, while tapping the active card still works. Confirming a `pin` (through the PIN box or a read-back card) also fills `state` and `district` from India Post data unless a confirmed value clashes. `fill_portal` refuses pending values, including secure values from a photo awaiting confirmation. The owner's own answer in a checked input box or a tap on an option (`input_value`) is their confirmation: it is saved as confirmed and filled at once. Cards are only for what speech-to-text can mishear: names, address lines and numbers. `nic_code` is looked up from `find_nic` (not dictated by the owner), so `save_field` saves it as confirmed and fills it with no card. Choices (`organisation_type`, `activity`, `itr_filed`, `gstin`, `social_category`, `gender`, `divyang`) and `state`, `district` and `bank_name` are hard to mishear, so `save_field` saves them as confirmed and fills them with no card when the owner spoke or typed a message this turn (the model decides whether the owner gave that choice); on non-owner turns (such as a document photo or portal event) they stay pending until a tap or a card. So is a `pan_name` equal to the confirmed Aadhaar `name` (ignoring case, spaces and dots); a different PAN name goes on a card.
3. **Only the owner presses Submit.** There is no submit tool. The portal's Submit button is a real click by the owner.
4. **Nothing is stored by this app.** Everything lives in memory per WebSocket session, with no database. Logs record event names only, never text or values. Photos are dropped after OCR. Sarvam and OpenAI process requests under their own retention policies (Sarvam keeps Document AI jobs for a limited window; OpenAI may keep abuse-monitoring logs even with `store=false`), so the demo uses fake documents.

Everything else (wording, question order, language, when to read back) is the model's call, guided by `app/prompts/system.md` and `app/skills/udyam.md`.

Never use the words "agent" or "on your behalf" in user-facing copy. The app helps prepare *their* application.

## Layout

```
requirements.txt   requirements-browser.txt   requirements-dev.txt   .env.example   README.md
app/
  main.py        FastAPI: serves web/, GET /api/config, WS /ws (receive loop + per-socket worker)
  turns.py       handle(): one client message → one turn (STT, secure values, documents, read-back taps,
                 portal events), and the same for a message while the Demo runs
  agent.py       which model (OpenAI, or GLM / DeepSeek on Sarvam Token Factory) and the turn loop:
                 Responses API + tools; stops when the model replies with text; failover to the other provider
  tools.py       tool schemas + implementations (operate on Session)
  demo.py        the scripted Demo (no keys needed): pause/resume and the AI cutting in
  demo_script.py the Demo's steps (each reads the form first) and the cache of Sarvam audio for its lines
  fields.py      field rules and validators; confirm_card / cancel_card (atomic read-back confirmation);
                 input boxes and tap options (ask_input); OCR fields → a safe note for the model
  session.py     Session: history, facts{name:{value,status}}, vault{kind:value}, readback_card, lang;
                 compact_find() and hidden() for exact-value masking; owner language and reply language
  speech.py      streamed replies (deltas, sentence splitter, per-sentence TTS, barge-in) and hands-free mode
                 (relays browser PCM to Sarvam realtime STT: VAD, partials, barge-in)
  sarvam.py      SarvamClient: stt, tts, ocr; Sarvam model + speaker per language, voice gender
  lookup.py      states, find_pin over data/pincodes.json.gz, NIC search, the portal's lookup data
  browser_portal.py  PORTAL_MODE=browser: one server-side Chromium, a page per session, paced frames + owner input
  official_portal.py PORTAL_TARGET=official: the same page on the real Udyam form; the owner presses every button (the OTP sheet's Send presses Validate)
  prompts/system.md
  skills/udyam.md   Udyam domain knowledge (fields, classification, NIC, what the owner does)
  data/nic.json     ~40 common micro-business activities: [{code, title, keywords}]
  data/pincodes.json.gz  India Post offices by PIN (GeoNames, CC BY 4.0), built by scripts/build_pincodes.py
  data/banks.json   IFSC bank code → bank name (razorpay/ifsc, MIT)
web/             chat UI (single page, no build step), scripts loaded in this order:
  i18n-strings.js  UI strings per language        i18n-fields.js  field and group names
  i18n-notices.js  pop-ups and fixed error texts  i18n-errors.js  texts the server raises (BadMessage, SarvamError)
  base.js          feature strings, t(), shared state
  speech.js        reply audio playback           chat.js     owner and assistant bubbles, text box
  cards.js         progress, read-back card, AI panel   ai-stats.js  the AI panel's lines: who answered, how fast
  portal.js        portal tab: iframe bridge or browser-mode frames
  sheets.js        secure sheet, input boxes, tap answers   otp-retry.js  wrong, expired, resent OTP notes
  recorder.js      press-to-talk
  live.js          hands-free mic stream          screens.js  document photos, menu, language picker
  i18n-review.js   review sheet strings           review.js   review sheet: the whole form in the owner's language
  switches.js      TEST_SWITCHES: the menu's "AI model down" / "Sarvam voice down" switches
  receipt.js       the privacy receipt card and the menu's "Privacy receipt"
  app.js           socket, server message dispatch, startup
  css/             base.css, chat.css, sheets.css, controls.css
  portal/          practice Udyam portal, loaded in an iframe: index.html, portal.css, forms.js (markup, field
                   table, demo data), fields.js (fields, fills, confirms), activity.js (NIC, plants), otp.js (OTP
                   checks, expiry, Resend), submit.js (OTPs, certificate, startup)
tests/           pytest: privacy, form, inputs, language, UI strings, speech, app, browser portal and UI
deck/            Udyam-Saathi-deck.pdf (the hackathon submission, exported from the Figma deck; its run
                 steps predate the removal of Docker) + an earlier HTML version
```

## Env (`.env.example`, every variable optional)

```
LLM_PROVIDER=auto      # openai | sarvam | auto (OpenAI if its key is set, else Token Factory on the Sarvam key)
OPENAI_API_KEY=        # brain on OpenAI; with no model key at all: "AI key not set" + Demo mode only
OPENAI_MODEL=gpt-6-luna
LLM_MODEL=             # either provider; Token Factory default glm5.3-flash (or deepseekv4.1-flash-1017, glm5.3, sarvam-105b)
LLM_REASONING=low      # OPENAI_REASONING also works; mapped to what Token Factory accepts (GLM: low|high)
LLM_MAX_OUTPUT_TOKENS= # Token Factory default 4096 (it has no cap of its own and reasoning counts against it)
LLM_BASE_URL=          # Token Factory default https://api.sarvam.ai/v2
LLM_FALLBACK=          # 1 with both keys: the other provider answers a turn the first one fails or stalls on (see below)
LLM_FALLBACK_MODEL=    # the backup's model; default its provider's (OPENAI_MODEL, or glm5.3-flash)
LLM_FAILOVER_S=15      # seconds the first model may take before its reply starts, when a backup is set
SARVAM_API_KEY=        # speech-to-text, text-to-speech, document OCR, Token Factory; without it the browser speech API is used and no photo buttons show
SARVAM_STT_MODEL=saaras:v4      # mode=codemix, language_code=unknown, keyterms from names the owner gave
SARVAM_TTS_MODEL=bulbul:v4-flash  # enable_preprocessing=true; ml (no v4 personas) and any rejected persona use bulbul:v3 "shubh"
SARVAM_TTS_SPEAKER=    # Hindi/English/Hinglish voice, default shubh_enhi_ads
SARVAM_TTS_GENDER=     # male|female override for the prompt's Hindi verb forms
OPENAI_STREAM=1        # 0 turns off streaming (one assistant event per reply)
OPENAI_PARALLEL_TOOLS=1  # 0 makes the model call one tool per round
DEBUG_TIMING=          # 1 logs first-text / first-audio milliseconds (timings only, never content)
LIVE_MODE=1            # 0 turns off hands-free mode
LIVE_SILENCE_MS=1200   # silence that ends a hands-free turn (Sarvam VAD silence_duration_ms)
PORTAL_MODE=iframe     # browser: run the portal in a server-side Chromium (needs requirements-browser.txt)
PORTAL_CHROMIUM=       # path to a Chromium binary, if Playwright's own is not installed
PORTAL_BASE_URL=       # where that Chromium loads /portal/ from; default http://127.0.0.1:<server port>
PORTAL_MAX_SESSIONS=4  # browser-mode pages per server (under 100 MB each); past it a session uses the iframe
PORTAL_TARGET=practice # official: browser mode opens the real Udyam form (see "Official site" below)
PORTAL_OFFICIAL_URL=   # the official form's URL; tests point it at tests/fixtures/official.html
PORTAL_PROXY=          # a proxy for Chromium, where the server reaches the web through one
ACCESS_CODE=           # when set, /ws needs ?code= (from the shared link /?code=...); a wrong code gets an error and close 4401
MAX_CONNECTIONS=50     # open sockets per server; past it a new one gets an error and close 4429
MAX_TURNS=300          # messages per connection, Resets included (not portal_reopen); past it each message gets an error
DEMO=1                 # 0 turns the scripted Demo off (no button, no script audio made at startup)
TEST_SWITCHES=         # 1 shows two menu switches that simulate the AI model or Sarvam voice going down (see below)
```

`GET /api/config` returns `{"llm": bool, "provider": "openai"|"sarvam"|"", "sarvam": bool, "live": bool, "model": str, "fallback": "openai"|"sarvam"|"", "portal": "iframe"|"browser", "official": bool, "demo": bool, "switches": bool}`. `fallback` is the backup provider, or empty when `LLM_FALLBACK` is off or a key is missing.

**Failover** (`app/agent.py`, `LLM_FALLBACK=1`). Each model round goes to the first model; the other is the backup. If the first raises a provider error, or has not started this round's reply within `LLM_FAILOVER_S` (it is then cancelled), the same round goes to the backup with the same input: the plain-text history, the turn's tool calls and their results, minus the first provider's encrypted reasoning items. Tools that already ran are not run again. A turn stays on the model that answered its first round, so reasoning items only ever go back to the provider that wrote them. Cancelling the turn (Reset, a disconnect) closes the round's stream and never starts the backup. Once the round's reply has said anything, nothing fails over: an error then ends the turn as it does without a backup. A model that failed is tried last for 120 s. The log records `llm_failover` with the two providers and the reason, never content. With both models down the turn ends with the usual error.

**Test switches** (`TEST_SWITCHES=1`, off by default). Two menu switches let someone watching pull the plug on one conversation, so a fallback can be seen working. They hold across New conversation and end with the socket; other conversations are unaffected. **Test: AI model down** fails the first model of each turn before any request is sent (no cool-down, so other conversations keep it): with a backup the other model answers and the panel says "OpenAI was switched off for the test, so Sarvam took over."; without one the turn ends with the usual error. **Test: Sarvam voice down** skips Sarvam text-to-speech, so replies arrive with no `audio_chunk` and the browser reads them with `speechSynthesis`. The server refuses `audio` with an `error` and answers `live_start` with `live_state` `unavailable` (stopping any listening). Meanwhile the phone uses the browser's speech recognition for press-to-talk and turns hands-free off, restoring it when the switch goes off. The scripted Demo is not affected. `live` is true when the Sarvam key is set and `LIVE_MODE` is not 0. `portal` is the mode asked for; a session that cannot launch Chromium still gets the iframe.

## Fields

These ids are used everywhere: tools, WS messages, portal DOM `id="f-<id>"`. The portal mirrors the real form's six steps and numbering (source: the official sample form, udyamregistration.gov.in/docs/UdyamApplication.pdf). "opt" fields may stay empty; every other field is required before Submit.

| step | id | real-form label | kind |
|---|---|---|---|
| 1 Aadhaar | aadhaar | 1. Aadhaar Number | **vault** |
| 1 Aadhaar | name | 2. Name of Entrepreneur (as per Aadhaar) | text |
| 2 PAN | organisation_type | 3. Type of Organisation | choice (real list): Proprietary, Hindu Undivided Family, Partnership, Co-Operative, Private Limited Company, Public Limited Company, Self Help Group, Limited Liability Partnership, Society, Trust, Others |
| 2 PAN | pan | 4.1 PAN | **vault** |
| 2 PAN | pan_name | 4.1.1 Name of PAN Holder | text |
| 2 PAN | pan_dob | 4.1.2 DOB or DOI as per PAN | date DD/MM/YYYY |
| 2 PAN | itr_filed | 4.2 Have you filed the ITR for Previous Year(PY) (2024-25) | choice (radios): Yes, No |
| 2 PAN | gstin | 4.3 Do you have GSTIN ? | choice (radios): Yes, No, Exempted |
| 2 PAN | investment | 5(A) Written down value of plant & machinery (₹) | int |
| 2 PAN | turnover | 6(A) Total turnover (₹) | int |
| 3 Basic | mobile | 9. Mobile Number | text (10 digits) |
| 3 Basic | email | 10. Email | text (email) |
| 3 Basic | social_category | 11. Social Category | choice (radios): General, SC, ST, OBC |
| 3 Basic | gender | 12. Gender | choice (radios): Male, Female, Others |
| 3 Basic | divyang | 13. Specially Abled(DIVYANG) | choice (radios): Yes, No |
| 3 Basic | business_name | 8. Name of Enterprise | text |
| 4 Address | address_flat | 14. Flat/Door/Block No. | text |
| 4 Address | address_premises | 14. Name of Premises/Building | text, opt |
| 4 Address | address_village | 14. Village/Town | text |
| 4 Address | address_block | 14. Block | text, opt |
| 4 Address | address_road | 14. Road/Street/Lane | text, opt |
| 4 Address | address_city | 14. City | text |
| 4 Address | pin | 14. Pin | text (6 digits) |
| 4 Address | state | 14. State | choice (state list in tools.py) |
| 4 Address | district | 14. District | text (a dropdown of the state's districts from the PIN data; another spelling is added as its own option) |
| 6 Other | incorporation_date | 17a. Date of Incorporation/Registration | date DD/MM/YYYY |
| 6 Other | start_date | 17. Date of commencement | date DD/MM/YYYY |
| 6 Other | bank_name | 18. Bank Name | text |
| 6 Other | ifsc | 18. IFS Code | text (ABCD0XXXXXX) |
| 6 Other | bank_account | 18. Bank Account Number | **vault** |
| 6 Other | activity | 19. Major Activity of Unit | choice (radios): Manufacturing, Services (trading counts as Services) |
| 6 Other | nic_code | 20. NIC code (the first activity added) | text (from find_nic); the portal types the code into Search NIC Code, picks the 2/4/5-digit dropdowns and presses Add Activity |
| 6 Other | workers_male | 21. Persons employed: Male | int |
| 6 Other | workers_female | 21. Persons employed: Female | int |
| 6 Other | workers_other | 21. Persons employed: Others | int, opt (0 if empty) |

**Layout and flow.** One white card with two-column rows and small dark buttons, labels and placeholders as on the sample, English only. A red ribbon on every screen says "PRACTICE FORM · Not the government website · Nothing is sent or saved"; there is no logo or government header. The page shows only Aadhaar Verification until the OTP is verified, then PAN Verification, then the rest once PAN is validated (as the real site does). Values filled into a step that is not shown yet are kept and appear when it opens. After validation the PAN inputs lock; a new PAN value unlocks them and needs `validate_pan` again. Likewise the Aadhaar number and name lock once the OTP is verified. An OTP counts only for the Aadhaar number and name it was sent for: a changed value for either, after the OTP was verified or while one is pending (being sent, in the box, or being checked), unlocks the block, drops that OTP and sends `otp_cleared`, so `generate_otp` and a new OTP are needed. The server drops its own verified or requested OTP when it sends a changed Aadhaar number or name, and the `fill_portal` result (or the read-back note) tells the model to generate a new OTP. In a live conversation, correcting an Aadhaar number after verification requires a New conversation.

**Lists.** `GET /api/portal/data` returns `{"districts": {state: [district]}, "nic": {"divisions", "classes", "codes"}}` from the bundled PIN data and NIC-2008 (`app/data/nic/nic2008_heads.tsv` holds the 2- and 4-digit titles; `scripts/build_nic_heads.py` rebuilds it). Excluded NIC codes are left out. The portal loads it once; if it fails, filled values still show as their own options.

Portal-only (no field id, never filled by the assistant; the owner can change them on the portal): 4.1 PAN consent (ticks itself once a valid PAN is in), 5(B) exclusion (empty counts as 0) and Net investment = A − B, 6(B) export turnover = 0 (read-only, as on the real form) and Net turnover = A − B, 7. Name as per PAN (copied from pan_name), 14. District Industries Centre (one option, "DIC <DISTRICT>", picked when the district is set), 16. Previous EM-II/UAM = N/A, 17b. Business commenced = Yes, 20. more activities (search, Manufacturing/Services/Trading radios, dropdowns, Add Activity, Delete), 21. Total = sum, 22–27. NSIC B2B = Yes and GeM, TReDS, NCS, Skill India unanswered (all optional).

**15. Plant/Unit** is required before Submit and is never copied silently. `portal_action` `add_plant` types the business name into Plant/Unit Name, presses Add Unit, chooses it, types the official address into the plant rows, picks state and district and presses Add Plant, all on screen. The owner can add or delete units themselves.

The assistant's practice-form checklist tracks required fields sent, Aadhaar OTP verification, current PAN validation and the Add Plant request. It refreshes after tool calls. Re-sending identical PAN details is skipped; changing a PAN detail requires fresh validation. The portal itself checks manual changes, declarations and final readiness. Numeric inputs accept decimal digits in Indian scripts and convert them to 0–9 before validation.

**Defaults as on the real form:** the Aadhaar consent, the child-labour declaration and the final declaration come ticked. Under Submit the portal lists what is still missing. **Submit & Get Final OTP** asks "Are you sure that you have entered correct data?…" and a second confirm; only the owner's own (trusted) clicks on OK continue. Then a final OTP box opens (any 6 digits but 000000, see the OTP rules below; sends `otp_sent` with `box:"final"` so the code stays hidden); after the owner enters it and presses **Final Submit**, the portal shows the sample certificate (marked SAMPLE: URN, enterprise, organisation type, major activity, social category, gender, divyang, dates, official address, mobile, email, DIC, MSME-DFO, date of registration, enterprise type by year, units and NIC codes) and sends `submitted`.

**Review sheet** (`web/review.js`, display only). The form is English only, so once every required field is confirmed, none is pending and the practice form's own Submit is unlocked (`submit_state`, below; plant/unit, OTP and PAN included), the chat shows a "Your form is filled" card; its button opens a full-screen sheet with every filled field given in the chat (it says so: an edit typed on the form itself shows only there), grouped like the Form card, field names and values (Yes/No, gender, dates) in the owner's language and everything else as entered (vault values masked). Each row's **Change** closes the sheet and puts "Change my <field> to " (in that language) in the chat box for the owner to finish and send; nothing is sent for them. **Looks right, go to Submit** opens the portal and sends `show_submit` (iframe: postMessage; browser mode on the practice page: `portal_input`), which scrolls Submit into view and marks it. The owner still presses Submit, OK twice and types the final OTP. The sheet sends no field value, confirmation or chat message, and a field going back to pending, or the form's Submit locking again, disables the button; the sheet then says which. The practice form counts as not ready until it says `ready:true`, again after every (re)open. When the form closes (`portal_closed`) or the official page leaves its host, the sheet closes and stays blocked until the form is back. New conversation keeps the form where it is (no new `portal_mode`): official stays field-only, closed stays closed, and the emptied practice form must say `ready:true` again. On the official site, on its host, which sends no `submit_state`, the fields alone decide.

OTP is not a field. The owner types both OTPs (any 6 digits but 000000) into the portal's OTP boxes. In browser mode, `otp_sent` carries `box: "aadhaar"|"final"` (on the official site it carries no box and means the Aadhaar OTP) and the app opens an OTP sheet; its Send goes as `portal_input` `{kind:"otp",box,value}`, and the server types the code into that box and presses its button (Validate OTP or Final Submit) as the owner's own action. The OTP never reaches the model.

**A wrong, expired or resent OTP (practice form).** Each OTP box has its own **Resend OTP** button beside its Validate or Final Submit. The practice form takes any 6 digits, except that `000000` stands in for a wrong code, and a code expires 10 minutes after it was sent (by Generate, Submit's second OK, or Resend). Like the real site, it checks the code after the postback and shows its own English message under the box ("Invalid OTP. Please enter the correct OTP." for a wrong code or one that is not 6 digits, "OTP has expired. Please click Resend OTP to get a new OTP." for an old one), and posts `{"type":"otp_rejected","box":"aadhaar"|"final","reason":"format"|"wrong"|"expired"}`: why, never the code. Resend empties the box, notes that a new OTP was sent, restarts the 10 minutes and posts `otp_sent` with `resent: true`; it does nothing while that box is closed or resending, its code is being checked, the Aadhaar OTP is already verified, or the certificate is issued. A Resend while the Demo is typing the Aadhaar code stops the Demo typing it. The app (`web/otp-retry.js`) explains each one in the owner's language in a note above the form, and in browser mode brings the OTP sheet back with the reason and a Resend OTP button (`portal_input` `{kind:"otp_resend",box}`), which the server turns into a press of that box's Resend button only while the box is open. Pressing it clears the digits typed in the sheet and holds its Send until the form answers (or 4 seconds pass), so an old code can't race the new one; a Resend the owner presses during the Demo brings the sheet up too. On the official site the sheet has no Resend button and the driver ignores `otp_resend`: the owner taps the site's own. `otp_rejected` is handled in the browser only and never sent to the server or the model.

## Model tools (`tools.py`)

| tool | args | effect |
|---|---|---|
| `ask_secure` | kind: aadhaar\|pan\|bank_account, prompt | sends `secure_box`; the result tells the model to wait for the owner |
| `save_field` | name, value | validates the format and stores it as pending; vault kinds are refused. A `mobile` is stored as its 10 digits, starting 6 to 9: "+91", "(+91)", "91 " or "0 " in front comes off, but a 91 or 0 run into the number ("919876543210") is refused, since it could be an Aadhaar or bank account. choices and `state`, `district`, `bank_name` are stored as confirmed and filled (no card) |
| `read_back` | names[] | sends ONE "Please check" / "कृपया जाँचें" card for the pending fields with a Correct button and a server-side snapshot of the values, titled by its sections (owner, business, address, money). Refused in the same turn as `ask_input` |
| `ask_photo` | document: aadhaar\|pan\|passbook, prompt | after the reply, sends `input_box` with kind `photo`: one photo button for that document (passbook covers a cheque). For when a photo is easier than typing. Refused without a Sarvam key, with a card waiting, or with a secure value in the prompt |
| `ask_input` | name: mobile\|email\|pin\|ifsc\|a choice field, prompt, options[] | after the reply, sends `input_box`: a checked box, IFSC as photo or typed, or tap options (options [] = all of the field's choices; PIN options are `find_pin` labels). Refuses options outside the field's choices, any secure value, and a second widget in the turn |
| `find_pin` | locality, city, district, state | top 3 PINs from data/pincodes.json.gz as "421103 · Shahad (Kalyan, Thane, Maharashtra)" |
| `confirm_fields` | names[] | confirms and fills the open read-back card when the owner agreed without changes, or verifies fields already confirmed; refuses pending fields otherwise |
| `fill_portal` | names[] | sends `portal_fill` for confirmed fields and vault kinds; refuses pending or unknown fields |
| `portal_action` | action: generate_otp\|validate_pan\|add_plant | sends `portal_action`; `generate_otp` also sends `show_tab` portal (the model has no tab tools: each would cost a model round). `validate_pan` needs organisation_type, pan, pan_name and pan_dob on the portal; the portal checks the Aadhaar OTP, them and PAN consent and sends `pan_validated`. `add_plant` needs business_name, address_flat, address_village, address_city, pin, state and district on the portal |
| `find_nic` | query | top 5 matches from data/nic.json |
| `classify` | investment, turnover | Micro / Small / Medium (₹2.5cr/₹10cr, ₹25cr/₹100cr, ₹125cr/₹500cr; whichever limit is crossed decides) |

Tool errors come back as text (`"refused: ..."`) so the model can recover. The turn loop runs until the model answers with text (a safety cap of 12 tool rounds).

## WebSocket `/ws` (JSON messages)

Query: `code` (see `ACCESS_CODE`) and `audio=opus`, sent when the browser decoded a short Ogg Opus test clip. Without it, reply audio is MP3.

**Client → server**
- `{"type":"user_text","text":str,"id"?:str,"card"?:str|null}` (optional `id` echoed on `transcript` / `error`)
- `{"type":"audio","b64":str,"mime":str,"id"?:str,"card"?:str|null}` → server runs STT → echoes `transcript` → runs the turn
- For text and audio, `card` is the id of the newest still-active read-back card rendered in the chat when the owner sent the message. If `card` is missing, null, or stale, the reply goes through the normal chat turn without confirming a card.
- `{"type":"secure_value","kind":str,"value":str}` → vault. A typed bank account is confirmed and filled immediately; a photo still requires the owner’s check. The model is told `[Owner typed AADHAAR in the secure box ✓]` and a turn runs.
- `{"type":"document","kind":"aadhaar|pan|passbook","b64":str,"mime":str}` → Sarvam OCR. Secure fields go to the vault pending owner confirmation. The server forwards a name only if it contains letters, spaces, and periods, a DOB only if it parses as a date, and an IFSC only if it matches the IFSC format. In addresses, it masks identifiers, possible OTPs, and other long numbers. It can keep a clear house or plot number and one clear postal PIN near the end. For an ambiguous address it tells the model `[address from photo withheld — ask the owner]`. Aadhaar and PAN can use the pending vault path. A photo of a value the owner already confirmed leaves it confirmed.
  Photos are offered only for these three documents, where they are needed: a photo card under the input in the secure box (Aadhaar, PAN; a passbook or cheque for the bank account), the passbook button under the IFSC question, and `ask_photo`. There is no general upload menu. All are hidden without a Sarvam key.
- `{"type":"input_value","box":str,"value":str}` → the answer to the open `input_box`. The server checks it again (mobile: the same 10 digits `save_field` keeps; PIN: 6 digits; email; IFSC `^[A-Z]{4}0[A-Z0-9]{6}$`; a choice from the options), refuses a stored secure value, then saves it as confirmed, sends `field` and `portal_fill`, echoes the answer's label as `transcript` (with `input`: the field name) and runs a turn with a note like `[Owner answered gender = Male in the tap options. Saved, confirmed and filled on the portal; no check needed.]`. A PIN also fills `state` and `district` (unless they were confirmed as something else; then the model is told to ask). An IFSC also fills `bank_name` from its bank code. A bad value gets `input_error` and no turn; a closed box gets `input_closed` and an `error`.
- `{"type":"readback_yes","card":str}` → confirms and fills the exact values shown on the current read-back card if `card` matches and drafts are unchanged
- `{"type":"portal_event","event":"otp_sent|otp_cleared|otp_verified|pan_validated|submitted",...}` → `otp_sent` is a no-op. `otp_cleared` only marks the OTP unverified (no model turn). `pan_validated` includes `ok:bool` and optional `code` from the iframe contract below. The server maps failures to fixed messages and uses `other` for an unrecognized or missing code. A successful `otp_verified` echoes the opaque field revisions present when the form requested the OTP. Only a match with the current vault and name revisions can mark verification complete or start a model turn. `pan_validated` also runs a model turn. `submitted` ends any active read-back. The chat shows the certificate and next steps from the iframe event.
- `{"type":"set_lang","lang":"hi|en|kn|gu|bn|mr|te|ta|pa|ml"}`: the start-screen pick. It sets only the first reply's language and clears any language the owner asked for; `reset` keeps it.

**Language.** After the first message the reply follows the owner (`app/session.py`): native script → that language; romanized Hindi or Devanagari mixed with English → Hinglish (Hindi words in Devanagari, English in Latin); two or more English words → English; names, numbers and "ok" → no change. Romanized text never moves the owner away from a non-Hindi language. An explicit request ("speak Hindi", "हिंदी में बोलो", "English please") switches at once and sticks until the next request. The model gets the owner's language plus the picker and STT language as hints. The reply's own script picks the TTS language.
**Hands-free mode** (`app/speech.py`). Available when Sarvam speech and a model are (one Sarvam key is enough). On by default; the Hands-free switch in the menu turns it off, and press-to-talk works as before. The mic is red while it listens in either mode. The browser opens the mic with echo cancellation and noise suppression and streams 16 kHz mono 16-bit PCM. The server relays it to Sarvam realtime speech-to-text (`wss://api.sarvam.ai/speech-to-text-realtime/ws`, `saaras:v4`, `mode=codemix`, `stream_type=fast`, `language_code=auto` or the language the owner asked for, keyterms from names they gave, server VAD). These messages are handled as they arrive, never queued behind a turn:
- `{"type":"live_start"}` → opens the speech-to-text socket; answered with `live_state`
- `{"type":"live_audio","b64":str,"card":str|null}` → about 100 ms of PCM (at most 500 ms per frame). `card` is the read-back card on screen; the one showing when speech starts goes with the final transcript, so a spoken yes confirms that card only. Dropped while the secure box is open (from `ask_secure` until `secure_value` or `secure_cancel`); the browser also stops sending while the secure box is open, the portal is in front, or the tab is hidden.
- `{"type":"live_stop"}` → closes it
- `{"type":"secure_cancel"}` → the owner closed the secure box without entering a value
- A final transcript becomes an owner turn exactly like a typed one (language hints from Sarvam's detected language), with its `transcript` echoing the utterance id. The first partial transcript cuts off the reply being spoken (barge-in). Neither audio nor transcripts are logged.
- `{"type":"interrupt"}` → the owner pressed the mic: stop the current reply now (see barge-in below). Not queued.
- `{"type":"live_played","id":str,"ms":int}` → duplex mode only: the browser cut reply `id` after `ms` of audio. The history keeps only the sentences heard (a sentence cut midway keeps its first words and "…").
- `{"type":"test_switch","part":"model"|"voice","on":bool}` → `TEST_SWITCHES=1` only (otherwise, or with another part or a non-boolean `on`, an `error`). Handled as it arrives. Answered with `test_switches`. See **Test switches** below.
- `{"type":"privacy_receipt"}` → the menu's "Privacy receipt": answered with `privacy_receipt`, as it arrives (allowed while the destination is locked)

**Duplex mode** (`app/duplex.py`, on when hands-free runs with a Sarvam key and `LIVE_DUPLEX` is not 0; `/api/config` adds `"live_engine":"sarvam","live_duplex":bool`). The same cascade, made to listen while it talks:
- Reply audio streams as raw PCM from Sarvam's TTS stream (`linear16`, 24 kHz) the moment it is made: `{"type":"live_out_audio","id","seq","rate","b64"}`, then `{"type":"live_out_done","id"}`; the final `assistant` carries `audio:"live"`. The browser plays it gaplessly (`web/liveplayer.js`).
- Speech over an audible reply sends `{"type":"live_out_duck","id","on":true}` (volume to 30%). A backchannel ("haan", "hmm", "accha"… per language, under 2 s of speech) leaves the reply playing and starts no turn; anything else stops it with `{"type":"live_out_clear","id"}`. The browser no longer stops on `live_partial`. A yes that starts within 1 s of the end of a reply while a card is waiting is still an answer to that card.
- Turns end after 600 ms of silence (`LIVE_DUPLEX_SILENCE_MS`). An utterance that sounds unfinished (a trailing connector, comma or digits being read out) waits 0.9 s more and merges with what follows; speech that resumes before any reply audio cancels that reply and merges the words into one turn.
- If no answer audio has started 0.6 s after the owner finished, a short cached acknowledgement in the reply language ("जी।", "Okay.") plays first (`ack-` ids; `LIVE_DUPLEX_ACK=0` turns it off).
- `{"type":"demo"}` → start the scripted demo
- `{"type":"demo_spoken","id":str}` → the browser finished speaking that Demo line (see `ack` below). Handled as it arrives.
- `{"type":"demo_audio","playing":bool}` → while the Demo runs, whether reply audio is playing. Handled as it arrives.
- `{"type":"demo_resume"}` → ▶ Continue demo: closes any card, box or secure box still open and carries the script on. Handled as it arrives.
- `{"type":"reset"}` → wipe the session
- `{"type":"portal_input","kind":"click"|"scroll"|"text"|"key"|"resize"|"ack"|"view"|"show_submit"|"otp_resend",...}` → browser mode only. `ack`: the phone drew the last frame. `view` (`on`: bool): the portal is in or out of sight. `show_submit`: the review sheet's "Looks right" (see below); the practice page scrolls Submit into view and marks it, nothing is pressed, and the official site gets nothing. `otp_resend` (`box`: aadhaar or final): the owner pressed Resend OTP on the OTP sheet (practice form only). The rest are the owner's own tap (`x`,`y` in page CSS pixels), scroll (`x`,`y`,`dy`), typed text (`text`, at most 64 characters per message), key (`key`: Backspace, Tab, Enter, Escape, arrows, Delete) or view size (`w` 320 to 1280, `h` 480 to 2000). Handled as it arrives, never queued behind a turn. Anything else is ignored.
- `{"type":"portal_reopen"}` → browser mode only. Opens a fresh portal page in the same mode (or falls back to the iframe if opening fails), clears any prior OTP verification and PAN approval, and refills every confirmed field and entered secure value. Once it is queued, it locks the destination: every later message that carries details, and any hands-free transcript that ends meanwhile, is refused until the phone acknowledges the new page's `portal_mode` (practice or official), so nothing goes into a form the owner did not see. Hands-free audio sent while locked is dropped without an error, and the speech-to-text connection is replaced, so nothing it heard for the old form (even speech it has not reported yet) can come back as a turn. The same happens when the official page leaves or returns to its origin. If the turn queue is full, the reopen is not queued: the server sends an error and `portal_closed` again, the destination stays as it was, and the owner can press again. The reopen itself runs on the turn worker, after any turn under way.

**Server → client**

Every `lang` below is one of the 10 language codes (`hi`, `en`, `kn`, `gu`, `bn`, `mr`, `te`, `ta`, `pa`, `ml`).

- `{"type":"hello","config":{...}}`
- **A reply with the AI key streams** (`app/speech.py`), all events sharing one `id`:
  - `{"type":"assistant_start","id":str,"lang":str}`: open an empty bubble; hide "•••".
  - `{"type":"assistant_delta","id":str,"text":str}`: append to the bubble. Hold back any suffix that could still become a current or retired secure value, ignoring separators as in vault masking. Mask complete matches before display or speech. On interruption, discard the unresolved suffix rather than flushing it into chat and history.
  - `{"type":"audio_chunk","id":str,"seq":int,"b64":str,"mime":"audio/mpeg"|"audio/ogg"}`: one complete clip per sentence (MP3 at 128k, or Ogg Opus at 24 kHz and 32k with `audio=opus`) (split at `। . ? !` or a newline, at least about 20 characters, never inside `1.5`, `₹1,50,000.00`, "Dr." or an initial). Play in `seq` order with no gaps. The first goes out after the first sentence, before the text finishes.
  - `{"type":"assistant","id":str,"text":str,"lang":str,"audio_b64":null,"audio"?:"stream"}`: the final text, always sent. `audio:"stream"` means chunks follow or have arrived; without it the browser speaks the text with `speechSynthesis`.
  - `{"type":"audio_end","id":str}`: no more chunks. If none arrived (TTS failed) or none decoded, the browser speaks the final text itself, and "Listen again" does the same.
  - A read-back card or an input box, if any, follows the final `assistant` (never both in one turn).
- Opening secure entry or moving into the portal discards any press-to-talk capture in progress, including pending mic permission and late browser transcripts. Returning to chat requires a fresh mic press.
- **Barge-in:** a new `user_text`, `audio` or `input_value`, `interrupt`, or a hands-free partial transcript, cuts off the reply being streamed or spoken: the model stream closes, unsent audio is dropped, `assistant` carries the text so far (that is what the history keeps), any card from that turn is dropped, and `audio_end` follows. Even before the first word, interruption stops the reply's remaining tool calls, new portal dispatches (including inside a batch) and follow-up model rounds once observed. A late provider response is discarded. The new message waits its turn; confirmed facts remain confirmed. Only model tool jobs carry a cancellation flag, never serialized. Queued and held browser jobs check it before starting. A running field finishes rather than leaving a private number half typed. Already dispatched iframe messages and fills already posted to the practice page's queue cannot be recalled. Owner input, approvals, reopen refills and scripted Demo jobs are independent.
- **Without the AI key,** a reply is one `{"type":"assistant","text":str,"lang":str,"audio_b64":null}`.
- **A Demo line** is one `{"type":"assistant","id":str,"text":str,"lang":str,"audio_b64":str|null,"ack":true}`: `text` has known vault values masked (also in its audio and in what the AI is told the Demo was saying); `audio_b64` is Sarvam's MP3 for the line (null without a key or if TTS failed; the browser voice reads it). The browser sends `demo_spoken` with the `id` when the line ends on its own (never when cut off).
- `{"type":"demo_state","state":"running"|"paused"|"waiting"|"done"}`: the Demo is playing, paused for someone who cut in, waiting on a card or box the AI opened, or finished. The browser shows **▶ Continue demo** while paused or waiting. The phone enters Demo mode (hands-free off) on the first `demo_state`, not when it asks, so a refused request leaves it as it was. Starting the Demo clears the chat and the practice form (in browser mode too); pausing and resuming never clear them. When a reconnect starts a fresh session, the phone leaves Demo mode, hides ▶ Continue demo and restores the usual microphone controls.
- `{"type":"transcript","text":str,"id"?:str}`: the owner's words (shown as their bubble), echoing `id` when sent
- `{"type":"ai_view","text":str}`: the owner's latest message as the model received it (with any known vault values masked), plus the form state (for the "What the AI sees" toggle). In Demo mode it shows the scripted turn.
- `{"type":"ai_stats","provider":"openai"|"sarvam","model":str,"failover"?:{"from":"openai"|"sarvam","reason":"error"|"stall"|"switch"},"first_words_ms"?:int,"first_audio_ms"?:int,"stt_ms"?:int}`: after each model turn outside the Demo (its lines and the AI's answers to someone cutting in send none), once its audio is out: which model answered and how fast, shown as lines at the top of the "What the AI sees" panel ("First words 1.4 s · first audio 2.1 s · speech to text 0.6 s"). `failover` names the model that failed (`error`), had not started its reply in time (`stall`) or was switched off by the test switch (`switch`) before the backup answered. The times are milliseconds from the start of the turn (after speech-to-text) to the first `assistant_delta` with visible text (masking may hold words back until the reply ends, and that wait counts) and to the first `audio_chunk` sent; `stt_ms` is how long Sarvam took to transcribe a press-to-talk recording. Each is left out when it did not happen (no Sarvam voice, typed or hands-free input). They are measured on every turn; `DEBUG_TIMING=1` also logs them.
- `{"type":"live_state","on":bool,"reason"?:"off"|"unavailable"|"ended"|"stopped"|"demo"}`: hands-free listening is on or off. `ended` means Sarvam closed the socket (the browser retries once); otherwise the browser falls back to press-to-talk.
- `{"type":"live_speech","on":bool}`: Sarvam heard speech start or stop (the mic ring brightens)
- `{"type":"live_partial","id":str,"text":str,"done"?:true}`: the owner's words so far (secure values masked), shown in their bubble and stopping playback; `done` with empty text drops a bubble that came to nothing
- `{"type":"input_box","id":str,"name":str,"kind":"mobile|email|pin|ifsc|choice|photo","prompt":str,"options":[{"value":str,"label":str}],"lang":str}`: sent by `ask_input`. `mobile`, `email` and `pin` open the checked box at once (mobile shows +91 and enables Send only at 10 digits starting 6 to 9) with a chip under the question to reopen it; `ifsc` shows [📷 Passbook photo] (the passbook OCR flow); `photo` (from `ask_photo`, `name` is the document) shows one photo button, and sending the photo closes it and [⌨ Type IFSC]; `choice` shows reply buttons for up to 3 options and, for more, every option as a row in a list under the question (WhatsApp style), with a filter box above more than 12. A tap is the answer. The box says its value goes to the AI and the form, unlike the secure box.
- `{"type":"input_closed","id":str}`: a new reply started, so the box is gone (speaking or typing the answer still works)
- `{"type":"document_read","id":str}`: the photo sent with this `document` id was read. An `error` with the same id means it was not; the screen offers a retry. The browser sends JPEG or PNG only, redrawing other formats as JPEG.
- `{"type":"input_error","id":str,"message":str}`: the server refused the value; the box opens again with the field's own message
- `{"type":"demo_tap_input","id":str,"value":str}`: Demo mode only, animates the scripted tap
- `{"type":"readback","id":str,"lang":str,"items":[{"name":str,"display":str}],"sections":["owner"|"business"|"address"|"money"]}`: sent by `read_back`; the sections title one grouped card ("Business details · Address"); shows one "Please check" / "कृपया जाँचें" card with a "Correct ✓" / "सही है ✓" button so the owner sees exactly what a yes approves (secure values masked)
- `{"type":"readback_confirmed","id":str}`: marks that card confirmed (button disabled, "✓ सही है" / "✓ Correct")
- `{"type":"readback_cancelled","id":str}`: marks an older or invalidated card inactive (button disabled)
- `{"type":"field","name":str,"status":"pending|confirmed","display":str}`: the progress card. Vault values display masked as `XXXX XXXX 1234`.
- `{"type":"secure_box","kind":str,"prompt":str}`: opens the secure keypad
- `{"type":"portal_fill","name":str,"value":str}`
- `{"type":"portal_action","action":"generate_otp"|"validate_pan"|"add_plant","demo"?:true}`. `demo` is present during the scripted demo.
- `{"type":"show_tab","tab":"chat|portal"}`
- `{"type":"portal_mode","mode":"browser"|"iframe","window"?:true}`: browser mode only (`window` with `PORTAL_WINDOW=1`), once per socket, after Chromium has (or has not) opened the portal for this session, and again after `portal_reopen`; on the official site, again whenever the page leaves the configured origin (without `hostname`) or comes back to it. `iframe` means it fell back.
- `{"type":"portal_closed"}`: browser mode only, sent when the server-side portal page closes or its browser/context disconnects; the phone shows a notice with a "Reopen form" button above the chat and portal panes, so it works even while the destination lock disables them.
- **Binary message** (browser mode only): one screencast frame of the portal page. A 12-byte header of three big-endian uint32 (width and height in CSS pixels, scroll y), then a JPEG. Frames start only after `portal_mode`; the next one comes only after the browser sends `ack` for this one.
- `{"type":"portal_relay","data":{...}}`: browser mode, an event from the server-side portal (`otp_sent`, `otp_cleared`, `otp_verified`, `otp_rejected`, `pan_validated`, `submit_state`, `submitted`, the same shapes as the iframe's below; the page's `submit_state` is sent again once `portal_mode` is out, since the phone ignores relays before it). The browser handles it exactly as an iframe message, including sending `portal_event` back.
- `{"type":"test_switches","model":bool,"voice":bool}`: what this conversation now simulates as down
- `{"type":"privacy_receipt","model_messages":int,"ids_hidden":int,"vault":["aadhaar"|"pan"|"bank_account"],"photos":int}`: after `submitted` (following the certificate) and on request. The chat shows it as a "Privacy receipt" card. `model_messages` counts AI turns started: one per turn (an owner message, secure entry, photo or card answer, or a portal event the model is told about, such as PAN validated) once its first request to the model starts, even if that request then fails; tool follow-ups in the same turn add nothing, and there are none without a key. The card calls it "Times the AI was asked". `ids_hidden` counts secure values masked in text on its way to the model (owner messages, notes, tool arguments and results), plus IDs and account-like numbers taken out of photo text or read from a photo into the vault (a value found both ways counts once). Text sent again as history is not counted again. `vault` lists the kinds in the secure box now (typed there or read from a photo); a value a later photo dropped is no longer listed, though it stays masked. It says what the box holds, not that a value never reached the model: the server cannot tell whether the owner also typed or said it in the chat, so the card says the box never sends its values to the AI and that the chat can be sent to it, and asks for IDs only in the box. `photos` counts document photos read; the app keeps no copy. The card also asks for OTPs only on the portal form, not in the chat, and that the app keeps nothing from the conversation once it ends while the AI, speech and photo-reading services keep data under their own policies (rule 4), and the owner's own photos stay on their device. Counts and kinds only, never a value. New conversation starts from zero.
- `{"type":"thinking","on":bool}`
- `{"type":"error","message":str,"id"?:str}` (echoes `id` when caused by a client message with `id`)

## Chat page ↔ portal iframe (`postMessage`, same origin)

- parent → portal: `{"type":"fill","name","value"}`, `{"type":"action","action":"generate_otp"|"validate_pan"|"add_plant","demo":bool}`, `{"type":"reset"}`, `{"type":"show_submit"}` (scrolls Submit into view and marks it for a few seconds; it never presses it). `demo:true` accompanies `generate_otp` during the scripted demo so the portal enters the mock OTP.
- portal → parent: `{"type":"otp_sent","box":"aadhaar"|"final","resent"?:true}` (Generate, Submit or Resend OTP pressed), `{"type":"otp_rejected","box":"aadhaar"|"final","reason":"format"|"wrong"|"expired"}` (a code refused: never the code), `{"type":"otp_cleared","revision":{...}}` (the Aadhaar number or name changed, dropping a verified or pending OTP), `{"type":"otp_verified","revision":{"aadhaar":str,"name"?:str}}`, `{"type":"pan_validated","ok":bool,"code"?:"missing_fields"|"pan_format"|"dob_format"|"no_consent"|"no_otp"|"other"}`, `{"type":"submit_state","ready":bool}` (whether Submit is unlocked; sent when it changes, at load and after a reset; for the review sheet only, not forwarded), `{"type":"submitted","urn":str,"enterprise":str,"owner":str,"org":str,"etype":str,"activity":str,"nic":str,"date":str}`

The parent forwards the event types to the server as `portal_event`, with the result fields for `pan_validated`. The certificate fields stay in the browser and feed the chat's certificate and next-steps cards.

## Browser portal (`PORTAL_MODE=browser`)

Off by default. One Chromium per server process (Playwright), started by the first session that needs it; each socket gets its own browser context and page at `/portal/index.html`, closed with the socket. `portal_fill` and `portal_action` still go to the chat (the progress card hears of them) and also queue on that page, where they run in order without blocking the turn:
- text fields are cleared and typed key by key (35 ms a key), then Tab; radios are checked and selects chosen like a person would; a field in a step the page has not shown yet, a field that already holds a value or is locked after OTP or PAN validation (so a correction replaces a masked number instead of adding to it, and clears the verification or approval before `generate_otp` or `validate_pan` runs again), a value longer than the box, a district not in the list and the NIC block go through the page's own `fill` message instead
- `generate_otp` clicks Validate & Generate OTP once the page's queue is empty, so a correction sent just before it has landed (still busy after 15 s, it goes in the queue as the page's own action); `validate_pan` and `add_plant` use the page's own action
- the driver can click only Validate & Generate OTP. Submit, the confirm's OK and Final Submit raise an error in code; only forwarded `portal_input` from the owner can press them, and the confirm's OK still requires a trusted click.

`PORTAL_WINDOW=1` launches that Chromium headed, one window per session at its own size: `portal_mode` carries `window: true`, the server sends no frames and ignores `resize`, and the browser hides the portal pane and tab and stays on the chat. The owner types OTPs in the app's OTP sheet (or in that window) and presses Submit in that window, so the hard rules hold unchanged.

Frames are paced after bizki's live view (itself after vercel-labs/agent-browser):
- Chromium is acked at once and encodes at most every third compositor frame; the server keeps only the newest.
- At most one frame is with the phone; the next goes after its `ack`, and never more than 10 a second. A lost ack stops nothing for longer than 5 s.
- Binary frames, not base64 JSON (a third smaller). JPEG quality 45 at 1x: headless screencast frames come out at CSS-pixel size whatever the device scale, so 2x only cost rendering.
- While the portal is out of sight (chat tab, hidden page) the browser sends `view` off and the screencast stops. Showing it again, a start or a resize also sends one screenshot, since the screencast only sends on a repaint.
- In a full Demo run this is 17 frames (about 650 KB) where every repaint used to be sent (535 frames).

Each page loads only from the app's own origin (other requests are aborted). If opening the page fails or times out, or the session ends first, its context is closed before the slot is freed. Chromium runs with `--disable-dev-shm-usage` (for hosts with a small `/dev/shm`) and without extensions, sync or background networking. `PORTAL_MAX_SESSIONS` (default 4) caps the pages one server runs; the next session gets the iframe.

The page's events reach the server through an exposed binding and go to the browser as `portal_relay`. If Chromium does not launch, every session falls back to the iframe. Nothing is logged except exception types. Run it with `pip install -r requirements-browser.txt && playwright install --with-deps chromium`, then start with `PORTAL_MODE=browser`.

### Official site (`PORTAL_TARGET=official`)

Browser mode only, off by default. The page opens `PORTAL_OFFICIAL_URL` (default `https://udyamregistration.gov.in/UdyamRegistration.aspx`) and loads nothing from other hosts. `portal_mode` carries `target: "official"`, and the portal's bar then shows the site's host. If Chromium is unavailable the session gets the practice iframe as usual. Demo is refused while this is configured (and the browser hides it, from `config.official`), even while Chromium starts: its made-up identity must never be typed into the real site.
- While the destination is resolving, the phone disables form and conversation input. On an official-configured host it displays the effective destination (including a practice fallback), then sends `{"type":"portal_ready","target":"official"|"practice"}`. For the official target both messages include `hostname`, the configured form's host, sent only while the loaded page is on its exact origin. The server rejects input until the current socket acknowledges the matching target and hostname. Earlier values are never replayed into a different target. The form is only ever PORTAL_OFFICIAL_URL's origin (scheme, host and port), and `hostname` is that URL's host; the phone never acknowledges anything else. Route checks see only the first URL of a redirect, so the driver checks the loaded page's origin before the first acknowledgement and on every main-frame navigation. Off that origin (after a redirect, Reset, a postback or a tap), `portal_mode` goes out without `hostname` and input stays locked. Every change of origin, the way back included, clears the acknowledgement. Nothing is typed and no tap reaches the page unless it is on the origin and acknowledged: the driver checks before each keystroke, and each key goes to a randomly tagged box that a page elsewhere lacks. Fills meanwhile are held. Back on the origin, `portal_mode` carries the hostname again; once the phone acknowledges it, the held fills are typed.
- Fills: each field maps to an official control ID (`ctl00_ContentPlaceHolder1_*`) where the page's scripts name it, else to the words its numbered bold label starts with. A label only gives its own box: its `for=`, a box inside it, or the next box in its `.form-group` with no other label in between; if none, the fill fails and the owner types it. Lists and radio groups are matched on their visible text (the site uses codes as values). Number boxes get digits only; PAN and IFSC upper case. Each fill first waits for any page load or UpdatePanel postback, then waits for the one it causes.
- Steps: Aadhaar and name show first, type of organisation and PAN after the OTP, everything else after PAN validation. A fill for a later step is held and sent again when the page reaches it. The driver keeps the newest value per field and drops any older job when it comes up, so a held value never overwrites a correction. A fill the current step has no box for, and `nic_code` always, goes on the session's `on_screen` list; `turn_state` names those fields so the model asks the owner to fill them on screen, and drops each one the form later takes.
- OTP revision: when the owner presses Validate & Generate OTP, the page reports the revisions of the Aadhaar number and name the driver placed, and `otp_verified` echoes them. A press is seen before the site acts on it and nothing proves the site dropped an earlier one, so once two presses carry different revisions the result is ambiguous until Reset: the server does not accept it and tells the owner to start a New conversation. Pressing again with the same details stays valid.
- Buttons: the driver ticks no declaration and presses no button but one. `portal_action` only scrolls the button into view, and the tool tells the model to ask the owner to press it. The exception is the Aadhaar OTP: `otp_sent` carries no `box`, so the app opens its Aadhaar OTP sheet, and its Send (`portal_input` `{kind:"otp",box:"aadhaar",value}`) is the owner's press of Validate. The driver types the code into `ctl00_ContentPlaceHolder1_txtOtp1` and presses `ctl00_ContentPlaceHolder1_btnValidate`, by those IDs only: a guessed box or button could belong to another step. Like a fill, each key goes in only while the page is on the form's origin and acknowledged. If the box or button is missing, the page is elsewhere, or typing fails, the browser gets `portal_relay` `otp_unplaced` (never the digits) and asks the owner to type the code into the form.
- Events read off the page once a second, and only while the page is on the form's origin and acknowledged; a read that a page load cut across is dropped: an OTP box shown (`otp_sent`), the PAN section shown (`otp_verified`), the rest of the form shown (`pan_validated`, ok), and a Udyam number on a page other than the form once the form was past PAN, that is the receipt after Final Submit (`submitted` with `official: true` and `urn`). A number in the form's own text (an "already registered" notice, say) never counts.
- The site's `alert` and `confirm` go to the browser as `portal_relay` `dialog` (`kind`, `text`); the owner's answer comes back as `portal_input` `{kind: "dialog", ok}`. The owner's taps and keys run in order on their own task, so a tap that opens a dialog never blocks the socket.

## Demo mode

The scripted demo follows Sunita Devi, who cooks for weddings and parties in Kalyan, Maharashtra 421301. Her business is Sunita Catering, a proprietorship with two women workers, ₹50,000 in investment, and ₹3,00,000 in turnover. The portal shows Services and NIC 56210 (Event catering), GSTIN No (a tap), and her official address added as Unit 1 with `add_plant`. Midway she says "English please" and the rest is in English. The demo uses fake IDs and the practice OTP `123456`. It pauses for the viewer to tap Submit, OK twice and the final OTP. `DEMO=0` turns it off.

**Voice.** With a Sarvam key each line is Sarvam's MP3 in the configured voice (first-person Hindi verbs follow its gender). The script's lines are made once at server start and shared in memory (they are fictional); a line built from someone's own details is made when reached and never kept. Without a key, or if TTS fails, the browser's `speechSynthesis` reads them. The script waits for each line's `demo_spoken`, with a length-based timeout if none comes.

**Cutting in** (`app/demo.py`, `app/demo_script.py`). The script is a list of steps, each of which reads the form first: a question asks only for fields still missing, a card reads back the pending values the script itself supplied and confirms them with a scripted tap or yes, a tap, secure box or portal step is skipped once done (a scripted tap or secure value gives way to one someone watching entered first). The PAN name defaults to the Aadhaar name only once that is confirmed. The script's last line says the form is ready only when nothing is unconfirmed, no portal step was refused, the portal approved the PAN details as they are now (`pan_validated` is tracked during the Demo; each answer settles the oldest open validation request and counts only for the PAN fields as filled when that request went out, so any refill of a PAN detail, even back to the same value, needs a new approval; the script asks again before its closing line and waits up to 5 s), the Aadhaar OTP still verifies the Aadhaar number and name on the portal (after a correction the script requests a new OTP before its closing line, which the portal types itself in the Demo, and waits up to 12 s for `otp_verified`), and every confirmed value is on the portal; otherwise it says the form is not complete. A question after the script ends gets the same verdict in the model's note. A step can stop only at a wait, so it is never half-applied; after a pause it runs again from its start, after "चलिए, आगे बढ़ते हैं।" / "Let's carry on.". Hands-free stays off during the Demo.
- Pressing the mic, typing or speaking pauses the script at once (`demo_state` `paused`) and stops its line.
- With an AI key, what was said or typed (press-to-talk audio goes through speech-to-text) runs one normal model turn. The model gets a note that a walkthrough with a made-up owner is running, what it last said, to reply in a few sentences in the language used, to save any new or corrected detail under the usual rules, and not to ask the next question. `portal_action` is refused in that turn: the script presses its own portal steps. The script never overwrites what the AI saved, and builds its card, category and NIC lines from current values. It never confirms what someone watching gave: those values go on their own card and the script waits (`waiting`) for a Correct tap; ▶ leaves them unconfirmed and off the portal.
- If the AI has not started answering within 8 s, or fails, its turn is dropped and the script carries on. Otherwise the script waits while a card, input box or secure box the AI opened is still open (`waiting`), then carries on 3 s after the reply audio ends. A follow-up within those 3 s is answered too. `demo_resume` (▶) carries on at once, closing anything still open; pressed while the AI is still answering, it takes effect the moment the answer ends.
- Answers to a box the AI opened (`input_value`, `secure_value`) and a Correct tap are applied with no model turn of their own. A secure value that replaces one already on the portal is filled there again.
- Without an AI key, typing shows the words and pauses; the mic pauses too. ▶ carries on. `audio` and `document` sent anyway get an `error` ("Demo mode plays a script and does not listen…").
- After the script ends, a typed or spoken question still gets an AI answer (with a key); without one, a short reply asking for a reset.
