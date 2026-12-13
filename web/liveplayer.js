/* Hands-free duplex reply audio (app/duplex.py): raw PCM16 chunks played gaplessly with Web Audio.
   live_out_audio queues a chunk, live_out_duck lowers the volume while the owner talks over the reply,
   live_out_clear stops the reply at once and reports how much was heard (live_played). */
(function () {
  "use strict";

  const LEAD = 0.05; // Seconds of headroom before the first chunk, so the start is not clipped.
  const DUCKED = 0.3;
  const state = { ctx: null, gain: null, nextAt: 0, replies: new Map(), cleared: new Set(), speaking: false };
  const listeners = new Set();

  function context() {
    if (state.ctx) return state.ctx;
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    try {
      state.ctx = new Ctx();
      state.gain = state.ctx.createGain();
      state.gain.connect(state.ctx.destination);
    } catch (_) {
      state.ctx = null;
    }
    return state.ctx;
  }

  function unlock() {
    const ctx = context();
    if (ctx && ctx.state === "suspended") ctx.resume().catch(() => {});
  }

  function setSpeaking(on) {
    if (state.speaking === on) return;
    state.speaking = on;
    listeners.forEach((fn) => { try { fn(on); } catch (_) {} });
  }

  function refreshSpeaking() {
    const ctx = state.ctx;
    setSpeaking(Boolean(ctx) && state.nextAt > ctx.currentTime && state.replies.size > 0);
  }

  function pcm(b64) {
    const bin = atob(b64);
    const n = bin.length >> 1;
    const out = new Float32Array(n);
    for (let i = 0; i < n; i += 1) {
      let v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8);
      if (v >= 0x8000) v -= 0x10000;
      out[i] = v / 32768;
    }
    return out;
  }

  function entry(id) {
    let item = state.replies.get(id);
    if (!item) {
      item = { next: 0, waiting: new Map(), sources: [], segments: [], done: false };
      state.replies.set(id, item);
    }
    return item;
  }

  function retire(id, item) {
    if (item && item.done && item.sources.length === 0 && item.waiting.size === 0) {
      state.replies.delete(id);
    }
  }

  function play(item, id, b64, rate) {
    const ctx = context();
    const samples = pcm(b64);
    if (!ctx || !samples.length) return;
    unlock();
    const buffer = ctx.createBuffer(1, samples.length, rate || 24000);
    buffer.copyToChannel(samples, 0);
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(state.gain);
    const at = Math.max(ctx.currentTime + (state.nextAt > ctx.currentTime ? 0 : LEAD), state.nextAt);
    state.nextAt = at + buffer.duration;
    item.segments.push({ start: at, end: at + buffer.duration });
    item.sources.push(source);
    source.onended = () => {
      item.sources = item.sources.filter((s) => s !== source);
      retire(id, item);
      refreshSpeaking();
    };
    source.start(at);
    setSpeaking(true);
  }

  function push(id, seq, b64, rate) {
    if (!id || !b64 || state.cleared.has(id)) return;
    const item = entry(id);
    item.waiting.set(typeof seq === "number" ? seq : item.next, { b64, rate });
    while (item.waiting.has(item.next)) {
      const chunk = item.waiting.get(item.next);
      item.waiting.delete(item.next);
      item.next += 1;
      play(item, id, chunk.b64, chunk.rate);
    }
  }

  function heardMs(item) {
    if (!state.ctx || !item.segments.length) return 0;
    const now = state.ctx.currentTime;
    let sec = 0;
    for (const seg of item.segments) {
      if (now <= seg.start) break;
      sec += Math.min(now, seg.end) - seg.start;
    }
    return Math.round(sec * 1000);
  }

  function clear(id, report = true) {
    const item = state.replies.get(id);
    state.cleared.add(id);
    if (state.cleared.size > 100) state.cleared = new Set(Array.from(state.cleared).slice(-50));
    if (!item) return;
    const ms = heardMs(item);
    item.sources.forEach((s) => { try { s.stop(); } catch (_) {} });
    state.replies.delete(id);
    if (state.ctx) state.nextAt = state.ctx.currentTime;
    duck(false);
    refreshSpeaking();
    const U = window.Udyam;
    if (report && U && U.state && U.state.ws && U.state.ws.readyState === WebSocket.OPEN) {
      U.state.ws.send(JSON.stringify({ type: "live_played", id, ms }));
    }
  }

  function done(id) {
    const item = state.replies.get(id);
    if (!item) return;
    item.done = true;
    retire(id, item);
    refreshSpeaking();
  }

  function duck(on) {
    if (!state.gain || !state.ctx) return;
    state.gain.gain.setTargetAtTime(on ? DUCKED : 1, state.ctx.currentTime, 0.05);
  }

  function stop() {
    Array.from(state.replies.keys()).forEach((id) => clear(id, true));
  }

  window.Udyam = window.Udyam || {};
  window.Udyam.livePlayer = {
    push, clear, done, duck, stop, unlock,
    onSpeaking: (fn) => listeners.add(fn),
    isSpeaking: () => state.speaking
  };
})();
