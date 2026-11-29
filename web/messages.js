/* Assistant, system, and error bubbles, plus the text box. Owner bubbles live in chat-bubbles.js. */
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
      row.udyamChunks.forEach((b64, seq) => U.audioQueue.push(`replay-${replays}`, seq, b64));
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

  function appendReadback(lang, items) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row assistant";
    const card = document.createElement("section");
    card.className = "readback-card";
    const title = document.createElement("h3");
    title.className = "readback-title";
    title.textContent = U.i18n.t("pleaseCheck", lang);
    card.setAttribute("aria-label", title.textContent);
    const list = document.createElement("dl");
    list.className = "readback-list";
    const rows = Array.isArray(items) ? items : [];
    rows.forEach((item) => {
      if (!item || typeof item !== "object") return;
      const name = typeof item.name === "string" ? item.name : "";
      const wrap = document.createElement("div");
      wrap.className = "readback-item";
      const label = document.createElement("dt");
      label.className = "readback-label";
      label.textContent = U.progress.fieldLabel(name);
      const value = document.createElement("dd");
      value.className = "readback-value";
      value.textContent = item.display == null ? "" : String(item.display);
      wrap.appendChild(label);
      wrap.appendChild(value);
      list.appendChild(wrap);
    });
    card.appendChild(title);
    card.appendChild(list);
    row.appendChild(card);
    el.transcript.appendChild(row);
    scrollTranscript();
  }

  function tile(list, label, value, wide) {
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
      const sample = document.createElement("p");
      sample.className = "cert-kicker";
      sample.textContent = t("certSample");
      card.appendChild(sample);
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
    appendReadback,
    showSubmitted,
    appendSystemNote,
    appendErrorBubble,
    setThinking,
    sendUserText,
    handleSendClick
  };
})();
