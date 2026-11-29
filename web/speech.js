/* Queued assistant speech. Each clip finishes before the next starts. */
(function () {
  "use strict";

  const state = {
    queue: [],
    busy: false,
    token: 0,
    cancel: null,
    audio: null,
    audioUrl: null,
    utterance: null,
    voices: []
  };

  function loadVoices() {
    if (!("speechSynthesis" in window)) return;
    state.voices = window.speechSynthesis.getVoices() || [];
  }

  loadVoices();
  if ("speechSynthesis" in window) {
    window.speechSynthesis.addEventListener("voiceschanged", loadVoices);
  }

  function bytesFromBase64(b64) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
    return bytes;
  }

  function stop() {
    if (window.Udyam && window.Udyam.audioQueue) window.Udyam.audioQueue.stop();
    state.token += 1;
    state.queue.length = 0;
    state.busy = false;
    if (state.cancel) {
      const cancel = state.cancel;
      state.cancel = null;
      cancel();
    }
    if (state.audio) {
      try {
        state.audio.pause();
        state.audio.currentTime = 0;
      } catch (_) {}
      state.audio = null;
    }
    if (state.audioUrl) {
      URL.revokeObjectURL(state.audioUrl);
      state.audioUrl = null;
    }
    if ("speechSynthesis" in window) {
      try { window.speechSynthesis.cancel(); } catch (_) {}
    }
    state.utterance = null;
  }

  function enqueue(text, lang, audioB64) {
    if (!text && !audioB64) return;
    const norm = window.Udyam?.i18n ? window.Udyam.i18n.normalize(lang) : (lang === "en" ? "en" : "hi");
    state.queue.push({ text: text || "", lang: norm, audioB64: audioB64 || null });
    drain();
  }

  function drain() {
    if (state.busy || !state.queue.length) return;
    const item = state.queue.shift();
    const token = state.token;
    state.busy = true;
    playOne(item, token).then(() => {
      if (token !== state.token) return;
      state.busy = false;
      drain();
    });
  }

  function playOne(item, token) {
    return new Promise((resolve) => {
      let settled = false;
      const finish = () => {
        if (settled) return;
        settled = true;
        if (state.cancel === finish) state.cancel = null;
        resolve();
      };
      state.cancel = finish;

      const speak = () => {
        if (token !== state.token || !item.text || !("speechSynthesis" in window)) {
          finish();
          return;
        }
        try {
          const i18n = window.Udyam?.i18n;
          const prefix = i18n ? i18n.normalize(item.lang) : (item.lang === "en" ? "en" : "hi");
          const targetLang = i18n ? i18n.bcp47(prefix) : `${prefix}-IN`;
          const utter = new SpeechSynthesisUtterance(item.text);
          utter.lang = targetLang;
          const voices = state.voices.length ? state.voices : window.speechSynthesis.getVoices();
          const exact = voices.find((v) => v.lang && v.lang.toLowerCase() === targetLang.toLowerCase());
          const fallback = voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(prefix));
          if (exact || fallback) utter.voice = exact || fallback;
          utter.onend = finish;
          utter.onerror = finish;
          state.utterance = utter;
          if (window.speechSynthesis.paused) {
            try { window.speechSynthesis.resume(); } catch (_) {}
          }
          window.speechSynthesis.speak(utter);
        } catch (_) {
          finish();
        }
      };

      if (token !== state.token) {
        finish();
        return;
      }

      if (!item.audioB64) {
        speak();
        return;
      }

      try {
        const url = URL.createObjectURL(new Blob([bytesFromBase64(item.audioB64)], { type: "audio/mpeg" }));
        const audio = new Audio(url);
        state.audio = audio;
        state.audioUrl = url;
        let movedOn = false;
        const cleanupUrl = () => {
          if (state.audio === audio) state.audio = null;
          if (state.audioUrl === url) {
            URL.revokeObjectURL(url);
            state.audioUrl = null;
          }
        };
        const fallback = () => {
          if (movedOn || settled) return;
          movedOn = true;
          cleanupUrl();
          speak();
        };
        audio.addEventListener("ended", () => {
          if (movedOn) return;
          movedOn = true;
          cleanupUrl();
          finish();
        });
        audio.addEventListener("error", fallback);
        const played = audio.play();
        if (played && typeof played.catch === "function") played.catch(fallback);
      } catch (_) {
        speak();
      }
    });
  }

  function playNow(text, lang, audioB64) {
    stop();
    enqueue(text, lang, audioB64);
  }

  window.Udyam = window.Udyam || {};
  window.Udyam.speech = { stop, enqueue, playNow };
})();
