/* Assistant, system, and error bubbles, plus the text box. Owner bubbles live in chat-bubbles.js. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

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
    bubble.textContent = text;

    const footer = document.createElement("div");
    footer.className = "msg-footer";

    const replayBtn = document.createElement("button");
    replayBtn.type = "button";
    replayBtn.className = "replay-btn";
    replayBtn.innerHTML = "<span>🔊</span><span>Listen / सुनें</span>";
    replayBtn.addEventListener("click", () => {
      window.Udyam.speech.playNow(text, lang, audioB64);
    });

    footer.appendChild(replayBtn);
    row.appendChild(bubble);
    row.appendChild(footer);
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
    const row = document.createElement("div");
    row.className = "msg-row system";
    const bubble = document.createElement("div");
    bubble.className = "bubble bubble-system";
    bubble.textContent = text;
    row.appendChild(bubble);
    el.transcript.appendChild(row);
    scrollTranscript();
  }

  function appendErrorBubble(text) {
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
    if (!U.ws.send({ type: "user_text", text })) return;
    window.Udyam.chat.placeholder();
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
