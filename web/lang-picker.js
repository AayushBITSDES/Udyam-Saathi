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
