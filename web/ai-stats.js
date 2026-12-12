/* The lines at the top of the "What the AI sees" panel (`ai_stats`): which model answered the last turn, the one
   it took over from when the first model failed or took too long, and how fast the reply came: first words, first
   audio, and speech-to-text for a recording. Its strings are here, all 10 languages. */
(function () {
  "use strict";

  const U = window.Udyam;
  const S = U.strings = U.strings || {};
  const ADD = {
    en: {
      aiFirstWords: "First words {s} s", aiFirstAudio: "first audio {s} s", aiStt: "speech to text {s} s",
      aiAnswered: "Answered by {provider} · {model}",
      aiTookOverError: "{from} did not answer, so {provider} took over.",
      aiTookOverStall: "{from} took too long, so {provider} took over."
    },
    hi: {
      aiFirstWords: "पहले शब्द {s} सेकंड में", aiFirstAudio: "पहली आवाज़ {s} सेकंड में", aiStt: "आवाज़ पहचानने में {s} सेकंड",
      aiAnswered: "जवाब दिया: {provider} · {model}",
      aiTookOverError: "{from} ने जवाब नहीं दिया, इसलिए {provider} ने जवाब दिया।",
      aiTookOverStall: "{from} ने बहुत देर लगाई, इसलिए {provider} ने जवाब दिया।"
    },
    gu: {
      aiFirstWords: "પહેલા શબ્દ {s} સેકન્ડમાં", aiFirstAudio: "પહેલો અવાજ {s} સેકન્ડમાં", aiStt: "અવાજ ઓળખવામાં {s} સેકન્ડ",
      aiAnswered: "જવાબ આપ્યો: {provider} · {model}",
      aiTookOverError: "{from} એ જવાબ ન આપ્યો, તેથી {provider} એ જવાબ આપ્યો.",
      aiTookOverStall: "{from} એ બહુ વાર લગાડી, તેથી {provider} એ જવાબ આપ્યો."
    },
    bn: {
      aiFirstWords: "প্রথম শব্দ {s} সেকেন্ডে", aiFirstAudio: "প্রথম আওয়াজ {s} সেকেন্ডে", aiStt: "কথা চিনতে {s} সেকেন্ড",
      aiAnswered: "উত্তর দিয়েছে: {provider} · {model}",
      aiTookOverError: "{from} উত্তর দেয়নি, তাই {provider} উত্তর দিয়েছে।",
      aiTookOverStall: "{from} খুব দেরি করেছে, তাই {provider} উত্তর দিয়েছে।"
    },
    mr: {
      aiFirstWords: "पहिले शब्द {s} सेकंदात", aiFirstAudio: "पहिला आवाज {s} सेकंदात", aiStt: "आवाज ओळखण्यात {s} सेकंद",
      aiAnswered: "उत्तर दिले: {provider} · {model}",
      aiTookOverError: "{from} ने उत्तर दिले नाही, म्हणून {provider} ने उत्तर दिले.",
      aiTookOverStall: "{from} ला खूप वेळ लागला, म्हणून {provider} ने उत्तर दिले."
    },
    pa: {
      aiFirstWords: "ਪਹਿਲੇ ਸ਼ਬਦ {s} ਸਕਿੰਟ ਵਿੱਚ", aiFirstAudio: "ਪਹਿਲੀ ਆਵਾਜ਼ {s} ਸਕਿੰਟ ਵਿੱਚ", aiStt: "ਆਵਾਜ਼ ਪਛਾਣਨ ਵਿੱਚ {s} ਸਕਿੰਟ",
      aiAnswered: "ਜਵਾਬ ਦਿੱਤਾ: {provider} · {model}",
      aiTookOverError: "{from} ਨੇ ਜਵਾਬ ਨਹੀਂ ਦਿੱਤਾ, ਇਸ ਲਈ {provider} ਨੇ ਜਵਾਬ ਦਿੱਤਾ।",
      aiTookOverStall: "{from} ਨੇ ਬਹੁਤ ਦੇਰ ਲਾਈ, ਇਸ ਲਈ {provider} ਨੇ ਜਵਾਬ ਦਿੱਤਾ।"
    },
    kn: {
      aiFirstWords: "ಮೊದಲ ಪದಗಳು {s} ಸೆಕೆಂಡ್‌ನಲ್ಲಿ", aiFirstAudio: "ಮೊದಲ ಧ್ವನಿ {s} ಸೆಕೆಂಡ್‌ನಲ್ಲಿ", aiStt: "ಧ್ವನಿ ಗುರುತಿಸಲು {s} ಸೆಕೆಂಡ್",
      aiAnswered: "ಉತ್ತರಿಸಿದ್ದು: {provider} · {model}",
      aiTookOverError: "{from} ಉತ್ತರಿಸಲಿಲ್ಲ, ಹಾಗಾಗಿ {provider} ಉತ್ತರಿಸಿತು.",
      aiTookOverStall: "{from} ತುಂಬಾ ತಡ ಮಾಡಿತು, ಹಾಗಾಗಿ {provider} ಉತ್ತರಿಸಿತು."
    },
    te: {
      aiFirstWords: "మొదటి మాటలు {s} సెకన్లలో", aiFirstAudio: "మొదటి ధ్వని {s} సెకన్లలో", aiStt: "మాట గుర్తించడానికి {s} సెకన్లు",
      aiAnswered: "సమాధానం ఇచ్చింది: {provider} · {model}",
      aiTookOverError: "{from} సమాధానం ఇవ్వలేదు, అందుకే {provider} సమాధానం ఇచ్చింది.",
      aiTookOverStall: "{from} చాలా ఆలస్యం చేసింది, అందుకే {provider} సమాధానం ఇచ్చింది."
    },
    ta: {
      aiFirstWords: "முதல் சொற்கள் {s} விநாடியில்", aiFirstAudio: "முதல் குரல் {s} விநாடியில்", aiStt: "பேச்சை அறிய {s} விநாடி",
      aiAnswered: "பதில் அளித்தது: {provider} · {model}",
      aiTookOverError: "{from} பதில் அளிக்கவில்லை, அதனால் {provider} பதில் அளித்தது.",
      aiTookOverStall: "{from} மிகவும் தாமதித்தது, அதனால் {provider} பதில் அளித்தது."
    },
    ml: {
      aiFirstWords: "ആദ്യ വാക്കുകൾ {s} സെക്കൻഡിൽ", aiFirstAudio: "ആദ്യ ശബ്ദം {s} സെക്കൻഡിൽ", aiStt: "സംസാരം തിരിച്ചറിയാൻ {s} സെക്കൻഡ്",
      aiAnswered: "മറുപടി നൽകിയത്: {provider} · {model}",
      aiTookOverError: "{from} മറുപടി നൽകിയില്ല, അതിനാൽ {provider} മറുപടി നൽകി.",
      aiTookOverStall: "{from} വളരെ വൈകി, അതിനാൽ {provider} മറുപടി നൽകി."
    }
  };
  Object.keys(ADD).forEach((code) => {
    S[code] = Object.assign(S[code] || {}, ADD[code]);
  });

  const PROVIDERS = { openai: "OpenAI", sarvam: "Sarvam" };
  const el = U.el;
  el.aiViewStats = document.getElementById("ai-view-stats");
  let stats = null; // The last turn's `ai_stats`, or null before any.

  function name(provider) {
    return PROVIDERS[provider] || String(provider || "");
  }

  function fill(key, values) {
    return U.tr(key).replace(/\{(\w+)\}/g, (_, k) => (k in values ? values[k] : ""));
  }

  function seconds(ms) {
    return (ms / 1000).toFixed(1);
  }

  // "First words 1.4 s · first audio 2.1 s · speech to text 0.6 s", each part only when it was measured.
  function times() {
    const parts = [];
    [["first_words_ms", "aiFirstWords"], ["first_audio_ms", "aiFirstAudio"], ["stt_ms", "aiStt"]].forEach(([key, label]) => {
      const ms = stats[key];
      if (typeof ms === "number" && isFinite(ms) && ms >= 0) parts.push(fill(label, { s: seconds(ms) }));
    });
    return parts.join(" · ");
  }

  function lines() {
    if (!stats || !stats.provider) return [];
    const values = { provider: name(stats.provider), model: String(stats.model || ""), from: "" };
    const out = [fill("aiAnswered", values)];
    const over = stats.failover;
    if (over && over.from) {
      values.from = name(over.from);
      const key = { stall: "aiTookOverStall", switch: "aiTookOverSwitch" }[over.reason] || "aiTookOverError";
      out.push(fill(key, values));
    }
    const speed = times();
    if (speed) out.push(speed);
    return out;
  }

  function renderStats() {
    if (!el.aiViewStats) return;
    const text = lines();
    el.aiViewStats.textContent = text.join("\n");
    el.aiViewStats.hidden = text.length === 0;
    el.aiViewStats.classList.toggle("is-failover", Boolean(stats && stats.failover));
  }

  function setStats(msg) {
    stats = msg && typeof msg === "object" ? msg : null;
    renderStats();
  }

  // The panel re-renders on a language change and clears on a new conversation; the line follows both.
  const view = U.aiView;
  const render = view.render;
  const reset = view.reset;
  view.render = function () {
    render();
    renderStats();
  };
  view.reset = function () {
    stats = null;
    reset();
    renderStats();
  };
  view.setStats = setStats;
  view.statsLines = lines;
})();
