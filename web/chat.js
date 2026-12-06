/* The chat: owner bubbles (server transcripts, in send order), assistant, system and error bubbles, and the text box. */

/* Owner bubbles show server transcripts only, in send order. */
(function () {
  "use strict";

  const pending = [];

  const SECURE_MARKER_LABELS = {
    aadhaar: { en: "Aadhaar ✓ sent securely", hi: "आधार ✓ सुरक्षित भेजा" },
    pan: { en: "PAN ✓ sent securely", hi: "पैन ✓ सुरक्षित भेजा" },
    bank_account: { en: "Bank account ✓ sent securely", hi: "बैंक खाता ✓ सुरक्षित भेजा" }
  };

  const SECRET_TRANSCRIPTS = {
    "[AADHAAR ✓]": "aadhaar",
    "[PAN ✓]": "pan",
    "[BANK ACCOUNT ✓]": "bank_account"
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
    const keyMap = { aadhaar: "markerAadhaar", pan: "markerPan", bank_account: "markerBank" };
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

/* Assistant, system, and error bubbles, plus the text box. Owner bubbles are above. */
(function () {
  "use strict";

  const U = window.Udyam;
  const el = U.el;

  function formatTime() {
    return new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }

  function hideWelcome() {
    if (el.welcomeCard && !el.welcomeCard.hidden) {
      el.welcomeCard.hidden = true;
    }
  }

  function scrollTranscript() {
    el.transcript.scrollTop = el.transcript.scrollHeight;
  }

  function appendAssistantBubble(text, lang, audioB64, replyId) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row assistant";
    row.udyamAudio = audioB64 || null;
    row.udyamChunks = [];
    row.udyamText = text;
    if (replyId) row.dataset.replyId = replyId;

    const bubble = document.createElement("div");
    bubble.className = "bubble bubble-assistant";

    const body = document.createElement("span");
    body.className = "bubble-text";
    body.textContent = text;

    const meta = document.createElement("div");
    meta.className = "bubble-meta";

    const replayBtn = document.createElement("button");
    replayBtn.type = "button";
    replayBtn.className = "replay-btn";
    replayBtn.setAttribute("aria-label", U.i18n.t("listenAgain", lang));
    replayBtn.innerHTML = '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11 5 6 9H2v6h4l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/></svg>';
    replayBtn.addEventListener("click", () => {
      replay(row, lang);
    });

    const time = document.createElement("span");
    time.className = "bubble-time";
    time.textContent = formatTime();

    meta.appendChild(replayBtn);
    meta.appendChild(time);
    bubble.appendChild(body);
    bubble.appendChild(meta);
    row.appendChild(bubble);
    row.udyamBody = body;
    el.transcript.appendChild(row);
    scrollTranscript();
    return row;
  }

  let replays = 0;
  function replay(row, lang) {
    const speech = window.Udyam.speech;
    if (row.udyamChunks.length && U.audioQueue.supported()) {
      speech.stop();
      replays += 1;
      const id = `replay-${replays}`;
      row.udyamChunks.forEach((b64, seq) => U.audioQueue.push(id, seq, b64));
      U.audioQueue.end(id).then((played) => {
        if (played || U.audioQueue.isMuted(id)) return;
        row.udyamChunks = []; // None decoded: from now on the browser voice reads it.
        speech.playNow(row.udyamText, lang, row.udyamAudio);
      });
      return;
    }
    speech.playNow(row.udyamText, lang, row.udyamAudio);
  }

  function rowFor(replyId) {
    if (!replyId) return null;
    return Array.from(el.transcript.querySelectorAll(".msg-row.assistant"))
      .find((node) => node.dataset.replyId === replyId) || null;
  }

  // A streamed reply: the bubble opens empty and grows with each assistant_delta.
  function startStream(replyId, lang) {
    const row = rowFor(replyId) || appendAssistantBubble("", lang, null, replyId);
    row.classList.add("is-streaming");
    return row;
  }

  function appendDelta(replyId, text) {
    const row = rowFor(replyId) || startStream(replyId, U.state.lang);
    row.udyamText += text;
    row.udyamBody.textContent = row.udyamText;
    scrollTranscript();
  }

  // The final text replaces what streamed (they match unless a secure value was masked late).
  function finishStream(replyId, text) {
    const row = rowFor(replyId);
    if (!row) return false;
    row.udyamText = text;
    row.udyamBody.textContent = text;
    row.classList.remove("is-streaming");
    return true;
  }

  function addBubbleAudio(replyId, b64) {
    const row = rowFor(replyId);
    if (row && b64) row.udyamChunks.push(b64);
  }

  function tile(list, label, value, wide) {
    if (value == null || value === "") return;
    const wrap = document.createElement("div");
    wrap.className = wide ? "readback-item span-2" : "readback-item";
    const dt = document.createElement("dt");
    dt.className = "readback-label";
    dt.textContent = label;
    const dd = document.createElement("dd");
    dd.className = "readback-value";
    dd.textContent = value == null ? "" : String(value);
    wrap.appendChild(dt);
    wrap.appendChild(dd);
    list.appendChild(wrap);
  }

  function cardRow(title, build) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row assistant";
    const card = document.createElement("section");
    card.className = "readback-card";
    const heading = document.createElement("h3");
    heading.className = "readback-title";
    heading.textContent = title;
    card.setAttribute("aria-label", title);
    card.appendChild(heading);
    build(card);
    row.appendChild(card);
    el.transcript.appendChild(row);
  }

  function showSubmitted(data) {
    const lang = U.state.lang;
    const t = (key) => U.i18n.t(key, lang);
    const info = data && typeof data === "object" ? data : {};
    cardRow(t("certTitle"), (card) => {
      if (info.official !== true) { // The official site's Udyam number is real; the practice one is a sample.
        const sample = document.createElement("p");
        sample.className = "cert-kicker";
        sample.textContent = t("certSample");
        card.appendChild(sample);
      }
      const list = document.createElement("dl");
      list.className = "readback-list";
      tile(list, t("certUrn"), info.urn, true);
      tile(list, t("certEnterprise"), info.enterprise);
      tile(list, t("certOwner"), info.owner);
      tile(list, t("certOrg"), info.org);
      tile(list, t("certType"), info.etype);
      tile(list, t("certActivity"), info.activity);
      tile(list, t("certNic"), info.nic);
      tile(list, t("certDate"), info.date);
      card.appendChild(list);
    });
    cardRow(t("nextTitle"), (card) => {
      const list = document.createElement("ol");
      list.className = "next-steps";
      ["nextKeep", "nextUpdate", "nextItr", "nextLoans"].forEach((key) => {
        const item = document.createElement("li");
        item.textContent = t(key);
        list.appendChild(item);
      });
      card.appendChild(list);
    });
    scrollTranscript();
  }

  function appendSystemNote(text) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row system";
    const bubble = document.createElement("div");
    bubble.className = "bubble-system";
    bubble.textContent = text;
    row.appendChild(bubble);
    el.transcript.appendChild(row);
    scrollTranscript();
  }

  function appendPortalClosed() {
    hideWelcome();
    const lang = U.state.lang;
    const row = document.createElement("div");
    row.className = "msg-row system portal-closed-row";
    const card = document.createElement("div");
    card.className = "bubble-system portal-closed-card";
    const text = document.createElement("p");
    text.className = "portal-closed-text";
    text.textContent = U.i18n.t("portalClosedNotice", lang);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "portal-reopen-btn";
    btn.textContent = U.i18n.t("reopenForm", lang);
    btn.addEventListener("click", () => {
      if (btn.disabled) return;
      if (U.ws.send({ type: "portal_reopen" })) {
        btn.disabled = true;
      }
    });
    card.appendChild(text);
    card.appendChild(btn);
    row.appendChild(card);
    el.transcript.appendChild(row);
    scrollTranscript();
  }

  function markPortalReopened() {
    if (!el.transcript) return;
    el.transcript.querySelectorAll(".portal-closed-card").forEach((card) => {
      card.classList.add("is-reopened");
      const btn = card.querySelector(".portal-reopen-btn");
      if (btn) btn.disabled = true;
    });
  }

  function appendErrorBubble(text) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row system";
    const bubble = document.createElement("div");
    bubble.className = "bubble-error";
    bubble.textContent = text;
    row.appendChild(bubble);
    el.transcript.appendChild(row);
    scrollTranscript();
  }

  function setThinking(on) {
    el.typingIndicator.hidden = !on;
    if (on) scrollTranscript();
  }

  // card: id of the active read-back card when the owner sent it; omit to read it now.
  function sendUserText(rawText, card) {
    const text = (rawText || "").trim();
    if (!text) return;
    const id = U.ws.nextId();
    const cardId = card === undefined ? U.readback.activeId() : card;
    window.Udyam.speech.stop();  // The owner is talking: the reply stops at once.
    U.audioQueue.unlock();
    if (!U.ws.send({ type: "user_text", text, id, card: cardId })) return;
    window.Udyam.chat.placeholder(id);
  }

  function handleSendClick() {
    const val = el.textInput.value;
    if (!val.trim()) return;
    el.textInput.value = "";
    sendUserText(val);
  }

  U.messages = {
    appendAssistantBubble,
    startStream,
    appendDelta,
    finishStream,
    addBubbleAudio,
    showSubmitted,
    appendSystemNote,
    appendPortalClosed,
    markPortalReopened,
    appendErrorBubble,
    setThinking,
    sendUserText,
    handleSendClick
  };
})();
