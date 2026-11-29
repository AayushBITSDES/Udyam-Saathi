/* Languages, codes and t(key): strings live in i18n-north.js, i18n-south.js and per-feature files. */
(function () {
  "use strict";

  const LANG_NAMES = {
    en: "English", hi: "हिंदी", kn: "ಕನ್ನಡ", gu: "ગુજરાતી", bn: "বাংলা",
    mr: "मराठी", te: "తెలుగు", ta: "தமிழ்", pa: "ਪੰਜਾਬੀ", ml: "മലയാളം"
  };

  const PROCEED = {
    en: "Proceed in English", hi: "हिंदी में आगे बढ़ें", kn: "ಕನ್ನಡದಲ್ಲಿ ಮುಂದುವರಿಯಿರಿ",
    gu: "ગુજરાતીમાં આગળ વધો", bn: "বাংলায় এগিয়ে যান", mr: "मराठीत पुढे जा",
    te: "తెలుగులో కొనసాగండి", ta: "தமிழில் தொடரவும்", pa: "ਪੰਜਾਬੀ ਵਿੱਚ ਅੱਗੇ ਵਧੋ",
    ml: "മലയാളത്തിൽ തുടരുക"
  };

  const STRINGS = (window.Udyam = window.Udyam || {}).strings = window.Udyam.strings || {};

  function isSupported(code) {
    return typeof code === "string" && Object.prototype.hasOwnProperty.call(LANG_NAMES, code);
  }

  function normalize(code) {
    if (typeof code === "string") {
      const base = code.trim().toLowerCase().split("-")[0];
      if (isSupported(base)) return base;
    }
    return "en";
  }

  function bcp47(code) { return `${normalize(code)}-IN`; }
  function langName(code) { return LANG_NAMES[normalize(code)]; }
  function proceedText(code) { return PROCEED[normalize(code)] || PROCEED.en; }

  function t(key, code) {
    const table = STRINGS[normalize(code)] || STRINGS.en;
    return (Object.prototype.hasOwnProperty.call(table, key) && table[key]) ? table[key] : (STRINGS.en[key] || "");
  }

  window.Udyam = window.Udyam || {};
  window.Udyam.i18n = { LANGS: Object.keys(LANG_NAMES), isSupported, normalize, bcp47, langName, proceedText, t };
})();
