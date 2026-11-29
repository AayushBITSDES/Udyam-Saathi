/* Phone chrome: side menu, voice/text dock mode, audio toggle, and Hindi/English labels. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const $ = (id) => document.getElementById(id);
  const menu = $("menu-backdrop");
  const btnMenu = $("btn-menu");
  const dock = $("dock");

  function openMenu() {
    menu.hidden = false;
    btnMenu.setAttribute("aria-expanded", "true");
  }

  function closeMenu() {
    menu.hidden = true;
    btnMenu.setAttribute("aria-expanded", "false");
  }

  function setMode(mode) {
    dock.dataset.mode = mode === "text" ? "text" : "voice";
    if (mode === "text") U.el.textInput.focus();
  }

  function toggleAudio() {
    state.audioEnabled = !state.audioEnabled;
    if (!state.audioEnabled) {
      U.speech.stop();
    }
    if (U.el.btnAudio) {
      U.el.btnAudio.setAttribute("aria-pressed", String(state.audioEnabled));
    }
    if (U.el.audioSide) {
      U.el.audioSide.classList.toggle("is-muted", !state.audioEnabled);
    }
  }

  // Swaps every i18n label and placeholder using web/i18n.js (with English fallback).
  function applyLang(lang) {
    const key = U.i18n.normalize(lang);
    document.documentElement.lang = key;
    document.querySelectorAll("[data-i18n], [data-hi][data-en]").forEach((node) => {
      const i18nKey = node.dataset.i18n;
      if (i18nKey) {
        node.textContent = U.i18n.t(i18nKey, key);
      } else {
        node.textContent = node.dataset[key] || node.dataset.en;
      }
    });
    document.querySelectorAll("[data-i18n-ph], [data-ph-hi]").forEach((node) => {
      const i18nKey = node.dataset.i18nPh;
      if (i18nKey) {
        node.placeholder = U.i18n.t(i18nKey, key);
      } else {
        node.placeholder = key === "hi" ? node.dataset.phHi : node.dataset.phEn;
      }
    });
    document.querySelectorAll("[data-i18n-aria]").forEach((node) => {
      node.setAttribute("aria-label", U.i18n.t(node.dataset.i18nAria, key));
    });
    if (U.aiView) U.aiView.render();
  }

  function bind() {
    btnMenu.addEventListener("click", openMenu);
    $("btn-menu-close").addEventListener("click", closeMenu);
    menu.addEventListener("click", (e) => {
      if (e.target === menu || e.target.closest(".menu-item")) closeMenu();
    });
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !menu.hidden) closeMenu();
    });
    $("btn-type").addEventListener("click", () => setMode("text"));
    $("btn-voice-back").addEventListener("click", () => setMode("voice"));
    $("btn-audio").addEventListener("click", toggleAudio);
    $("btn-demo-hero").addEventListener("click", () => U.el.btnDemo.click());
  }

  bind();
  U.ui = { setMode, applyLang, closeMenu, toggleAudio };
})();
