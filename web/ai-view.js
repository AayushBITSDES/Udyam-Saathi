/* "What the AI sees" panel. Its copy is in i18n-panel.js and follows the owner's language. */
(function () {
  "use strict";

  const U = window.Udyam;
  const el = U.el;
  let text = null; // null: nothing sent yet, so the explanation shows.

  function t(key) {
    return U.i18n.t(key, U.state.lang);
  }

  function render() {
    el.aiViewText.textContent = text === null ? t("aiViewEmpty") : (text || t("aiViewBlank"));
  }

  function reset() {
    text = null;
    render();
  }

  function setText(value) {
    text = typeof value === "string" ? value : "";
    render();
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

  U.aiView = { setText, reset, toggle, close, render };
})();
