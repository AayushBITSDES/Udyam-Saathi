/* Phone chrome: document photos, the side menu and dock, and the language picker. */

/* Document photo, offered where it is needed: the secure box (Aadhaar, PAN, bank account) and the IFSC
   question (passbook). The kind is known, so the photo is downscaled and sent as a document message. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  let docEpoch = 0;

  function pickFor(kind) {
    state.docPreset = null;
    if (!state.config.sarvam) {
      U.showToast("Sarvam key not set: document photo reading is unavailable / Sarvam कुंजी सेट नहीं है");
      return;
    }
    state.docPreset = kind;
    el.fileCamera.value = "";
    el.fileCamera.click();
  }

  function handleFileSelected(e) {
    const file = e.target.files && e.target.files[0];
    const kind = state.docPreset;
    state.docPreset = null;
    el.fileCamera.value = "";
    if (!file || !kind) return;
    state.pendingDocFile = file;
    submitDocument(kind);
  }

  // Line drawings of the three documents, inside camera-viewfinder corners. Generic shapes, no official marks.
  const ART = {
    aadhaar: '<rect x="9" y="9" width="46" height="28" rx="4"/><rect x="14" y="14" width="10" height="12" rx="1.5"/>' +
      '<path d="M29 16h20M29 21h14M29 26h17M14 31h7M24 31h7M34 31h7"/>',
    pan: '<rect x="9" y="9" width="46" height="28" rx="4"/><path d="M9 15h46"/><rect x="14" y="19" width="9" height="11" rx="1.5"/>' +
      '<path d="M28 21h18M28 26h11M39 32c2-3 4 2 6-1s3 1 5-1"/>',
    passbook: '<path d="M32 12v26M10 12c8-3 15-3 22 0v26c-7-3-14-3-22 0zM32 12c7-3 14-3 22 0v26c-8-3-15-3-22 0z"/>' +
      '<path d="M15 18h12M15 23h12M15 28h8M37 18h12M37 23h12M37 28h8"/>',
  };
  const FINDER = '<path class="doc-finder" d="M2 9V5a3 3 0 0 1 3-3h4M55 2h4a3 3 0 0 1 3 3v4M62 37v4a3 3 0 0 1-3 3h-4M9 44H5a3 3 0 0 1-3-3v-4"/>';
  const CAMERA = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" ' +
    'stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/>' +
    '<circle cx="12" cy="13" r="4"/></svg>';

  function art(kind) {
    return `<svg class="doc-art" viewBox="0 0 64 46" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" ` +
      `stroke-linejoin="round" aria-hidden="true">${FINDER}<g class="doc-shape">${ART[kind] || ART.aadhaar}</g></svg>`;
  }

  // A card that asks for a photo of one document: in the secure box and under the assistant's question.
  function captureCard(kind) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "doc-capture";
    card.dataset.kind = kind;
    card.innerHTML = `<span class="doc-capture-art">${art(kind)}</span><span class="doc-capture-text"><strong></strong>` +
      `<small></small></span><span class="doc-capture-cam" aria-hidden="true">${CAMERA}</span>`;
    card.querySelector("strong").textContent = U.tr(`${kind}Photo`);
    card.querySelector("small").textContent = U.tr("photoHint");
    card.addEventListener("click", () => pickFor(kind));
    return card;
  }

  function mountCapture(slot, kind) {
    slot.replaceChildren(captureCard(kind));
  }

  // The owner's side of the chat while the server reads this upload; document_read or an error with
  // the same id ends it.
  function showReading(kind, id) {
    const welcome = document.getElementById("welcome-card");
    if (welcome) welcome.hidden = true;
    const row = document.createElement("div");
    row.className = "msg-row owner doc-reading-row";
    row.dataset.docId = id;
    row.dataset.kind = kind;
    row.innerHTML = `<div class="doc-reading"><span class="doc-reading-art">${art(kind)}<i class="doc-scan"></i></span>` +
      `<span class="doc-reading-text"></span></div>`;
    row.querySelector(".doc-reading-text").textContent = U.tr("readingPhoto");
    el.transcript.appendChild(row);
    el.transcript.scrollTop = el.transcript.scrollHeight;
  }

  function readingRow(id) {
    if (!id) return null;
    return Array.from(el.transcript.querySelectorAll(".doc-reading-row:not(.is-done)"))
      .find((row) => row.dataset.docId === id) || null;
  }

  // The server read this upload.
  function doneReading(id) {
    const row = readingRow(id);
    if (!row) return;
    row.classList.remove("is-failed");
    row.classList.add("is-done");
    row.querySelector(".doc-reading-text").textContent = U.tr("photoRead");
  }

  // This upload could not be read: say so and keep a retry on the chip.
  function failedReading(id) {
    const row = readingRow(id);
    if (!row || row.classList.contains("is-failed")) return;
    row.classList.add("is-failed");
    row.querySelector(".doc-reading-text").textContent = U.tr("photoFailed");
    const retry = document.createElement("button");
    retry.type = "button";
    retry.className = "doc-retry";
    retry.textContent = U.tr("tryAgain");
    retry.addEventListener("click", () => {
      row.remove();
      pickFor(row.dataset.kind);
    });
    row.querySelector(".doc-reading").appendChild(retry);
  }

  function cancelPending() {
    docEpoch += 1;
    state.docPreset = null;
    state.pendingDocFile = null;
  }

  async function submitDocument(kind) {
    const file = state.pendingDocFile;
    state.pendingDocFile = null;
    if (!file) return;
    // The photo replaces typing: close the secure box (which tells the server, so listening can resume).
    if (state.currentSecureKind) U.secure.closeSecureSheet();

    const epoch = docEpoch;
    try {
      const { b64, mime } = await prepareImagePayload(file);
      if (epoch !== docEpoch) return;
      const id = U.ws.nextId();
      if (!U.ws.send({ type: "document", kind, b64, mime, id })) return;
      if (state.inputBox && state.inputBox.kind === "photo") U.choices.answered(state.inputBox.id);
      showReading(kind, id);
    } catch (_) {
      if (epoch !== docEpoch) return;
      U.showToast(U.tr("photoFormat"));
    }
  }

  // Sarvam reads JPEG and PNG. Those go as they are when small; anything else the browser can open (WebP,
  // HEIC on some phones) and large photos are redrawn as a JPEG. A file it can't open is refused here.
  async function prepareImagePayload(file) {
    if (["image/jpeg", "image/png"].includes(file.type) && file.size <= 1400000) {
      return { b64: await U.blobToBase64(file), mime: file.type };
    }
    const img = await loadImageFromFile(file);
    const scale = Math.min(1, 1600 / Math.max(img.width, img.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.width * scale));
    canvas.height = Math.max(1, Math.round(img.height * scale));
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
    if (!blob) throw new Error("unreadable image");
    return { b64: await U.blobToBase64(blob), mime: "image/jpeg" };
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

  U.docs = {
    handleFileSelected, cancelPending, submitDocument, pickFor, captureCard, mountCapture, showReading, doneReading,
    failedReading
  };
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
    document.querySelectorAll("[data-i18n-title]").forEach((node) => {
      node.setAttribute("title", U.i18n.t(node.dataset.i18nTitle, key));
    });
    document.querySelectorAll("[data-i18n-alt]").forEach((node) => {
      node.setAttribute("alt", U.i18n.t(node.dataset.i18nAlt, key));
    });
    const trust = document.getElementById("secure-trust-text");
    if (trust && state.currentInput) {
      trust.textContent = U.i18n.t("inputTrust", key);
    }
    if (U.el.btnLangProceed) U.el.btnLangProceed.textContent = U.i18n.proceedText(key);
    if (U.aiView) U.aiView.render();
    if (U.live) U.live.render();
    if (U.progress) U.progress.updateProgressSummary();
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
    if (U.config) U.config.setLang(selectedCode, false);
    else U.ui.applyLang(selectedCode);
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
