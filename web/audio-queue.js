/* Plays a streamed reply: one MP3 per sentence (audio_chunk), decoded and scheduled back to back. */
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
      state.replies.set(id, { chain: Promise.resolve(), chunks: 0, ended: false, text: "", lang: "" });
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
      if (buffer) schedule(buffer, generation);
    });
    return true;
  }

  // audio_end: if no chunk arrived (TTS failed), the caller speaks the text another way.
  function end(id) {
    const entry = reply(id);
    entry.ended = true;
    return entry.chunks > 0;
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

  window.Udyam = window.Udyam || {};
  window.Udyam.audioQueue = {
    unlock, begin, push, end, stop, onSpeaking,
    isMuted: (id) => state.muted.has(id),
    isSpeaking: () => state.speaking,
    supported: () => Boolean(window.AudioContext || window.webkitAudioContext)
  };
})();
