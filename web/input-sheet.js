/* Checked input boxes (mobile with +91, PIN, email, typed IFSC) in the secure sheet's layout.
   Unlike the secure box, these values go to the AI as normal chat; the trust line says so. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  // Pasted "+91 98765 43210" or "098765 43210" becomes 9876543210.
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
      clean: (v) => v.replace(/\s+/g, ""), ok: (v) => /^[^\s@]+@([^\s@.]+\.)+[^\s@.]{2,}$/.test(v) },
    ifsc: { key: "ifsc", placeholder: "SBIN0001624", mode: "text", max: 11, upper: true,
      clean: (v) => v.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 11), ok: (v) => /^[A-Z]{4}0[A-Z0-9]{6}$/.test(v) }
  };

  function tr(key) {
    return U.i18n.t(key, state.lang);
  }

  function meta() {
    return state.currentInput ? KINDS[state.currentInput.kind === "ifsc" ? "ifsc" : state.currentInput.name] : null;
  }

  function open(box, error) {
    const m = KINDS[box.kind === "ifsc" ? "ifsc" : box.name];
    if (!m) return;
    U.secure.closeSecureSheet();
    state.currentInput = box;
    el.secureSheet.dataset.variant = "number";
    el.secureSheet.classList.add("is-open-input");
    el.secureTitle.textContent = tr(`${m.key}Title`);
    el.secureHint.textContent = tr(`${m.key}Hint`);
    el.securePrompt.textContent = box.prompt || "";
    el.btnSecureSubmit.textContent = tr("send");
    el.btnSecureSubmit.classList.remove("is-outline");
    el.secureOtpIntro.hidden = true;
    el.secureOtpWrap.hidden = true;
    el.secureInputBox.hidden = false;
    el.securePrefix.textContent = m.prefix || "";
    el.securePrefix.hidden = !m.prefix;
    el.secureDivider.hidden = !m.prefix;
    const trust = document.getElementById("secure-trust-text");
    if (trust) trust.textContent = tr("inputTrust");

    const input = el.secureInput;
    input.value = "";
    input.placeholder = m.placeholder;
    input.maxLength = m.max;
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
    if (trust) trust.textContent = U.i18n.t("secureTrust", state.lang);
  }

  function onInput() {
    const m = meta();
    if (!m) return;
    el.secureInput.value = m.clean(el.secureInput.value);
    el.secureError.hidden = true;
    // The Send button wakes up only once the value has the right shape (mobile: 10 digits from 6 to 9).
    el.btnSecureSubmit.disabled = !m.ok(el.secureInput.value);
  }

  function submit(e) {
    if (e) e.preventDefault();
    const box = state.currentInput;
    const m = meta();
    if (!box || !m) return;
    const value = m.clean(el.secureInput.value);
    if (!m.ok(value)) {
      el.secureError.textContent = tr(`${m.key}Err`);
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
    if (m) open(box, tr(`${m.key}Err`));
  }

  function isOpenFor(id) {
    return Boolean(state.currentInput && state.currentInput.id === id && !el.secureSheet.hidden);
  }

  U.inputSheet = { open, restore, onInput, submit, refused, isOpenFor, kinds: KINDS };
})();
