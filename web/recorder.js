(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  let captureEpoch = 0;

  // Card id for the recording that just ended: the one active when it started, or null if
  // the active card changed meanwhile (new card shown, or the old one confirmed/cancelled).
  function spokenCard() {
    const started = state.recCard === undefined ? null : state.recCard;
    state.recCard = undefined;
    return started === U.readback.activeId() ? started : null;
  }

  function toggleMic() {
    window.Udyam.speech.stop();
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
    el.btnMic.setAttribute("aria-label", active ? "Stop voice recording" : "Start voice recording");
    el.recBar.hidden = !active;
    el.btnMic.closest(".dock").classList.toggle("is-recording", active);

    if (active) {
      el.recStatusText.textContent = statusText || "सुन रहे हैं... / Listening...";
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

  async function startRecording() {
    window.Udyam.speech.stop();
    // The card the owner is answering is the one showing when they start talking.
    state.recCard = U.readback.activeId();

    if (state.config.sarvam) {
      await startMediaRecorder();
    } else {
      startWebSpeech();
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

  async function startMediaRecorder() {
    const epoch = captureEpoch;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
      U.showToast("Microphone recording not supported in this browser — please type below.");
      return;
    }

    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (_) {
      if (epoch !== captureEpoch) return;
      U.showToast("Microphone permission denied / माइक की अनुमति नहीं मिली");
      return;
    }
    if (epoch !== captureEpoch) {
      stream.getTracks().forEach((t) => t.stop());
      return;
    }

    state.mediaStream = stream;
    state.audioChunks = [];
    const mime = pickAudioMime();
    let recorder;
    try {
      recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    } catch (_) {
      stream.getTracks().forEach((t) => t.stop());
      state.mediaStream = null;
      U.showToast("Unable to start microphone recorder.");
      return;
    }

    state.mediaRecorder = recorder;
    const actualMime = recorder.mimeType || mime || "audio/webm";

    recorder.addEventListener("dataavailable", (e) => {
      if (epoch !== captureEpoch) return;
      if (e.data && e.data.size > 0) {
        state.audioChunks.push(e.data);
      }
    });

    recorder.addEventListener("stop", async () => {
      if (epoch !== captureEpoch) return;
      cleanupMediaResources();
      const card = spokenCard();
      const chunks = state.audioChunks;
      state.audioChunks = [];
      if (!chunks.length) return;
      const blob = new Blob(chunks, { type: actualMime });
      if (blob.size < 256) return;
      try {
        const b64 = await U.blobToBase64(blob);
        if (epoch !== captureEpoch) return;
        U.ws.send({ type: "audio", b64, mime: actualMime, id: U.ws.nextId(), card });
      } catch (_) {
        if (epoch !== captureEpoch) return;
        U.showToast("Could not process audio recording.");
      }
    });

    recorder.start(250);
    setRecordingUI(true, "बोलें, सुन रहे हैं... / Recording...");

    // 30s hard cap
    state.recCapTimerId = setTimeout(() => {
      if (epoch === captureEpoch && state.recording) stopRecording();
    }, 30000);

    // 6s silence auto-stop via AnalyserNode
    startSilenceMonitor(stream);
  }

  function startSilenceMonitor(stream) {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;

    try {
      const ctx = new AudioCtx();
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);

      const data = new Uint8Array(analyser.fftSize);
      let lastSoundAt = Date.now();
      state.audioCtx = ctx;

      const check = () => {
        if (!state.recording || state.audioCtx !== ctx) return;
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
        state.silenceRafId = requestAnimationFrame(check);
      };

      state.silenceRafId = requestAnimationFrame(check);
    } catch (_) {
      // Fall back to 30s cap only
    }
  }

  function cleanupMediaResources() {
    if (state.silenceRafId) {
      cancelAnimationFrame(state.silenceRafId);
      state.silenceRafId = null;
    }
    if (state.audioCtx) {
      try {
        state.audioCtx.close();
      } catch (_) {}
      state.audioCtx = null;
    }
    if (state.mediaStream) {
      state.mediaStream.getTracks().forEach((t) => t.stop());
      state.mediaStream = null;
    }
    state.mediaRecorder = null;
  }

  function startWebSpeech() {
    const epoch = captureEpoch;
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      U.showToast("Voice recognition not supported here — please type below.");
      return;
    }

    const rec = new SR();
    rec.lang = U.i18n.bcp47(state.lang);
    rec.interimResults = true;
    rec.continuous = true;

    state.speechRec = rec;
    state.speechFinalText = "";
    state.speechInterimText = "";
    state.speechSent = false;

    let silenceTimer = null;
    const resetSilence = () => {
      if (silenceTimer) clearTimeout(silenceTimer);
      silenceTimer = setTimeout(() => {
        if (epoch === captureEpoch && state.recording) stopRecording();
      }, 6000);
    };

    rec.addEventListener("result", (event) => {
      if (epoch !== captureEpoch) return;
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
      state.speechFinalText = finalStr.trim();
      state.speechInterimText = interimStr.trim();
      el.recStatusText.textContent = "…";
    });

    rec.addEventListener("error", (e) => {
      if (epoch !== captureEpoch) return;
      if (silenceTimer) clearTimeout(silenceTimer);
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        U.showToast("Microphone permission denied / माइक की अनुमति नहीं मिली");
      } else if (e.error !== "aborted" && e.error !== "no-speech") {
        U.showToast("Voice recognition error — please try again or type.");
      }
      finalizeWebSpeech(epoch);
    });

    rec.addEventListener("end", () => {
      if (epoch !== captureEpoch) return;
      if (silenceTimer) clearTimeout(silenceTimer);
      finalizeWebSpeech(epoch);
    });

    try {
      rec.start();
      setRecordingUI(true, "बोलें... / Listening (Web Speech)...");
      resetSilence();
      state.recCapTimerId = setTimeout(() => {
        if (epoch === captureEpoch && state.recording) stopRecording();
      }, 30000);
    } catch (_) {
      state.speechRec = null;
      setRecordingUI(false);
      U.showToast("Could not start voice recognition.");
    }
  }

  function finalizeWebSpeech(epoch) {
    if (epoch !== captureEpoch) return;
    if (state.speechSent) {
      setRecordingUI(false);
      state.speechRec = null;
      return;
    }
    state.speechSent = true;
    const spoken = `${state.speechFinalText} ${state.speechInterimText}`.trim();
    state.speechFinalText = "";
    state.speechInterimText = "";
    state.speechRec = null;
    setRecordingUI(false);
    const card = spokenCard();
    if (spoken) {
      U.messages.sendUserText(spoken, card);
    }
  }

  function stopRecording() {
    setRecordingUI(false);

    if (state.mediaRecorder && state.mediaRecorder.state !== "inactive") {
      try {
        state.mediaRecorder.stop();
      } catch (_) {
        cleanupMediaResources();
      }
      return;
    }

    if (state.speechRec) {
      try {
        state.speechRec.stop();
      } catch (_) {
        finalizeWebSpeech(captureEpoch);
      }
    }
  }

  function cancelRecording() {
    captureEpoch += 1;
    const media = state.mediaRecorder;
    const rec = state.speechRec;
    state.mediaRecorder = null;
    state.speechRec = null;
    state.audioChunks = [];
    state.speechFinalText = "";
    state.speechInterimText = "";
    state.speechSent = true;
    state.recCard = undefined;
    setRecordingUI(false);
    cleanupMediaResources();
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
