/* The line at the top of the "What the AI sees" panel: which model answered the last turn, and the one it took
   over from when the first model failed or took too long (`ai_stats`). Its strings are here, all 10 languages. */
(function () {
  "use strict";

  const U = window.Udyam;
  const S = U.strings = U.strings || {};
  const ADD = {
    en: {
      aiAnswered: "Answered by {provider} · {model}",
      aiTookOverError: "{from} did not answer, so {provider} took over.",
      aiTookOverStall: "{from} took too long, so {provider} took over."
    },
    hi: {
      aiAnswered: "जवाब दिया: {provider} · {model}",
      aiTookOverError: "{from} ने जवाब नहीं दिया, इसलिए {provider} ने जवाब दिया।",
      aiTookOverStall: "{from} ने बहुत देर लगाई, इसलिए {provider} ने जवाब दिया।"
    },
    gu: {
      aiAnswered: "જવાબ આપ્યો: {provider} · {model}",
      aiTookOverError: "{from} એ જવાબ ન આપ્યો, તેથી {provider} એ જવાબ આપ્યો.",
      aiTookOverStall: "{from} એ બહુ વાર લગાડી, તેથી {provider} એ જવાબ આપ્યો."
    },
    bn: {
      aiAnswered: "উত্তর দিয়েছে: {provider} · {model}",
      aiTookOverError: "{from} উত্তর দেয়নি, তাই {provider} উত্তর দিয়েছে।",
      aiTookOverStall: "{from} খুব দেরি করেছে, তাই {provider} উত্তর দিয়েছে।"
    },
    mr: {
      aiAnswered: "उत्तर दिले: {provider} · {model}",
      aiTookOverError: "{from} ने उत्तर दिले नाही, म्हणून {provider} ने उत्तर दिले.",
      aiTookOverStall: "{from} ला खूप वेळ लागला, म्हणून {provider} ने उत्तर दिले."
    },
    pa: {
      aiAnswered: "ਜਵਾਬ ਦਿੱਤਾ: {provider} · {model}",
      aiTookOverError: "{from} ਨੇ ਜਵਾਬ ਨਹੀਂ ਦਿੱਤਾ, ਇਸ ਲਈ {provider} ਨੇ ਜਵਾਬ ਦਿੱਤਾ।",
      aiTookOverStall: "{from} ਨੇ ਬਹੁਤ ਦੇਰ ਲਾਈ, ਇਸ ਲਈ {provider} ਨੇ ਜਵਾਬ ਦਿੱਤਾ।"
    },
    kn: {
      aiAnswered: "ಉತ್ತರಿಸಿದ್ದು: {provider} · {model}",
      aiTookOverError: "{from} ಉತ್ತರಿಸಲಿಲ್ಲ, ಹಾಗಾಗಿ {provider} ಉತ್ತರಿಸಿತು.",
      aiTookOverStall: "{from} ತುಂಬಾ ತಡ ಮಾಡಿತು, ಹಾಗಾಗಿ {provider} ಉತ್ತರಿಸಿತು."
    },
    te: {
      aiAnswered: "సమాధానం ఇచ్చింది: {provider} · {model}",
      aiTookOverError: "{from} సమాధానం ఇవ్వలేదు, అందుకే {provider} సమాధానం ఇచ్చింది.",
      aiTookOverStall: "{from} చాలా ఆలస్యం చేసింది, అందుకే {provider} సమాధానం ఇచ్చింది."
    },
    ta: {
      aiAnswered: "பதில் அளித்தது: {provider} · {model}",
      aiTookOverError: "{from} பதில் அளிக்கவில்லை, அதனால் {provider} பதில் அளித்தது.",
      aiTookOverStall: "{from} மிகவும் தாமதித்தது, அதனால் {provider} பதில் அளித்தது."
    },
    ml: {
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

  function lines() {
    if (!stats || !stats.provider) return [];
    const values = { provider: name(stats.provider), model: String(stats.model || ""), from: "" };
    const out = [fill("aiAnswered", values)];
    const over = stats.failover;
    if (over && over.from) {
      values.from = name(over.from);
      out.push(fill(over.reason === "stall" ? "aiTookOverStall" : "aiTookOverError", values));
    }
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
