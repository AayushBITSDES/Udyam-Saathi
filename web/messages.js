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
    appendSystemNote,
    appendErrorBubble,
    setThinking,
    sendUserText,
    handleSendClick
  };
})();
