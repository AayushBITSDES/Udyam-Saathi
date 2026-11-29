/* Owner bubbles show server transcripts only, in send order. */
(function () {
  "use strict";

  const pending = [];

  function transcriptEl() {
    return document.getElementById("transcript");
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
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row owner";
    const bubble = document.createElement("div");
    bubble.className = "bubble bubble-owner";
    bubble.textContent = text;
    row.appendChild(bubble);
    transcriptEl().appendChild(row);
    scroll();
    return bubble;
  }

  function placeholder() {
    const bubble = appendOwner("…");
    bubble.setAttribute("aria-busy", "true");
    pending.push(bubble);
  }

  function transcript(text) {
    const bubble = pending.shift();
    if (bubble && bubble.isConnected) {
      bubble.textContent = text || "";
      bubble.removeAttribute("aria-busy");
      scroll();
      return;
    }
    appendOwner(text || "");
  }

  function dropPlaceholder() {
    const bubble = pending.shift();
    if (bubble && bubble.parentElement) bubble.parentElement.remove();
  }

  function discard() {
    while (pending.length) dropPlaceholder();
  }

  window.Udyam = window.Udyam || {};
  window.Udyam.chat = { placeholder, transcript, dropPlaceholder, discard };
})();
