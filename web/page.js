/* Wires the page: buttons, sheets, and startup. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  // Drops everything the browser holds for the old server session. Used by New conversation and by reconnect.
  function clearSessionState() {
    window.Udyam.speech.stop();
    U.recorder.cancelRecording();
    el.textInput.value = "";
    U.ui.setMode("voice");
    U.secure.closeSecureSheet();
    if (U.review) U.review.close();
    U.choices.reset();
    U.docs.cancelPending();

    U.progress.resetFieldState();
    U.progress.renderProgressCard();
    if (U.review && U.review.reset) U.review.reset();
    if (U.reviewShots) U.reviewShots.reset();
    if (el.stepBar) el.stepBar.hidden = true;
    if (U.live && U.live.setHintOverride) U.live.setHintOverride("");
    state.awaitingOtp = false;
    state.otpVerified = false;
    state.talkLang = null;
    state.demo = false;  // A fresh session is never in Demo mode: no stale flag, no ▶ Continue, mic back to normal.
    document.getElementById("btn-demo-continue").hidden = true;
    window.Udyam.chat.discard();
    U.messages.setThinking(false);
    el.portalBadge.hidden = true;
    U.portal.resetPortal();
  }

  // Empties the chat (all but the welcome card) and the "What the AI sees" panel.
  function clearTranscript() {
    Array.from(el.transcript.children).forEach((child) => {
      if (child !== el.welcomeCard) child.remove();
    });
    el.welcomeCard.hidden = false;
    U.aiView.reset();
  }

  U.session = { clearSessionState, clearTranscript };

  function handleReset() {
    state.resetPending = true; // Until the server says it reset too, a reconnect must not resume the old one.
    clearSessionState();
    clearTranscript();
    el.llmBanner.hidden = state.config.llm;

    // Not yet back in a conversation (no socket, or no hello on it yet): nothing is sent. The phone comes back
    // to a new conversation instead (see resetPending in app.js).
    if (state.wsJoined) {
      U.ws.send({ type: "reset" });
      // The server starts a fresh session; keep the language picked on the start screen.
      U.ws.send({ type: "set_lang", lang: state.lang });
    }
    U.live.configured();
    U.live.resume();
    U.portal.switchTab("chat");
  }

  function bindEvents() {
    el.btnLang.addEventListener("click", () => {
      U.picker.open(state.lang);
    });

    el.btnDemo.addEventListener("click", U.ws.startDemo);

    el.btnReset.addEventListener("click", handleReset);

    document.getElementById("btn-portal-reopen").addEventListener("click", (event) => {
      if (U.ws.send({ type: "portal_reopen" })) {
        event.currentTarget.disabled = true;
        if (U.portalView) U.portalView.closeFrame(); // The old form is going away; nothing of it stays tappable.
      }
    });

    document.getElementById("btn-demo-continue").addEventListener("click", (event) => {
      event.currentTarget.hidden = true;
      U.audioQueue.unlock();
      if (U.livePlayer) U.livePlayer.unlock();
      U.ws.send({ type: "demo_resume" });
    });

    el.btnAiView.addEventListener("click", U.aiView.toggle);
    el.btnAiViewClose.addEventListener("click", U.aiView.close);

    el.tabChat.addEventListener("click", () => U.portal.switchTab("chat"));
    el.tabPortal.addEventListener("click", () => U.portal.switchTab("portal"));

    if (el.stepBar) el.stepBar.addEventListener("click", () => U.review && U.review.open());
    if (el.btnReviewBack) el.btnReviewBack.addEventListener("click", () => U.review && U.review.close());
    if (el.btnReviewWordmark) el.btnReviewWordmark.addEventListener("click", () => U.review && U.review.close());
    if (el.btnReviewPortal) {
      el.btnReviewPortal.addEventListener("click", () => {
        if (U.review && U.review.goToSubmit) U.review.goToSubmit();
        else {
          if (U.review) U.review.close();
          U.portal.switchTab("portal");
        }
      });
    }

    el.btnMic.addEventListener("click", () => {
      U.ui.setMode("voice");
      // Hands-free on: the mic pauses and resumes listening. Off: press to talk, as before.
      if (U.live.isOn()) U.live.toggleMute();
      else U.recorder.toggleMic();
    });
    el.btnSend.addEventListener("click", U.messages.handleSendClick);
    el.textInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        U.messages.handleSendClick();
      }
    });

    el.fileCamera.addEventListener("change", U.docs.handleFileSelected);


    el.secureForm.addEventListener("submit", U.secure.handleSecureSubmit);
    el.btnSecureSubmit.addEventListener("click", U.secure.handleOtpClick);
    el.secureInput.addEventListener("input", U.secure.onSecureInput);
    if (el.secureInputConfirm) el.secureInputConfirm.addEventListener("input", U.secure.onSecureConfirmInput);
    if (el.btnSecureToggle) el.btnSecureToggle.addEventListener("click", U.secure.toggleReveal);
    el.btnSecureCancel.addEventListener("click", U.secure.closeSecureSheet);
    el.secureSheet.addEventListener("click", (e) => {
      if (e.target === el.secureSheet) U.secure.closeSecureSheet();
    });

    U.portal.bindFrame();
    window.addEventListener("message", U.portal.onPortalMessage);
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (!el.secureSheet.hidden) U.secure.closeSecureSheet();
        else if (U.review && U.review.isOpen()) U.review.close();
      }
    });

    // Helper for console testing without a backend
    window.udyamTest = {
      emit: (msg) => U.ws.emit(msg)
    };
  }

  function init() {
    U.live.init();
    U.progress.resetFieldState();
    U.progress.renderProgressCard();
    U.picker.init();
    bindEvents();
    U.config.fetchConfig();
    // The Opus check takes a few milliseconds; connect after it so the server knows which audio to send.
    U.audioQueue.probeOpus().then(() => U.ws.connectWebSocket());
    // Leaving or reloading the page: say goodbye, so the server ends this conversation now rather than keeping
    // it for a phone that will not come back. A page kept for the back button keeps it, and comes back to it.
    window.addEventListener("pagehide", (event) => {
      if (event.persisted || !state.ws) return;
      const ws = state.ws;
      state.ws = null;
      if (state.reconnectTimer) clearTimeout(state.reconnectTimer);
      state.reconnectTimer = null;
      try {
        ws.close(1000);
      } catch (_) {
        // Already closing
      }
    });
    // Back from the back/forward cache: its socket may have been closed while the page was frozen.
    window.addEventListener("pageshow", (event) => {
      if (event.persisted && (!state.ws || state.ws.readyState > WebSocket.OPEN)) U.ws.connectWebSocket();
    });
  }

  init();
})();
