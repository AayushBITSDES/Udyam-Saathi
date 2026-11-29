/* Shared session state, DOM refs, and helpers used by the other scripts. */
(function () {
  "use strict";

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
    demo: false,
    awaitingDemoOtp: false,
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
    toastTimerId: null
  };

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

  window.Udyam = window.Udyam || {};
  window.Udyam.state = state;
  window.Udyam.el = el;
  window.Udyam.showToast = showToast;
  window.Udyam.blobToBase64 = blobToBase64;
})();
