// Slides 7-12 of deck.html, kept here so each source file stays under 500 lines (AGENTS.md).
// A plain script (no fetch) so the deck still opens from file:// and prints to PDF.
// Set LIVE_URL to the hosted prototype and print the PDF again.
const LIVE_URL = "";

document.currentScript.insertAdjacentHTML("beforebegin", `
  <!-- SLIDE 7: PRODUCT WALKTHROUGH -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">1 · Problem and solution: product walkthrough</div>
      <h2>Pick a language, talk, check one card, and watch the form fill</h2>
      <div class="accent-line"></div>
    </div>

    <div class="slide-body">
      <div class="shot-row short">
        <figure class="shot">
          <img src="../docs/screens/01-language-picker.png" alt="Language picker">
          <figcaption>10 languages</figcaption>
        </figure>
        <figure class="shot">
          <img src="../docs/screens/03-readback.png" alt="Read-back card">
          <figcaption>Hear it back, say yes</figcaption>
        </figure>
        <figure class="shot">
          <img src="../docs/screens/04-secure-aadhaar.png" alt="Aadhaar secure box">
          <figcaption>Secure box</figcaption>
        </figure>
        <figure class="shot shot-wide">
          <img src="../docs/screens/06-demo-wide.png" alt="Chat and portal side by side during Demo">
          <figcaption>Chat and practice portal side by side; confirmed values appear in the form as the owner talks.</figcaption>
        </figure>
      </div>

      <div class="card" style="padding: 14px 20px;">
        <ul class="clean" style="font-size: 14px;">
          <li><strong>A session:</strong> the owner picks a language and turns on hands-free. The app asks for name, business type, address, workers, investment and turnover, one question at a time, out loud.</li>
          <li>For Aadhaar, PAN or a bank account it opens the <strong>secure box</strong>: the owner types the number or photographs the card; the AI only learns the box was filled.</li>
          <li>Answers come back on a <strong>कृपया जाँचें</strong> card, read aloud. After a spoken “हाँ” they fill the form on the right. The owner types the OTP and presses Submit.</li>
        </ul>
      </div>
    </div>

    <div class="slide-footer">
      <span>Captures from Demo mode (no API keys). IDs on screen are fake.</span>
      <span>Slide 8 / 13</span>
    </div>
  </section>

  <!-- SLIDE 8: HOW IT WORKS (ARCHITECTURE) -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">3 · What it depends on: how it works</div>
      <h2>One WebSocket session per owner, one container, no database</h2>
      <div class="accent-line"></div>
    </div>

    <div class="slide-body">
      <div class="arch-row">
        <div class="arch-box">
          <h3>1. Phone browser</h3>
          <div class="arch-item"><strong>Voice:</strong> hands-free (streams the mic, hears when the owner stops, can be interrupted) or press to talk. Replies play sentence by sentence.</div>
          <div class="arch-item"><strong>Secure box:</strong> Aadhaar, PAN and bank account typed or photographed, sent straight to the vault.</div>
          <div class="arch-item"><strong>Portal panel:</strong> the practice portal, or a live view of a server-side browser.</div>
        </div>

        <div class="arch-arrow">⇄</div>

        <div class="arch-box mid">
          <h3>2. FastAPI server (<code>/ws</code>)</h3>
          <div class="arch-item"><strong>Session in memory:</strong> history, facts (pending or confirmed) and the vault. Nothing written to disk.</div>
          <div class="arch-item"><strong>Redaction:</strong> vault values are replaced with tokens in everything sent to the AI.</div>
          <div class="arch-item"><strong>Tool loop</strong> (up to 12 rounds): <code>ask_secure</code>, <code>save_field</code>, <code>read_back</code>, <code>fill_portal</code>, <code>find_nic</code>, <code>classify</code>, <code>portal_action</code>. No submit tool.</div>
          <div class="arch-item"><strong>Portal drivers:</strong> practice portal, or Playwright Chromium on the official site (fills boxes only, never clicks).</div>
        </div>

        <div class="arch-arrow">⇄</div>

        <div class="arch-box">
          <h3>3. AI and speech services</h3>
          <div class="arch-item"><strong>Conversation:</strong> OpenAI gpt-6-luna, or GLM-5.3 Flash / DeepSeek V4.1 Flash / Sarvam-105B on Sarvam Token Factory.</div>
          <div class="arch-item"><strong>Speech-to-text:</strong> Sarvam Saaras v4, streaming, Hindi / English / Hinglish.</div>
          <div class="arch-item"><strong>Text-to-speech:</strong> Sarvam Bulbul v4 flash.</div>
          <div class="arch-item"><strong>ID photos:</strong> Sarvam Document Intelligence; the photo is dropped after reading.</div>
        </div>
      </div>

      <div class="banner-note">
        <strong>Runs anywhere Python runs:</strong> <code>uvicorn app.main:app --port 3000</code> serves it on port 3000. With no <code>.env</code> and no keys it still opens, shows “AI key not set”, and the Demo plays a full Hindi registration.
      </div>
    </div>

    <div class="slide-footer">
      <span>Source: SPEC.md (fields, tools, WebSocket messages, hard rules)</span>
      <span>Slide 9 / 13</span>
    </div>
  </section>

  <!-- SLIDE 9: DEPENDENCIES, COST AND RISK -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">3 · What it depends on: cost, risk and fallbacks</div>
      <h2>Every paid service is optional and has a fallback</h2>
      <div class="accent-line"></div>
    </div>

    <div class="slide-body">
      <table class="clean-table dense">
        <thead>
          <tr>
            <th style="width: 17%;">Dependency</th>
            <th style="width: 19%;">List price (Nov 2026)</th>
            <th style="width: 30%;">Cost and availability risk</th>
            <th style="width: 34%;">If it fails or gets costly</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td><strong>Conversation model</strong><br/>OpenAI gpt-6-luna</td>
            <td>$0.10 input, $0.50 output per 1M tokens; cached input $0.01</td>
            <td>US vendor; models get retired and prices change; data leaves India.</td>
            <td>One setting switches to <strong>Sarvam Token Factory</strong>, hosted in India: GLM-5.3 Flash at ₹13.5 / ₹45 per 1M tokens (introductory prices until end of 2026), or any OpenAI-compatible model.</td>
          </tr>
          <tr>
            <td><strong>Speech-to-text</strong><br/>Sarvam Saaras v4</td>
            <td>About ₹30 per hour of audio (₹0.49 a minute)</td>
            <td>Single vendor for Indian-language speech; rate limits at peak.</td>
            <td>Browser speech recognition, then typing in the chat box.</td>
          </tr>
          <tr>
            <td><strong>Text-to-speech</strong><br/>Sarvam Bulbul v4 flash</td>
            <td>About ₹15 to 30 per 10,000 characters</td>
            <td>Same vendor as speech-to-text. The largest cost per session.</td>
            <td>Browser speech synthesis. Every reply is also shown as text.</td>
          </tr>
          <tr>
            <td><strong>ID photo reading</strong><br/>Sarvam Document Intelligence</td>
            <td>About ₹0.5 to 1 per page</td>
            <td>Same vendor; blurry photos fail.</td>
            <td>The owner types the number in the secure box.</td>
          </tr>
          <tr>
            <td><strong>Udyam portal</strong><br/>udyamregistration.gov.in</td>
            <td>Free; no public API</td>
            <td>The form can change without notice; OTP and captcha steps; the site may slow down or block automated browsers.</td>
            <td>Practice portal for demos; fields not found are left for the owner to type; the confirmed values stay on screen as a checked list.</td>
          </tr>
        </tbody>
      </table>

      <div class="banner-navy">
        <strong>Concentration risk:</strong> three of the four paid services come from Sarvam. Each one has a fallback, and every key is optional, so an outage slows the owner down but never locks them out.
      </div>
    </div>

    <div class="slide-footer">
      <span>Prices: sarvam.ai/api-pricing, Sarvam Token Factory docs, OpenAI pricing (third-party listings); ₹94 per US$</span>
      <span>Slide 10 / 13</span>
    </div>
  </section>

  <!-- SLIDE 10: COST -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">3 · What it depends on: cost per registration</div>
      <h2>₹0 for the owner, under ₹30 to run one registration</h2>
      <div class="accent-line"></div>
    </div>

    <div class="slide-body">
      <div class="grid-2">
        <div class="card">
          <h3>Estimated cost of one full registration</h3>
          <table class="clean-table dense" style="margin-top: 8px;">
            <tbody>
              <tr><td>Speech-to-text, ~20 min of audio</td><td style="text-align: right;"><strong>₹10</strong></td></tr>
              <tr><td>Text-to-speech, ~4,000 characters of replies</td><td style="text-align: right;"><strong>₹6 to 12</strong></td></tr>
              <tr><td>Conversation model, ~25 turns with prompt caching</td><td style="text-align: right;"><strong>₹1 to 3</strong></td></tr>
              <tr><td>Two ID photos read</td><td style="text-align: right;"><strong>₹1 to 2</strong></td></tr>
              <tr><td><strong>Total</strong></td><td style="text-align: right;"><strong>≈ ₹18 to 27</strong></td></tr>
            </tbody>
          </table>
          <p class="small-note" style="margin-top: 8px;">Estimated from list prices and the prototype’s message sizes. The pilot will measure it.</p>
        </div>

        <div style="display: flex; flex-direction: column; gap: 16px;">
          <div class="card-green">
            <div class="big-stat" style="color: var(--green);">₹0</div>
            <p class="lead"><strong>Price to the owner, always.</strong> Today they pay ₹800 to 2,500 to a middleman for the same form.</p>
          </div>
          <div class="card-navy">
            <h3>Keeping it cheap for hosts</h3>
            <ul class="clean">
              <li>Prompt caching and low reasoning effort keep the model under ₹3 a session.</li>
              <li>Voice is the main cost, and it falls back to free browser speech.</li>
              <li>No database, so no storage or data-retention bill.</li>
            </ul>
          </div>
        </div>
      </div>
    </div>

    <div class="slide-footer">
      <span>Estimate: 25 turns, 20 min of audio, 4,000 spoken characters, 2 document pages, at Nov 2026 list prices</span>
      <span>Slide 11 / 13</span>
    </div>
  </section>

  <!-- SLIDE 11: GO-TO-MARKET -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">4 · Launch plan: first users and growth</div>
      <h2>Reach owners through people they already trust</h2>
      <div class="accent-line"></div>
      <p class="subtitle">No partnerships are claimed as signed. Never presented as a government product.</p>
    </div>

    <div class="slide-body">
      <div class="grid-3">
        <div class="card-saffron">
          <span class="tag saffron">Days 1 to 30 · Pilot</span>
          <h3 style="margin-top: 10px;">15 vs. 15 in Kalyan and Mumbai suburbs</h3>
          <ul class="clean">
            <li>15 first-time owners use Udyam Saathi; 15 register the usual way.</li>
            <li>Measure completion rate, time to submit, errors, and real cost per registration.</li>
            <li>An NGO partner is being lined up to reach owners.</li>
          </ul>
        </div>

        <div class="card-navy">
          <span class="tag">Channels</span>
          <h3 style="margin-top: 10px;">Hosts who meet owners every day</h3>
          <ul class="clean">
            <li><strong>NGOs and self-help group federations</strong> running livelihood programmes.</li>
            <li><strong>Bank business correspondents and lenders</strong>, who need the owner’s Udyam number before an MSME loan.</li>
            <li>Open source with one-command setup, so any of them can host it.</li>
          </ul>
        </div>

        <div class="card-green">
          <span class="tag green">Who pays</span>
          <h3 style="margin-top: 10px;">The host, at under ₹30 a registration</h3>
          <ul class="clean">
            <li><strong>Lenders:</strong> a registered owner is a borrower ready for priority-sector credit.</li>
            <li><strong>CSR and NGO budgets</strong> for small-business livelihoods.</li>
            <li>The owner pays nothing.</li>
          </ul>
        </div>
      </div>

      <div class="card">
        <h3>After the pilot</h3>
        <div class="grid-3" style="margin-top: 6px;">
          <div>
            <p class="lead"><strong>1. WhatsApp voice notes</strong></p>
            <p class="small-note">The same server, secure box and vault, in the app owners already use.</p>
          </div>
          <div>
            <p class="lead"><strong>2. Voice in all 10 languages</strong></p>
            <p class="small-note">The picker offers 10 languages today; voice is strongest in Hindi, English and Hinglish.</p>
          </div>
          <div>
            <p class="lead"><strong>3. Official site, every step</strong></p>
            <p class="small-note">The official-site mode is tested live on step 1; prove it on every step, still stopping at every button.</p>
          </div>
        </div>
      </div>
    </div>

    <div class="slide-footer">
      <span>Pilot metrics and partner selection are next steps</span>
      <span>Slide 12 / 13</span>
    </div>
  </section>

  <!-- SLIDE 12: TRY IT -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">Try the prototype</div>
      <h2>A working prototype you can open now</h2>
      <div class="accent-line"></div>
    </div>

    <div class="slide-body">
      <div class="grid-2">
        <div class="card">
          <h3>Try it in two minutes</h3>
          <ul class="clean">
            <li>Open the app on a phone, pick a language and press the mic. Speak as the owner would: “मेरा नाम सुनीता है, मैं शादियों का खाना बनाती हूँ.”</li>
            <li>Or press <strong>Demo</strong>: a full Hindi registration plays with made-up details and no keys.</li>
            <li>Turn on <strong>“What the AI sees”</strong> to check that IDs never reach the model.</li>
            <li>The owner types the OTPs and presses Submit; the app never does.</li>
          </ul>
        </div>

        <div class="card-navy" style="display: flex; flex-direction: column; justify-content: space-between;">
          <div>
            <span class="tag saffron">Open source</span>
            ${LIVE_URL ? `<h3 style="margin-top: 12px;">Live prototype</h3>
            <p style="font-size: 18px; font-weight: 700; color: var(--navy); word-break: break-all;">${LIVE_URL}</p>` : ""}
            <h3 style="margin-top: 12px;">Run it yourself</h3>
            <div class="code-mono" style="margin-top: 10px; font-size: 14px;">
              git clone https://github.com/AayushBITSDES/Udyam-Saathi<br/>
              cd Udyam-Saathi &amp;&amp; python -m venv .venv<br/>
              .venv/bin/pip install -r requirements.txt<br/>
              .venv/bin/uvicorn app.main:app --port 3000
            </div>
            <p class="small-note" style="margin-top: 10px;">Opens on <strong>port 3000</strong>. Every key is optional; <code>.env.example</code> lists them all.</p>
          </div>

          <div style="border-top: 1px solid #c5d2ef; padding-top: 14px; margin-top: 14px;">
            <p class="lead"><strong>GitHub repository:</strong></p>
            <p style="font-size: 16.5px; font-weight: 700; color: var(--navy); word-break: break-all;">https://github.com/AayushBITSDES/Udyam-Saathi</p>
          </div>
        </div>
      </div>

      <div class="banner-note">
        <strong>Our ask:</strong> introductions to field NGOs, SHG networks or lenders for the Kalyan pilot, and pull requests for more languages and official-site steps.
      </div>
    </div>

    <div class="slide-footer">
      <span>Udyam Saathi · Open-source voice assistant for small business owners · Free for owners</span>
      <span>Slide 13 / 13</span>
    </div>
  </section>

`);
