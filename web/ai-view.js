/* "What the AI sees" panel. */
(function () {
  "use strict";

  const U = window.Udyam;
  const el = U.el;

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

  U.aiView = { setText, toggle, close };
})();
