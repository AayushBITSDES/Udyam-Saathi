/* Owner input outside the chat: the secure sheet, checked input boxes, and tap answers. */

/* Full-screen secure entry sheet (05-secure-number.png). Aadhaar, PAN and bank account go to the server's
   vault. In browser mode the OTPs are typed here too: they go straight to the form, never to the AI. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  // Titles, hints and errors are the i18n keys `${i18n}Title`, `${i18n}Hint` and `${i18n}Err`.
  const SECURE_META = {
    aadhaar: {
      i18n: "aadhaar", placeholder: "2345 6789 1234", inputMode: "numeric", maxLength: 12,
      uppercase: false, long: false, regex: /^\d{12}$/
    },
    pan: {
      i18n: "pan", placeholder: "ABCDE1234F", inputMode: "text", maxLength: 10,
      uppercase: true, long: false, regex: /^[A-Z]{5}[0-9]{4}[A-Z]$/
    },
    bank_account: {
      i18n: "bank", placeholder: "123456789012", inputMode: "numeric", maxLength: 18,
      uppercase: false, long: true, regex: /^\d{9,18}$/
    },
    otp: {
      i18n: "otp", placeholder: "123456", inputMode: "numeric", maxLength: 6,
      uppercase: false, long: false, regex: /^\d{6}$/
    }
  };

  function openSecureSheet(kind, promptText) {
    const meta = SECURE_META[kind];
    if (!meta) return;

    if (state.currentInput && U.inputSheet) U.inputSheet.restore();
    U.recorder.cancelRecording();
    state.currentSecureKind = kind;
    el.secureTitle.textContent = U.tr(`${meta.i18n}Title`);
    el.secureHint.textContent = U.tr(`${meta.i18n}Hint`);
    el.btnSecureSubmit.textContent = U.tr("secureSend");
    el.secureInputBox.hidden = false;
    el.securePrefix.hidden = true;
    el.secureDivider.hidden = true;

    el.securePrompt.textContent = promptText || "";
    el.secureInput.value = "";
    el.secureInput.placeholder = meta.placeholder;
    // No maxlength: it would cut a pasted "2345 6789 1234" before the spaces are stripped. onSecureInput trims.
    el.secureInput.removeAttribute("maxlength");
    el.secureInput.inputMode = meta.inputMode;
    el.secureInput.classList.toggle("uppercase", meta.uppercase);
    el.secureInput.classList.toggle("is-long", Boolean(meta.long));
    if (meta.inputMode === "numeric") {
      el.secureInput.setAttribute("pattern", "[0-9]*");
    } else {
      el.secureInput.removeAttribute("pattern");
    }

    el.secureError.hidden = true;
    el.secureError.textContent = "";
    const photo = Boolean(state.config.sarvam && PHOTO_OF[kind]);
    el.securePhoto.hidden = !photo;
    if (photo) U.docs.mountCapture(el.securePhotoSlot, PHOTO_OF[kind]);
    el.secureSheet.hidden = false;
    // Pause server-side hands-free STT only while the secure box is actually open on screen.
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "secure_open" }));
    }
    setTimeout(() => el.secureInput.focus(), 50);
  }

  // Inline buttons under the assistant's reply so the full-screen box never hijacks the chat
  // while the owner still has a question; tapping opens the secure box (and pauses the mic).
  function markOfferedAnswered(kind) {
    if (!el.transcript) return;
    el.transcript.querySelectorAll(`.secure-offer-row[data-secure-kind="${CSS.escape(String(kind))}"]`).forEach((row) => {
      row.classList.add("is-answered");
      row.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    });
  }

  function offer(kind, promptText) {
    const meta = SECURE_META[kind];
    if (!meta || !el.transcript) return;
    if (U.choices) U.choices.closeAll();
    const row = document.createElement("div");
    row.className = "msg-row assistant choice-row secure-offer-row";
    row.dataset.secureKind = kind;
    const wrap = document.createElement("div");
    wrap.className = "choice-wrap";
    wrap.setAttribute("role", "group");
    wrap.setAttribute("aria-label", promptText || U.tr(`${meta.i18n}Title`));

    const openBtn = document.createElement("button");
    openBtn.type = "button";
    openBtn.className = "choice-btn choice-open";
    openBtn.textContent = `🔒 ${U.tr(`${meta.i18n}Title`)}`;
    openBtn.addEventListener("click", () => openSecureSheet(kind, promptText));
    wrap.appendChild(openBtn);

    if (state.config.sarvam && PHOTO_OF[kind]) {
      const photoKind = PHOTO_OF[kind];
      const photoBtn = document.createElement("button");
      photoBtn.type = "button";
      photoBtn.className = "choice-btn";
      photoBtn.textContent = `📷 ${U.tr(`${photoKind}Photo`)}`;
      photoBtn.addEventListener("click", () => U.docs.pickFor(photoKind));
      wrap.appendChild(photoBtn);
    }

    row.appendChild(wrap);
    el.transcript.appendChild(row);
    el.transcript.scrollTop = el.transcript.scrollHeight;
  }

  // The document that holds each secure number. The photo is read on the server; the number in it goes
  // straight to the vault and comes back as a masked card for the owner to check.
  const PHOTO_OF = { aadhaar: "aadhaar", pan: "pan", bank_account: "passbook" };

  function closeSecureSheet() {
    // Tell the server the box is gone, so hands-free listening can resume.
    if (state.currentSecureKind && state.ws &&
        state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "secure_cancel" }));
    }
    el.secureSheet.hidden = true;
    el.secureInput.value = "";
    el.secureError.hidden = true;
    el.secureError.textContent = "";
    state.currentSecureKind = null;
    if (state.currentInput && U.inputSheet) U.inputSheet.restore();
  }

  function handleSecureSubmit(e) {
    e.preventDefault();
    if (state.currentInput && U.inputSheet) {
      U.inputSheet.submit(e);
      return;
    }
    const kind = state.currentSecureKind;
    const meta = SECURE_META[kind];
    if (!meta) return;

    let val = el.secureInput.value.replace(/\s+/g, "");
    if (meta.uppercase) {
      val = val.toUpperCase();
    }

    if (!meta.regex.test(val)) {
      el.secureError.textContent = U.tr(`${meta.i18n}Err`);
      el.secureError.hidden = false;
      el.secureInput.focus();
      return;
    }

    // Never log secure values. The OTP goes to the form's own box, never to the AI.
    const sent = kind === "otp"
      ? U.ws.send({ type: "portal_input", kind: "otp", box: state.otpBox || "aadhaar", value: val })
      : U.ws.send({ type: "secure_value", kind, value: val });
    val = "";
    el.secureInput.value = "";
    if (sent) {
      markOfferedAnswered(kind);
      closeSecureSheet();
    }
  }

  function onSecureInput() {
    if (state.currentInput && U.inputSheet) {
      U.inputSheet.onInput();
      return;
    }
    const max = (SECURE_META[state.currentSecureKind] || {}).maxLength || 18;
    // Digits in any script ("१२३४") count, as on the server (app/session.py normalize_secret).
    const typed = U.inputSheet ? U.inputSheet.asciiDigits(el.secureInput.value) : el.secureInput.value;
    if (state.currentSecureKind === "pan") {
      el.secureInput.value = typed.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, max);
    } else {
      el.secureInput.value = typed.replace(/\D/g, "").slice(0, max);
    }
    el.secureError.hidden = true;
  }

  // Browser mode: the form sent an OTP, so the owner types it here instead of in the form window.
  function openOtpSheet(box) {
    state.otpBox = box === "final" ? "final" : "aadhaar";
    openSecureSheet("otp", "");
  }

  function closeOtpSheet() {
    if (state.currentSecureKind === "otp") closeSecureSheet();
  }

  U.secure = { offer, markOfferedAnswered, openSecureSheet, closeSecureSheet, handleSecureSubmit, onSecureInput, openOtpSheet, closeOtpSheet };
})();

/* Checked input boxes (mobile with +91, PIN, email, typed IFSC) in the secure sheet's layout.
   Unlike the secure box, these values go to the AI as normal chat; the trust line says so. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  // A decimal digit in any script reads as 0-9, as on the server: Unicode keeps each script's 0-9 together
  // and in order, so a digit's value is how far it sits into its block of ten.
  function asciiDigits(text) {
    return text.replace(/\p{Nd}/gu, (ch) => {
      let code = ch.codePointAt(0);
      const start = code;
      while (/\p{Nd}/u.test(String.fromCodePoint(code - 1))) code -= 1;
      return String((start - code) % 10);
    });
  }

  // The server's rule (app/numbers.py mobile_digits): "+91 98765 43210", "91 98765 43210" and "0 98765 43210"
  // give 9876543210, but a 91 or 0 run into the number ("919876543210") does not, since it could be an Aadhaar
  // or bank account typed here by mistake. The box sends what was typed, so the server can tell the two apart.
  function mobileDigits(value) {
    const text = asciiDigits(value.trim());
    if (!/^\(?\+?[0-9 ().-]+$/.test(text)) return null;
    const groups = text.match(/[0-9]+/g) || [];
    let digits = groups.join("");
    if (text.replace(/^\(/, "").startsWith("+")) {
      if (!(digits.length === 12 && digits.startsWith("91"))) return null;
      digits = digits.slice(2);
    } else if (groups.length > 1 && (groups[0] === "91" || groups[0] === "0") && digits.length === groups[0].length + 10) {
      digits = digits.slice(groups[0].length);
    }
    return /^[6-9][0-9]{9}$/.test(digits) ? digits : null;
  }

  const KINDS = {
    mobile: { key: "mobile", placeholder: "98765 43210", mode: "numeric", max: 20, prefix: "+91",
      clean: (v) => v.replace(/[^\p{Nd} ()+.-]/gu, "").slice(0, 20), ok: (v) => mobileDigits(v) !== null },
    pin: { key: "pin", placeholder: "421301", mode: "numeric", max: 6,
      clean: (v) => asciiDigits(v).replace(/\D/g, "").slice(0, 6), ok: (v) => /^[1-9]\d{5}$/.test(v) },
    email: { key: "email", placeholder: "name@gmail.com", mode: "email", max: 120,
      clean: (v) => v.replace(/\s+/g, "").slice(0, 120), ok: (v) => /^[^\s@]+@([^\s@.]+\.)+[^\s@.]{2,}$/.test(v) },
    ifsc: { key: "ifsc", placeholder: "SBIN0001624", mode: "text", max: 11, upper: true,
      clean: (v) => v.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 11), ok: (v) => /^[A-Z]{4}0[A-Z0-9]{6}$/.test(v) }
  };

  function meta() {
    return state.currentInput ? KINDS[state.currentInput.kind === "ifsc" ? "ifsc" : state.currentInput.name] : null;
  }

  function open(box, error) {
    const m = KINDS[box.kind === "ifsc" ? "ifsc" : box.name];
    if (!m) return;
    U.secure.closeSecureSheet();
    state.currentInput = box;
    el.secureSheet.classList.add("is-open-input");
    el.securePhoto.hidden = true;
    el.secureTitle.textContent = U.tr(`${m.key}Title`);
    el.secureHint.textContent = U.tr(`${m.key}Hint`);
    el.securePrompt.textContent = box.prompt || "";
    el.btnSecureSubmit.textContent = U.tr("send");
    el.btnSecureSubmit.classList.remove("is-outline");
    el.secureInputBox.hidden = false;
    el.securePrefix.textContent = m.prefix || "";
    el.securePrefix.hidden = !m.prefix;
    el.secureDivider.hidden = !m.prefix;
    const trust = document.getElementById("secure-trust-text");
    if (trust) trust.textContent = U.tr("inputTrust");

    const input = el.secureInput;
    input.value = "";
    input.placeholder = m.placeholder;
    input.removeAttribute("maxlength"); // Each kind's clean() trims, after removing spaces and +91.
    input.inputMode = m.mode;
    input.type = m.mode === "email" ? "email" : "text";
    input.classList.toggle("uppercase", Boolean(m.upper));
    input.classList.remove("is-long");
    if (m.mode === "numeric") input.setAttribute("pattern", "[0-9]*");
    else input.removeAttribute("pattern");
    el.secureError.textContent = error || "";
    el.secureError.hidden = !error;
    el.btnSecureSubmit.disabled = true;
    el.secureSheet.hidden = false;
    setTimeout(() => input.focus(), 50);
  }

  // Called by closeSecureSheet: puts the secure layout back the way the secure box expects it.
  function restore() {
    state.currentInput = null;
    el.secureSheet.classList.remove("is-open-input");
    el.secureInput.type = "text";
    el.btnSecureSubmit.disabled = false;
    const trust = document.getElementById("secure-trust-text");
    if (trust) trust.textContent = U.tr("secureTrust");
  }

  function onInput() {
    const m = meta();
    if (!m) return;
    const value = el.secureInput.value = m.clean(el.secureInput.value);
    // The Send button wakes up only once the value has the right shape (mobile: 10 digits from 6 to 9).
    const ok = m.ok(value);
    el.btnSecureSubmit.disabled = !ok;
    // A mobile run together with 91 or 0 in front ("919876543210") is refused on purpose: it could be an
    // Aadhaar or bank account. Say what the box wants rather than leave Send grey with no reason.
    const digits = asciiDigits(value).replace(/\D/g, "");
    const runTogether = m.key === "mobile" && !ok
      && (digits.length > 12 || (digits.length > 10 && !/[^\p{Nd}]/u.test(value)));
    el.secureError.textContent = runTogether ? U.tr("mobileErr") : "";
    el.secureError.hidden = !runTogether;
  }

  function submit(e) {
    if (e) e.preventDefault();
    const box = state.currentInput;
    const m = meta();
    if (!box || !m) return;
    const value = m.clean(el.secureInput.value).trim();
    if (!m.ok(value)) {
      el.secureError.textContent = U.tr(`${m.key}Err`);
      el.secureError.hidden = false;
      el.secureInput.focus();
      return;
    }
    U.speech.stop();
    if (U.ws.send({ type: "input_value", box: box.id, value })) {
      if (U.choices) U.choices.answered(box.id);
      U.secure.closeSecureSheet();
    }
  }

  // The server refused the value (input_error): show the kind's message in the sheet again.
  function refused(box) {
    const m = KINDS[box.kind === "ifsc" ? "ifsc" : box.name];
    if (m) open(box, U.tr(`${m.key}Err`));
  }

  function isOpenFor(id) {
    return Boolean(state.currentInput && state.currentInput.id === id && !el.secureSheet.hidden);
  }

  U.inputSheet = { asciiDigits, open, restore, onInput, submit, refused, isOpenFor, kinds: KINDS };
})();

/* Answers under the assistant's question (input_box): WhatsApp-style reply buttons for up to three
   options, an inline vertical list card for four or more (with a filter box for long lists), IFSC as
   passbook photo or typed, a document photo button, and a chip that reopens the mobile/PIN/email box.
   A tap is the owner's answer and confirmation. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  const MAX_BUTTONS = 3;
  const FILTER_AFTER = 12;
  const OPTION_KEYS = { Yes: "optYes", No: "optNo", Male: "optMale", Female: "optFemale", Others: "optOthers", Exempted: "optExempted" };
  const FILTER_TEXT = {
    en: "Type to filter…",
    hi: "खोजने के लिए लिखें…",
    gu: "શોધવા માટે લખો…",
    bn: "খুঁজতে লিখুন…",
    mr: "शोधण्यासाठी लिहा…",
    pa: "ਲੱਭਣ ਲਈ ਲਿਖੋ…",
    kn: "ಹುಡುಕಲು ಟೈಪ್ ಮಾಡಿ…",
    te: "వెతకడానికి టైప్ చేయండి…",
    ta: "தேட தட்டச்சு செய்யவும்…",
    ml: "തിരയാൻ ടൈപ്പ് ചെയ്യുക…"
  };
  const NO_MATCH_TEXT = {
    en: "No matching options",
    hi: "कोई विकल्प नहीं मिला",
    gu: "કોઈ વિકલ્પ મળ્યો નથી",
    bn: "কোনো বিকল্প মেলেনি",
    mr: "कोणताही पर्याय सापडला नाही",
    pa: "ਕੋਈ ਵਿਕਲਪ ਨਹੀਂ ਮਿਲਿਆ",
    kn: "ಯಾವುದೇ ಆಯ್ಕೆ ಕಂಡುಬಂದಿಲ್ಲ",
    te: "సరిపోయే ఎంపిక లేదు",
    ta: "பொருந்தும் விருப்பம் இல்லை",
    ml: "പൊരുത്തപ്പെടുന്ന ഓപ്ഷനുകളൊന്നുമില്ല"
  };

  function localStr(table, lang) {
    const code = U.i18n ? U.i18n.normalize(lang || state.lang) : "en";
    return table[code] || table.en;
  }

  // Buttons speak the reply's language, like the read-back card; the value sent stays the form's English.
  function optionLabel(option, lang) {
    const key = option.label === option.value ? OPTION_KEYS[option.value] : null;
    return key ? U.i18n.t(key, lang || state.lang) : option.label;
  }

  function widget(id) {
    return el.transcript ? el.transcript.querySelector(`.choice-row[data-box="${CSS.escape(String(id))}"]`) : null;
  }

  function button(text, className, onClick) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = className;
    btn.textContent = text;
    btn.addEventListener("click", onClick);
    return btn;
  }

  function buildChoiceList(box, options, wrap) {
    wrap.classList.add("is-list");
    const card = document.createElement("div");
    card.className = "choice-card";

    const items = [];
    let emptyNote = null;

    if (options.length > FILTER_AFTER) {
      const filterWrap = document.createElement("div");
      filterWrap.className = "choice-filter-wrap";
      const search = document.createElement("input");
      search.type = "search";
      search.className = "choice-filter";
      search.autocomplete = "off";
      search.spellcheck = false;
      const placeholder = localStr(FILTER_TEXT, box.lang);
      search.placeholder = placeholder;
      search.setAttribute("aria-label", placeholder);
      filterWrap.appendChild(search);
      card.appendChild(filterWrap);

      emptyNote = document.createElement("p");
      emptyNote.className = "choice-empty";
      emptyNote.textContent = localStr(NO_MATCH_TEXT, box.lang);
      emptyNote.hidden = true;

      search.addEventListener("input", () => {
        const q = search.value.trim().toLowerCase();
        let visible = 0;
        items.forEach(({ btn, label, value }) => {
          const match = !q || label.toLowerCase().includes(q) || value.toLowerCase().includes(q);
          btn.hidden = !match;
          if (match) visible += 1;
        });
        emptyNote.hidden = visible > 0;
      });
    }

    const stack = document.createElement("div");
    stack.className = "choice-stack";
    options.forEach((option) => {
      const label = optionLabel(option, box.lang);
      const btn = button(label, "choice-btn choice-item", () => answer(box, option.value, btn));
      btn.dataset.value = option.value;
      items.push({ btn, label, value: String(option.value || "") });
      stack.appendChild(btn);
    });
    card.appendChild(stack);
    if (emptyNote) card.appendChild(emptyNote);
    wrap.appendChild(card);
  }

  function show(box) {
    if (!box || !box.id || !el.transcript) return;
    closeAll();
    state.inputBox = box;
    const row = document.createElement("div");
    row.className = "msg-row assistant choice-row";
    row.dataset.box = box.id;
    const wrap = document.createElement("div");
    wrap.className = "choice-wrap";
    wrap.setAttribute("role", "group");
    wrap.setAttribute("aria-label", box.prompt || "");
    const options = Array.isArray(box.options) ? box.options : [];

    if (box.kind === "choice" && options.length <= MAX_BUTTONS) {
      options.forEach((option) => {
        const btn = button(optionLabel(option, box.lang), "choice-btn", () => answer(box, option.value, btn));
        btn.dataset.value = option.value;
        wrap.appendChild(btn);
      });
    } else if (box.kind === "choice") {
      buildChoiceList(box, options, wrap);
    } else if (box.kind === "photo") {
      // The model asked for a photo of one document (ask_photo); the server reads it.
      row.classList.add("has-capture");
      wrap.appendChild(U.docs.captureCard(box.name));
    } else if (box.kind === "ifsc") {
      wrap.appendChild(button(`📷 ${U.tr("passbookPhoto")}`, "choice-btn", () => U.docs.pickFor("passbook")));
      wrap.appendChild(button(`⌨ ${U.tr("typeIfsc")}`, "choice-btn", () => U.inputSheet.open(box)));
    } else {
      wrap.appendChild(button(`⌨ ${U.tr(`${box.kind}Title`) || U.tr("typeIt")}`, "choice-btn choice-open",
        () => U.inputSheet.open(box)));
    }
    row.appendChild(wrap);
    el.transcript.appendChild(row);
    const prev = row.previousElementSibling;
    if (box.kind === "choice" && options.length > MAX_BUTTONS && prev &&
        row.offsetHeight + prev.offsetHeight > el.transcript.clientHeight - 24) {
      el.transcript.scrollTop = Math.max(0, prev.offsetTop - el.transcript.offsetTop - 12);
    } else {
      el.transcript.scrollTop = el.transcript.scrollHeight;
    }
  }

  function answer(box, value, btn) {
    if (!state.inputBox || state.inputBox.id !== box.id) return;
    U.speech.stop();
    U.audioQueue.unlock();
    if (!U.ws.send({ type: "input_value", box: box.id, value })) return;
    answered(box.id, value);
    if (btn) btn.classList.add("is-chosen");
  }

  // Lock the widget once an answer is on its way; the server echoes it as the owner's bubble.
  function answered(id, value) {
    const row = widget(id);
    if (row) {
      row.classList.add("is-answered");
      row.querySelectorAll("button, input").forEach((node) => {
        node.disabled = true;
        if (node.tagName === "BUTTON" && value != null && node.dataset.value === value) {
          node.classList.add("is-chosen");
        }
      });
    }
  }

  function close(id) {
    const row = widget(id);
    if (row && !row.classList.contains("is-answered")) {
      row.classList.add("is-closed");
      row.querySelectorAll("button, input").forEach((node) => { node.disabled = true; });
    }
    if (U.inputSheet.isOpenFor(id)) U.secure.closeSecureSheet();
    if (state.inputBox && state.inputBox.id === id) state.inputBox = null;
  }

  function closeAll() {
    if (state.inputBox) close(state.inputBox.id);
  }

  // input_error: unlock the widget so the owner can try again.
  function refused(id) {
    const box = state.inputBox;
    const row = widget(id);
    if (!box || box.id !== id) return;
    if (row) {
      row.classList.remove("is-answered");
      row.querySelectorAll("button, input").forEach((node) => {
        node.disabled = false;
        node.classList.remove("is-chosen");
      });
    }
    if (U.inputSheet.kinds[box.kind] || box.kind === "ifsc") U.inputSheet.refused(box);
  }

  // Demo mode: show the scripted tap; the server saves the answer itself.
  function demoTap(id, value) {
    const row = widget(id);
    const btn = row && Array.from(row.querySelectorAll(".choice-btn")).find((b) => b.dataset.value === value);
    if (btn) btn.classList.add("is-pressed");
    setTimeout(() => {
      if (btn) btn.classList.remove("is-pressed");
      answered(id, value);
      if (state.inputBox && state.inputBox.id === id) state.inputBox = null;
    }, 180);
  }

  function reset() {
    closeAll();
    state.inputBox = null;
  }

  U.choices = { show, close, closeAll, answered, refused, demoTap, reset };
})();
