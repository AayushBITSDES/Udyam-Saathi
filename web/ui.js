/* Phone chrome: side menu, voice/text dock mode, and Hindi/English labels. */
(function () {
  "use strict";

  const U = window.Udyam;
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

  // Swaps every data-hi / data-en label, and data-ph-* placeholders.
  function applyLang(lang) {
    const key = lang === "en" ? "en" : "hi";
    document.documentElement.lang = key;
    document.querySelectorAll("[data-hi][data-en]").forEach((node) => {
      node.textContent = node.dataset[key];
    });
    document.querySelectorAll("[data-ph-hi]").forEach((node) => {
      node.placeholder = key === "en" ? node.dataset.phEn : node.dataset.phHi;
    });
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
    $("btn-camera-inline").addEventListener("click", () => U.docs.handleCameraClick());
    $("btn-demo-hero").addEventListener("click", () => U.el.btnDemo.click());
  }

  bind();
  U.ui = { setMode, applyLang, closeMenu };
})();
