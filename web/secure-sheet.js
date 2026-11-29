/* Secure keypad. Values go to the server vault and never into the transcript. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  const SECURE_META = {
    aadhaar: {
      title: "Aadhaar Number · आधार नंबर",
      hint: "Enter 12 digits (e.g. 234567891234)",
      placeholder: "123456789012",
      inputMode: "numeric",
      maxLength: 12,
      uppercase: false,
      regex: /^\d{12}$/,
      err: "Please enter exactly 12 digits / कृपया 12 अंकों का आधार नंबर डालें"
    },
    pan: {
      title: "PAN · पैन नंबर",
      hint: "Format: ABCDE1234F (5 letters, 4 digits, 1 letter)",
      placeholder: "ABCDE1234F",
      inputMode: "text",
      maxLength: 10,
      uppercase: true,
      regex: /^[A-Z]{5}[0-9]{4}[A-Z]$/,
      err: "Enter valid 10-character PAN (ABCDE1234F) / सही PAN नंबर डालें"
    },
    bank_account: {
      title: "Bank Account Number · बैंक खाता",
      hint: "Enter 9 to 18 digits",
      placeholder: "123456789012",
      inputMode: "numeric",
      maxLength: 18,
      uppercase: false,
      regex: /^\d{9,18}$/,
      err: "Enter 9 to 18 digits / कृपया 9 से 18 अंकों का खाता नंबर डालें"
    }
  };

  function openSecureSheet(kind, promptText) {
    const meta = SECURE_META[kind];
    if (!meta) return;

    state.currentSecureKind = kind;
    el.secureTitle.textContent = meta.title;
    el.securePrompt.textContent = promptText || meta.hint;
    el.secureHint.textContent = meta.hint;

    el.secureInput.value = "";
    el.secureInput.placeholder = meta.placeholder;
    el.secureInput.maxLength = meta.maxLength;
    el.secureInput.inputMode = meta.inputMode;
    el.secureInput.classList.toggle("uppercase", meta.uppercase);
    if (meta.inputMode === "numeric") {
      el.secureInput.setAttribute("pattern", "[0-9]*");
    } else {
      el.secureInput.removeAttribute("pattern");
    }

    el.secureError.hidden = true;
    el.secureError.textContent = "";
    el.secureSheet.hidden = false;

    setTimeout(() => {
      el.secureInput.focus();
    }, 50);
  }

  function closeSecureSheet() {
    el.secureSheet.hidden = true;
    el.secureInput.value = "";
    el.secureError.hidden = true;
    el.secureError.textContent = "";
    state.currentSecureKind = null;
  }

  function handleSecureSubmit(e) {
    e.preventDefault();
    const kind = state.currentSecureKind;
    const meta = SECURE_META[kind];
    if (!meta) return;

    let val = el.secureInput.value.replace(/\s+/g, "");
    if (meta.uppercase) {
      val = val.toUpperCase();
    }

    if (!meta.regex.test(val)) {
      el.secureError.textContent = meta.err;
      el.secureError.hidden = false;
      el.secureInput.focus();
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
    if (state.currentSecureKind === "pan") {
      el.secureInput.value = el.secureInput.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
    } else {
      el.secureInput.value = el.secureInput.value.replace(/\D/g, "");
    }
    el.secureError.hidden = true;
  }

  U.secure = { openSecureSheet, closeSecureSheet, handleSecureSubmit, onSecureInput };
})();
