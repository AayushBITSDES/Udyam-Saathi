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

  function appendAssistantBubble(text, lang, audioB64) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row assistant";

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
    replayBtn.setAttribute("aria-label", lang === "en" ? "Listen again" : "फिर से सुनें");
    replayBtn.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11 5 6 9H2v6h4l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/></svg>';
    replayBtn.addEventListener("click", () => {
      window.Udyam.speech.playNow(text, lang, audioB64);
    });

    const time = document.createElement("span");
    time.className = "bubble-time";
    time.textContent = formatTime();

    meta.appendChild(replayBtn);
    meta.appendChild(time);
    bubble.appendChild(body);
    bubble.appendChild(meta);
    row.appendChild(bubble);
    el.transcript.appendChild(row);
    scrollTranscript();
  }

  function appendReadback(lang, items) {
    hideWelcome();
    const english = lang === "en";
    const row = document.createElement("div");
    row.className = "msg-row assistant";
    const card = document.createElement("section");
    card.className = "readback-card";
    const title = document.createElement("h3");
    title.className = "readback-title";
    title.textContent = english ? "Please check" : "कृपया जाँचें";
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

  function sendUserText(rawText) {
    const text = (rawText || "").trim();
    if (!text) return;
    const id = U.ws.nextId();
    if (!U.ws.send({ type: "user_text", text, id })) return;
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
    appendReadback,
    appendSystemNote,
    appendErrorBubble,
    setThinking,
    sendUserText,
    handleSendClick
  };
})();
