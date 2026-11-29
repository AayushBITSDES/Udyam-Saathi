/* Owner bubbles show server transcripts only, in send order. */
(function () {
  "use strict";

  const pending = [];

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
    if (idx >= 0) {
      const [{ bubble }] = pending.splice(idx, 1);
      if (bubble && bubble.isConnected) {
        const body = bubble.querySelector(".bubble-text");
        const time = bubble.querySelector(".bubble-time");
        if (body) body.textContent = text || "";
        if (time) time.textContent = formatTime();
        bubble.removeAttribute("aria-busy");
        scroll();
        return;
      }
    }
    appendOwner(text || "");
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
  window.Udyam.chat = { placeholder, transcript, dropPlaceholder, discard };
})();
