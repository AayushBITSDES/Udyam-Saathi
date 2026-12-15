/* Owner input outside the chat: S1 type-twice secure entry, S3 6-box OTP & 10-box PAN, checked input boxes, and tap answers. */

/* Full-screen Secure Entry sheet (S1 & S3) and checked input boxes (mobile, PIN, email, IFSC).
   Aadhaar, PAN and bank account go to the server's vault; OTPs go straight to the form, never to the vault or the AI. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  let otpChallenge = null;

  const SECURE_META = {
    aadhaar: {
      i18n: "aadhaar", fieldLabelKey: "aadhaarFieldLabel", placeholder: "2345 6789 1234",
      inputMode: "numeric", maxLength: 12, uppercase: false, long: false,
      typeTwice: true, boxCount: 0, submitKey: "sendSecurely", submitIcon: "arrow",
      regex: /^\d{12}$/
    },
    pan: {
      i18n: "pan", fieldLabelKey: "panFieldLabel", placeholder: "ABCDE1234F",
      inputMode: "text", maxLength: 10, uppercase: true, long: false,
      typeTwice: false, boxCount: 0, submitKey: "sendSecurely", submitIcon: "arrow",
      regex: /^[A-Z]{5}[0-9]{4}[A-Z]$/
    },
    bank_account: {
      i18n: "bank", fieldLabelKey: "bankFieldLabel", placeholder: "123456789012",
      inputMode: "numeric", maxLength: 18, uppercase: false, long: true,
      typeTwice: true, boxCount: 0, submitKey: "sendSecurely", submitIcon: "arrow",
      regex: /^\d{9,18}$/
    },
    otp: {
      i18n: "otp", fieldLabelKey: "otpTitle", placeholder: "123456",
      inputMode: "numeric", maxLength: 6, uppercase: false, long: false,
      typeTwice: false, boxCount: 6, submitKey: "verifyBtn", submitIcon: "check",
      regex: /^\d{6}$/
    }
  };

  const PHOTO_OF = { aadhaar: "aadhaar", pan: "pan", bank_account: "passbook" };
  let boxInputs = [];
  let revealed = false;

  function cleanVal(raw, kind) {
    const meta = SECURE_META[kind];
    if (!meta) return raw;
    // Digits in any Indian script (a pasted ૧૨૩૪૫૬) count as 0–9 before anything is stripped (digits.js).
    const text = asciiDigits(String(raw || ""));
    if (kind === "pan") return text.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, meta.maxLength);
    return text.replace(/\D/g, "").slice(0, meta.maxLength);
  }

  function setSubmitAppearance(key, iconName, lang) {
    const code = lang || state.lang;
    if (el.btnSecureSubmitText) el.btnSecureSubmitText.textContent = U.i18n.t(key, code);
    if (el.btnSecureSubmitIcon) el.btnSecureSubmitIcon.innerHTML = U.icon(iconName || "arrow", 20);
  }

  // The practice form sends no SMS and takes any 6 digits; the real one sends a code to the owner's phone.
  // Which phone depends on the step, so the copy doesn't guess a number.
  function otpSubtitle(lang) {
    return U.i18n.t(state.portalTarget === "practice" ? "otpPracticeSub" : "otpSentSub", lang || state.lang);
  }

  function boxAriaLabel(kind, idx, count, lang) {
    const code = lang || state.lang;
    const tpl = U.i18n.t("otpBoxAria", code);
    return tpl.replace("{i}", String(idx + 1)).replace("{n}", String(count));
  }

  function setReveal(on, lang) {
    revealed = Boolean(on);
    const t = revealed ? "text" : "password";
    el.secureInput.type = t;
    if (el.secureInputConfirm) el.secureInputConfirm.type = t;
    if (el.btnSecureToggle) el.btnSecureToggle.textContent = U.i18n.t(revealed ? "hideLabel" : "showLabel", lang || state.lang);
  }

  function syncBoxesFromInput() {
    if (!boxInputs.length) return;
    const val = el.secureInput.value || "";
    boxInputs.forEach((box, idx) => {
      const ch = val[idx] || "";
      box.value = ch;
      box._prevVal = ch;
    });
  }

  function syncInputFromBoxes() {
    if (!boxInputs.length) return;
    const kind = state.currentSecureKind;
    el.secureInput.value = cleanVal(boxInputs.map((b) => b.value).join(""), kind);
  }

  function buildBoxGrid(kind, count) {
    boxInputs = [];
    el.secureBoxes.innerHTML = "";
    el.secureBoxes.hidden = false;
    el.secureField1Wrap.classList.add("is-sr");
    el.secureInput.tabIndex = -1;
    el.secureInput.setAttribute("aria-hidden", "true");

    // Only the OTP uses boxes: one digit each.
    const cleanBoxChar = (ch) => (/\d/.test(ch) ? ch : "");

    const fillFrom = (startIdx, rawText) => {
      const cleaned = cleanVal(rawText, kind);
      let cursor = startIdx;
      for (let i = 0; i < cleaned.length && cursor < count; i += 1) {
        const ch = cleanBoxChar(cleaned[i]);
        if (ch) {
          boxInputs[cursor].value = ch;
          boxInputs[cursor]._prevVal = ch;
          cursor += 1;
        }
      }
      syncInputFromBoxes();
      updateSecureValidity();
      const target = Math.min(cursor, count - 1);
      boxInputs[target].focus();
    };

    for (let i = 0; i < count; i += 1) {
      const inp = document.createElement("input");
      inp.type = "text";
      inp.className = "box-digit";
      inp.maxLength = count;
      inp.autocomplete = i === 0 && kind === "otp" ? "one-time-code" : "off";
      inp.spellcheck = false;
      inp.inputMode = "numeric";
      inp.setAttribute("pattern", "[0-9]*");
      inp.setAttribute("aria-label", boxAriaLabel(kind, i, count));
      inp._prevVal = "";

      inp.addEventListener("input", (e) => {
        el.secureError.hidden = true;
        const val = inp.value || "";
        const prev = inp._prevVal || "";
        const isMulti = (e && e.inputType === "insertFromPaste")
          || (e && typeof e.data === "string" && e.data.length > 1)
          || val.length > 2
          || (val.length === 2 && !prev);
        if (isMulti) {
          inp.value = "";
          inp._prevVal = "";
          fillFrom(i, val);
          return;
        }
        let rawChar = val;
        if (val.length === 2 && prev.length === 1) {
          if (e && typeof e.data === "string" && e.data.length === 1) rawChar = e.data;
          else rawChar = val.startsWith(prev) ? val.slice(1) : val[0];
        }
        const ch = cleanBoxChar(rawChar);
        if (!ch && rawChar) {
          inp.value = prev;
          return;
        }
        inp.value = ch;
        inp._prevVal = ch;
        syncInputFromBoxes();
        updateSecureValidity();
        if (ch && i < count - 1) boxInputs[i + 1].focus();
      });

      inp.addEventListener("paste", (e) => {
        const txt = (e.clipboardData && e.clipboardData.getData("text")) || "";
        if (!txt) return;
        e.preventDefault();
        const cleaned = cleanVal(txt, kind);
        fillFrom(cleaned.length >= count ? 0 : i, cleaned);
      });

      inp.addEventListener("keydown", (e) => {
        if (e.key === "Backspace") {
          if (!inp.value && i > 0) {
            e.preventDefault();
            boxInputs[i - 1].value = "";
            boxInputs[i - 1]._prevVal = "";
            syncInputFromBoxes();
            updateSecureValidity();
            boxInputs[i - 1].focus();
          } else if (inp.value) {
            setTimeout(() => {
              inp._prevVal = inp.value || "";
              syncInputFromBoxes();
              updateSecureValidity();
            }, 0);
          }
        } else if (e.key === "ArrowLeft" && i > 0) {
          e.preventDefault();
          boxInputs[i - 1].focus();
        } else if (e.key === "ArrowRight" && i < count - 1) {
          e.preventDefault();
          boxInputs[i + 1].focus();
        }
      });

      boxInputs.push(inp);
      el.secureBoxes.appendChild(inp);
    }
  }

  function updateSecureValidity() {
    const kind = state.currentSecureKind;
    const meta = SECURE_META[kind];
    if (!meta) return;
    const v1 = cleanVal(el.secureInput.value, kind);
    if (meta.typeTwice) {
      const v2 = cleanVal(el.secureInputConfirm.value, kind);
      if (!v2) {
        el.secureMatchLine.hidden = true;
      } else if (v1 === v2 && meta.regex.test(v1)) {
        el.secureMatchLine.hidden = false;
        el.secureMatchLine.classList.remove("is-err");
        el.secureMatchLine.innerHTML = `${U.icon("check", 16)}<span></span>`;
        el.secureMatchLine.querySelector("span").textContent = U.tr("numbersMatch");
      } else if (v1.startsWith(v2)) {
        el.secureMatchLine.hidden = false;
        el.secureMatchLine.classList.remove("is-err");
        el.secureMatchLine.innerHTML = `${U.icon("check", 16)}<span></span>`;
        el.secureMatchLine.querySelector("span").textContent = U.tr("firstDigitsMatch").replace("{n}", String(v2.length));
      } else {
        el.secureMatchLine.hidden = false;
        el.secureMatchLine.classList.add("is-err");
        el.secureMatchLine.textContent = U.tr("numbersMismatch");
      }
      el.btnSecureSubmit.disabled = !(meta.regex.test(v1) && v1 === v2);
    } else {
      el.secureMatchLine.hidden = true;
      const waiting = kind === "otp" && U.otpRetry && U.otpRetry.isWaiting && U.otpRetry.isWaiting();
      el.btnSecureSubmit.disabled = waiting || !meta.regex.test(v1);
    }
  }

  function openSecureSheet(kind, promptText) {
    const meta = SECURE_META[kind];
    if (!meta) return;

    if (state.currentInput && U.inputSheet) U.inputSheet.restore();
    if (U.review && U.review.isOpen()) U.review.close();
    U.recorder.cancelRecording();
    state.currentSecureKind = kind;
    boxInputs = [];
    el.secureBoxes.hidden = true;
    el.secureBoxes.innerHTML = "";
    el.secureField1Wrap.classList.remove("is-sr");
    el.secureInput.removeAttribute("tabindex");
    el.secureInput.removeAttribute("aria-hidden");

    el.secureTitle.textContent = U.tr(`${meta.i18n}Title`);
    el.secureInput.setAttribute("aria-label", el.secureTitle.textContent);
    if (kind === "otp") {
      el.secureSubtitle.textContent = otpSubtitle(state.lang);
      el.secureSubtitle.hidden = false;
    } else if (meta.typeTwice) {
      el.secureSubtitle.hidden = true;  // The two labelled fields explain themselves.
    } else if (kind === "pan") {
      el.secureSubtitle.textContent = U.tr("panHint");
      el.secureSubtitle.hidden = false;
    } else {
      el.secureSubtitle.hidden = true;
    }

    if (U.progress) {
      U.progress.renderStepBar(el.secureStepSegs, el.secureStepLabel, U.progress.stepForKind(kind));
      el.secureStepBar.hidden = false;
    }

    el.secureLabel1.textContent = U.tr(meta.fieldLabelKey);
    el.secureLabel1.hidden = meta.boxCount > 0;
    el.secureField2Wrap.hidden = !meta.typeTwice;
    el.secureMatchLine.hidden = true;
    el.otpAiNote.hidden = kind !== "otp";
    el.secureAssure.hidden = kind === "otp";
    el.secureAssureTitle.textContent = U.tr("secureAssureTitle");
    el.secureAssureBody.textContent = U.tr("secureAssureBody");
    el.secureDockText.textContent = U.tr("secureDockNote");
    setSubmitAppearance(meta.submitKey, meta.submitIcon);

    el.secureInputBox.hidden = false;
    el.securePrefix.hidden = true;
    el.secureDivider.hidden = true;
    el.btnSecureToggle.hidden = !meta.typeTwice;
    setReveal(!meta.typeTwice);

    el.securePrompt.textContent = promptText || "";
    el.securePrompt.hidden = !promptText;
    el.secureHint.hidden = true;

    el.secureInput.value = "";
    el.secureInputConfirm.value = "";
    el.secureInput.placeholder = meta.placeholder;
    el.secureInputConfirm.placeholder = meta.placeholder;
    el.secureInput.removeAttribute("maxlength");
    el.secureInput.inputMode = meta.inputMode;
    el.secureInputConfirm.inputMode = meta.inputMode;
    el.secureInput.classList.toggle("uppercase", meta.uppercase);
    el.secureInput.classList.toggle("is-long", Boolean(meta.long));
    el.secureInputConfirm.classList.toggle("is-long", Boolean(meta.long));
    if (meta.inputMode === "numeric") {
      el.secureInput.setAttribute("pattern", "[0-9]*");
      el.secureInputConfirm.setAttribute("pattern", "[0-9]*");
    } else {
      el.secureInput.removeAttribute("pattern");
      el.secureInputConfirm.removeAttribute("pattern");
    }

    if (meta.boxCount > 0) {
      buildBoxGrid(kind, meta.boxCount);
    }

    el.secureError.hidden = true;
    el.secureError.textContent = "";
    if (U.otpRetry) U.otpRetry.onOpen(kind);
    const photo = Boolean(state.config.sarvam && PHOTO_OF[kind]);
    el.securePhoto.hidden = !photo;
    if (photo) U.docs.mountCapture(el.securePhotoSlot, PHOTO_OF[kind]);
    el.btnSecureSubmit.disabled = true;
    el.secureSheet.hidden = false;
    U.modal.open(el.secureSheet);

    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "secure_open" }));
    }
    setTimeout(() => {
      if (el.secureSheet.hidden) return;
      if (el.secureSheet.contains(document.activeElement) && document.activeElement !== document.body) return;
      if (boxInputs.length) boxInputs[0].focus();
      else el.secureInput.focus();
    }, 50);
  }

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
    openBtn.innerHTML = `${U.icon("lock", 16)}<span></span>`;
    openBtn.querySelector("span").textContent = U.tr(`${meta.i18n}Title`);
    openBtn.addEventListener("click", () => openSecureSheet(kind, promptText));
    wrap.appendChild(openBtn);

    if (state.config.sarvam && PHOTO_OF[kind]) {
      const photoKind = PHOTO_OF[kind];
      const photoBtn = document.createElement("button");
      photoBtn.type = "button";
      photoBtn.className = "choice-btn";
      photoBtn.innerHTML = `${U.icon("camera", 16)}<span></span>`;
      photoBtn.querySelector("span").textContent = U.tr(`${photoKind}Photo`);
      photoBtn.addEventListener("click", () => U.docs.pickFor(photoKind));
      wrap.appendChild(photoBtn);
    }

    row.appendChild(wrap);
    el.transcript.appendChild(row);
    el.transcript.scrollTop = el.transcript.scrollHeight;
  }

  function closeSecureSheet() {
    if (state.currentSecureKind && state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "secure_cancel" }));
    }
    el.secureSheet.hidden = true;
    U.modal.close(el.secureSheet);
    el.secureInput.value = "";
    el.secureInputConfirm.value = "";
    el.secureBoxes.innerHTML = "";
    el.secureBoxes.hidden = true;
    el.secureField1Wrap.classList.remove("is-sr");
    el.secureInput.removeAttribute("tabindex");
    el.secureInput.removeAttribute("aria-hidden");
    boxInputs = [];
    el.secureError.hidden = true;
    el.secureError.textContent = "";
    if (U.otpRetry) U.otpRetry.onClose();
    state.currentSecureKind = null;
    state.otpBox = null;
    otpChallenge = null;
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

    let val = cleanVal(el.secureInput.value, kind);
    if (meta.uppercase) val = val.toUpperCase();

    if (!meta.regex.test(val)) {
      el.secureError.textContent = U.tr(`${meta.i18n}Err`);
      el.secureError.hidden = false;
      (boxInputs[0] || el.secureInput).focus();
      return;
    }
    if (meta.typeTwice && val !== cleanVal(el.secureInputConfirm.value, kind)) {
      el.secureError.textContent = U.tr("numbersMismatch");
      el.secureError.hidden = false;
      el.secureInputConfirm.focus();
      return;
    }

    // requestSubmit() can produce a trusted submit event. OTP requires the owner's Send button
    // activation instead (including the browser's implicit click when the owner presses Enter).
    if (kind === "otp" && (e.type !== "click" || !e.isTrusted)) return;
    const sent = kind === "otp" ? sendOtp(val) : U.ws.send({ type: "secure_value", kind, value: val });
    val = "";
    el.secureInput.value = "";
    el.secureInputConfirm.value = "";
    if (sent) {
      markOfferedAnswered(kind);
      closeSecureSheet();
    }
  }

  function handleOtpClick(e) {
    if (state.currentSecureKind === "otp") handleSecureSubmit(e);
  }

  function onSecureInput() {
    if (state.currentInput && U.inputSheet) {
      U.inputSheet.onInput();
      return;
    }
    const kind = state.currentSecureKind;
    el.secureInput.value = cleanVal(el.secureInput.value, kind);
    if (boxInputs.length) syncBoxesFromInput();
    el.secureError.hidden = true;
    updateSecureValidity();
  }

  function onSecureConfirmInput() {
    const kind = state.currentSecureKind;
    el.secureInputConfirm.value = cleanVal(el.secureInputConfirm.value, kind);
    el.secureError.hidden = true;
    updateSecureValidity();
  }

  function toggleReveal() {
    setReveal(!revealed);
  }

  function sendOtp(value) {
    if (!otpChallenge || otpChallenge.mode !== state.portalMode) return false;
    const { box, ticket, mode } = otpChallenge;
    if (mode === "iframe") return U.portal.sendIframeOtp(box, ticket, value);
    const msg = { type: "portal_input", kind: "otp", box, value };
    if (ticket !== undefined) msg.ticket = ticket;
    return U.ws.send(msg);
  }

  function clearBoxes() {
    el.secureInput.value = "";
    syncBoxesFromInput();
    updateSecureValidity();
  }

  function bindOtpChallenge(box, ticket) {
    const kind = box === "final" ? "final" : "aadhaar";
    state.otpBox = kind;
    otpChallenge = { box: kind, ticket: ticket !== undefined ? ticket : state.otpTicket, mode: state.portalMode };
  }

  function openOtpSheet(box, ticket) {
    const kind = box === "final" ? "final" : "aadhaar";
    state.otpBox = kind;
    openSecureSheet("otp", "");
    bindOtpChallenge(box, ticket);
  }

  function closeOtpSheet(box) {
    if (state.currentSecureKind === "otp" && (!box || otpChallenge?.box === box)) closeSecureSheet();
  }

  function relabelOpen(lang) {
    const code = lang || state.lang;
    if (el.transcript) {
      el.transcript.querySelectorAll(".secure-offer-row:not(.is-answered)").forEach((row) => {
        const kind = row.dataset.secureKind;
        const meta = SECURE_META[kind];
        if (!meta) return;
        const openBtn = row.querySelector(".choice-open span");
        if (openBtn) openBtn.textContent = U.i18n.t(`${meta.i18n}Title`, code);
        const photoBtn = row.querySelector(".choice-btn:not(.choice-open) span");
        const photoKind = PHOTO_OF[kind];
        if (photoBtn && photoKind) photoBtn.textContent = U.i18n.t(`${photoKind}Photo`, code);
      });
    }
    const kind = state.currentSecureKind;
    const meta = SECURE_META[kind];
    if (!meta || !el.secureSheet || el.secureSheet.hidden) return;
    el.secureTitle.textContent = U.i18n.t(`${meta.i18n}Title`, code);
    if (kind === "otp") {
      el.secureSubtitle.textContent = otpSubtitle(code);
    } else if (meta.typeTwice) {
      el.secureSubtitle.hidden = true;
    } else if (kind === "pan") {
      el.secureSubtitle.textContent = U.i18n.t("panHint", code);
    }
    if (U.progress) {
      U.progress.renderStepBar(el.secureStepSegs, el.secureStepLabel, U.progress.stepForKind(kind), code);
    }
    el.secureLabel1.textContent = U.i18n.t(meta.fieldLabelKey, code);
    el.secureAssureTitle.textContent = U.i18n.t("secureAssureTitle", code);
    el.secureAssureBody.textContent = U.i18n.t("secureAssureBody", code);
    el.secureDockText.textContent = U.i18n.t("secureDockNote", code);
    setSubmitAppearance(meta.submitKey, meta.submitIcon, code);
    if (el.btnSecureToggle) el.btnSecureToggle.textContent = U.i18n.t(revealed ? "hideLabel" : "showLabel", code);
    if (boxInputs.length) {
      boxInputs.forEach((inp, idx) => inp.setAttribute("aria-label", boxAriaLabel(kind, idx, boxInputs.length, code)));
    }
    if (!el.secureError.hidden) el.secureError.textContent = U.i18n.t(`${meta.i18n}Err`, code);
    updateSecureValidity();
  }

  U.secure = {
    offer, markOfferedAnswered, openSecureSheet, closeSecureSheet,
    handleSecureSubmit, handleOtpClick, onSecureInput, onSecureConfirmInput, toggleReveal,
    openOtpSheet, closeOtpSheet, bindOtpChallenge, clearBoxes, updateValidity: updateSecureValidity,
    setSubmitAppearance, relabelOpen
  };
})();

/* Checked input boxes (mobile with +91, PIN, email, typed IFSC) in the sheet layout. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  function mobileDigits(value) {
    let digits = value.replace(/\D/g, "");
    if (digits.length > 10 && digits.startsWith("91")) digits = digits.slice(2);
    else if (digits.length > 10 && digits.startsWith("0")) digits = digits.slice(1);
    return digits.slice(0, 10);
  }

  const KINDS = {
    mobile: { key: "mobile", placeholder: "98765 43210", mode: "numeric", max: 16, prefix: "+91",
      clean: mobileDigits, ok: (v) => /^[6-9]\d{9}$/.test(v) },
    pin: { key: "pin", placeholder: "421301", mode: "numeric", max: 6,
      clean: (v) => v.replace(/\D/g, "").slice(0, 6), ok: (v) => /^[1-9]\d{5}$/.test(v) },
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
    el.secureBoxes.hidden = true;
    el.secureField1Wrap.classList.remove("is-sr");
    el.secureInput.removeAttribute("tabindex");
    el.secureInput.removeAttribute("aria-hidden");
    el.secureField2Wrap.hidden = true;
    el.secureMatchLine.hidden = true;
    el.otpAiNote.hidden = true;
    el.btnSecureToggle.hidden = true;
    el.secureLabel1.hidden = true;
    // The hidden label still names the field for screen readers: never leave the last sheet's name on it.
    el.secureLabel1.textContent = U.tr(`${m.key}Title`);

    el.secureTitle.textContent = U.tr(`${m.key}Title`);
    el.secureInput.setAttribute("aria-label", el.secureTitle.textContent);
    el.secureSubtitle.textContent = U.tr(`${m.key}Hint`);
    el.secureSubtitle.hidden = false;
    el.securePrompt.textContent = box.prompt || "";
    el.securePrompt.hidden = !box.prompt;
    el.secureHint.hidden = true;

    if (U.progress) {
      U.progress.renderStepBar(el.secureStepSegs, el.secureStepLabel, U.progress.stepForKind(m.key));
      el.secureStepBar.hidden = false;
    }

    U.secure.setSubmitAppearance("send", "arrow");
    el.secureInputBox.hidden = false;
    el.securePrefix.textContent = m.prefix || "";
    el.securePrefix.hidden = !m.prefix;
    el.secureDivider.hidden = !m.prefix;
    el.secureAssure.hidden = false;
    el.secureAssureTitle.textContent = U.tr("inputTrust");
    el.secureAssureBody.textContent = "";
    el.secureDockText.textContent = U.tr("inputTrust");

    const input = el.secureInput;
    input.value = "";
    input.placeholder = m.placeholder;
    input.removeAttribute("maxlength");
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
    U.modal.open(el.secureSheet);
    setTimeout(() => input.focus(), 50);
  }

  function restore() {
    state.currentInput = null;
    el.secureSheet.classList.remove("is-open-input");
    el.secureInput.type = "text";
    el.btnSecureSubmit.disabled = false;
    el.secureLabel1.hidden = false;
    el.secureAssureTitle.textContent = U.tr("secureAssureTitle");
    el.secureAssureBody.textContent = U.tr("secureAssureBody");
    el.secureDockText.textContent = U.tr("secureDockNote");
  }

  function onInput() {
    const m = meta();
    if (!m) return;
    el.secureInput.value = m.clean(el.secureInput.value);
    el.secureError.hidden = true;
    el.btnSecureSubmit.disabled = !m.ok(el.secureInput.value);
  }

  function submit(e) {
    if (e) e.preventDefault();
    const box = state.currentInput;
    const m = meta();
    if (!box || !m) return;
    const value = m.clean(el.secureInput.value);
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

  // The server refused the value (input_error): show the kind's message in the sheet again. A missing or
  // unknown reason keeps the localized format hint; raw server text is never shown.
  function refused(box, code) {
    const m = KINDS[box.kind === "ifsc" ? "ifsc" : box.name];
    if (m) open(box, U.tr(code === "secure_value" ? "inputSecureErr" : `${m.key}Err`));
  }

  function isOpenFor(id) {
    return Boolean(state.currentInput && state.currentInput.id === id && !el.secureSheet.hidden);
  }

  function relabelOpen(lang) {
    const m = meta();
    if (!m || !el.secureSheet || el.secureSheet.hidden) return;
    const code = lang || state.lang;
    el.secureTitle.textContent = U.i18n.t(`${m.key}Title`, code);
    el.secureInput.setAttribute("aria-label", el.secureTitle.textContent);
    el.secureSubtitle.textContent = U.i18n.t(`${m.key}Hint`, code);
    if (U.progress) {
      U.progress.renderStepBar(el.secureStepSegs, el.secureStepLabel, U.progress.stepForKind(m.key), code);
    }
    U.secure.setSubmitAppearance("send", "arrow", code);
    el.secureAssureTitle.textContent = U.i18n.t("inputTrust", code);
    el.secureDockText.textContent = U.i18n.t("inputTrust", code);
    if (!el.secureError.hidden) el.secureError.textContent = U.i18n.t(`${m.key}Err`, code);
  }

  U.inputSheet = { open, restore, onInput, submit, refused, isOpenFor, relabelOpen, kinds: KINDS };
})();
