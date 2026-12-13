/* Test switches (TEST_SWITCHES=1 on the server): two menu switches that pull the plug on this conversation's
   AI model or Sarvam voice, so someone watching sees the fallback work. "AI model down" fails the first model of
   each turn: with a backup set (LLM_FALLBACK=1) the other one answers, and the "What the AI sees" panel says so.
   "Sarvam voice down" stops Sarvam speech: replies are read by the phone's own voice, the mic uses the browser's
   speech recognition, and hands-free waits until the switch is off. Strings are here, all 10 languages. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  const S = U.strings = U.strings || {};
  const ADD = {
    en: {
      switchModel: "Test: AI model down", switchVoice: "Test: Sarvam voice down",
      switchModelOn: "AI model switched off for this conversation.", switchVoiceOn: "Sarvam voice switched off. The phone's own voice takes over.",
      switchOff: "Back to normal.", aiTookOverSwitch: "{from} was switched off for the test, so {provider} took over."
    },
    hi: {
      switchModel: "टेस्ट: AI मॉडल बंद", switchVoice: "टेस्ट: Sarvam आवाज़ बंद",
      switchModelOn: "इस बातचीत के लिए AI मॉडल बंद किया गया।", switchVoiceOn: "Sarvam आवाज़ बंद। अब फ़ोन की अपनी आवाज़ बोलेगी।",
      switchOff: "सब पहले जैसा।", aiTookOverSwitch: "टेस्ट के लिए {from} बंद था, इसलिए {provider} ने जवाब दिया।"
    },
    gu: {
      switchModel: "ટેસ્ટ: AI મોડેલ બંધ", switchVoice: "ટેસ્ટ: Sarvam અવાજ બંધ",
      switchModelOn: "આ વાતચીત માટે AI મોડેલ બંધ કર્યું.", switchVoiceOn: "Sarvam અવાજ બંધ. હવે ફોનનો પોતાનો અવાજ બોલશે.",
      switchOff: "બધું પહેલાં જેવું.", aiTookOverSwitch: "ટેસ્ટ માટે {from} બંધ હતું, તેથી {provider} એ જવાબ આપ્યો."
    },
    bn: {
      switchModel: "পরীক্ষা: AI মডেল বন্ধ", switchVoice: "পরীক্ষা: Sarvam কণ্ঠ বন্ধ",
      switchModelOn: "এই কথোপকথনের জন্য AI মডেল বন্ধ করা হয়েছে।", switchVoiceOn: "Sarvam কণ্ঠ বন্ধ। এখন ফোনের নিজের কণ্ঠ বলবে।",
      switchOff: "সব আগের মতো।", aiTookOverSwitch: "পরীক্ষার জন্য {from} বন্ধ ছিল, তাই {provider} উত্তর দিয়েছে।"
    },
    mr: {
      switchModel: "चाचणी: AI मॉडेल बंद", switchVoice: "चाचणी: Sarvam आवाज बंद",
      switchModelOn: "या संभाषणासाठी AI मॉडेल बंद केले.", switchVoiceOn: "Sarvam आवाज बंद. आता फोनचा स्वतःचा आवाज बोलेल.",
      switchOff: "सर्व पूर्वीसारखे.", aiTookOverSwitch: "चाचणीसाठी {from} बंद होते, म्हणून {provider} ने उत्तर दिले."
    },
    pa: {
      switchModel: "ਟੈਸਟ: AI ਮਾਡਲ ਬੰਦ", switchVoice: "ਟੈਸਟ: Sarvam ਆਵਾਜ਼ ਬੰਦ",
      switchModelOn: "ਇਸ ਗੱਲਬਾਤ ਲਈ AI ਮਾਡਲ ਬੰਦ ਕੀਤਾ ਗਿਆ।", switchVoiceOn: "Sarvam ਆਵਾਜ਼ ਬੰਦ। ਹੁਣ ਫ਼ੋਨ ਦੀ ਆਪਣੀ ਆਵਾਜ਼ ਬੋਲੇਗੀ।",
      switchOff: "ਸਭ ਪਹਿਲਾਂ ਵਰਗਾ।", aiTookOverSwitch: "ਟੈਸਟ ਲਈ {from} ਬੰਦ ਸੀ, ਇਸ ਲਈ {provider} ਨੇ ਜਵਾਬ ਦਿੱਤਾ।"
    },
    kn: {
      switchModel: "ಪರೀಕ್ಷೆ: AI ಮಾದರಿ ಆಫ್", switchVoice: "ಪರೀಕ್ಷೆ: Sarvam ಧ್ವನಿ ಆಫ್",
      switchModelOn: "ಈ ಸಂಭಾಷಣೆಗೆ AI ಮಾದರಿ ಆಫ್ ಮಾಡಲಾಗಿದೆ.", switchVoiceOn: "Sarvam ಧ್ವನಿ ಆಫ್. ಈಗ ಫೋನ್‌ನ ಸ್ವಂತ ಧ್ವನಿ ಮಾತನಾಡುತ್ತದೆ.",
      switchOff: "ಎಲ್ಲವೂ ಮೊದಲಿನಂತೆ.", aiTookOverSwitch: "ಪರೀಕ್ಷೆಗಾಗಿ {from} ಆಫ್ ಆಗಿತ್ತು, ಹಾಗಾಗಿ {provider} ಉತ್ತರಿಸಿತು."
    },
    te: {
      switchModel: "పరీక్ష: AI మోడల్ ఆఫ్", switchVoice: "పరీక్ష: Sarvam గొంతు ఆఫ్",
      switchModelOn: "ఈ సంభాషణకు AI మోడల్ ఆఫ్ చేయబడింది.", switchVoiceOn: "Sarvam గొంతు ఆఫ్. ఇప్పుడు ఫోన్ సొంత గొంతు మాట్లాడుతుంది.",
      switchOff: "అంతా మునుపటిలా.", aiTookOverSwitch: "పరీక్ష కోసం {from} ఆఫ్ చేయబడింది, అందుకే {provider} సమాధానం ఇచ్చింది."
    },
    ta: {
      switchModel: "சோதனை: AI மாடல் நிறுத்தம்", switchVoice: "சோதனை: Sarvam குரல் நிறுத்தம்",
      switchModelOn: "இந்த உரையாடலுக்கு AI மாடல் நிறுத்தப்பட்டது.", switchVoiceOn: "Sarvam குரல் நிறுத்தப்பட்டது. இனி தொலைபேசியின் சொந்தக் குரல் பேசும்.",
      switchOff: "எல்லாம் முன்பு போல.", aiTookOverSwitch: "சோதனைக்காக {from} நிறுத்தப்பட்டது, அதனால் {provider} பதில் அளித்தது."
    },
    ml: {
      switchModel: "പരിശോധന: AI മോഡൽ ഓഫ്", switchVoice: "പരിശോധന: Sarvam ശബ്ദം ഓഫ്",
      switchModelOn: "ഈ സംഭാഷണത്തിന് AI മോഡൽ ഓഫ് ചെയ്തു.", switchVoiceOn: "Sarvam ശബ്ദം ഓഫ്. ഇനി ഫോണിന്റെ സ്വന്തം ശബ്ദം സംസാരിക്കും.",
      switchOff: "എല്ലാം പഴയപോലെ.", aiTookOverSwitch: "പരിശോധനയ്ക്കായി {from} ഓഫ് ചെയ്തിരുന്നു, അതിനാൽ {provider} മറുപടി നൽകി."
    }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });

  const PARTS = { model: "switchModel", voice: "switchVoice" };
  const on = { model: false, voice: false }; // As the server last confirmed (`test_switches`).
  let liveBefore = false; // Hands-free was on when the voice switch went on, so it comes back after.
  const buttons = {};

  function render() {
    Object.keys(PARTS).forEach((part) => {
      const btn = buttons[part];
      if (!btn) return;
      btn.hidden = !state.config.switches;
      btn.setAttribute("aria-checked", String(on[part]));
      btn.classList.toggle("is-on", on[part]);
      btn.querySelector(".menu-label").textContent = U.tr(PARTS[part]);
    });
  }

  function toggle(part) {
    if (!state.config.switches || !state.ws || state.ws.readyState !== WebSocket.OPEN) return;
    state.ws.send(JSON.stringify({ type: "test_switch", part, on: !on[part] }));
  }

  // `test_switches` from the server: what this conversation now simulates as down.
  function onState(msg) {
    const was = { ...on };
    on.model = msg.model === true;
    on.voice = msg.voice === true;
    state.voiceDown = on.voice; // recorder.js then uses the browser's speech recognition.
    if (on.voice && !was.voice) {
      liveBefore = Boolean(U.live && U.live.isWanted());
      if (liveBefore) U.live.stop();
    } else if (!on.voice && was.voice && liveBefore) {
      liveBefore = false;
      U.live.start();
    }
    const changed = Object.keys(PARTS).find((part) => on[part] !== was[part]);
    if (changed) U.showToast(U.tr(on[changed] ? `${PARTS[changed]}On` : "switchOff"));
    render();
    if (U.live) U.live.render();
  }

  // A new server session (each socket's hello) starts with nothing switched off. /api/config and New
  // conversation leave the switches alone: the server keeps them for the socket.
  function newSession() {
    on.model = on.voice = false;
    state.voiceDown = false;
    liveBefore = false;
    render();
  }

  function init() {
    Object.keys(PARTS).forEach((part) => {
      buttons[part] = document.getElementById(`btn-switch-${part}`);
      if (buttons[part]) buttons[part].addEventListener("click", () => toggle(part));
    });
    // The labels follow the owner's language with the rest of the page.
    const view = U.aiView;
    const renderView = view.render;
    view.render = function () {
      renderView();
      render();
    };
    render();
  }

  U.switches = { init, newSession, onState, render, isOn: (part) => on[part] === true };
  init();
})();
