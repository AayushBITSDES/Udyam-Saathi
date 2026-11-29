/* "What the AI sees" panel. */
(function () {
  "use strict";

  const U = window.Udyam;
  const el = U.el;

  const EMPTY = "No message sent to the AI yet. Values entered in the secure box (Aadhaar, PAN, bank account) are masked. What you type or say in chat goes to the AI as is.";

  function reset() {
    el.aiViewText.textContent = EMPTY;
  }

  function setText(text) {
    el.aiViewText.textContent = text || "(empty)";
  }

  function toggle() {
    const open = el.aiViewPanel.hidden;
    el.aiViewPanel.hidden = !open;
    el.btnAiView.setAttribute("aria-expanded", String(open));
  }

  function close() {
    el.aiViewPanel.hidden = true;
    el.btnAiView.setAttribute("aria-expanded", "false");
  }

  U.aiView = { setText, reset, toggle, close };
})();
