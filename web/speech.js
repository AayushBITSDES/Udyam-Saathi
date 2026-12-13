/* Reply playback: the streamed per-sentence audio queue and queued whole-reply speech. */

/* Plays a streamed reply: one clip (MP3 or Ogg Opus) per sentence (audio_chunk), decoded and scheduled back to back. */
(function () {
  "use strict";

  const state = {
    ctx: null,
    generation: 0,
    nextAt: 0,
    sources: new Set(),
    replies: new Map(), // id -> { chain, chunks, ended }
    muted: new Set(), // replies cut off by stop(): their late chunks stay silent
    speaking: false,
    listeners: new Set()
  };

  function context() {
    if (state.ctx) return state.ctx;
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    try {
      state.ctx = new Ctx();
    } catch (_) {
      state.ctx = null;
    }
    return state.ctx;
  }

  // Browsers start audio only after a tap; call this from the mic, send and language buttons.
  function unlock() {
    const ctx = context();
    if (ctx && ctx.state === "suspended") ctx.resume().catch(() => {});
  }

  function bytes(b64) {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i);
    return out.buffer;
  }

  function setSpeaking(on) {
    if (state.speaking === on) return;
    state.speaking = on;
    state.listeners.forEach((fn) => {
      try { fn(on); } catch (_) {}
    });
  }

  function reply(id) {
    if (!state.replies.has(id)) {
      state.replies.set(id, { chain: Promise.resolve(), chunks: 0, played: 0, ended: false, text: "", lang: "" });
    }
    return state.replies.get(id);
  }

  function schedule(buffer, generation) {
    const ctx = state.ctx;
    if (!ctx || generation !== state.generation) return;
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);
    const startAt = Math.max(ctx.currentTime + 0.02, state.nextAt);
    source.start(startAt);
    state.nextAt = startAt + buffer.duration;
    state.sources.add(source);
    setSpeaking(true);
    source.onended = () => {
      state.sources.delete(source);
      if (!state.sources.size) setSpeaking(false);
    };
  }

  // Chunks of one reply decode in parallel but play strictly in seq order.
  function begin(id) {
    if (id) reply(id);
  }

  function push(id, seq, b64) {
    if (state.muted.has(id)) return false;
    const ctx = context();
    if (!ctx || !b64) return false;
    unlock();
    const generation = state.generation;
    const entry = reply(id);
    entry.chunks += 1;
    const decoded = new Promise((resolve) => {
      try {
        ctx.decodeAudioData(bytes(b64), resolve, () => resolve(null));
      } catch (_) {
        resolve(null);
      }
    });
    entry.chain = entry.chain.then(() => decoded).then((buffer) => {
      if (!buffer) return;
      entry.played += 1;
      schedule(buffer, generation);
    });
    return true;
  }

  // audio_end: resolves once every chunk has been tried, to whether any decoded. If none arrived (TTS
  // failed) or none decoded (a format this browser can't play), the caller speaks the text another way.
  function end(id) {
    const entry = reply(id);
    entry.ended = true;
    return entry.chain.then(() => entry.played > 0);
  }

  function stop() {
    state.generation += 1;
    state.sources.forEach((source) => {
      try { source.stop(); } catch (_) {}
    });
    state.sources.clear();
    state.replies.forEach((_, id) => state.muted.add(id));
    if (state.muted.size > 200) state.muted = new Set(Array.from(state.muted).slice(-100));
    state.replies.clear();
    state.nextAt = 0;
    setSpeaking(false);
  }

  function onSpeaking(fn) {
    state.listeners.add(fn);
  }

  // A 40 ms silent Ogg Opus clip. If Web Audio decodes it, replies are asked for as Opus (/ws?audio=opus),
  // about a quarter the size of MP3. Older iPhones fail here and keep MP3.
  const OPUS_PROBE = "T2dnUwACAAAAAAAAAAAAAAAAAAAAAENewaEBE09wdXNIZWFkAQE4AcBdAAAAAABPZ2dTAAAAAAAAAAAAAAAAAAABAAAASZW+VAEuT3B1c1RhZ3MGAAAAZmZtcGVnAQAAABQAAABlbmNvZGVyPUxhdmMgbGlib3B1c09nZ1MABLgIAAAAAAAAAAAAAAIAAAAUlUElAwcGBggL5jsjq2AICKyzDsYICKyzDsY=";
  let opusCheck = null;
  function probeOpus() {
    if (opusCheck) return opusCheck;
    opusCheck = new Promise((resolve) => {
      const Offline = window.OfflineAudioContext || window.webkitOfflineAudioContext;
      if (!Offline) {
        resolve(false);
        return;
      }
      const timer = setTimeout(() => resolve(false), 1000);
      const finish = (ok) => {
        clearTimeout(timer);
        resolve(ok);
      };
      try {
        const done = new Offline(1, 1, 24000).decodeAudioData(
          bytes(OPUS_PROBE), (buffer) => finish(Boolean(buffer && buffer.length)), () => finish(false)
        );
        if (done && done.catch) done.catch(() => finish(false));
      } catch (_) {
        finish(false);
      }
    }).then((ok) => {
      window.Udyam.audioQueue.opus = ok;
      return ok;
    });
    return opusCheck;
  }

  window.Udyam = window.Udyam || {};
  window.Udyam.audioQueue = {
    unlock, begin, push, end, stop, onSpeaking, probeOpus,
    opus: false, // Set by probeOpus().
    isMuted: (id) => state.muted.has(id),
    isSpeaking: () => state.speaking,
    supported: () => Boolean(window.AudioContext || window.webkitAudioContext)
  };
})();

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
    if (window.Udyam && window.Udyam.livePlayer) window.Udyam.livePlayer.stop();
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

  // onDone runs when this clip ends on its own (the Demo's line ack), never when stop() cuts it off.
  function enqueue(text, lang, audioB64, onDone) {
    if (!text && !audioB64) return;
    const norm = window.Udyam?.i18n ? window.Udyam.i18n.normalize(lang) : (lang === "en" ? "en" : "hi");
    state.queue.push({ text: text || "", lang: norm, audioB64: audioB64 || null, onDone: onDone || null });
    drain();
  }

  function drain() {
    if (state.busy || !state.queue.length) return;
    const item = state.queue.shift();
    const token = state.token;
    state.busy = true;
    playOne(item, token).then(() => {
      if (token !== state.token) return;
      if (item.onDone) {
        try { item.onDone(); } catch (_) {}
      }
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
  window.Udyam.speech = { stop, enqueue, playNow, isBusy: () => state.busy || state.queue.length > 0 };
})();
