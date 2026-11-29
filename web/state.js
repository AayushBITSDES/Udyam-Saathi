/* Shared session state, DOM refs, and helpers used by the other scripts. */
(function () {
  "use strict";

  const state = {
    lang: "en",
    audioEnabled: true,
    config: { llm: true, sarvam: true, model: "" },
    activeTab: "chat",
    ws: null,
    wsConnected: false,
    hasConnectedOnce: false,
    reconnectAttempt: 0,
    reconnectTimer: null,
    fields: {},
    awaitingDemoOtp: false,
    portalReady: false,
    portalQueue: [],
    portalMode: "iframe", // "browser" when the server runs the portal page (PORTAL_MODE=browser)
    currentSecureKind: null,
    pendingDocFile: null,
    docPreset: null, // "passbook" when the IFSC buttons asked for the photo
    inputBox: null, // the input_box under the last reply, until answered or closed
    currentInput: null, // the input_box shown in the sheet
    demo: false, // the scripted Demo is running (no hands-free listening)
    recording: false,
    recStartAt: 0,
    recTimerId: null,
    recCapTimerId: null,
    toastTimerId: null
  };

  const el = {
    phone: document.getElementById("phone"),
    connBadge: document.getElementById("conn-badge"),
    connLabel: document.getElementById("conn-label"),
    langGrid: document.getElementById("lang-grid"),
    btnLangProceed: document.getElementById("btn-lang-proceed"),
    btnReset: document.getElementById("btn-reset"),
    btnLang: document.getElementById("btn-lang"),
    langLabel: document.getElementById("lang-label"),
    btnUploadDoc: document.getElementById("btn-upload-doc"),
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
    progressCard: document.getElementById("progress-card"),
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
    btnAudio: document.getElementById("btn-audio"),
    audioSide: document.getElementById("audio-side"),
    btnVoiceBack: document.getElementById("btn-voice-back"),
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
    secureInputBox: document.getElementById("secure-input-box"),
    secureInput: document.getElementById("secure-input"),
    securePrefix: document.getElementById("secure-prefix"),
    secureDivider: document.getElementById("secure-divider"),
    secureOtpIntro: document.getElementById("secure-otp-intro"),
    secureOtpTarget: document.getElementById("secure-otp-target"),
    secureOtpWrap: document.getElementById("secure-otp-wrap"),
    secureOtpBoxes: document.getElementById("secure-otp-boxes"),
    btnSecureResend: document.getElementById("btn-secure-resend"),
    secureHint: document.getElementById("secure-hint"),
    secureError: document.getElementById("secure-error"),
    btnSecureCancel: document.getElementById("btn-secure-cancel"),
    btnSecureSubmit: document.getElementById("btn-secure-submit")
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
