/* The privacy receipt: a card in the chat saying what this conversation sent to the AI and what it kept from it
   (`privacy_receipt`). It follows Submit, and the menu's "Privacy receipt" asks for it at any time. The server
   sends counts only. Strings are here, all 10 languages. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const S = U.strings = U.strings || {};
  const ADD = {
    en: {
      rcptTitle: "Privacy receipt", rcptMessages: "Messages sent to the AI", rcptHidden: "IDs masked before reaching the AI",
      rcptPhotos: "Photos read, then deleted", rcptVault: "Kept in the secure box, never sent to the AI: {list}",
      rcptVaultNone: "No Aadhaar, PAN or bank account entered yet.",
      rcptOtp: "OTPs: typed by you on the form, never sent to the AI.",
      rcptNothing: "This app saves nothing. Closing this page clears it all.",
      kindAadhaar: "Aadhaar", kindPan: "PAN", kindBank: "bank account"
    },
    hi: {
      rcptTitle: "प्राइवेसी रसीद", rcptMessages: "AI को भेजे गए संदेश", rcptHidden: "AI तक पहुँचने से पहले छिपाए गए ID",
      rcptPhotos: "पढ़कर हटाई गई फ़ोटो", rcptVault: "सुरक्षित बॉक्स में रहे, AI को कभी नहीं भेजे गए: {list}",
      rcptVaultNone: "अभी तक आधार, पैन या बैंक खाता नहीं डाला गया।",
      rcptOtp: "OTP: आपने खुद फ़ॉर्म में डाला, AI को कभी नहीं भेजा गया।",
      rcptNothing: "यह ऐप कुछ भी सेव नहीं करता। पेज बंद करते ही सब मिट जाता है।",
      kindAadhaar: "आधार", kindPan: "पैन", kindBank: "बैंक खाता"
    },
    gu: {
      rcptTitle: "પ્રાઇવસી રસીદ", rcptMessages: "AI ને મોકલેલા સંદેશ", rcptHidden: "AI સુધી પહોંચતા પહેલાં છુપાવેલા ID",
      rcptPhotos: "વાંચીને કાઢી નાખેલા ફોટા", rcptVault: "સુરક્ષિત બોક્સમાં રહ્યા, AI ને ક્યારેય ન મોકલ્યા: {list}",
      rcptVaultNone: "હજી આધાર, પાન કે બેંક ખાતું નાખ્યું નથી.",
      rcptOtp: "OTP: તમે જાતે ફોર્મમાં નાખ્યો, AI ને ક્યારેય ન મોકલ્યો.",
      rcptNothing: "આ એપ કંઈ સેવ કરતી નથી. પેજ બંધ કરતાં બધું ભૂંસાઈ જાય છે.",
      kindAadhaar: "આધાર", kindPan: "પાન", kindBank: "બેંક ખાતું"
    },
    bn: {
      rcptTitle: "প্রাইভেসি রসিদ", rcptMessages: "AI-কে পাঠানো বার্তা", rcptHidden: "AI-তে পৌঁছানোর আগে লুকানো ID",
      rcptPhotos: "পড়ে মুছে ফেলা ছবি", rcptVault: "সুরক্ষিত বাক্সে রইল, AI-কে কখনও পাঠানো হয়নি: {list}",
      rcptVaultNone: "এখনও আধার, প্যান বা ব্যাংক অ্যাকাউন্ট দেওয়া হয়নি।",
      rcptOtp: "OTP: আপনি নিজে ফর্মে লিখেছেন, AI-কে কখনও পাঠানো হয়নি।",
      rcptNothing: "এই অ্যাপ কিছুই সেভ করে না। পেজ বন্ধ করলেই সব মুছে যায়।",
      kindAadhaar: "আধার", kindPan: "প্যান", kindBank: "ব্যাংক অ্যাকাউন্ট"
    },
    mr: {
      rcptTitle: "प्रायव्हसी पावती", rcptMessages: "AI ला पाठवलेले संदेश", rcptHidden: "AI पर्यंत पोहोचण्याआधी लपवलेले ID",
      rcptPhotos: "वाचून हटवलेले फोटो", rcptVault: "सुरक्षित बॉक्समध्ये राहिले, AI ला कधीही पाठवले नाही: {list}",
      rcptVaultNone: "अजून आधार, पॅन किंवा बँक खाते टाकलेले नाही.",
      rcptOtp: "OTP: तुम्ही स्वतः फॉर्ममध्ये टाकला, AI ला कधीही पाठवला नाही.",
      rcptNothing: "हे ॲप काहीही सेव्ह करत नाही. पेज बंद केल्यावर सर्व पुसले जाते.",
      kindAadhaar: "आधार", kindPan: "पॅन", kindBank: "बँक खाते"
    },
    pa: {
      rcptTitle: "ਪ੍ਰਾਈਵੇਸੀ ਰਸੀਦ", rcptMessages: "AI ਨੂੰ ਭੇਜੇ ਸੁਨੇਹੇ", rcptHidden: "AI ਤੱਕ ਪਹੁੰਚਣ ਤੋਂ ਪਹਿਲਾਂ ਲੁਕਾਏ ID",
      rcptPhotos: "ਪੜ੍ਹ ਕੇ ਮਿਟਾਈਆਂ ਫ਼ੋਟੋਆਂ", rcptVault: "ਸੁਰੱਖਿਅਤ ਬਾਕਸ ਵਿੱਚ ਰਹੇ, AI ਨੂੰ ਕਦੇ ਨਹੀਂ ਭੇਜੇ: {list}",
      rcptVaultNone: "ਹਾਲੇ ਆਧਾਰ, ਪੈਨ ਜਾਂ ਬੈਂਕ ਖਾਤਾ ਨਹੀਂ ਪਾਇਆ।",
      rcptOtp: "OTP: ਤੁਸੀਂ ਖੁਦ ਫ਼ਾਰਮ ਵਿੱਚ ਪਾਇਆ, AI ਨੂੰ ਕਦੇ ਨਹੀਂ ਭੇਜਿਆ।",
      rcptNothing: "ਇਹ ਐਪ ਕੁਝ ਵੀ ਸੇਵ ਨਹੀਂ ਕਰਦੀ। ਪੇਜ ਬੰਦ ਕਰਦੇ ਹੀ ਸਭ ਮਿਟ ਜਾਂਦਾ ਹੈ।",
      kindAadhaar: "ਆਧਾਰ", kindPan: "ਪੈਨ", kindBank: "ਬੈਂਕ ਖਾਤਾ"
    },
    kn: {
      rcptTitle: "ಗೌಪ್ಯತೆ ರಸೀದಿ", rcptMessages: "AI ಗೆ ಕಳುಹಿಸಿದ ಸಂದೇಶಗಳು", rcptHidden: "AI ತಲುಪುವ ಮೊದಲು ಮರೆಮಾಡಿದ ID",
      rcptPhotos: "ಓದಿ ಅಳಿಸಿದ ಫೋಟೋಗಳು", rcptVault: "ಸುರಕ್ಷಿತ ಬಾಕ್ಸ್‌ನಲ್ಲೇ ಉಳಿದವು, AI ಗೆ ಎಂದೂ ಕಳುಹಿಸಿಲ್ಲ: {list}",
      rcptVaultNone: "ಇನ್ನೂ ಆಧಾರ್, PAN ಅಥವಾ ಬ್ಯಾಂಕ್ ಖಾತೆ ಹಾಕಿಲ್ಲ.",
      rcptOtp: "OTP: ನೀವೇ ಫಾರ್ಮ್‌ನಲ್ಲಿ ಹಾಕಿದ್ದು, AI ಗೆ ಎಂದೂ ಕಳುಹಿಸಿಲ್ಲ.",
      rcptNothing: "ಈ ಆ್ಯಪ್ ಏನನ್ನೂ ಉಳಿಸುವುದಿಲ್ಲ. ಪುಟ ಮುಚ್ಚಿದರೆ ಎಲ್ಲವೂ ಅಳಿಸಿಹೋಗುತ್ತದೆ.",
      kindAadhaar: "ಆಧಾರ್", kindPan: "PAN", kindBank: "ಬ್ಯಾಂಕ್ ಖಾತೆ"
    },
    te: {
      rcptTitle: "గోప్యత రసీదు", rcptMessages: "AI కి పంపిన సందేశాలు", rcptHidden: "AI కి చేరకముందే దాచిన ID లు",
      rcptPhotos: "చదివి తొలగించిన ఫోటోలు", rcptVault: "సురక్షిత బాక్స్‌లోనే ఉన్నాయి, AI కి ఎప్పుడూ పంపలేదు: {list}",
      rcptVaultNone: "ఇంకా ఆధార్, PAN లేదా బ్యాంకు ఖాతా వేయలేదు.",
      rcptOtp: "OTP: మీరే ఫారమ్‌లో వేశారు, AI కి ఎప్పుడూ పంపలేదు.",
      rcptNothing: "ఈ యాప్ ఏదీ సేవ్ చేయదు. పేజీ మూసేస్తే అంతా చెరిగిపోతుంది.",
      kindAadhaar: "ఆధార్", kindPan: "PAN", kindBank: "బ్యాంకు ఖాతా"
    },
    ta: {
      rcptTitle: "தனியுரிமை ரசீது", rcptMessages: "AI க்கு அனுப்பிய செய்திகள்", rcptHidden: "AI ஐ அடையும் முன் மறைத்த ID கள்",
      rcptPhotos: "படித்து நீக்கிய புகைப்படங்கள்", rcptVault: "பாதுகாப்புப் பெட்டியிலேயே இருந்தன, AI க்கு ஒருபோதும் அனுப்பவில்லை: {list}",
      rcptVaultNone: "இன்னும் ஆதார், PAN அல்லது வங்கிக் கணக்கு இடவில்லை.",
      rcptOtp: "OTP: நீங்களே படிவத்தில் இட்டீர்கள், AI க்கு ஒருபோதும் அனுப்பவில்லை.",
      rcptNothing: "இந்த ஆப் எதையும் சேமிப்பதில்லை. பக்கத்தை மூடினால் எல்லாம் அழிந்துவிடும்.",
      kindAadhaar: "ஆதார்", kindPan: "PAN", kindBank: "வங்கிக் கணக்கு"
    },
    ml: {
      rcptTitle: "സ്വകാര്യതാ രസീത്", rcptMessages: "AI-യിലേക്ക് അയച്ച സന്ദേശങ്ങൾ", rcptHidden: "AI-യിൽ എത്തുംമുമ്പ് മറച്ച ID-കൾ",
      rcptPhotos: "വായിച്ച് മായ്ച്ച ഫോട്ടോകൾ", rcptVault: "സുരക്ഷിത ബോക്സിൽ തന്നെ, AI-യിലേക്ക് ഒരിക്കലും അയച്ചില്ല: {list}",
      rcptVaultNone: "ഇതുവരെ ആധാർ, PAN അല്ലെങ്കിൽ ബാങ്ക് അക്കൗണ്ട് നൽകിയിട്ടില്ല.",
      rcptOtp: "OTP: നിങ്ങൾ തന്നെ ഫോമിൽ നൽകി, AI-യിലേക്ക് ഒരിക്കലും അയച്ചില്ല.",
      rcptNothing: "ഈ ആപ്പ് ഒന്നും സേവ് ചെയ്യുന്നില്ല. പേജ് അടച്ചാൽ എല്ലാം മായും.",
      kindAadhaar: "ആധാർ", kindPan: "PAN", kindBank: "ബാങ്ക് അക്കൗണ്ട്"
    }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });

  const KINDS = { aadhaar: "kindAadhaar", pan: "kindPan", bank_account: "kindBank" };

  function count(value) {
    return typeof value === "number" && isFinite(value) && value >= 0 ? String(Math.floor(value)) : "0";
  }

  // The card, in the language on screen when it arrives (like the certificate above it).
  function show(msg) {
    const info = msg && typeof msg === "object" ? msg : {};
    const t = U.tr;
    U.messages.cardRow(t("rcptTitle"), (card) => {
      card.classList.add("receipt-card");
      const list = document.createElement("dl");
      list.className = "readback-list";
      U.messages.tile(list, t("rcptMessages"), count(info.model_messages));
      U.messages.tile(list, t("rcptHidden"), count(info.ids_hidden));
      U.messages.tile(list, t("rcptPhotos"), count(info.photos), true);
      card.appendChild(list);
      const kept = (Array.isArray(info.vault) ? info.vault : []).filter((kind) => KINDS[kind]).map((kind) => t(KINDS[kind]));
      const lines = document.createElement("ul");
      lines.className = "receipt-lines";
      [kept.length ? t("rcptVault").replace("{list}", kept.join(", ")) : t("rcptVaultNone"), t("rcptOtp"), t("rcptNothing")]
        .forEach((text) => {
          const item = document.createElement("li");
          item.textContent = text;
          lines.appendChild(item);
        });
      card.appendChild(lines);
    });
    U.messages.scrollTranscript();
  }

  function request() {
    U.ui.closeMenu();
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "privacy_receipt" }));
    }
  }

  const btn = document.getElementById("btn-receipt");
  function render() {
    const label = btn && btn.querySelector(".menu-label");
    if (label) label.textContent = U.tr("rcptTitle");
  }
  if (btn) btn.addEventListener("click", request);
  // The menu label follows the owner's language with the rest of the page.
  const view = U.aiView;
  const renderView = view.render;
  view.render = function () {
    renderView();
    render();
  };
  render();

  U.receipt = { show, request };
})();
