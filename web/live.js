/* Hands-free mode: the mic stays open, audio streams to the server as 16 kHz PCM (live_audio), the
   server's speech detection decides when a turn ends, and talking over a reply stops it.
   Upload pauses while the secure box is open, the portal is in front, or the tab is hidden. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  const STALE = new Error("stale");
  // Drop mic frames while more than this is already queued unsent on the socket. A 100 ms frame is
  // 3200 bytes of PCM, about 4.3 KB as base64 JSON, so 32 KiB is roughly 0.75 s of audio: brief stalls
  // are absorbed, but on a slow link stale speech is skipped instead of piling up without bound and
  // arriving seconds late. Only live_audio is gated; control messages are still sent.
  const LIVE_AUDIO_HIGH_WATER = 32 * 1024;
  const live = {
    wanted: false, // the toggle
    running: false, // the server has a speech-to-text socket open
    muted: false, // the owner tapped the mic to pause
    stream: null, ctx: null, node: null, source: null,
    retried: false,
    gen: 0, // bumped by every start and stop, so a mic that opens late knows it is no longer wanted
    touched: false, // the owner used the toggle, so the default no longer applies
    hintOverride: ""
  };

  function supported() {
    return Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia &&
      (window.AudioContext || window.webkitAudioContext) && window.AudioWorkletNode);
  }

  function available() {
    return Boolean(state.portalTarget && state.config.live && state.config.llm && !state.voiceDown && supported());
  }

  // The owner is working in the form: its tab is open, or (side by side) focus is anywhere in the form pane,
  // such as the iframe or browser mode's key catcher. Checked on every audio frame.
  function portalFocused() {
    return state.activeTab === "portal" || el.panePortal.contains(document.activeElement);
  }

  // Why audio may not go out right now, or "" when it may.
  function blocked() {
    if (!state.portalTarget || !live.wanted || !live.running || live.muted || state.demo) return "off";
    if (!el.secureSheet.hidden && state.currentSecureKind) return "private";
    if (portalFocused()) return "private";
    if (document.visibilityState === "hidden") return "off";
    return "";
  }

  function toBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    let bin = "";
    for (let i = 0; i < bytes.length; i += 0x8000) {
      bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    }
    return btoa(bin);
  }

  // Opens the mic for start number `gen`. "ok", "failed", or "stale" when a stop or a newer start came
  // first (the permission prompt can take seconds); a stale open stops its own tracks.
  async function openMic(gen) {
    if (live.stream) return "ok";
    let stream = null;
    let ctx = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 }
      });
      if (gen !== live.gen) throw STALE;
      const Ctx = window.AudioContext || window.webkitAudioContext;
      ctx = new Ctx();
      await ctx.audioWorklet.addModule("pcm-worklet.js");
      if (gen !== live.gen) throw STALE;
      const source = ctx.createMediaStreamSource(stream);
      const node = new AudioWorkletNode(ctx, "pcm-16k");
      node.port.onmessage = (e) => onFrame(e.data);
      source.connect(node);
      Object.assign(live, { stream, ctx, source, node });
      if (ctx.state === "suspended") await ctx.resume();
      return "ok";
    } catch (err) {
      if (live.stream !== stream) {
        if (stream) stream.getTracks().forEach((t) => t.stop());
        try { if (ctx) ctx.close(); } catch (_) {}
      } else {
        closeMic();
      }
      return err === STALE ? "stale" : "failed";
    }
  }

  function closeMic() {
    if (live.stream) live.stream.getTracks().forEach((t) => t.stop());
    try { if (live.source) live.source.disconnect(); } catch (_) {}
    try { if (live.ctx) live.ctx.close(); } catch (_) {}
    live.stream = live.ctx = live.node = live.source = null;
    setLevel(0);
  }

  function onFrame(data) {
    const why = blocked();
    setLevel(why ? 0 : data.level);
    render();
    if (why || !state.ws || state.ws.readyState !== WebSocket.OPEN) return;
    // Congested socket: skip this frame rather than queue it. Nothing is held back and no flag latches,
    // so the next 100 ms frame after the socket drains goes out on its own.
    if ((state.ws.bufferedAmount || 0) > LIVE_AUDIO_HIGH_WATER) return;
    // The read-back card on screen as this audio was heard, so a spoken yes confirms that card.
    const card = U.readback && U.readback.activeId ? U.readback.activeId() : null;
    state.ws.send(JSON.stringify({ type: "live_audio", b64: toBase64(data.pcm), card }));
  }

  function setLevel(level) {
    const scaled = Math.min(1, level * 6);
    el.btnMic.style.setProperty("--level", scaled.toFixed(2));
    if (live.running && live.wanted && !live.muted) U.chat.setMeterLevel(level);
  }

  async function start() {
    live.wanted = true;
    render();
    if (!available()) return;
    const gen = ++live.gen;
    const opened = await openMic(gen);
    if (gen !== live.gen || !live.wanted || opened === "stale") return;
    if (opened === "failed") {
      U.showToast(U.tr("liveUnavailable"));
      setWanted(false);
      return;
    }
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "live_start" }));
    }
  }

  function stop() {
    live.gen += 1;
    live.wanted = false;
    live.running = false;
    if (state.ws && state.ws.readyState === WebSocket.OPEN) state.ws.send(JSON.stringify({ type: "live_stop" }));
    closeMic();
    render();
  }

  function setWanted(on) {
    live.touched = true;
    if (on) start();
    else stop();
  }

  // live_state from the server.
  function onState(msg) {
    live.running = Boolean(msg.on);
    if (live.running && !live.wanted) {
      // Listening started after the owner turned it off: close it again.
      live.running = false;
      if (state.ws && state.ws.readyState === WebSocket.OPEN) state.ws.send(JSON.stringify({ type: "live_stop" }));
    } else if (live.running) {
      live.retried = false;
    } else if (live.wanted && msg.reason === "ended" && !live.retried) {
      live.retried = true; // Sarvam closed the socket: try once more before falling back.
      setTimeout(() => { if (live.wanted) start(); }, 800);
    } else if (live.wanted && msg.reason !== "stopped") {
      if (msg.reason !== "demo") U.showToast(U.tr("liveUnavailable"));
      live.wanted = false;
      closeMic();
    }
    render();
  }

  // The mic button while hands-free is on: pause or resume listening (and stop the reply, like barge-in).
  function toggleMute() {
    U.speech.stop();
    U.audioQueue.unlock();
    if (U.livePlayer) U.livePlayer.unlock();
    live.muted = !live.muted;
    if (live.ctx && live.ctx.state === "suspended") live.ctx.resume().catch(() => {});
    render();
  }

  function onSpeech(on) {
    el.btnMic.classList.toggle("is-hearing", Boolean(on) && live.running);
    render();
  }

  // A partial transcript: the owner is talking, so the reply stops here too.
  function onPartial(msg) {
    // Duplex mode: the server decides between a backchannel and a real interruption (live_out_clear).
    if (msg.text && !state.config.live_duplex) U.speech.stop();
    if (U.chat.partial) U.chat.partial(msg.id, msg.text || "", Boolean(msg.done));
  }

  function setHintOverride(text) {
    live.hintOverride = text || "";
    render();
  }

  function render() {
    const active = live.running && live.wanted;
    const dock = el.btnMic.closest(".dock");
    dock.classList.toggle("is-live", active && !live.muted);
    el.btnMic.classList.toggle("is-live", active && !live.muted);
    if (el.btnLive) {
      el.btnLive.hidden = !available();
      el.btnLive.setAttribute("aria-checked", String(live.wanted));
      el.btnLive.classList.toggle("is-on", live.wanted);
    }
    if (!el.dockIdle || state.recording) return;
    const why = blocked();
    if (!active) el.dockIdle.textContent = live.hintOverride || U.tr("pressMic");
    else if (live.muted) el.dockIdle.textContent = U.tr("livePaused");
    else if (why === "private") el.dockIdle.textContent = U.tr("livePrivate");
    else if (el.btnMic.classList.contains("is-hearing")) el.dockIdle.textContent = U.tr("liveHearing");
    else el.dockIdle.textContent = live.hintOverride || U.tr("liveListening");
  }

  // After reset or a reconnect the server has a new session: ask for listening again.
  function resume() {
    live.running = false;
    if (live.wanted && live.stream && state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "live_start" }));
    } else if (live.wanted && !live.stream && available()) {
      start();
    }
    render();
  }

  // On by default when both keys are set (config arrives after boot): the owner just talks and sees their
  // words appear as they speak. The mic itself opens on the first tap anywhere, because browsers allow
  // audio and mic only after one. The Hands-free switch in the menu turns it off (press-to-talk).
  function configured() {
    if (available() && !live.touched && !state.demo) live.wanted = true;
    render();
  }

  function init() {
    el.btnLive = document.getElementById("btn-live");
    el.dockIdle = document.getElementById("dock-idle");
    if (el.btnLive) el.btnLive.addEventListener("click", () => setWanted(!live.wanted));
    document.addEventListener("visibilitychange", render);
    // Kept until it opens the mic: a tap before config arrives (the language screen) must not use it up.
    const firstTap = () => {
      if (live.touched || state.demo) document.removeEventListener("pointerdown", firstTap, true);
      else if (live.wanted && !live.stream && available()) {
        document.removeEventListener("pointerdown", firstTap, true);
        start();
      }
    };
    document.addEventListener("pointerdown", firstTap, true);
    // The reply being played shows moving bars, so the owner knows they can talk over it.
    const markSpeaking = (on) => {
      el.transcript.querySelectorAll(".msg-row.assistant.is-speaking").forEach((row) => row.classList.remove("is-speaking"));
      const rows = el.transcript.querySelectorAll(".msg-row.assistant[data-reply-id]");
      if (on && rows.length) rows[rows.length - 1].classList.add("is-speaking");
    };
    U.audioQueue.onSpeaking(markSpeaking);
    U.livePlayer.onSpeaking(markSpeaking);
    render();
  }

  // Demo mode is scripted: no listening while it runs.
  function pauseForDemo() {
    state.demo = true;
    if (live.wanted) {
      stop();
      live.wanted = false;
    }
    render();
  }

  U.live = {
    init, configured, start, stop, onState, onSpeech, onPartial, toggleMute, resume, render, pauseForDemo,
    setHintOverride, formFocused: portalFocused,
    isOn: () => live.wanted && live.running,
    isWanted: () => live.wanted // read-only, for the UI test
  };
})();
