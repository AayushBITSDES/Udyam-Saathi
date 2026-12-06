(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  let captureEpoch = 0;
  // The newest recording. Each recording owns a token holding its start-time card id, transcript
  // and media handles, so a late callback from an older recording can never read a newer one's.
  let current = null;

  function newRecording() {
    return {
      epoch: captureEpoch,
      card: U.readback.activeId(), // the card showing when the owner started talking
      sent: false,
      finalText: "",
      interimText: "",
      chunks: [],
      rec: null,
      recorder: null,
      stream: null,
      ctx: null,
      raf: null
    };
  }

  // This recording's own card id, or null if the active card changed since it started
  // (new card shown, or the old one confirmed/cancelled). Never another recording's id.
  function spokenCard(tok) {
    return tok.card === U.readback.activeId() ? tok.card : null;
  }

  function toggleMic() {
    window.Udyam.speech.stop();
    U.audioQueue.unlock();
    if (state.recording) {
      stopRecording();
    } else {
      startRecording();
    }
  }
  function setRecordingUI(active, statusText) {
    state.recording = active;
    el.btnMic.classList.toggle("recording", active);
    el.btnMic.setAttribute("aria-pressed", String(active));
    el.btnMic.dataset.i18nAria = active ? "stopMic" : "startMic";
    el.btnMic.setAttribute("aria-label", U.i18n.t(el.btnMic.dataset.i18nAria, state.lang));
    el.recBar.hidden = !active;
    el.btnMic.closest(".dock").classList.toggle("is-recording", active);

    if (active) {
      el.recStatusText.textContent = statusText || U.i18n.t("listening", state.lang);
      state.recStartAt = Date.now();
      el.recTimer.textContent = "0:00";
      state.recTimerId = setInterval(() => {
        const secs = Math.floor((Date.now() - state.recStartAt) / 1000);
        const mins = Math.floor(secs / 60);
        const rem = String(secs % 60).padStart(2, "0");
        el.recTimer.textContent = `${mins}:${rem}`;
      }, 250);
    } else {
      if (state.recTimerId) {
        clearInterval(state.recTimerId);
        state.recTimerId = null;
      }
      if (state.recCapTimerId) {
        clearTimeout(state.recCapTimerId);
        state.recCapTimerId = null;
      }
    }
  }

  // Barge-in: pressing the mic silences the reply here and tells the server to stop making it.
  function interruptReply() {
    window.Udyam.speech.stop();
    U.audioQueue.unlock();
    if (state.ws && state.ws.readyState === WebSocket.OPEN) U.ws.send({ type: "interrupt" });
  }

  async function startRecording() {
    if (state.currentSecureKind || state.activeTab === "portal") return;
    if (state.demo && !state.config.llm) {  // No AI to answer: the mic pauses the Demo, ▶ carries it on.
      interruptReply();
      U.showToast(U.i18n.t("micDemo", state.lang));
      return;
    }
    interruptReply();  // In the Demo this also pauses the script; the recording is then answered by the AI.
    const tok = newRecording();
    current = tok;
    if (state.config.sarvam) {
      await startMediaRecorder(tok);
    } else {
      startWebSpeech(tok);
    }
  }

  function pickAudioMime() {
    if (typeof MediaRecorder === "undefined") return "";
    const candidates = [
      "audio/webm;codecs=opus",
      "audio/webm",
      "audio/mp4",
      "audio/ogg;codecs=opus"
    ];
    for (const mime of candidates) {
      if (MediaRecorder.isTypeSupported(mime)) return mime;
    }
    return "";
  }

  async function startMediaRecorder(tok) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
      U.showToast("Microphone recording not supported in this browser — please type below.");
      return;
    }

    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (_) {
      if (tok.epoch !== captureEpoch || current !== tok) return;
      U.showToast("Microphone permission denied / माइक की अनुमति नहीं मिली");
      return;
    }
    if (tok.epoch !== captureEpoch || current !== tok) {
      stream.getTracks().forEach((t) => t.stop());
      return;
    }

    tok.stream = stream;
    const mime = pickAudioMime();
    let recorder;
    try {
      recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    } catch (_) {
      releaseMedia(tok);
      U.showToast("Unable to start microphone recorder.");
      return;
    }

    tok.recorder = recorder;
    const actualMime = recorder.mimeType || mime || "audio/webm";

    recorder.addEventListener("dataavailable", (e) => {
      if (tok.epoch !== captureEpoch) return;
      if (e.data && e.data.size > 0) {
        tok.chunks.push(e.data);
      }
    });

    recorder.addEventListener("stop", async () => {
      releaseMedia(tok);
      if (tok.epoch !== captureEpoch) return;
      const chunks = tok.chunks;
      tok.chunks = [];
      if (!chunks.length) return;
      const blob = new Blob(chunks, { type: actualMime });
      if (blob.size < 256) {  // A tap, not speech: tell the owner instead of dropping it silently.
        U.showToast(U.i18n.t("micShort", state.lang));
        return;
      }
      try {
        const b64 = await U.blobToBase64(blob);
        if (tok.epoch !== captureEpoch) return;
        U.ws.send({ type: "audio", b64, mime: actualMime, id: U.ws.nextId(), card: spokenCard(tok) });
      } catch (_) {
        if (tok.epoch !== captureEpoch) return;
        U.showToast("Could not process audio recording.");
      }
    });

    recorder.start(250);
    setRecordingUI(true, U.i18n.t("recording", state.lang));

    // 30s hard cap
    state.recCapTimerId = setTimeout(() => {
      if (current === tok && state.recording) stopRecording();
    }, 30000);

    // 6s silence auto-stop via AnalyserNode
    startSilenceMonitor(tok);
  }

  function startSilenceMonitor(tok) {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;

    try {
      const ctx = new AudioCtx();
      const source = ctx.createMediaStreamSource(tok.stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);

      const data = new Uint8Array(analyser.fftSize);
      let lastSoundAt = Date.now();
      tok.ctx = ctx;

      const check = () => {
        if (current !== tok || !state.recording || tok.ctx !== ctx) return;
        analyser.getByteTimeDomainData(data);
        let sumSq = 0;
        for (let i = 0; i < data.length; i += 1) {
          const centered = (data[i] - 128) / 128;
          sumSq += centered * centered;
        }
        const rms = Math.sqrt(sumSq / data.length);
        if (rms > 0.02) {
          lastSoundAt = Date.now();
        } else if (Date.now() - lastSoundAt >= 6000) {
          stopRecording();
          return;
        }
        tok.raf = requestAnimationFrame(check);
      };

      tok.raf = requestAnimationFrame(check);
    } catch (_) {
      // Fall back to 30s cap only
    }
  }

  // Free this recording's own mic stream and analyser; never touches a newer recording's.
  function releaseMedia(tok) {
    if (tok.raf) {
      cancelAnimationFrame(tok.raf);
      tok.raf = null;
    }
    if (tok.ctx) {
      try {
        tok.ctx.close();
      } catch (_) {}
      tok.ctx = null;
    }
    if (tok.stream) {
      tok.stream.getTracks().forEach((t) => t.stop());
      tok.stream = null;
    }
  }

  function startWebSpeech(tok) {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      U.showToast("Voice recognition not supported here — please type below.");
      return;
    }

    const rec = new SR();
    rec.lang = U.i18n.bcp47(state.talkLang || state.lang);
    rec.interimResults = true;
    rec.continuous = true;
    tok.rec = rec;

    let silenceTimer = null;
    const resetSilence = () => {
      if (silenceTimer) clearTimeout(silenceTimer);
      silenceTimer = setTimeout(() => {
        if (current === tok && state.recording) stopRecording();
      }, 6000);
    };

    rec.addEventListener("result", (event) => {
      if (tok.epoch !== captureEpoch) return;
      resetSilence();
      let finalStr = "";
      let interimStr = "";
      for (let i = 0; i < event.results.length; i += 1) {
        const res = event.results[i];
        const piece = res[0] ? res[0].transcript : "";
        if (res.isFinal) {
          finalStr += piece + " ";
        } else {
          interimStr += piece;
        }
      }
      tok.finalText = finalStr.trim();
      tok.interimText = interimStr.trim();
      if (current === tok) el.recStatusText.textContent = "…";
    });

    rec.addEventListener("error", (e) => {
      if (tok.epoch !== captureEpoch) return;
      if (silenceTimer) clearTimeout(silenceTimer);
      if (current === tok) {
        if (e.error === "not-allowed" || e.error === "service-not-allowed") {
          U.showToast("Microphone permission denied / माइक की अनुमति नहीं मिली");
        } else if (e.error !== "aborted" && e.error !== "no-speech") {
          U.showToast("Voice recognition error — please try again or type.");
        }
      }
      finalizeWebSpeech(tok);
    });

    rec.addEventListener("end", () => {
      if (tok.epoch !== captureEpoch) return;
      if (silenceTimer) clearTimeout(silenceTimer);
      finalizeWebSpeech(tok);
    });

    try {
      rec.start();
      setRecordingUI(true, U.i18n.t("listening", state.lang));
      resetSilence();
      state.recCapTimerId = setTimeout(() => {
        if (current === tok && state.recording) stopRecording();
      }, 30000);
    } catch (_) {
      tok.rec = null;
      setRecordingUI(false);
      U.showToast("Could not start voice recognition.");
    }
  }

  // Sends this recording's own transcript with its own card. If a newer recording has started,
  // its UI and timers are left alone; the late text is still sent, never with the newer card.
  function finalizeWebSpeech(tok) {
    if (tok.epoch !== captureEpoch || tok.sent) return;
    tok.sent = true;
    tok.rec = null;
    if (current === tok) setRecordingUI(false);
    const spoken = `${tok.finalText} ${tok.interimText}`.trim();
    if (spoken) {
      U.messages.sendUserText(spoken, spokenCard(tok));
    }
  }

  function stopRecording() {
    const tok = current;
    setRecordingUI(false);
    if (!tok) return;

    if (tok.recorder && tok.recorder.state !== "inactive") {
      try {
        tok.recorder.stop();
      } catch (_) {
        releaseMedia(tok);
      }
      return;
    }

    if (tok.rec) {
      try {
        tok.rec.stop();
      } catch (_) {
        finalizeWebSpeech(tok);
      }
    }
  }

  function cancelRecording() {
    captureEpoch += 1;
    const tok = current;
    current = null;
    setRecordingUI(false);
    if (!tok) return;
    tok.sent = true;
    tok.chunks = [];
    const media = tok.recorder;
    const rec = tok.rec;
    tok.recorder = null;
    tok.rec = null;
    releaseMedia(tok);
    if (media && media.state !== "inactive") {
      try { media.stop(); } catch (_) {}
    }
    if (rec) {
      try {
        rec.abort();
      } catch (_) {
        try { rec.stop(); } catch (__) {}
      }
    }
  }

  U.recorder = { toggleMic, stopRecording, cancelRecording };
})();
