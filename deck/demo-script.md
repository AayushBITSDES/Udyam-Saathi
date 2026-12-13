# Demo script

Two ways to record. Both use Sunita Devi, Sunita Catering, which cooks for weddings and parties in Kalyan, Maharashtra 421301. Proprietary, Services, NIC 56210 (Event catering), 2 female workers, investment ₹50,000, turnover ₹3,00,000. Every ID below is fake. The practice portal OTP is `123456`. The portal copies the real form's layout (Aadhaar first, PAN after the OTP, the rest after PAN validation) and says PRACTICE FORM at the top.

The app opens on a language picker (English, Hindi, Kannada, Gujarati, Bengali, Marathi, Telugu, Tamil, Punjabi, Malayalam), then a Namaste home screen with **Watch the demo**.

---

## A. Scripted Demo: about 2 minutes, no keys needed

Press **Watch the demo** on the home screen. The run is Hindi until the address, then Sunita says "English please" and the rest is in English. Clock starts at that click. The times below are from the earlier all-Hindi run: re-time them after one rehearsal on the machine you will use.

**Voice.** With a Sarvam key the lines speak in Sarvam's voice (made once when the server starts). Without one, the browser's voice reads them.

**Cutting in.** You or the visitor can stop it at any point:
- Tap the mic and speak, or type. The voice stops at once.
- With an AI key, the AI answers in the language used. If a detail changes ("she has three women workers", "her name is Sunita Sharma"), it saves it, and the script uses the new value from then on. About 3 seconds after the answer it says "चलिए, आगे बढ़ते हैं" and repeats the question it was on. Tap **▶ Continue demo** to carry on sooner. If the AI is slow (8 seconds) the script carries on by itself.
- Without an AI key, cutting in only pauses. Tap **▶ Continue demo** when you are ready.
- Keep hands-free off in a meeting room; the Demo uses the mic button only.

There are four **कृपया जाँचें** cards, only for names, the address and numbers. The first two are tapped for you (**सही है ✓**); the last two are confirmed by a spoken **जी** / **हाँ, सब सही है**. Choices (organisation type, ITR, GST, gender, category, divyang) fill as soon as they are answered. Aadhaar, PAN, and bank account are filled in the secure box by the script. The portal OTP is typed inside the mock portal. The run stops before Submit: the owner still presses **Submit & Get Final OTP**, presses **OK** on both questions, enters the OTP shown on the portal, and taps **Final Submit**. The declarations come ticked, as on the real form.

| Time | What you see |
|---|---|
| 0:00–0:06 | Greeting, then Sunita says she cooks for weddings and parties in Kalyan. |
| 0:06–0:14 | Aadhaar secure box opens and closes. The chat shows `[AADHAAR ✓]`, not the number. |
| 0:14–0:20 | Name question, then card 1 (**Name: Sunita Devi**) is tapped. |
| 0:20–0:24 | Portal opens. The line asks the owner to type the OTP themselves. Demo fills `123456` in the portal; the PAN step appears. |
| 0:24–0:31 | Organisation question; "अकेली" fills Proprietary at once. Then the PAN secure box. Chat shows `[PAN ✓]`. |
| 0:31–0:41 | The PAN name matches Aadhaar, so SUNITA DEVI fills at once. Card 2 (date of birth 12/08/1986) is tapped. PAN fields fill, PAN Validate runs, and the rest of the form appears. |
| 0:41–0:49 | ITR, GST and gender as buttons; the scripted taps on **नहीं**, **नहीं** and **महिला** fill them with no card. |
| 0:49–1:08 | Enterprise name, mobile, email, OBC and not divyang (category and divyang fill at once), then the address and PIN 421301. Card 3 (name, mobile, email, address) confirmed by **जी।** District and DIC THANE fill, then the portal types the same address in as Unit 1 (Add Unit, Add Plant). |
| 1:08–1:28 | ₹50,000 investment and ₹3,00,000 turnover (Micro), both dates 15/03/2024, the bank-account secure box (`[BANK ACCOUNT ✓]`), and State Bank of India with IFSC `DEMO0504020`. The bank name fills at once. |
| 1:28–1:46 | NIC 56210 Event catering and 0 male, 2 female, 0 other workers. Card 4 (money, dates, IFSC, NIC, workers) confirmed by **हाँ, सब सही है।** The portal searches 56210, picks the 2/4/5-digit dropdowns and presses Add Activity. |
| 1:46–1:52 | “फ़ॉर्म तैयार है…” The portal comes forward. Recording of the script ends here. (The scripted pauses add up to about 113 s. Waiting for the owner at the portal OTP adds to that.) |

After 1:52, on camera, press **Submit & Get Final OTP**, **OK** twice, enter the OTP the portal shows, and tap **Final Submit**. The sample certificate appears. Caption the clip **Demo mode: no keys needed**. The script itself does not listen: only what someone says or types when cutting in goes to speech recognition and the AI. Without a Sarvam key the voice is the browser’s `speechSynthesis`.

---

## B. Live voice

Needs `SARVAM_API_KEY` (the conversation then runs on Token Factory) or both `OPENAI_API_KEY` and `SARVAM_API_KEY`. Reload, pick **English** or **हिंदी**, and do not press Demo. Speak Hinglish naturally: the replies come back in Hinglish whatever you picked, and "Hindi mein bolo" or "English please" switches the language for good. Replies stream in word by word and the voice starts after the first sentence. With hands-free off, tapping the mic while it is talking stops it at once and starts listening.

Hands-free is on by default with a Sarvam key: the first tap opens the mic, then just talk and pause when you're done. Your words appear as you speak. To show barge-in hands-free, start talking while it is answering: the voice stops and it listens. Tap the mic to pause listening; switch **Hands-free** off in the menu to go back to press-to-talk.

Say one short answer at a time. When a **कृपया जाँचें** card is the last message, either tap **सही है ✓** or say a plain **हाँ**. Extra words count as a change, and nothing is confirmed.

1. Say you cook for weddings and parties in Kalyan.
2. Type a fake Aadhaar in the secure box. It never appears in the chat.
3. Confirm the name on the card (tap or **हाँ**).
4. On the portal, type OTP `123456` yourself.
5. Say the business is hers alone. Type a fake PAN (`DEMOX0042Z`) in the secure box. Say the PAN shows the same name (it fills with no card), then confirm the date of birth on the card.
6. Tap **No** for ITR and the right GSTIN answer (no card follows). Say investment was ₹50,000, turnover was ₹3,00,000.
7. Give the enterprise name. Type a mobile starting 6 to 9 in the +91 box (Send stays off until it has 10 digits) and the example email in its box. Tap OBC in the list, **Female**, and **No** for divyang.
8. Give the Kalyan address and say you don't know the PIN. Tap **421301 · Kalyan** from the matches; State and District fill too. Confirm the card with the enterprise name and address. Say yes when it asks if the work happens there: the portal adds it as Unit 1.
9. Say the work started on 15 March 2024.
10. When it offers the passbook photo, tap **Type IFSC** and enter `SBIN0001624`: the bank name fills itself. Type a fake bank account in the secure box.
11. Agree to Services and NIC 56210.
12. Say two women work there and no one else. Confirm the last card: money, dates, NIC and workers.
13. On the portal, press Submit yourself, OK twice, then the final OTP.

Open **What the AI sees** once around the Aadhaar step and hold on `[AADHAAR ✓]`.

Optional: start with `PORTAL_MODE=browser .venv/bin/uvicorn app.main:app --port 3000` (after `.venv/bin/pip install -r requirements-browser.txt && .venv/bin/playwright install --with-deps chromium`) to show the portal running in a browser on the server. The steps are the same; the fills on the portal tab are typed key by key, and Submit, OK and the OTPs are still your own taps on the picture.

Nothing in either take is a government filing. The portal on screen is a practice copy, marked as one.
