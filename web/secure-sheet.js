/* Full-screen secure entry sheet (05-secure-number.png & 06-secure-otp.png). */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  const SECURE_META = {
    aadhaar: {
      variant: "number",
      i18n: "aadhaar",
      submitKey: "secureSend",
      title: { en: "Enter your Aadhaar number", hi: "अपना आधार नंबर डालें" },
      hint: { en: "12 digits (e.g. 2345 6789 1234)", hi: "12 अंक (उदा. 2345 6789 1234)" },
      placeholder: "2345 6789 1234",
      inputMode: "numeric",
      maxLength: 12,
      uppercase: false,
      long: false,
      submit: { en: "Send", hi: "भेजें" },
      regex: /^\d{12}$/,
      err: { en: "Please enter exactly 12 digits", hi: "कृपया 12 अंकों का आधार नंबर डालें" }
    },
    pan: {
      variant: "number",
      i18n: "pan",
      submitKey: "secureSend",
      title: { en: "Enter your PAN", hi: "अपना पैन नंबर डालें" },
      hint: { en: "Format: ABCDE1234F (5 letters, 4 digits, 1 letter)", hi: "प्रारूप: ABCDE1234F" },
      placeholder: "ABCDE1234F",
      inputMode: "text",
      maxLength: 10,
      uppercase: true,
      long: false,
      submit: { en: "Send", hi: "भेजें" },
      regex: /^[A-Z]{5}[0-9]{4}[A-Z]$/,
      err: { en: "Enter valid 10-character PAN (ABCDE1234F)", hi: "सही 10-अक्षरों वाला PAN डालें" }
    },
    bank_account: {
      variant: "number",
      i18n: "bank",
      submitKey: "secureSend",
      title: { en: "Enter your bank account", hi: "अपना बैंक खाता नंबर डालें" },
      hint: { en: "9 to 18 digits", hi: "9 से 18 अंक" },
      placeholder: "123456789012",
      inputMode: "numeric",
      maxLength: 18,
      uppercase: false,
      long: true,
      submit: { en: "Send", hi: "भेजें" },
      regex: /^\d{9,18}$/,
      err: { en: "Enter 9 to 18 digits", hi: "कृपया 9 से 18 अंकों का खाता नंबर डालें" }
    },
    otp: {
      variant: "otp",
      i18n: "otp",
      submitKey: "secureOtpSubmit",
      title: { en: "Enter OTP", hi: "OTP डालें" },
      hint: { en: "Enter the 6-digit code", hi: "6 अंकों का कोड डालें" },
      digits: 6,
      submit: { en: "Submit OTP", hi: "OTP जमा करें" },
      regex: /^\d{6}$/,
      err: { en: "Please enter all 6 digits", hi: "कृपया सभी 6 अंक डालें" }
    }
  };

  function langKey() {
    return U.i18n ? U.i18n.normalize(state.lang) : (state.lang === "en" ? "en" : "hi");
  }

  function tr(key, fallback) {
    return (U.i18n ? U.i18n.t(key, langKey()) : fallback) || fallback;
  }

  function renderOtpBoxes(count) {
    el.secureOtpBoxes.innerHTML = "";
    for (let i = 0; i < count; i += 1) {
      const box = document.createElement("input");
      box.type = "text";
      box.inputMode = "numeric";
      box.maxLength = 1;
      box.placeholder = "X";
      box.className = "secure-otp-digit";
      box.setAttribute("aria-label", `OTP digit ${i + 1}`);
      box.addEventListener("input", () => {
        const clean = box.value.replace(/\D/g, "");
        box.value = clean.slice(-1);
        el.secureError.hidden = true;
        if (box.value && el.secureOtpBoxes.children[i + 1]) {
          el.secureOtpBoxes.children[i + 1].focus();
        }
      });
      box.addEventListener("keydown", (e) => {
        if (e.key === "Backspace" && !box.value && el.secureOtpBoxes.children[i - 1]) {
          el.secureOtpBoxes.children[i - 1].focus();
        }
      });
      box.addEventListener("paste", (e) => {
        const text = (e.clipboardData?.getData("text") || "").replace(/\D/g, "");
        if (!text) return;
        e.preventDefault();
        Array.from(el.secureOtpBoxes.children).forEach((node, idx) => {
          node.value = text[idx] || "";
        });
        const focusIdx = Math.min(text.length, count - 1);
        el.secureOtpBoxes.children[focusIdx]?.focus();
      });
      el.secureOtpBoxes.appendChild(box);
    }
  }

  function readOtpValue() {
    return Array.from(el.secureOtpBoxes.querySelectorAll(".secure-otp-digit"))
      .map((node) => node.value.trim())
      .join("");
  }

  function openSecureSheet(kind, promptText) {
    const meta = SECURE_META[kind];
    if (!meta) return;

    const k = langKey() === "hi" ? "hi" : "en";
    const isOtp = meta.variant === "otp";
    if (state.currentInput && U.inputSheet) U.inputSheet.restore();
    state.currentSecureKind = kind;
    el.secureSheet.dataset.variant = meta.variant;
    el.secureTitle.textContent = tr(`${meta.i18n}Title`, meta.title[k]);
    el.secureHint.textContent = tr(`${meta.i18n}Hint`, meta.hint[k]);
    el.btnSecureSubmit.textContent = tr(meta.submitKey, meta.submit[k]);
    el.btnSecureSubmit.classList.toggle("is-outline", isOtp);

    el.secureOtpIntro.hidden = !isOtp;
    el.secureOtpWrap.hidden = !isOtp;
    el.secureInputBox.hidden = isOtp;
    el.securePrefix.hidden = true;
    el.secureDivider.hidden = true;

    if (isOtp) {
      el.secureOtpTarget.textContent = promptText || "";
      el.securePrompt.textContent = "";
      renderOtpBoxes(meta.digits);
    } else {
      el.securePrompt.textContent = promptText || "";
      el.secureInput.value = "";
      el.secureInput.placeholder = meta.placeholder;
      el.secureInput.maxLength = meta.maxLength;
      el.secureInput.inputMode = meta.inputMode;
      el.secureInput.classList.toggle("uppercase", meta.uppercase);
      el.secureInput.classList.toggle("is-long", Boolean(meta.long));
      if (meta.inputMode === "numeric") {
        el.secureInput.setAttribute("pattern", "[0-9]*");
      } else {
        el.secureInput.removeAttribute("pattern");
      }
    }

    el.secureError.hidden = true;
    el.secureError.textContent = "";
    el.secureSheet.hidden = false;

    setTimeout(() => {
      if (isOtp) {
        el.secureOtpBoxes.children[0]?.focus();
      } else {
        el.secureInput.focus();
      }
    }, 50);
  }

  function closeSecureSheet() {
    // Tell the server the box is gone, so hands-free listening can resume.
    if (state.currentSecureKind && state.currentSecureKind !== "otp" && state.ws &&
        state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "secure_cancel" }));
    }
    el.secureSheet.hidden = true;
    el.secureInput.value = "";
    if (el.secureOtpBoxes) el.secureOtpBoxes.innerHTML = "";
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

    const k = langKey() === "hi" ? "hi" : "en";
    let val = meta.variant === "otp"
      ? readOtpValue()
      : el.secureInput.value.replace(/\s+/g, "");
    if (meta.uppercase) {
      val = val.toUpperCase();
    }

    if (!meta.regex.test(val)) {
      el.secureError.textContent = tr(`${meta.i18n}Err`, meta.err[k]);
      el.secureError.hidden = false;
      if (meta.variant === "otp") {
        el.secureOtpBoxes.children[0]?.focus();
      } else {
        el.secureInput.focus();
      }
      return;
    }

    // Never log secure values
    const sent = U.ws.send({ type: "secure_value", kind, value: val });
    val = "";
    el.secureInput.value = "";
    if (sent) {
      closeSecureSheet();
    }
  }

  function onSecureInput() {
    if (state.currentInput && U.inputSheet) {
      U.inputSheet.onInput();
      return;
    }
    if (state.currentSecureKind === "pan") {
      el.secureInput.value = el.secureInput.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
    } else {
      el.secureInput.value = el.secureInput.value.replace(/\D/g, "");
    }
    el.secureError.hidden = true;
  }

  if (el.btnSecureResend) {
    el.btnSecureResend.addEventListener("click", () => {
      U.portal.postToPortal({ type: "action", action: "generate_otp", demo: false });
      U.showToast(tr("secureOtpResent", state.lang === "en" ? "OTP requested again" : "दोबारा OTP भेजा गया"));
    });
  }

  U.secure = { openSecureSheet, closeSecureSheet, handleSecureSubmit, onSecureInput };
})();
