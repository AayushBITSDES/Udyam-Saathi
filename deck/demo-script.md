# Demo script

Two ways to record. Both use Sunita Devi, Sunita Catering, which cooks for weddings and parties in Kalyan, Maharashtra 421301. Proprietary, Services, NIC 56210 (Event catering), 2 female workers, investment ₹50,000, turnover ₹3,00,000. Every ID below is fake. The practice portal OTP is `123456`. The portal copies the real form's layout (Aadhaar first, PAN after the OTP, the rest after PAN validation) and says PRACTICE FORM at the top.

The app opens on a language picker (English, Hindi, Kannada, Gujarati, Bengali, Marathi, Telugu, Tamil, Punjabi, Malayalam), then a Namaste home screen with **Watch the demo**.

---

## A. Scripted Demo — about 2:13, no keys

Press **Watch the demo** on the home screen. Do not type and do not speak. The run is Hindi. Clock starts at that click.

The first two **कृपया जाँचें** cards are tapped for you (**सही है ✓**). Every later card is confirmed by a spoken **हाँ** (or **जी** / **जी, ठीक है** / **हाँ, सही है** / **हाँ, सब सही है**). Aadhaar, PAN, and bank account are filled in the secure box by the script. The portal OTP is typed inside the mock portal. The run stops before Submit: the owner still presses **Submit & Get Final OTP**, presses **OK** on both questions, enters the OTP shown on the portal, and taps **Final Submit**. The declarations come ticked, as on the real form.

| Time | What you see |
|---|---|
| 0:00–0:07 | Greeting, then Sunita says she cooks for weddings and parties in Kalyan. |
| 0:07–0:14 | Aadhaar secure box opens and closes. The chat shows `[AADHAAR ✓]`, not the number. |
| 0:14–0:21 | Name question, then the first card (**Name: Sunita Devi**) is tapped. |
| 0:21–0:25 | Portal opens. The line asks the owner to type the OTP themselves. Demo fills `123456` in the portal; the PAN step appears. |
| 0:25–0:32 | Organisation question, then the PAN secure box. Chat shows `[PAN ✓]`. |
| 0:32–0:42 | Second card (Proprietary, SUNITA DEVI, 12/08/1986) is tapped. PAN fields fill, PAN Validate runs, and the rest of the form appears. |
| 0:42–0:58 | ITR question with **हाँ · नहीं** buttons; the scripted tap on **नहीं** ticks the radio with no card. Same for GST (**नहीं**). Then ₹50,000 investment, ₹3,00,000 turnover. Card confirmed by **जी, ठीक है।** Micro. |
| 0:55–1:12 | Gender buttons; the tap on **महिला** fills it. Enterprise name (Sunita Catering), mobile, `sunita.catering@example.com` on one card confirmed by **हाँ।** OBC and not divyang fill without a card. |
| 1:10–1:22 | Address and PIN 421301. Card confirmed by **जी।** District and DIC THANE are picked from the dropdowns, then the portal types the same address in as Unit 1 (Add Unit, Add Plant). |
| 1:20–1:30 | Both dates 15/03/2024. Card confirmed by **हाँ।** |
| 1:30–1:35 | Bank-account secure box. Chat shows `[BANK ACCOUNT ✓]`. |
| 1:35–1:44 | State Bank of India, IFSC `DEMO0504020`. Card confirmed by **हाँ।** |
| 1:44–1:52 | Services, NIC 56210 Event catering. Card confirmed by **हाँ, सही है।** The portal searches 56210, picks the 2/4/5-digit dropdowns and presses Add Activity. |
| 1:50–1:59 | 0 male, 2 female, 0 other workers. Card confirmed by **हाँ।** |
| 1:59–2:06 | Short summary. Sunita says **हाँ, सब सही है।** |
| 2:06–2:13 | “फ़ॉर्म तैयार है…” The portal comes forward. Recording of the script ends here. (The scripted pauses add up to about 132 s. Waiting for the owner at the portal OTP adds to that.) |

After 2:13, on camera, press **Submit & Get Final OTP**, **OK** twice, enter the OTP the portal shows, and tap **Final Submit**. The sample certificate appears. Caption the clip **Demo mode — no keys needed**. Do not say the speech recognition or the document reading was live. The voice in Demo mode is the browser’s `speechSynthesis`.

---

## B. Live voice

Needs `SARVAM_API_KEY` (the conversation then runs on Token Factory) or both `OPENAI_API_KEY` and `SARVAM_API_KEY`. Reload, pick **English** or **हिंदी**, and do not press Demo. Speak Hinglish naturally: the replies come back in Hinglish whatever you picked, and "Hindi mein bolo" or "English please" switches the language for good. Replies stream in word by word and the voice starts after the first sentence. With hands-free off, tapping the mic while it is talking stops it at once and starts listening.

Hands-free is on by default with a Sarvam key: the first tap opens the mic, then just talk and pause when you're done. Your words appear as you speak. To show barge-in hands-free, start talking while it is answering: the voice stops and it listens. Tap the mic to pause listening; switch **Hands-free** off in the menu to go back to press-to-talk.

Say one short answer at a time. When a **कृपया जाँचें** card is the last message, either tap **सही है ✓** or say a plain **हाँ**. Extra words count as a change, and nothing is confirmed.

1. Say you cook for weddings and parties in Kalyan.
2. Type a fake Aadhaar in the secure box. It never appears in the chat.
3. Confirm the name on the card (tap or **हाँ**).
4. On the portal, type OTP `123456` yourself.
5. Say the business is hers alone. Type a fake PAN (`DEMOX0042Z`) in the secure box. Confirm name and date of birth on the card.
6. Tap **No** for ITR and the right GSTIN answer (no card follows). Say investment was ₹50,000, turnover was ₹3,00,000. Confirm the card.
7. Give the enterprise name. Type a mobile starting 6 to 9 in the +91 box (Send stays off until it has 10 digits) and the example email in its box. Tap OBC in the list, **Female**, and **No** for divyang.
8. Give the Kalyan address and say you don't know the PIN. Tap **421301 · Kalyan** from the matches; State and District fill too. Confirm the address card. Say yes when it asks if the work happens there: the portal adds it as Unit 1.
9. Say the work started on 15 March 2024. Confirm both dates.
10. When it offers the passbook photo, tap **Type IFSC** and enter `SBIN0001624`: the bank name fills itself. Type a fake bank account in the secure box.
11. Agree to Services and NIC 56210. Confirm.
12. Say two women work there and no one else. Confirm.
13. On the portal, press Submit yourself, OK twice, then the final OTP.

Open **What the AI sees** once around the Aadhaar step and hold on `[AADHAAR ✓]`.

Optional: start with `docker compose -f docker-compose.yml -f docker-compose.browser.yml up --build` to show the portal running in a browser on the server. The steps are the same; the fills on the portal tab are typed key by key, and Submit, OK and the OTPs are still your own taps on the picture.

Nothing in either take is a government filing. The portal on screen is a practice copy, marked as one.
