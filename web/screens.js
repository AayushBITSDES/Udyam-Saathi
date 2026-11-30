/* Phone chrome: the document photo sheet, side menu and dock, and the language picker. */

/* Document photo: kind picker, downscale, then a document message on the socket. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  let docEpoch = 0;

  function handleCameraClick() {
    openPicker(null);
  }

  function openPicker(preset) {
    state.docPreset = null;
    if (!state.config.sarvam) {
      U.showToast("Sarvam key not set: document photo reading is unavailable / Sarvam कुंजी सेट नहीं है");
      return;
    }
    state.docPreset = preset;
    el.fileCamera.value = "";
    el.fileCamera.click();
  }

  // From the IFSC buttons: the kind is already known, so the photo goes without the kind picker.
  function pickFor(kind) {
    openPicker(kind);
  }

  function handleFileSelected(e) {
    const file = e.target.files && e.target.files[0];
    const preset = state.docPreset;
    state.docPreset = null;
    if (!file) return;
    state.pendingDocFile = file;
    if (preset) {
      submitDocument(preset);
      return;
    }
    el.docFileName.textContent = file.name || "Selected photo";
    el.docSheet.hidden = false;
  }

  function closeDocSheet() {
    el.docSheet.hidden = true;
    state.pendingDocFile = null;
    el.fileCamera.value = "";
  }

  function cancelPending() {
    docEpoch += 1;
    state.docPreset = null;
    closeDocSheet();
  }

  async function submitDocument(kind) {
    const file = state.pendingDocFile;
    closeDocSheet();
    if (!file) return;

    const epoch = docEpoch;
    try {
      const { b64, mime } = await prepareImagePayload(file);
      if (epoch !== docEpoch) return;
      if (!U.ws.send({ type: "document", kind, b64, mime, id: U.ws.nextId() })) return;
      U.messages.appendSystemNote(`Sent ${kind.toUpperCase()} photo for reading / फ़ोटो भेजी गई`);
    } catch (_) {
      if (epoch !== docEpoch) return;
      U.showToast("Failed to read photo / फ़ोटो पढ़ने में समस्या हुई");
    }
  }

  async function prepareImagePayload(file) {
    const defaultMime = file.type || "image/jpeg";
    if (file.size <= 1400000) {
      const b64 = await U.blobToBase64(file);
      return { b64, mime: defaultMime };
    }

    // Downscale large camera photos so WS payload stays fast and within limits
    try {
      const img = await loadImageFromFile(file);
      const maxDim = 1600;
      const scale = Math.min(1, maxDim / Math.max(img.width, img.height));
      const w = Math.max(1, Math.round(img.width * scale));
      const h = Math.max(1, Math.round(img.height * scale));
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0, w, h);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
      if (blob) {
        const b64 = await U.blobToBase64(blob);
        return { b64, mime: "image/jpeg" };
      }
    } catch (_) {
      // Fallback to raw file
    }

    const b64 = await U.blobToBase64(file);
    return { b64, mime: defaultMime };
  }

  function loadImageFromFile(file) {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => {
        URL.revokeObjectURL(url);
        resolve(img);
      };
      img.onerror = (err) => {
        URL.revokeObjectURL(url);
        reject(err);
      };
      img.src = url;
    });
  }

  U.docs = { handleCameraClick, handleFileSelected, closeDocSheet, cancelPending, submitDocument, pickFor };
})();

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

  // Swaps every i18n label and placeholder using t() in base.js (with English fallback).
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

/* Language picker screen (01-language.png): all 10 languages selectable. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  const STORAGE_KEY = "udyam_lang";

  const CARDS = [
    {
      code: "en",
      label: "English",
      font: '"Anek Latin", sans-serif',
      enabled: true,
      svg: "assets/figma/lang-en-Aa-grey.svg",
      selectedSvg: "assets/figma/lang-en-Aa.svg",
      w: 64,
      h: 40
    },
    {
      code: "hi",
      label: "हिंदी",
      font: '"Anek Devanagari", sans-serif',
      enabled: true,
      svg: "assets/figma/lang-hi-glyph.svg",
      selectedSvg: "assets/figma/lang-hi-glyph-blue.svg",
      w: 56,
      h: 40
    },
    {
      code: "kn",
      label: "ಕನ್ನಡ",
      font: '"Anek Kannada", sans-serif',
      enabled: true,
      svg: "assets/figma/lang-kn-te-glyph.svg",
      selectedSvg: "assets/figma/lang-kn-te-glyph-blue.svg",
      w: 56,
      h: 40
    },
    {
      code: "gu",
      label: "ગુજરાતી",
      font: '"Anek Gujarati", sans-serif',
      enabled: true,
      svg: "assets/figma/lang-gu-glyph.svg",
      selectedSvg: "assets/figma/lang-gu-glyph-blue.svg",
      w: 58.3568,
      h: 42.1075
    },
    {
      code: "bn",
      label: "বাংলা",
      font: '"Anek Bangla", sans-serif',
      enabled: true,
      svg: "assets/figma/lang-bn-glyph.svg",
      selectedSvg: "assets/figma/lang-bn-glyph-blue.svg",
      w: 56,
      h: 40
    },
    {
      code: "mr",
      label: "मराठी",
      font: '"Anek Devanagari", sans-serif',
      enabled: true,
      svg: "assets/figma/lang-mr-glyph.svg",
      selectedSvg: "assets/figma/lang-mr-glyph-blue.svg",
      w: 56,
      h: 40
    },
    {
      code: "te",
      label: "తెలుగు",
      font: '"Anek Telugu", sans-serif',
      enabled: true,
      svg: "assets/figma/lang-kn-te-glyph.svg",
      selectedSvg: "assets/figma/lang-kn-te-glyph-blue.svg",
      w: 56,
      h: 40
    },
    {
      code: "ta",
      label: "தமிழ்",
      font: '"Anek Tamil", sans-serif',
      enabled: true,
      svg: "assets/figma/lang-ta-glyph.svg",
      selectedSvg: "assets/figma/lang-ta-glyph-blue.svg",
      w: 56,
      h: 40.096
    },
    {
      code: "pa",
      label: "ਪੰਜਾਬੀ",
      font: '"Anek Gurmukhi", sans-serif',
      enabled: true,
      textGlyph: "ਅ",
      glyphClass: "lang-glyph-pa"
    },
    {
      code: "ml",
      label: "മലയാളം",
      font: '"Anek Malayalam", sans-serif',
      enabled: true,
      textGlyph: "അ",
      glyphClass: "lang-glyph-ml"
    }
  ];

  let selectedCode = "en";

  function readSavedLang() {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      return U.i18n.isSupported(saved) ? saved : null;
    } catch (_) {
      return null;
    }
  }

  function writeSavedLang(lang) {
    try {
      window.localStorage.setItem(STORAGE_KEY, lang);
    } catch (_) {
      // Storage may be disabled in private mode.
    }
  }

  function renderCards() {
    el.langGrid.innerHTML = "";
    CARDS.forEach((card) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "lang-card";
      btn.dataset.code = card.code;
      btn.setAttribute("role", "radio");

      const label = document.createElement("span");
      label.className = "lang-label";
      label.style.fontFamily = card.font;
      label.textContent = card.label;
      btn.appendChild(label);

      if (card.svg) {
        const img = document.createElement("img");
        img.className = "lang-glyph";
        img.src = card.svg;
        img.alt = "";
        img.setAttribute("width", String(card.w));
        img.setAttribute("height", String(card.h));
        img.style.width = `${card.w}px`;
        img.style.height = `${card.h}px`;
        btn.appendChild(img);
      } else if (card.textGlyph) {
        const glyph = document.createElement("span");
        glyph.className = `lang-glyph-text ${card.glyphClass}`;
        glyph.setAttribute("aria-hidden", "true");
        glyph.textContent = card.textGlyph;
        btn.appendChild(glyph);
      }

      if (card.enabled) {
        btn.addEventListener("click", () => select(card.code));
      } else {
        btn.setAttribute("aria-disabled", "true");
        btn.tabIndex = -1;
      }

      el.langGrid.appendChild(btn);
    });
  }

  function select(code) {
    selectedCode = U.i18n.normalize(code);
    el.langGrid.querySelectorAll(".lang-card").forEach((node) => {
      const card = CARDS.find((c) => c.code === node.dataset.code);
      if (!card || !card.enabled) return;
      const isSelected = card.code === selectedCode;
      node.classList.toggle("is-selected", isSelected);
      node.setAttribute("aria-checked", String(isSelected));
      const img = node.querySelector("img.lang-glyph");
      if (img) {
        img.src = isSelected ? card.selectedSvg : card.svg;
      }
    });
    el.btnLangProceed.textContent = U.i18n.proceedText(selectedCode);
  }

  function open(code) {
    select(code || state.lang || "en");
    el.phone.dataset.screen = "picker";
  }

  function close() {
    el.phone.dataset.screen = "chat";
  }

  function init() {
    renderCards();
    el.btnLangProceed.addEventListener("click", () => {
      writeSavedLang(selectedCode);
      U.config.setLang(selectedCode, true);
      close();
    });

    const saved = readSavedLang();
    if (saved) {
      U.config.setLang(saved, false);
      close();
    } else {
      open("en");
    }
  }

  U.picker = { init, open, close, select };
})();
