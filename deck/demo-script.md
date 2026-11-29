# Demo script — ≤ 3:00 YouTube recording

**Format:** screen recording of a phone-sized browser (≈390 px wide) with voiceover. Live AI keys preferred; Demo mode fallback below.
**Persona:** Sunita Devi, home tiffin service, Kalyan, Maharashtra 421301. Proprietary, Services, NIC 56210 (event catering / outdoor food), 2 female workers, investment ₹50,000, turnover ₹3,00,000. All IDs are fake. Mock OTP: `123456`.
**Timing:** 0:00–3:00 total. Keep cursor visible; highlight clicks with a soft ring.

---

## Pre-recording checklist (7 items)

1. **Mic** — test input for 5 s, set level so speech peaks near −6 dB, no clipping; headphones mic to avoid speaker echo.
2. **Browser zoom / viewport** — phone-sized viewport (≈390 px), zoom so the field card and chat input are both visible without scrolling.
3. **Quiet room, then noise on cue** — record the main flow quiet; have a ready noise source (a short pots/radio burst on a second device) for the retry shot at 1:54 (live keys only; Demo mode has no retry beat).
4. **Keys set** — `OPENAI_API_KEY` and `SARVAM_API_KEY` in `.env`, container restarted, `/api/config` shows both `true`. If not, use the fallback plan.
5. **Reset session** — click reset / reload: empty field card, empty OTP box, no leftover values from practice runs.
6. **Plain yes** — in a live take, answer every read-back with a plain "हाँ" / "हाँ, सही है" / "haan ji". Extra words ("हाँ, बिलकुल catering ही है") count as a correction and nothing gets confirmed.
7. **Screen recorder at 1080p, 30 fps** — capture system audio **and** mic, show cursor, record a 10 s test and check lip-sync before the take.

---

## Shot list

### 0:00–0:15 — Hook

**Screen:** app title / welcome card, then the welcome screen with the **Demo** button visible.
**Say (Hindi):** "Udyam registration free hai… par log ₹800 se ₹2,500 dete hain middlemen ko. Ye app voice se free mein taiyaar karwa deta hai. App kuchh bhi save nahi karta."
**Romanized:** "Udyam registration free hai… par log ₹800 se ₹2,500 dete hain middlemen ko. Ye app voice se free mein taiyaar karwa deta hai. App kuchh bhi save nahi karta."
**English gloss:** Udyam is free, yet people pay middlemen ₹800–2,500. This does it by voice, free, and the app saves nothing.
**Click:** none; hold a clear frame of the app name and the Demo button.

### 0:15–2:20 — Live flow in Hindi

**0:15–0:27 — Greeting**
**Screen:** chat only, portal hidden; mic icon ready.
**Say (assistant voice):** "नमस्ते! मैं आपकी Udyam registration तैयार करने में मदद करूँगा। आप बताइए, आपका काम क्या है?"
**Romanized:** "Namaste! Main aapki Udyam registration taiyar karne mein madad karunga. Aap bataiye, aapka kaam kya hai?"
**Click:** tap the mic (or type) to start Sunita's turn.

**0:27–0:42 — She describes her work in Hinglish**
**Say (Sunita):** "मैं घर पर टिफिन सर्विस चलाती हूँ, कल्याण में। रोज़ पच्चीस-तीस लोगों को खाना पहुँचाती हूँ।"
**Romanized:** "Main ghar par tiffin service chalati hoon, Kalyan mein. Roz pachchees-tees logon ko khana pahunchati hoon."
**Click:** let the transcript bubble appear; pause ~1 s so viewers can read the redacted text.

**0:42–0:52 — Checklist**
**Screen:** field progress card with pending ticks (name, mobile, organisation type…).
**Say (assistant):** "शानदार। अब हम कुछ जानकारी भरेंगे। सब कुछ आप confirm करेंगे, तभी फ़ॉर्म में जाएगा।"
**Romanized:** "Shandaar. Ab hum kuchh jaankari bharenge. Sab kuchh aap confirm karenge, tabhi form mein jaayega."
**Click:** none; pan across the pending card.

**0:52–1:10 — Aadhaar in the secure box + "What the AI sees"**
**Say (assistant):** "आधार नंबर आप सुरक्षित बॉक्स में टाइप कर दीजिए — मुझे दिखेगा नहीं।"
**Romanized:** "Aadhaar number aap surakshit box mein type kar dijiye — mujhe dikhega nahin."
**Click:** secure box opens → type fake Aadhaar `1234 5678 9012` → close → open the **"What the AI sees"** toggle → hold on `[AADHAAR ✓]`.
**Say (voiceover):** "देखिए, मॉडल को सिर्फ़ ये दिखता है — नंबर नहीं।"
**Romanized:** "Dekhiye, model ko sirf ye dikhta hai — number nahin."

**1:10–1:28 — Portal tab fills live, OTP typed by Sunita**
**Say (assistant):** "बढ़िया, फ़ॉर्म भर रहा हूँ। OTP आ गया है — आप टाइप कर दीजिए।"
**Romanized:** "Badhiya, form bhar raha hoon. OTP aa gaya hai — aap type kar dijiye."
**Click:** tap **Portal** tab → watch Aadhaar + name fill → tap **OTP generate** → type `123456` into the portal OTP box yourself → OTP verified tick → org type, PAN, PAN name & DOB fill → PAN validated.
**Say (voiceover, pointedly):** "OTP मैंने नहीं, Sunita ने टाइप किया।"

**1:28–1:44 — PAN via photo (or keypad) + NIC confirmation**
**Say (assistant):** "अब PAN कार्ड की फ़ोटो डालें — या कीपैड से टाइप करें।"
**Romanized:** "Ab PAN card ki photo daalein — ya keypad se type karein."
**Click:** tap the photo button → pick a fake PAN image → OCR returns `[PAN ✓]` → assistant reads NIC.
**Say (assistant):** "आपका काम 'event catering / outdoor food' है — NIC code 56210, सही?"
**Romanized:** "Aapka kaam 'event catering / outdoor food' hai — NIC code 56210, sahi?"
**Say (Sunita):** "हाँ, सही है।"
**Romanized:** "Haan, sahi hai."

**1:44–1:54 — "Teen lakh" read-back + Micro classification**
**Say (assistant):** "निवेश ₹50,000, टर्नओवर तीन लाख — आपका उद्यम Micro श्रेणी में है। क्या आंकड़े सही हैं?"
**Romanized:** "Nivesh ₹50,000, turnover teen lakh — aapka udyam Micro shreni mein hai. Kya aankde sahi hain?"
**Say (Sunita):** "हाँ, सही है।"
**Romanized:** "Haan, sahi hai."
**Click:** let the **Micro** classification chip appear.

**1:54–2:04 — Noise moment and retry (live keys only)**
**Click:** fire the noise burst off-camera while Sunita is speaking.
**Say (assistant):** "माफ़ कीजिए, आवाज़ साफ़ नहीं आई। कृपया दोबारा बोलिए।"
**Romanized:** "Maaf kijiye, aawaz saaf nahin aayi. Kripya dobara boliye."
**Say (Sunita, repeat clearly):** "हाँ, सही है।"
**Romanized:** "Haan, sahi hai."
**Click:** tap mic again; transcript bubble reappears and confirmation ticks green.

**2:04–2:12 — Full read-back**
**Say (assistant):** "एक बार और सुन लीजिए: Sunita Devi, कल्याण, Maharashtra 421301, Proprietary, Services, NIC 56210, दो महिला कर्मचारी, निवेश ₹50,000, टर्नओवर तीन लाख। सब सही?"
**Romanized:** "Ek baar aur sun lijiye: Sunita Devi, Kalyan, Maharashtra 421301, Proprietary, Services, NIC 56210, do mahila karmachari, nivesh ₹50,000, turnover teen lakh. Sab sahi?"
**Say (Sunita):** "हाँ, सब सही है।"
**Romanized:** "Haan, sab sahi hai."
**Click:** all pending marks flip to confirmed on the field card.

**2:12–2:20 — Owner taps Submit, mock certificate, nothing saved**
**Click:** tick both declaration boxes, press **Submit & Get Final OTP**, enter the final OTP, and press **Final Submit** in the portal (a real tap by Sunita) → mock certificate with URN slides in → reopen **"What the AI sees"** briefly to show placeholders only → hold on "Nothing saved".
**Say (voiceover):** "Submit Sunita ने दबाया। और बंद करते ही सब खत्म — कुछ सहेजा नहीं गया।"
**Romanized:** "Submit Sunita ne dabaya. Aur band karte hi sab khatm — kuchh saheja nahin gaya."

### 2:20–2:45 — How it works + privacy rules, one screen

**Screen:** single static slide, no camera movement. Left: the pipeline. Right: four numbered rules. Keep it on screen the whole 25 s.

**Left (text on screen):**
```
Browser ↔ WebSocket ↔ FastAPI turn loop
   ↔ OpenAI Responses API + tools · Sarvam STT / TTS / OCR
   ↔ mock portal iframe (owner types OTP, owner taps Submit)
```
**Right (text on screen):**
```
1. Aadhaar, PAN, bank, OTP never reach the model — vault + redaction
2. Only confirmed values enter the portal
3. Only the owner presses Submit
4. The app stores nothing — memory only, photos dropped after OCR
```
**Say (Hindi):** "कैसे चलता है: ब्राउज़र, WebSocket, FastAPI, OpenAI Responses API tools और Sarvam से आवाज़ और फ़ोटो। फ़ॉर्म mock portal में भरता है। चार कड़े नियम: मॉडल को Aadhaar, PAN, बैंक या OTP कभी नहीं दिखते; फ़ॉर्म में सिर्फ़ confirm की गई values जाती हैं; Submit सिर्फ़ आप दबाते हैं; और ऐप कुछ स्टोर नहीं करता।"
**Romanized:** "Kaise chalta hai: browser, WebSocket, FastAPI, OpenAI Responses API tools aur Sarvam se aawaz aur photo. Form mock portal mein bharta hai. Char kade niyam: model ko Aadhaar, PAN, bank ya OTP kabhi nahin dikhte; form mein sirf confirm ki gayi values jaati hain; Submit sirf aap dabate hain; aur app kuchh store nahin karta."

### 2:45–3:00 — Open source and one-command start

**Screen:** terminal, type `docker compose up --build` slowly, cut to browser at `http://localhost:3000`, end card with GitHub URL held for the last 5 s.
**Say (Hindi):** "Open source, MIT लाइसेंस। एक कमांड: docker compose up --build, फिर http://localhost:3000। कोई key नहीं? बस Demo दबाइए। GitHub: github.com/AayushBITSDES/Udyam-Saathi"
**Romanized:** "Open source, MIT license. Ek command: docker compose up --build, phir http://localhost:3000. Koi key nahin? Bas Demo dabaiye. GitHub: github.com/AayushBITSDES/Udyam-Saathi"
**On-screen link:** `https://github.com/AayushBITSDES/Udyam-Saathi`

---

## Fallback plan — if live AI keys misbehave

Switch to **Demo mode** (`app/demo.py`, ~2:18 scripted playback + ~15 s for the owner's final ticks and submit = ~2:33 total, leaving ~27 s for a short intro/outro within the 3:00 video limit):

1. Restart with no keys (or a `.env` with both blank), reload the page, click **Reset**, then press **Demo**.
2. Follow the scripted Demo timestamps (measured from **Demo** click):
   - **0:00–0:21** — Greeting, tiffin description, Aadhaar secure box `[AADHAAR ✓]`, Aadhaar name confirmation, `generate_otp` (portal opens; Demo types the mock OTP).
   - **0:21–0:44** — Organisation type (Proprietary), PAN secure box `[PAN ✓]`, PAN name/DOB confirmation, `validate_pan`.
   - **0:44–0:57** — Previous FY ITR, WDV investment (₹50,000), gross turnover (₹3,00,000) → Micro classification.
   - **0:57–1:13** — Enterprise name (`Sunita Home Tiffin`, field 8) + email, social category, gender, divyang, demo mobile.
   - **1:13–1:23** — Official address + PIN `421301`.
   - **1:23–1:33** — Incorporation & commencement date (`15/03/2024`).
   - **1:33–1:47** — Bank account secure box `[BANK ACCOUNT ✓]`, bank name & IFSC.
   - **1:47–1:52** — Major activity (`Services`) + NIC `56210 Event catering`.
   - **1:52–2:02** — Employees (`0` male, `2` female, `0` others).
   - **2:02–2:18** — Final summary + handoff to portal (`show_portal`).
   - **2:18–2:33** — Owner checks portal, ticks both declaration boxes, presses **Submit & Get Final OTP**, enters the OTP shown on the portal, and taps **Final Submit** → mock certificate.
   Demo mode has no noise/retry beat, and **"What the AI sees"** shows the scripted turn rather than a live model input.
3. Add a small persistent caption **"Demo mode — no keys needed"** so nobody thinks the live model is running.
4. Change the voiceover: drop the words "live" and "Sarvam"; say "ye scripted demo hai, bina kisi key ke chalta hai" ("this is a scripted demo, it runs without any key").
5. Keep every privacy claim — Demo mode emits the same events and shows the same `[AADHAAR ✓]` placeholders in **"What the AI sees"**.
6. Do not claim speech recognition or OCR was live in the recording; the browser voice in Demo mode is `speechSynthesis`.
