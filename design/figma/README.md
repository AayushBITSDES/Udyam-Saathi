# Udyam Saathi UI: Figma spec

Source: Figma file `lIOsFvtP64dh0IkAL0gBX5`, page "User Flow". Frames are iPhone 16/17 Pro, **402 × 874**. All numbers below are Figma px.
Screenshots in this folder are the visual target. Assets are in `web/assets/figma/` (use them as is; don't redraw).

| File | Frame |
|---|---|
| `01-language.png` | Language picker (109:1368) |
| `02-home.png` | Home / empty chat (109:1441) |
| `03-chat-recording.png` | Chat, mic recording (226:32) |
| `04-card-in-chat.png` | Card inside chat (230:141) |

## Tokens

- Font: **Anek Latin** (Google Fonts), weights 400/500/600/700. Devanagari text: **Anek Devanagari**. Language-card labels use the matching Anek family (Gurmukhi, Kannada, Gujarati, Bangla, Telugu, Tamil, Malayalam).
- Blue (primary, assistant bubble, mic idle, headings): `#0066EC`
- Light blue (user bubble, selected card, value tiles): `#E2EDFF`; selected card border `#8DB8FF`
- Header bg `#F9F9F9`, header border `#EAEAEA` (4px)
- Charcoal `#2F2F2F` (card labels), Charcoal-90 `#444444`, Charcoal-80 `#595959`, Charcoal-60 `#828282`, Grey `#CDCDCD` (card borders and glyphs), unselected card bg `#FEFEFE`
- Radius: buttons/cards 8; bubbles 16; bottom bar top corners 16
- Bottom bar shadow: `-2px -1px 6px rgba(0,0,0,0.25)`
- Card shadow: `-0.5px 0 6px rgba(0,0,0,0.05), 1px 2px 3px rgba(0,0,0,0.1)`

## Header (all screens)

- 402 × 120, bg `#F9F9F9`, 4px `#EAEAEA` border (reads as a bottom rule).
- Logo `logo-assignment-ind.svg` 40 × 40 at x 28, y 64.
- "Udyam Saathi" Anek Latin Bold 22, black, x 80, vertically centred on y 84.
- Menu `icon-menu.svg` 32 × 32 at x 338, y 68 (32 from right). Not on the language screen.

## Language picker (first screen)

- Title "Select your language", Bold 24, black, x 32, y 152. Subtitle "Choose your preferred language to continue.", Regular 12, y 192.
- Grid: 2 columns of 160 × 88 cards at x 32 and x 210 (18 gap); rows at y 240, 346, 452, 556, 662.
- Card: radius 8, 1px border. Label SemiBold 16 `#2F2F2F` at 16,16 inside. Big glyph bottom-right (glyph svg 56 × 40, 9px from right, 1px from bottom).
  - Selected: bg `#E2EDFF`, border `#8DB8FF`, blue glyph (English uses `lang-en-Aa.svg`, already blue).
  - Unselected: bg `#FEFEFE`, border `#CDCDCD`, grey glyph.
- Order: English (Aa) | हिंदी (अ) / ಕನ್ನಡ | ગુજરાતી / বাংলা | मराठी / తెలుగు | தமிழ் / ਪੰਜਾਬੀ | മലയാളം. Punjabi and Malayalam glyphs are text in `#CDCDCD` (64 and 70 px), not SVGs.
- Primary button "Proceed in English": 338 × 56 at x 32, 22 from bottom; `#0066EC`, radius 8, text Bold 22 white centred.

## Home (empty chat)

- "Namaste!" Bold 32 `#0066EC`, centred, top at y 208.
- Below it: "Welcome to Udyam Saathi!" plus the next line, Regular 14 black, centred, 342 wide, starting y 256.

## Chat

- Assistant bubble: bg `#0066EC`, white Medium 16 text, padding 8; radius 16 top-left, top-right and bottom-right, **0 bottom-left**; left edge x 32; width 216.
- Owner bubble: bg `#E2EDFF`, black Medium 16; radius 15 top-left, 16 top-right and bottom-left, **0 bottom-right**; right edge 32 from the right; width 216.
- Each bubble shows its time ("9:52 PM") Medium 12, right-aligned at the bottom inside (white on blue, black on light blue).
- Vertical gap between bubbles: 16.

## Bottom bar (home and chat)

- 402 × 210 pinned to the bottom, white, radius 16 on the top corners, bar shadow.
- "Press the microphone to speak", Medium 20 black, centred, 16 from the bar's top.
- Mic: 104 × 104 circle centred, 66 from the bar's top. Idle `mic-idle-blue.svg`, recording `mic-recording-red.svg`.
- Type: `circle-type.svg` 72 × 72 at x 28, 80 from the bar's top, with `icon-keyboard.svg` 32 centred; label "Type" Regular 16 centred under it (top 160).
- Audio: `circle-audio.svg` 72 × 72 at the right (x 298), with `icon-volume-up.svg`; label "Audio".

## Card in chat (style source for every card)

- White, radius 8, card shadow, 338 wide (x 32).
- Title Bold 16/20 `#444`; subtitle Regular 14/18 `#595959`.
- Value tiles: `#E2EDFF`, radius 8, about 150 × 52, two per row with a 5 gap. Label Regular 12/15 `#828282` at 8,8; value SemiBold 12/15 `#0066EC` at 8,27.
- Section heading above a card: "Scheme(s) that fit you:", SemiBold 24 `#0066EC`.

## Secure entry (from the Mobile No. and OTP frames: `05-secure-number.png`, `06-secure-otp.png`)

This is the visual language for the **secure box**: Aadhaar, PAN, OTP and bank account are typed here and never reach the AI. The mobile number is an ordinary chat answer now, so these frames are reused for the secure box, not for a login.

- Full-screen sheet over the chat, same 120px header but with `icon-arrow-back.svg` (40 × 40 at x 32, y 64) instead of the logo, title and menu. Back = cancel.
- Heading Bold 24 black at x 28–32, y 152 (for example "Enter your Aadhaar number" / "अपना आधार नंबर डालिए").
- Input: 342 × 64, white, **2px black border**, radius 8, at y 208. Optional prefix (like "+91") SemiBold 32 `#848282`, then a 48px-tall 2px vertical divider at x 94. Value text Medium 32; placeholder `#848282`.
- Under the input, at y 280: `icon-security.svg` (16 × 16) + "Your data is safe and encrypted." Regular 12 `#848282`. Use the trust line for this app: "Goes straight to the form. The AI never sees it." / "सीधे फ़ॉर्म में जाएगा। AI इसे कभी नहीं देखता।"
- OTP variant: "We have sent a …-digit verification code to:-" Regular 16, with the target in Bold 16 on the next line (at y 152); "Enter OTP" Bold 24 at y 224; one **61 × 64 box per digit** (2px black border, radius 8, 92px apart; use 6 boxes at the same size and spacing scaled to fit 338px); digit Medium 56 `#848282` until typed; "Request OTP Again" Regular 16 right-aligned at y 352.
- Footer note Regular 10 `#848282`, centred at y 776.
- Primary button 338 × 56 at 22 from the bottom: filled `#0066EC` with white Bold 22 ("Send" / "भेजें") for number entry; the OTP frame uses the **outline** variant (white, 2px black border, black Bold 22, "Submit OTP").
