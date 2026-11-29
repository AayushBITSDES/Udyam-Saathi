// Slides 7-12 of deck.html, kept here so each source file stays under 500 lines (AGENTS.md).
// A plain script (no fetch) so the deck still opens from file:// and prints to PDF.
document.currentScript.insertAdjacentHTML("beforebegin", `
  <!-- SLIDE 7: DEMO SCREENSHOTS PLACEHOLDERS -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">06 · Product Walkthrough (v1 Demo)</div>
      <h2>Three views in one mobile-first screen — verifiable end to end</h2>
      <div class="accent-line"></div>
    </div>

    <div class="slide-body">
      <div class="grid-3">
        <!-- Placeholder 1 -->
        <div class="mockup-frame">
          <div class="mockup-screen">
            <div class="mockup-topbar">
              <span>[UI PLACEHOLDER 1 · CHAT + SECURE BOX]</span>
              <span>Hindi / EN</span>
            </div>
            <div class="bubble user">“मैं घर से टिफिन सर्विस चलाती हूँ, कल्याण में।”</div>
            <div class="bubble bot">“समझ गई — Services / NIC 56210। कृपया अपना आधार नंबर नीचे सुरक्षित बॉक्स में लिखें।”</div>
            <div class="secure-box-mock">Secure Keypad (Vault only):<br/>Aadhaar: XXXX XXXX 4812 ✓</div>
            <div class="small-note">Progress: Name ✓ · NIC 56210 ✓ · Micro ✓</div>
          </div>
          <p class="small-note"><strong>Caption:</strong> Owner speaks naturally in Hindi/English. Sensitive IDs are entered in the masked secure box (or scanned via OCR) without entering chat history.</p>
        </div>

        <!-- Placeholder 2 -->
        <div class="mockup-frame">
          <div class="mockup-screen">
            <div class="mockup-topbar">
              <span>[UI PLACEHOLDER 2 · “WHAT THE AI SEES”]</span>
              <span>Toggle: ON</span>
            </div>
            <div class="code-mono">
              user_msg: "Mera naam Sunita Devi hai"<br/>
              system_note: "[Owner typed AADHAAR in the secure box ✓]"<br/>
              system_note: "[Owner typed PAN in the secure box ✓]"<br/>
              vault_leak_check: 0 raw IDs sent
            </div>
            <div class="small-note">Owner can tap <strong>“What the AI sees”</strong> at any moment to inspect the exact redacted text sent to the LLM.</div>
          </div>
          <p class="small-note"><strong>Caption:</strong> Live transparency view proves that Aadhaar, PAN, and bank numbers stay inside <code>session.vault</code> and never leave as raw numbers to the AI.</p>
        </div>

        <!-- Placeholder 3 -->
        <div class="mockup-frame">
          <div class="mockup-screen">
            <div class="mockup-topbar">
              <span>[UI PLACEHOLDER 3 · LIVE MOCK PORTAL]</span>
              <span>Tab: Portal</span>
            </div>
            <div style="font-size: 13px; display: flex; flex-direction: column; gap: 5px;">
              <div><strong>Name:</strong> Sunita Devi <span style="color: var(--green);">[confirmed]</span></div>
              <div><strong>Enterprise:</strong> Sunita Tiffin <span style="color: var(--green);">[confirmed]</span></div>
              <div><strong>NIC:</strong> 56210 — Event catering <span style="color: var(--green);">[confirmed]</span></div>
              <div><strong>Class:</strong> Micro (₹50k inv / ₹3L rev)</div>
              <div style="border-top: 1px solid var(--border); padding-top: 6px; margin-top: 4px;">
                <strong>Owner OTP:</strong> [ 1 2 3 4 5 6 ] &nbsp; <span style="background: var(--navy); color: #fff; padding: 2px 8px; border-radius: 4px; font-weight: 700;">Submit</span>
              </div>
            </div>
          </div>
          <p class="small-note"><strong>Caption:</strong> Confirmed fields fill the mock Udyam portal live via <code>postMessage</code>. Demo pauses so the owner types OTP and taps Submit.</p>
        </div>
      </div>
    </div>

    <div class="slide-footer">
      <span>Replace placeholder wireframes with live app captures if needed; all key demo steps remain text-readable</span>
      <span>Slide 7 / 12</span>
    </div>
  </section>

  <!-- SLIDE 8: HOW IT WORKS (ARCHITECTURE) -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">07 · How It Works</div>
      <h2>Simple, stateless architecture — one WebSocket session, zero database</h2>
      <div class="accent-line"></div>
    </div>

    <div class="slide-body">
      <div class="arch-row">
        <div class="arch-box">
          <h3>1. Client (Browser / Mobile Web)</h3>
          <div class="arch-item"><strong>Chat UI (<code>web/index.html</code>):</strong> Mic recording, text input, photo upload, audio playback.</div>
          <div class="arch-item"><strong>Secure Box:</strong> Direct Aadhaar, PAN &amp; bank input directly to vault.</div>
          <div class="arch-item"><strong>“What the AI sees” toggle:</strong> Renders live <code>ai_view</code> frames.</div>
          <div class="arch-item"><strong>Mock Udyam Portal (<code>iframe</code>):</strong> Receives <code>postMessage</code> field fills; owner enters OTP &amp; clicks Submit.</div>
        </div>

        <div class="arch-arrow">⇄</div>

        <div class="arch-box mid">
          <h3>2. FastAPI Backend (<code>/ws</code>)</h3>
          <div class="arch-item"><strong><code>redact.py</code>:</strong> Masks Aadhaar/PAN/bank numbers in every user transcript before AI sees it.</div>
          <div class="arch-item"><strong><code>session.py</code> (In-Memory):</strong> Holds <code>history</code>, <code>facts</code> (pending vs. confirmed), and <code>vault</code> (no DB).</div>
          <div class="arch-item"><strong><code>agent.py</code> + <code>tools.py</code>:</strong> Tool loop (max 12 rounds): <code>ask_secure</code>, <code>save_field</code>, <code>read_back</code>, <code>confirm_fields</code>, <code>fill_portal</code>, <code>find_nic</code> (40 activities), <code>classify</code>, <code>portal_action</code>.</div>
          <div class="arch-item"><strong><code>demo.py</code>:</strong> Scripted Hindi run emitting identical WS events with zero keys.</div>
        </div>

        <div class="arch-arrow">⇄</div>

        <div class="arch-box">
          <h3>3. AI, Speech &amp; OCR Services</h3>
          <div class="arch-item"><strong>Reasoning LLM:</strong> OpenAI GPT-6.2 Sol (Responses API + tool calls, low reasoning effort).</div>
          <div class="arch-item"><strong>Speech-to-Text:</strong> Sarvam Saaras v3 (Hindi / English / Hinglish).</div>
          <div class="arch-item"><strong>Text-to-Speech:</strong> Sarvam Bulbul v3 (natural Hindi/English read-back).</div>
          <div class="arch-item"><strong>Document OCR:</strong> Sarvam Document Intelligence (IDs → vault; photo dropped).</div>
        </div>
      </div>

      <div class="banner-note">
        <strong>Deployment simplicity:</strong> Runs in one container on port 3000 with <code>docker compose up</code>. Starts cleanly with no <code>.env</code> file or API keys (Demo mode + Web Speech fallback ready out of the box).
      </div>
    </div>

    <div class="slide-footer">
      <span>Source: SPEC.md system layout &amp; WebSocket protocol</span>
      <span>Slide 8 / 12</span>
    </div>
  </section>

  <!-- SLIDE 9: DEPENDENCIES & FALLBACKS -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">08 · What It Depends On &amp; Fallbacks</div>
      <h2>Every external dependency has a graceful fallback if it gets costly or stops</h2>
      <div class="accent-line"></div>
    </div>

    <div class="slide-body">
      <table class="clean-table">
        <thead>
          <tr>
            <th style="width: 24%;">Component</th>
            <th style="width: 26%;">What v1 Uses</th>
            <th style="width: 50%;">Fallback if It Gets Costly or Stops Working</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td><strong>Reasoning &amp; Tool-Calling LLM</strong></td>
            <td>OpenAI GPT-6.2 Sol<br/><span class="small-note">(via <code>OPENAI_MODEL</code>)</span></td>
            <td>Swap to <strong>any OpenAI-compatible model</strong> via one environment variable (including <strong>Sarvam-105B</strong> or open-weight models), plus built-in <strong>Demo mode</strong> with no keys.</td>
          </tr>
          <tr>
            <td><strong>Voice STT &amp; TTS</strong></td>
            <td>Sarvam Saaras v3 (STT) &amp; Bulbul v3 (TTS)</td>
            <td>Automatic fallback to the <strong>browser Web Speech API</strong> (<code>speechSynthesis</code> / speech recognition) and <strong>typing</strong> in the chat box.</td>
          </tr>
          <tr>
            <td><strong>Document Photo OCR</strong></td>
            <td>Sarvam Document Intelligence</td>
            <td>Falls back cleanly to <strong>typing directly on the secure keypad</strong> (Aadhaar, PAN, and bank numbers still go straight to <code>session.vault</code>).</td>
          </tr>
          <tr>
            <td><strong>Target Udyam Portal</strong></td>
            <td>ASP.NET portal (no public API) — v1 uses a <strong>mock portal</strong></td>
            <td>Next step: browser automation of the real portal that <strong>still stops before Submit</strong>. If the portal changes and form-filling breaks, conversation and read-back still produce a <strong>checked list of values</strong> the owner can copy in.</td>
          </tr>
        </tbody>
      </table>

      <div class="banner-navy">
        <strong>Resilience principle:</strong> No single vendor outage traps the business owner — voice degrades to browser speech/text, OCR degrades to the secure keypad, and form-filling degrades to a verified checklist.
      </div>
    </div>

    <div class="slide-footer">
      <span>All API keys are optional in .env; app boots and runs Demo mode on port 3000 with zero keys</span>
      <span>Slide 9 / 12</span>
    </div>
  </section>

  <!-- SLIDE 10: COST -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">09 · Unit Cost &amp; Economics</div>
      <h2>₹0 for the business owner — ~₹10 estimated LLM cost per registration</h2>
      <div class="accent-line"></div>
    </div>

    <div class="slide-body">
      <div class="grid-3">
        <div class="card-green">
          <div class="big-stat" style="color: var(--green);">₹0</div>
          <h3>Price to the applicant</h3>
          <p class="lead"><strong>Never charge the business owner.</strong> Compared against ₹800–2,500 paid today to human agents or cyber cafés.</p>
        </div>

        <div class="card-navy">
          <div class="big-stat">~₹10</div>
          <h3>Estimated LLM cost / run</h3>
          <p class="lead">~20 turns per registration at <strong>low reasoning effort</strong> with <strong>prompt caching</strong> (estimated from token counts at list prices).</p>
        </div>

        <div class="card-saffron">
          <div class="big-stat saffron">+ Speech</div>
          <h3>Sarvam STT / TTS / OCR</h3>
          <p class="lead">Sarvam voice and document OCR costs sit on top — <strong>to be measured directly in our pilot</strong> alongside real token counts.</p>
        </div>
      </div>

      <div class="card">
        <h3>How we keep operating costs predictable for NGOs &amp; community hosts</h3>
        <ul class="clean">
          <li><strong>Prompt caching + low reasoning effort:</strong> System prompt and Udyam domain skill stay cached across the ~20 turns of a session.</li>
          <li><strong>Model portability:</strong> One env var switches to lower-cost OpenAI-compatible models (e.g., Sarvam-105B or self-hosted open models) whenever needed.</li>
          <li><strong>Zero storage overhead:</strong> In-memory WebSocket sessions require no database infrastructure or long-term PII compliance storage.</li>
        </ul>
      </div>
    </div>

    <div class="slide-footer">
      <span>LLM figure is a list-price token estimate (~20 turns); actual LLM + Sarvam cost will be measured in the 30-day pilot</span>
      <span>Slide 10 / 12</span>
    </div>
  </section>

  <!-- SLIDE 11: LAUNCH PLAN -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">10 · Launch Plan</div>
      <h2>Prove completion in 30 days, distribute open-source, grow via WhatsApp</h2>
      <div class="accent-line"></div>
      <p class="subtitle">Concrete, grounded rollout — no signed partnerships claimed, never sold as a government product, never charging owners.</p>
    </div>

    <div class="slide-body">
      <div class="grid-2">
        <div class="card-saffron">
          <span class="tag saffron">Days 1–30 · Controlled Field Pilot</span>
          <h3 style="margin-top: 10px;">15 vs. 15 comparison in Kalyan / Mumbai suburbs</h3>
          <ul class="clean">
            <li><strong>15 guided sessions</strong> with real first-time owners (Hindi/Marathi speakers) using Udyam Saathi vs. <strong>15 doing it the usual way</strong>.</li>
            <li>Measure <strong>completion rate, time-to-ready, error rate</strong>, and actual LLM + Sarvam unit costs.</li>
            <li>An <strong>NGO pilot partner is being lined up</strong> to help reach first-time micro owners.</li>
          </ul>
        </div>

        <div class="card-navy">
          <span class="tag">Open-Source Distribution</span>
          <h3 style="margin-top: 10px;">Free for ecosystem multipliers to self-host</h3>
          <ul class="clean">
            <li>Published open-source on <strong>GitHub</strong> so <strong>NGOs, self-help groups (SHGs), banks’ business correspondents, and WhatsApp bots</strong> can run it free.</li>
            <li>One-command setup (<code>docker compose up</code>) lets community organizations deploy without custom engineering.</li>
          </ul>
        </div>
      </div>

      <div class="card">
        <h3>Post-pilot expansion sequence</h3>
        <div class="grid-3" style="margin-top: 6px;">
          <div>
            <p class="lead"><strong>1. WhatsApp voice-note channel</strong></p>
            <p class="small-note">Same FastAPI backend, redaction, and vault rules — meeting owners in the app already on their phone.</p>
          </div>
          <div>
            <p class="lead"><strong>2. More Indian languages</strong></p>
            <p class="small-note">Expand to languages Sarvam already supports: Marathi, Tamil, Kannada, Bengali, and beyond.</p>
          </div>
          <div>
            <p class="lead"><strong>3. Real-portal browser automation</strong></p>
            <p class="small-note">Automate filling the live ASP.NET portal while still stopping strictly before OTP &amp; Submit.</p>
          </div>
        </div>
      </div>
    </div>

    <div class="slide-footer">
      <span>Pilot metrics &amp; partner selection are active next steps; no external partnerships are claimed as signed</span>
      <span>Slide 11 / 12</span>
    </div>
  </section>

  <!-- SLIDE 12: WHAT'S NEXT / ASK -->
  <section class="slide">
    <div class="slide-header">
      <div class="eyebrow">11 · What’s Next &amp; Try It</div>
      <h2>Finish the form, keep the owner in control, and ship it in the open</h2>
      <div class="accent-line"></div>
    </div>

    <div class="slide-body">
      <div class="grid-2">
        <div class="card">
          <h3>Immediate next milestones</h3>
          <ul class="clean">
            <li>Run the <strong>30-person Kalyan / Mumbai suburbs pilot</strong> (15 guided vs. 15 usual) and publish real completion, timing, and Sarvam + LLM cost numbers.</li>
            <li>Ship the <strong>WhatsApp voice-note interface</strong> on the same FastAPI + vault backend.</li>
            <li>Build <strong>real Udyam portal browser automation</strong> that preserves our core rule: always stop before OTP &amp; Submit.</li>
            <li>Add <strong>Marathi, Tamil, Kannada, and Bengali</strong> voice flows using existing Sarvam language support.</li>
          </ul>
        </div>

        <div class="card-navy" style="display: flex; flex-direction: column; justify-content: space-between;">
          <div>
            <span class="tag saffron">Try It Now · Open Source</span>
            <h3 style="margin-top: 12px;">Run Udyam Saathi locally</h3>
            <div class="code-mono" style="margin-top: 10px; font-size: 14px;">
              git clone https://github.com/AayushBITSDES/Udyam-Saathi<br/>
              cd Udyam-Saathi &amp;&amp; docker compose up
            </div>
            <p class="small-note" style="margin-top: 10px;">Opens on <strong>port 3000</strong>. Works with zero API keys via the built-in Hindi Demo mode.</p>
          </div>

          <div style="border-top: 1px solid #c5d2ef; padding-top: 14px; margin-top: 14px;">
            <p class="lead"><strong>GitHub repository:</strong></p>
            <p style="font-size: 16.5px; font-weight: 700; color: var(--navy); word-break: break-all;">https://github.com/AayushBITSDES/Udyam-Saathi</p>
          </div>
        </div>
      </div>

      <div class="banner-note">
        <strong>Our ask:</strong> Try the live Demo mode, connect us with field NGOs or SHG networks for the 30-day Kalyan/Mumbai pilot, and contribute language &amp; portal-automation PRs on GitHub.
      </div>
    </div>

    <div class="slide-footer">
      <span>Udyam Saathi · Open-source voice assistant for small business owners · Free for applicants</span>
      <span>Slide 12 / 12</span>
    </div>
  </section>

`);
