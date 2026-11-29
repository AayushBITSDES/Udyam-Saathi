/* Owner bubbles show server transcripts only, in send order. */
(function () {
  "use strict";

  const pending = [];

  const SECURE_MARKER_LABELS = {
    aadhaar: { en: "Aadhaar ✓ sent securely", hi: "आधार ✓ सुरक्षित भेजा" },
    pan: { en: "PAN ✓ sent securely", hi: "पैन ✓ सुरक्षित भेजा" },
    bank_account: { en: "Bank account ✓ sent securely", hi: "बैंक खाता ✓ सुरक्षित भेजा" },
    otp: { en: "OTP ✓ sent securely", hi: "OTP ✓ सुरक्षित भेजा" }
  };

  const SECRET_TRANSCRIPTS = {
    "[AADHAAR ✓]": "aadhaar",
    "[PAN ✓]": "pan",
    "[BANK ACCOUNT ✓]": "bank_account",
    "[OTP ✓]": "otp"
  };

  function currentLang() {
    return (window.Udyam && window.Udyam.state && window.Udyam.state.lang) || "hi";
  }

  function transcriptEl() {
    return document.getElementById("transcript");
  }

  function formatTime() {
    return new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }

  function hideWelcome() {
    const welcome = document.getElementById("welcome-card");
    if (welcome && !welcome.hidden) welcome.hidden = true;
  }

  function scroll() {
    const el = transcriptEl();
    if (el) el.scrollTop = el.scrollHeight;
  }

  function appendOwner(text) {
    const secretKind = SECRET_TRANSCRIPTS[text];
    if (secretKind) {
      appendSecureMarker(secretKind, currentLang());
      return null;
    }
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row owner";
    const bubble = document.createElement("div");
    bubble.className = "bubble bubble-owner";

    const body = document.createElement("span");
    body.className = "bubble-text";
    body.textContent = text;

    const meta = document.createElement("div");
    meta.className = "bubble-meta";
    const time = document.createElement("span");
    time.className = "bubble-time";
    time.textContent = formatTime();
    meta.appendChild(time);

    bubble.appendChild(body);
    bubble.appendChild(meta);
    row.appendChild(bubble);
    transcriptEl().appendChild(row);
    scroll();
    return bubble;
  }

  function appendSecureMarker(kind, lang) {
    hideWelcome();
    const labels = SECURE_MARKER_LABELS[kind] || SECURE_MARKER_LABELS.aadhaar;
    const keyMap = { aadhaar: "markerAadhaar", pan: "markerPan", bank_account: "markerBank", otp: "markerOtp" };
    const i18nKey = keyMap[kind] || "markerAadhaar";
    const text = (window.Udyam?.i18n?.t(i18nKey, lang)) || (lang === "en" ? labels.en : labels.hi);

    const row = document.createElement("div");
    row.className = "msg-row owner";
    const bubble = document.createElement("div");
    bubble.className = "bubble bubble-owner";

    const marker = document.createElement("span");
    marker.className = "bubble-secure-row";
    const icon = document.createElement("img");
    icon.src = "assets/figma/icon-security.svg";
    icon.alt = "";
    icon.width = 15.907;
    icon.height = 16;
    const label = document.createElement("span");
    label.textContent = text;
    marker.appendChild(icon);
    marker.appendChild(label);

    const meta = document.createElement("div");
    meta.className = "bubble-meta";
    const time = document.createElement("span");
    time.className = "bubble-time";
    time.textContent = formatTime();
    meta.appendChild(time);

    bubble.appendChild(marker);
    bubble.appendChild(meta);
    row.appendChild(bubble);
    transcriptEl().appendChild(row);
    scroll();
  }

  function placeholder(id) {
    const bubble = appendOwner("…");
    bubble.setAttribute("aria-busy", "true");
    pending.push({ id: id == null ? null : String(id), bubble });
  }

  function findPendingIndex(id) {
    if (id == null) return -1;
    const key = String(id);
    return pending.findIndex((entry) => entry.id === key);
  }

  function transcript(text, id) {
    const idx = id == null
      ? pending.findIndex((entry) => entry.id == null)
      : findPendingIndex(id);
    const secretKind = SECRET_TRANSCRIPTS[text];
    if (secretKind) {
      if (idx >= 0) {
        const [{ bubble }] = pending.splice(idx, 1);
        if (bubble && bubble.parentElement) bubble.parentElement.remove();
      }
      appendSecureMarker(secretKind, currentLang());
      return;
    }
    if (idx >= 0) {
      const [{ bubble }] = pending.splice(idx, 1);
      if (bubble && bubble.isConnected) {
        const body = bubble.querySelector(".bubble-text");
        const time = bubble.querySelector(".bubble-time");
        if (body) body.textContent = text || "";
        if (time) time.textContent = formatTime();
        bubble.removeAttribute("aria-busy");
        bubble.classList.remove("is-live");
        scroll();
        return;
      }
    }
    appendOwner(text || "");
  }

  // Hands-free: the owner's words appear while they talk; the turn's transcript replaces them.
  function partial(id, text, done) {
    if (id == null) return;
    if (done && !text) {
      dropPlaceholder(id);
      return;
    }
    let idx = findPendingIndex(id);
    if (idx < 0) {
      placeholder(id);
      idx = findPendingIndex(id);
    }
    const { bubble } = pending[idx];
    const body = bubble && bubble.querySelector(".bubble-text");
    if (body) body.textContent = text;
    if (bubble) bubble.classList.add("is-live");
    scroll();
  }

  function dropPlaceholder(id) {
    if (id == null) return;
    const idx = findPendingIndex(id);
    if (idx < 0) return;
    const [{ bubble }] = pending.splice(idx, 1);
    if (bubble && bubble.parentElement) bubble.parentElement.remove();
  }

  function discard() {
    while (pending.length) {
      const { bubble } = pending.shift();
      if (bubble && bubble.parentElement) bubble.parentElement.remove();
    }
  }

  window.Udyam = window.Udyam || {};
  window.Udyam.chat = { placeholder, partial, transcript, dropPlaceholder, discard, appendSecureMarker };
})();
