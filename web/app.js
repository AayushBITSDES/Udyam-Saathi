(() => {
  "use strict";

  const FIELD_GROUPS = [
    {
      id: "identity",
      title: "Identity · पहचान",
      fields: [
        { id: "aadhaar", label: "Aadhaar" },
        { id: "name", label: "Name" },
        { id: "mobile", label: "Mobile" },
        { id: "pan", label: "PAN" }
      ]
    },
    {
      id: "business",
      title: "Business · व्यवसाय",
      fields: [
        { id: "organisation_type", label: "Org type" },
        { id: "business_name", label: "Enterprise name" },
        { id: "address", label: "Address" },
        { id: "district", label: "District" },
        { id: "state", label: "State" },
        { id: "pin", label: "PIN code" },
        { id: "start_date", label: "Start date" },
        { id: "activity", label: "Major activity" },
        { id: "nic_code", label: "NIC code" },
        { id: "workers_male", label: "Male staff" },
        { id: "workers_female", label: "Female staff" }
      ]
    },
    {
      id: "money",
      title: "Money & bank · धन और बैंक",
      fields: [
        { id: "investment", label: "Investment (₹)" },
        { id: "turnover", label: "Turnover (₹)" },
        { id: "bank_account", label: "Bank account" },
        { id: "ifsc", label: "IFSC" }
      ]
    }
  ];

  const ALL_FIELD_IDS = FIELD_GROUPS.flatMap((g) => g.fields.map((f) => f.id));

  const SECURE_META = {
    aadhaar: {
      title: "Aadhaar Number · आधार नंबर",
      hint: "Enter 12 digits (e.g. 234567891234)",
      placeholder: "123456789012",
      inputMode: "numeric",
      maxLength: 12,
      uppercase: false,
      regex: /^\d{12}$/,
      err: "Please enter exactly 12 digits / कृपया 12 अंकों का आधार नंबर डालें"
    },
    pan: {
      title: "PAN · पैन नंबर",
      hint: "Format: ABCDE1234F (5 letters, 4 digits, 1 letter)",
      placeholder: "ABCDE1234F",
      inputMode: "text",
      maxLength: 10,
      uppercase: true,
      regex: /^[A-Z]{5}[0-9]{4}[A-Z]$/,
      err: "Enter valid 10-character PAN (ABCDE1234F) / सही PAN नंबर डालें"
    },
    bank_account: {
      title: "Bank Account Number · बैंक खाता",
      hint: "Enter 9 to 18 digits",
      placeholder: "123456789012",
      inputMode: "numeric",
      maxLength: 18,
      uppercase: false,
      regex: /^\d{9,18}$/,
      err: "Enter 9 to 18 digits / कृपया 9 से 18 अंकों का खाता नंबर डालें"
    }
  };

  // State
  const state = {
    lang: "hi",
    config: { llm: true, sarvam: true, model: "" },
    activeTab: "chat",
    ws: null,
    wsConnected: false,
    hasConnectedOnce: false,
    reconnectAttempt: 0,
    reconnectTimer: null,
    fields: {},
    pendingUserBubble: null,
    portalReady: false,
    portalQueue: [],
    currentSecureKind: null,
    pendingDocFile: null,
    recording: false,
    recStartAt: 0,
    recTimerId: null,
    recCapTimerId: null,
    mediaRecorder: null,
    mediaStream: null,
    audioChunks: [],
    audioCtx: null,
    silenceRafId: null,
    speechRec: null,
    speechFinalText: "",
    speechInterimText: "",
    speechSent: false,
    activeAudio: null,
    activeAudioUrl: null,
    voices: [],
    toastTimerId: null
  };

  // DOM refs
  const el = {
    connBadge: document.getElementById("conn-badge"),
    connLabel: document.getElementById("conn-label"),
    btnReset: document.getElementById("btn-reset"),
    btnLang: document.getElementById("btn-lang"),
    langLabel: document.getElementById("lang-label"),
    btnDemo: document.getElementById("btn-demo"),
    btnAiView: document.getElementById("btn-ai-view"),
    btnAiViewClose: document.getElementById("btn-ai-view-close"),
    aiViewPanel: document.getElementById("ai-view-panel"),
    aiViewText: document.getElementById("ai-view-text"),
    llmBanner: document.getElementById("llm-banner"),
    tabChat: document.getElementById("tab-chat"),
    tabPortal: document.getElementById("tab-portal"),
    portalBadge: document.getElementById("portal-badge"),
    paneChat: document.getElementById("pane-chat"),
    panePortal: document.getElementById("pane-portal"),
    portalFrame: document.getElementById("portal-frame"),
    btnProgressToggle: document.getElementById("btn-progress-toggle"),
    progressBody: document.getElementById("progress-body"),
    progressCount: document.getElementById("progress-count"),
    progressFill: document.getElementById("progress-fill"),
    transcript: document.getElementById("transcript"),
    welcomeCard: document.getElementById("welcome-card"),
    typingIndicator: document.getElementById("typing-indicator"),
    toastBar: document.getElementById("toast-bar"),
    recBar: document.getElementById("rec-bar"),
    recStatusText: document.getElementById("rec-status-text"),
    recTimer: document.getElementById("rec-timer"),
    btnCamera: document.getElementById("btn-camera"),
    fileCamera: document.getElementById("file-camera"),
    textInput: document.getElementById("text-input"),
    btnSend: document.getElementById("btn-send"),
    btnMic: document.getElementById("btn-mic"),
    docSheet: document.getElementById("doc-sheet"),
    docFileName: document.getElementById("doc-file-name"),
    btnDocCancel: document.getElementById("btn-doc-cancel"),
    secureSheet: document.getElementById("secure-sheet"),
    secureTitle: document.getElementById("secure-title"),
    securePrompt: document.getElementById("secure-prompt"),
    secureForm: document.getElementById("secure-form"),
    secureInput: document.getElementById("secure-input"),
    secureHint: document.getElementById("secure-hint"),
    secureError: document.getElementById("secure-error"),
    btnSecureCancel: document.getElementById("btn-secure-cancel")
  };

  // --- Initialization ---
  function init() {
    resetFieldState();
    renderProgressCard();
    initVoices();
    bindEvents();
    fetchConfig();
    connectWebSocket();
  }

  function resetFieldState() {
    ALL_FIELD_IDS.forEach((id) => {
      state.fields[id] = { status: "empty", display: "" };
    });
  }

  function renderProgressCard() {
    el.progressBody.innerHTML = "";
    FIELD_GROUPS.forEach((group) => {
      const groupEl = document.createElement("div");
      groupEl.className = "field-group";

      const titleEl = document.createElement("div");
      titleEl.className = "field-group-title";
      titleEl.textContent = group.title;
      groupEl.appendChild(titleEl);

      const chipsEl = document.createElement("div");
      chipsEl.className = "field-chips";

      group.fields.forEach((f) => {
        const chip = document.createElement("div");
        chip.className = "field-chip";
        chip.id = `chip-${f.id}`;

        const icon = document.createElement("span");
        icon.className = "field-status-icon";
        icon.textContent = "•";

        const meta = document.createElement("div");
        meta.className = "field-meta";

        const label = document.createElement("span");
        label.className = "field-label";
        label.textContent = f.label;

        const value = document.createElement("span");
        value.className = "field-value";
        value.textContent = "—";

        meta.appendChild(label);
        meta.appendChild(value);
        chip.appendChild(icon);
        chip.appendChild(meta);
        chipsEl.appendChild(chip);
      });

      groupEl.appendChild(chipsEl);
      el.progressBody.appendChild(groupEl);
    });
    updateProgressSummary();
  }

  function updateFieldUI(name, status, display) {
    if (!Object.prototype.hasOwnProperty.call(state.fields, name)) {
      return;
    }
    state.fields[name] = { status, display: display || "" };

    const chip = document.getElementById(`chip-${name}`);
    if (chip) {
      chip.classList.remove("status-pending", "status-confirmed");
      const icon = chip.querySelector(".field-status-icon");
      const valEl = chip.querySelector(".field-value");

      if (status === "confirmed") {
        chip.classList.add("status-confirmed");
        icon.textContent = "✓";
      } else if (status === "pending") {
        chip.classList.add("status-pending");
        icon.textContent = "…";
      } else {
        icon.textContent = "•";
      }

      valEl.textContent = display ? display : "—";
      valEl.title = display || "";
    }
    updateProgressSummary();
  }

  function updateProgressSummary() {
    let confirmed = 0;
    let pending = 0;
    ALL_FIELD_IDS.forEach((id) => {
      const st = state.fields[id]?.status;
      if (st === "confirmed") confirmed += 1;
      else if (st === "pending") pending += 1;
    });
    const total = ALL_FIELD_IDS.length;
    el.progressCount.textContent = pending > 0
      ? `${confirmed} / ${total} (${pending} pending)`
      : `${confirmed} / ${total}`;
    el.progressFill.style.width = `${Math.round((confirmed / total) * 100)}%`;
  }

  // --- Config & Language ---
  async function fetchConfig() {
    try {
      const res = await fetch("/api/config", { cache: "no-store" });
      if (!res.ok) return;
      const cfg = await res.json();
      applyConfig(cfg);
    } catch (_) {
      // Ignore offline/static test failure; WS hello or defaults will handle
    }
  }

  function applyConfig(cfg) {
    if (!cfg || typeof cfg !== "object") return;
    state.config = {
      llm: cfg.llm !== false,
      sarvam: cfg.sarvam !== false,
      model: cfg.model || ""
    };
    el.llmBanner.hidden = state.config.llm;
  }

  function setLang(lang, sendToServer) {
    const normalized = lang === "en" ? "en" : "hi";
    state.lang = normalized;
    el.langLabel.textContent = normalized === "en" ? "English" : "हिंदी";
    const alt = el.btnLang.querySelector(".lang-alt");
    if (alt) {
      alt.textContent = normalized === "en" ? "/ हिं" : "/ EN";
    }
    if (sendToServer) {
      wsSend({ type: "set_lang", lang: normalized });
    }
  }

  // --- WebSocket ---
  function getWsUrl() {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${proto}//${window.location.host}/ws`;
  }

  function setConnStatus(status) {
    el.connBadge.classList.remove("conn-open", "conn-connecting", "conn-closed");
    if (status === "open") {
      el.connBadge.classList.add("conn-open");
      el.connLabel.textContent = "Live";
    } else if (status === "closed") {
      el.connBadge.classList.add("conn-closed");
      el.connLabel.textContent = "Reconnecting";
    } else {
      el.connBadge.classList.add("conn-connecting");
      el.connLabel.textContent = "Connecting";
    }
  }

  function connectWebSocket() {
    if (state.reconnectTimer) {
      clearTimeout(state.reconnectTimer);
      state.reconnectTimer = null;
    }

    setConnStatus("connecting");
    let ws;
    try {
      ws = new WebSocket(getWsUrl());
    } catch (_) {
      scheduleReconnect();
      return;
    }

    state.ws = ws;

    ws.addEventListener("open", () => {
      if (state.ws !== ws) return;
      state.wsConnected = true;
      state.reconnectAttempt = 0;
      setConnStatus("open");
      if (state.hasConnectedOnce) {
        appendSystemNote("Reconnected — new session / पुनः कनेक्ट हुआ — नया सत्र");
      }
      state.hasConnectedOnce = true;
    });

    ws.addEventListener("message", (event) => {
      if (state.ws !== ws) return;
      try {
        const msg = JSON.parse(event.data);
        handleServerMessage(msg);
      } catch (_) {
        // Ignore malformed server payload
      }
    });

    ws.addEventListener("close", () => {
      if (state.ws !== ws) return;
      state.wsConnected = false;
      setThinking(false);
      setConnStatus("closed");
      scheduleReconnect();
    });

    ws.addEventListener("error", () => {
      if (state.ws !== ws) return;
      setConnStatus("closed");
    });
  }

  function scheduleReconnect() {
    if (state.reconnectTimer) return;
    const delay = Math.min(15000, 1000 * Math.pow(2, state.reconnectAttempt));
    state.reconnectAttempt += 1;
    state.reconnectTimer = setTimeout(() => {
      state.reconnectTimer = null;
      connectWebSocket();
    }, delay);
  }

  function wsSend(payload) {
    if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
      showToast("Not connected yet — retrying... / कनेक्शन हो रहा है...");
      return false;
    }
    state.ws.send(JSON.stringify(payload));
    return true;
  }

  // --- Server Message Handling ---
  function handleServerMessage(msg) {
    if (!msg || typeof msg !== "object") return;

    switch (msg.type) {
      case "hello":
        if (msg.config) applyConfig(msg.config);
        break;

      case "assistant":
        setThinking(false);
        state.pendingUserBubble = null;
        if (msg.lang === "hi" || msg.lang === "en") {
          setLang(msg.lang, false);
        }
        appendAssistantBubble(msg.text || "", msg.lang || state.lang, msg.audio_b64 || null);
        playAssistantAudio(msg.text || "", msg.lang || state.lang, msg.audio_b64 || null);
        break;

      case "transcript":
        if (state.pendingUserBubble) {
          state.pendingUserBubble.textContent = msg.text || "";
          state.pendingUserBubble = null;
        } else {
          appendOwnerBubble(msg.text || "");
        }
        break;

      case "ai_view":
        el.aiViewText.textContent = msg.text || "(empty)";
        break;

      case "field":
        updateFieldUI(msg.name, msg.status, msg.display);
        // Demo mode fills vault fields itself; close the keypad once that field is confirmed.
        if (msg.status === "confirmed" && state.currentSecureKind === msg.name) closeSecureSheet();
        break;

      case "secure_box":
        openSecureSheet(msg.kind, msg.prompt);
        break;

      case "portal_fill":
        postToPortal({ type: "fill", name: msg.name, value: msg.value });
        markPortalUpdated();
        break;

      case "portal_action":
        postToPortal({ type: "action", action: msg.action });
        markPortalUpdated();
        break;

      case "show_tab":
        switchTab(msg.tab === "portal" ? "portal" : "chat");
        break;

      case "thinking":
        setThinking(Boolean(msg.on));
        break;

      case "error":
        setThinking(false);
        appendErrorBubble(msg.message || "Something went wrong");
        break;

      default:
        break;
    }
  }

  // --- Transcript UI ---
  function hideWelcome() {
    if (el.welcomeCard && !el.welcomeCard.hidden) {
      el.welcomeCard.hidden = true;
    }
  }

  function scrollTranscript() {
    el.transcript.scrollTop = el.transcript.scrollHeight;
  }

  function appendOwnerBubble(text) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row owner";

    const bubble = document.createElement("div");
    bubble.className = "bubble bubble-owner";
    bubble.textContent = text;

    row.appendChild(bubble);
    el.transcript.appendChild(row);
    scrollTranscript();
    return bubble;
  }

  function appendAssistantBubble(text, lang, audioB64) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row assistant";

    const bubble = document.createElement("div");
    bubble.className = "bubble bubble-assistant";
    bubble.textContent = text;

    const footer = document.createElement("div");
    footer.className = "msg-footer";

    const replayBtn = document.createElement("button");
    replayBtn.type = "button";
    replayBtn.className = "replay-btn";
    replayBtn.innerHTML = "<span>🔊</span><span>Listen / सुनें</span>";
    replayBtn.addEventListener("click", () => {
      playAssistantAudio(text, lang, audioB64);
    });

    footer.appendChild(replayBtn);
    row.appendChild(bubble);
    row.appendChild(footer);
    el.transcript.appendChild(row);
    scrollTranscript();
  }

  function appendSystemNote(text) {
    const row = document.createElement("div");
    row.className = "msg-row system";
    const bubble = document.createElement("div");
    bubble.className = "bubble bubble-system";
    bubble.textContent = text;
    row.appendChild(bubble);
    el.transcript.appendChild(row);
    scrollTranscript();
  }

  function appendErrorBubble(text) {
    const row = document.createElement("div");
    row.className = "msg-row system";
    const bubble = document.createElement("div");
    bubble.className = "bubble-error";
    bubble.textContent = text;
    row.appendChild(bubble);
    el.transcript.appendChild(row);
    scrollTranscript();
  }

  function setThinking(on) {
    el.typingIndicator.hidden = !on;
    if (on) {
      scrollTranscript();
    } else {
      state.pendingUserBubble = null;
    }
  }

  function showToast(text, durationMs = 3800) {
    if (state.toastTimerId) {
      clearTimeout(state.toastTimerId);
    }
    el.toastBar.textContent = text;
    el.toastBar.hidden = false;
    state.toastTimerId = setTimeout(() => {
      el.toastBar.hidden = true;
      state.toastTimerId = null;
    }, durationMs);
  }

  // --- Tabs & Portal Iframe Bridge ---
  function switchTab(tab) {
    state.activeTab = tab === "portal" ? "portal" : "chat";
    const isChat = state.activeTab === "chat";

    el.tabChat.classList.toggle("active", isChat);
    el.tabChat.setAttribute("aria-selected", String(isChat));
    el.tabPortal.classList.toggle("active", !isChat);
    el.tabPortal.setAttribute("aria-selected", String(!isChat));

    el.paneChat.classList.toggle("active", isChat);
    el.panePortal.classList.toggle("active", !isChat);

    if (!isChat) {
      el.portalBadge.hidden = true;
      el.panePortal.classList.add("highlight-pulse");
      setTimeout(() => el.panePortal.classList.remove("highlight-pulse"), 900);
    }
  }

  function markPortalUpdated() {
    if (state.activeTab !== "portal") {
      el.portalBadge.hidden = false;
    }
    el.panePortal.classList.add("highlight-pulse");
    setTimeout(() => el.panePortal.classList.remove("highlight-pulse"), 900);
  }

  function getTargetOrigin() {
    return window.location.origin && window.location.origin !== "null"
      ? window.location.origin
      : "*";
  }

  function postToPortal(message) {
    if (!state.portalReady || !el.portalFrame.contentWindow) {
      state.portalQueue.push(message);
      return;
    }
    el.portalFrame.contentWindow.postMessage(message, getTargetOrigin());
  }

  function flushPortalQueue() {
    if (!state.portalReady || !el.portalFrame.contentWindow) return;
    while (state.portalQueue.length > 0) {
      const msg = state.portalQueue.shift();
      el.portalFrame.contentWindow.postMessage(msg, getTargetOrigin());
    }
  }

  function handlePortalMessage(event) {
    if (event.source !== el.portalFrame.contentWindow) return;
    if (window.location.origin !== "null" && event.origin !== window.location.origin) {
      return;
    }
    const data = event.data;
    if (!data || typeof data !== "object") return;

    if (data.type === "otp_verified") {
      wsSend({ type: "portal_event", event: "otp_verified" });
    } else if (data.type === "submitted") {
      wsSend({ type: "portal_event", event: "submitted" });
    }
  }

  // --- Audio Output (MP3 + speechSynthesis fallback) ---
  function initVoices() {
    if (!("speechSynthesis" in window)) return;
    const load = () => {
      state.voices = window.speechSynthesis.getVoices() || [];
    };
    load();
    window.speechSynthesis.addEventListener("voiceschanged", load);
  }

  function stopPlayback() {
    if (state.activeAudio) {
      try {
        state.activeAudio.pause();
        state.activeAudio.currentTime = 0;
      } catch (_) {}
      state.activeAudio = null;
    }
    if (state.activeAudioUrl) {
      URL.revokeObjectURL(state.activeAudioUrl);
      state.activeAudioUrl = null;
    }
    if ("speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch (_) {}
    }
  }

  function playAssistantAudio(text, lang, audioB64) {
    stopPlayback();

    if (audioB64) {
      try {
        const bytes = base64ToUint8Array(audioB64);
        const blob = new Blob([bytes], { type: "audio/mpeg" });
        const url = URL.createObjectURL(blob);
        const audio = new Audio(url);
        state.activeAudio = audio;
        state.activeAudioUrl = url;

        const cleanup = () => {
          if (state.activeAudio === audio) {
            state.activeAudio = null;
          }
          if (state.activeAudioUrl === url) {
            URL.revokeObjectURL(url);
            state.activeAudioUrl = null;
          }
        };

        audio.addEventListener("ended", cleanup);
        audio.addEventListener("error", cleanup);
        const playPromise = audio.play();
        if (playPromise && typeof playPromise.catch === "function") {
          playPromise.catch(() => {
            // Autoplay blocked; user can tap "Listen / सुनें" on the bubble
            cleanup();
          });
        }
        return;
      } catch (_) {
        // Fall through to speechSynthesis
      }
    }

    if (!text || !("speechSynthesis" in window)) return;
    try {
      const targetLang = lang === "en" ? "en-IN" : "hi-IN";
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = targetLang;
      const voices = state.voices.length ? state.voices : window.speechSynthesis.getVoices();
      const exactVoice = voices.find((v) => v.lang && v.lang.toLowerCase() === targetLang.toLowerCase());
      const prefix = lang === "en" ? "en" : "hi";
      const fallbackVoice = voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(prefix));
      if (exactVoice || fallbackVoice) {
        utter.voice = exactVoice || fallbackVoice;
      }
      window.speechSynthesis.speak(utter);
    } catch (_) {}
  }

  // --- Voice Input (MediaRecorder when Sarvam is on; Web Speech API when off) ---
  function toggleMic() {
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
    stopPlayback();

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
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
      showToast("Microphone recording not supported in this browser — please type below.");
      return;
    }

    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (_) {
      showToast("Microphone permission denied / माइक की अनुमति नहीं मिली");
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
      showToast("Unable to start microphone recorder.");
      return;
    }

    state.mediaRecorder = recorder;
    const actualMime = recorder.mimeType || mime || "audio/webm";

    recorder.addEventListener("dataavailable", (e) => {
      if (e.data && e.data.size > 0) {
        state.audioChunks.push(e.data);
      }
    });

    recorder.addEventListener("stop", async () => {
      cleanupMediaResources();
      const chunks = state.audioChunks;
      state.audioChunks = [];
      if (!chunks.length) return;
      const blob = new Blob(chunks, { type: actualMime });
      if (blob.size < 256) return;
      try {
        const b64 = await blobToBase64(blob);
        wsSend({ type: "audio", b64, mime: actualMime });
      } catch (_) {
        showToast("Could not process audio recording.");
      }
    });

    recorder.start(250);
    setRecordingUI(true, "बोलें, सुन रहे हैं... / Recording...");

    // 30s hard cap
    state.recCapTimerId = setTimeout(() => {
      if (state.recording) stopRecording();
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
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      showToast("Voice recognition not supported here — please type below.");
      return;
    }

    const rec = new SR();
    rec.lang = state.lang === "en" ? "en-IN" : "hi-IN";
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
        if (state.recording) stopRecording();
      }, 6000);
    };

    rec.addEventListener("result", (event) => {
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
      const preview = `${state.speechFinalText} ${state.speechInterimText}`.trim();
      if (preview) {
        el.recStatusText.textContent = preview;
      }
    });

    rec.addEventListener("error", (e) => {
      if (silenceTimer) clearTimeout(silenceTimer);
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        showToast("Microphone permission denied / माइक की अनुमति नहीं मिली");
      } else if (e.error !== "aborted" && e.error !== "no-speech") {
        showToast("Voice recognition error — please try again or type.");
      }
      finalizeWebSpeech();
    });

    rec.addEventListener("end", () => {
      if (silenceTimer) clearTimeout(silenceTimer);
      finalizeWebSpeech();
    });

    try {
      rec.start();
      setRecordingUI(true, "बोलें... / Listening (Web Speech)...");
      resetSilence();
      state.recCapTimerId = setTimeout(() => {
        if (state.recording) stopRecording();
      }, 30000);
    } catch (_) {
      state.speechRec = null;
      setRecordingUI(false);
      showToast("Could not start voice recognition.");
    }
  }

  function finalizeWebSpeech() {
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
    if (spoken) {
      sendUserText(spoken);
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
        finalizeWebSpeech();
      }
    }
  }

  // --- Text Sending ---
  function sendUserText(rawText) {
    const text = (rawText || "").trim();
    if (!text) return;
    if (!wsSend({ type: "user_text", text })) return;
    state.pendingUserBubble = appendOwnerBubble(text);
  }

  function handleSendClick() {
    const val = el.textInput.value;
    if (!val.trim()) return;
    el.textInput.value = "";
    sendUserText(val);
  }

  // --- Camera / Document OCR ---
  function handleCameraClick() {
    if (!state.config.sarvam) {
      showToast("Sarvam key not set — document photo OCR is unavailable / Sarvam कुंजी सेट नहीं है");
      return;
    }
    el.fileCamera.value = "";
    el.fileCamera.click();
  }

  function handleFileSelected(e) {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    state.pendingDocFile = file;
    el.docFileName.textContent = file.name || "Selected photo";
    el.docSheet.hidden = false;
  }

  function closeDocSheet() {
    el.docSheet.hidden = true;
    state.pendingDocFile = null;
    el.fileCamera.value = "";
  }

  async function submitDocument(kind) {
    const file = state.pendingDocFile;
    closeDocSheet();
    if (!file) return;

    try {
      const { b64, mime } = await prepareImagePayload(file);
      wsSend({ type: "document", kind, b64, mime });
      appendSystemNote(`Sent ${kind.toUpperCase()} photo for reading / फ़ोटो भेजी गई`);
    } catch (_) {
      showToast("Failed to read photo / फ़ोटो पढ़ने में समस्या हुई");
    }
  }

  async function prepareImagePayload(file) {
    const defaultMime = file.type || "image/jpeg";
    if (file.size <= 1400000) {
      const b64 = await blobToBase64(file);
      return { b64, mime: defaultMime };
    }

    // Downscale large camera photos so WS payload stays fast and within limits
    try {
      const img = await loadImageFromFile(file);
      const maxDim = 1600;
      const scale = Math.min(1, maxDim / Math.max(img.width, img.height));
      const w = Math.max(1, Math.round(img.width * scale));
      const h = Math.max(1, Math.round(img.height * scale));
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0, w, h);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
      if (blob) {
        const b64 = await blobToBase64(blob);
        return { b64, mime: "image/jpeg" };
      }
    } catch (_) {
      // Fallback to raw file
    }

    const b64 = await blobToBase64(file);
    return { b64, mime: defaultMime };
  }

  function loadImageFromFile(file) {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => {
        URL.revokeObjectURL(url);
        resolve(img);
      };
      img.onerror = (err) => {
        URL.revokeObjectURL(url);
        reject(err);
      };
      img.src = url;
    });
  }

  // --- Secure Keypad Sheet ---
  function openSecureSheet(kind, promptText) {
    const meta = SECURE_META[kind];
    if (!meta) return;

    state.currentSecureKind = kind;
    el.secureTitle.textContent = meta.title;
    el.securePrompt.textContent = promptText || meta.hint;
    el.secureHint.textContent = meta.hint;

    el.secureInput.value = "";
    el.secureInput.placeholder = meta.placeholder;
    el.secureInput.maxLength = meta.maxLength;
    el.secureInput.inputMode = meta.inputMode;
    el.secureInput.classList.toggle("uppercase", meta.uppercase);
    if (meta.inputMode === "numeric") {
      el.secureInput.setAttribute("pattern", "[0-9]*");
    } else {
      el.secureInput.removeAttribute("pattern");
    }

    el.secureError.hidden = true;
    el.secureError.textContent = "";
    el.secureSheet.hidden = false;

    setTimeout(() => {
      el.secureInput.focus();
    }, 50);
  }

  function closeSecureSheet() {
    el.secureSheet.hidden = true;
    el.secureInput.value = "";
    el.secureError.hidden = true;
    el.secureError.textContent = "";
    state.currentSecureKind = null;
  }

  function handleSecureSubmit(e) {
    e.preventDefault();
    const kind = state.currentSecureKind;
    const meta = SECURE_META[kind];
    if (!meta) return;

    let val = el.secureInput.value.replace(/\s+/g, "");
    if (meta.uppercase) {
      val = val.toUpperCase();
    }

    if (!meta.regex.test(val)) {
      el.secureError.textContent = meta.err;
      el.secureError.hidden = false;
      el.secureInput.focus();
      return;
    }

    // Never log secure values
    const sent = wsSend({ type: "secure_value", kind, value: val });
    val = "";
    el.secureInput.value = "";
    if (sent) {
      closeSecureSheet();
    }
  }

  // --- Reset ---
  function handleReset() {
    stopPlayback();
    if (state.recording) stopRecording();
    closeSecureSheet();
    closeDocSheet();

    resetFieldState();
    renderProgressCard();
    state.pendingUserBubble = null;
    setThinking(false);

    // Clear chat messages except welcome card
    Array.from(el.transcript.children).forEach((child) => {
      if (child !== el.welcomeCard) {
        child.remove();
      }
    });
    el.welcomeCard.hidden = false;
    el.aiViewText.textContent = "No message sent to the AI yet. Aadhaar, PAN, and bank account numbers are always redacted before the AI sees anything.";
    el.portalBadge.hidden = true;

    postToPortal({ type: "reset" });
    wsSend({ type: "reset" });
    switchTab("chat");
  }

  // --- Helpers ---
  function blobToBase64(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = typeof reader.result === "string" ? reader.result : "";
        const commaIdx = result.indexOf(",");
        resolve(commaIdx >= 0 ? result.slice(commaIdx + 1) : result);
      };
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(blob);
    });
  }

  function base64ToUint8Array(b64) {
    const bin = atob(b64);
    const len = bin.length;
    const bytes = new Uint8Array(len);
    for (let i = 0; i < len; i += 1) {
      bytes[i] = bin.charCodeAt(i);
    }
    return bytes;
  }

  // --- Event Bindings ---
  function bindEvents() {
    el.btnLang.addEventListener("click", () => {
      setLang(state.lang === "hi" ? "en" : "hi", true);
    });

    el.btnDemo.addEventListener("click", () => {
      stopPlayback();
      state.pendingUserBubble = null;
      wsSend({ type: "demo" });
    });

    el.btnReset.addEventListener("click", handleReset);

    el.btnAiView.addEventListener("click", () => {
      const open = el.aiViewPanel.hidden;
      el.aiViewPanel.hidden = !open;
      el.btnAiView.setAttribute("aria-expanded", String(open));
    });

    el.btnAiViewClose.addEventListener("click", () => {
      el.aiViewPanel.hidden = true;
      el.btnAiView.setAttribute("aria-expanded", "false");
    });

    el.tabChat.addEventListener("click", () => switchTab("chat"));
    el.tabPortal.addEventListener("click", () => switchTab("portal"));

    el.btnProgressToggle.addEventListener("click", () => {
      const expanded = el.btnProgressToggle.getAttribute("aria-expanded") === "true";
      el.btnProgressToggle.setAttribute("aria-expanded", String(!expanded));
      el.progressBody.hidden = expanded;
    });

    el.btnMic.addEventListener("click", toggleMic);
    el.btnSend.addEventListener("click", handleSendClick);
    el.textInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        handleSendClick();
      }
    });

    el.btnCamera.addEventListener("click", handleCameraClick);
    el.fileCamera.addEventListener("change", handleFileSelected);

    el.btnDocCancel.addEventListener("click", closeDocSheet);
    el.docSheet.addEventListener("click", (e) => {
      if (e.target === el.docSheet) closeDocSheet();
    });
    el.docSheet.querySelectorAll(".doc-kind-btn").forEach((btn) => {
      btn.addEventListener("click", () => submitDocument(btn.dataset.kind));
    });

    el.secureForm.addEventListener("submit", handleSecureSubmit);
    el.secureInput.addEventListener("input", () => {
      if (state.currentSecureKind === "pan") {
        el.secureInput.value = el.secureInput.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
      } else {
        el.secureInput.value = el.secureInput.value.replace(/\D/g, "");
      }
      el.secureError.hidden = true;
    });
    el.btnSecureCancel.addEventListener("click", closeSecureSheet);
    el.secureSheet.addEventListener("click", (e) => {
      if (e.target === el.secureSheet) closeSecureSheet();
    });

    el.portalFrame.addEventListener("load", () => {
      state.portalReady = true;
      flushPortalQueue();
    });
    window.addEventListener("message", handlePortalMessage);
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (!el.secureSheet.hidden) closeSecureSheet();
        if (!el.docSheet.hidden) closeDocSheet();
      }
    });

    // Helper for console testing without a backend
    window.udyamTest = {
      emit: (msg) => handleServerMessage(msg)
    };
  }

  init();
})();
