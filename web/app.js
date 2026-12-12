/* The socket and server message dispatch, then the wiring and startup for the page. */

/* Socket, reconnect, config, language, and server message dispatch. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  let nextTurnId = 0;
  const finals = new Map(); // reply id -> final text, kept until its audio_end

  // The hosted access code arrives in the page fragment (/#code=...). index.html already captured and
  // stripped it at parse time; this also handles a fragment that reaches app.js unstripped. Either way it
  // lives only in this closure (reconnects reuse it), never in storage and never in a URL we build.
  let accessCode = "";
  (function captureAccessCode() {
    try {
      if (typeof window.UdyamAccessCode === "string" && window.UdyamAccessCode) {
        accessCode = window.UdyamAccessCode;
      } else {
        const hashParams = new URLSearchParams(window.location.hash.slice(1));
        const searchParams = new URLSearchParams(window.location.search);
        if (hashParams.has("code") || searchParams.has("code")) {
          // Fragment wins; a legacy ?code= page link is the fallback (its code was in the first HTTP request).
          accessCode = hashParams.get("code") || searchParams.get("code") || "";
          hashParams.delete("code");
          searchParams.delete("code");
          const search = searchParams.toString();
          const rest = hashParams.toString();
          window.history.replaceState(window.history.state, "", window.location.pathname + (search ? `?${search}` : "") + (rest ? `#${rest}` : ""));
        }
      }
    } catch (_) { /* No readable fragment: the socket answers 4401 as before. */ }
    try { delete window.UdyamAccessCode; } catch (_) { /* The closure copy above is the only one kept. */ }
  })();

  // Offered (never selected back) as one subprotocol token: udyam-auth.<base64url of the UTF-8 bytes>.
  // Base64 is not encryption and the header is readable on the wire, so hosted use needs TLS/WSS; it only
  // keeps the code out of the WebSocket URL. Padding is dropped ("=" is not a subprotocol token character).
  function accessSubprotocol() {
    if (!accessCode) return null;
    try {
      let bin = "";
      new TextEncoder().encode(accessCode).forEach((b) => { bin += String.fromCharCode(b); });
      const encoded = btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
      return encoded ? `udyam-auth.${encoded}` : null;
    } catch (_) {
      return null;
    }
  }

  function nextId() {
    nextTurnId += 1;
    return String(nextTurnId);
  }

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
      live: cfg.live === true,
      model: cfg.model || ""
    };
    el.llmBanner.hidden = state.config.llm;
    // The official site is connected: Demo's made-up details must not be typed into it, so there is no Demo.
    [el.btnDemo, document.getElementById("btn-demo-hero")].forEach((b) => { if (b) b.hidden = cfg.official === true || cfg.demo === false; });
    if (U.live) U.live.configured();
  }

  function setLang(lang, sendToServer) {
    const normalized = U.i18n.normalize(lang);
    state.lang = normalized;
    el.langLabel.textContent = U.i18n.langName(normalized);
    const alt = el.btnLang.querySelector(".lang-alt");
    if (alt) {
      alt.textContent = normalized === "en" ? "/ हिं" : "/ EN";
    }
    U.ui.applyLang(normalized);
    if (U.progress) U.progress.updateProgressSummary();
    if (sendToServer && state.ws && state.ws.readyState === WebSocket.OPEN) {
      wsSend({ type: "set_lang", lang: normalized });
    }
  }

  function showPortalClosed(closed) {
    document.getElementById("portal-closed").hidden = !closed;
    document.getElementById("btn-portal-reopen").disabled = false;
  }

  function setDestination(target, statusKey, hostname) {
    state.portalTarget = target;
    el.paneChat.inert = el.panePortal.inert = !target;
    const notice = document.getElementById("portal-destination");
    notice.hidden = !statusKey && target !== "official";
    if (statusKey) {
      notice.dataset.i18n = statusKey;
      notice.textContent = U.tr(statusKey);
    } else {
      delete notice.dataset.i18n;
      notice.textContent = target === "official" ? hostname : "";
    }
  }

  function getWsUrl() {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    // Only the non-secret audio choice rides in the query; the access code (if any) goes in the handshake
    // subprotocol instead (see accessSubprotocol), so it never appears in a WebSocket URL.
    const query = U.audioQueue.opus ? "?audio=opus" : ""; // Smaller replies when this browser decodes Opus.
    return `${proto}//${window.location.host}/ws${query}`;
  }

  function getWsProtocols() {
    const protocols = [];
    const credential = accessSubprotocol();
    if (credential) protocols.push(credential);
    protocols.push("udyam1"); // The fixed benign token the server selects; its presence is not a credential.
    return protocols;
  }

  function setConnStatus(status) {
    el.connBadge.classList.remove("conn-open", "conn-connecting", "conn-closed");
    if (status === "open") {
      el.connBadge.classList.add("conn-open");
      el.connLabel.dataset.i18n = "connLive";
      el.connLabel.textContent = U.tr("connLive");
    } else if (status === "closed") {
      el.connBadge.classList.add("conn-closed");
      el.connLabel.dataset.i18n = "connReconnecting";
      el.connLabel.textContent = U.tr("connReconnecting");
    } else {
      el.connBadge.classList.add("conn-connecting");
      el.connLabel.dataset.i18n = "connConnecting";
      el.connLabel.textContent = U.tr("connConnecting");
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
      ws = new WebSocket(getWsUrl(), getWsProtocols());
      ws.binaryType = "arraybuffer"; // Browser-portal frames; everything else is JSON text.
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
      wsSend({ type: "set_lang", lang: state.lang });
      if (state.hasConnectedOnce) restartedSession();
      state.hasConnectedOnce = true;
    });

    ws.addEventListener("message", (event) => {
      if (state.ws !== ws) return;
      if (typeof event.data !== "string") {
        if (U.portalView) U.portalView.frame(event.data);
        return;
      }
      try {
        const msg = JSON.parse(event.data);
        handleServerMessage(msg);
      } catch (_) {
        // Ignore malformed server payload
      }
    });

    ws.addEventListener("close", (event) => {
      if (state.ws !== ws) return;
      state.wsConnected = false;
      setDestination(null, "connReconnecting");
      U.messages.setThinking(false);
      setConnStatus("closed");
      if (event.code === 4401) return; // Wrong or missing access code: retrying won't help.
      scheduleReconnect();
    });

    ws.addEventListener("error", () => {
      if (state.ws !== ws) return;
      setConnStatus("closed");
    });
  }

  // A reconnect is a fresh server session: drop what the browser kept from the old one.
  function restartedSession() {
    U.session.clearSessionState();
    U.session.clearTranscript();
    U.portal.switchTab("chat");
    U.messages.appendSystemNote(U.tr("sessionRestarted"));
    el.llmBanner.hidden = state.config.llm;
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

  // Demo's effects (hands-free paused, banner hidden) wait for the server's demo_state, so a tap while
  // disconnected, or a request the server refuses, leaves nothing behind. The Demo buttons stay disabled until
  // the first hello.
  function startDemo() {
    wsSend({ type: "demo" });
  }

  function wsSend(payload) {
    if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
      U.showToast("Not connected yet — retrying... / कनेक्शन हो रहा है...");
      return false;
    }
    state.ws.send(JSON.stringify(payload));
    return true;
  }

  function handleServerMessage(msg) {
    if (!msg || typeof msg !== "object") return;

    switch (msg.type) {
      case "hello":
        setDestination(msg.config?.official ? null : "practice", msg.config?.official ? "connConnecting" : null);
        if (msg.config?.portal === "iframe") U.portalView.setMode("iframe");
        if (msg.config) applyConfig(msg.config);
        if (state.portalTarget) U.live.resume();
        // Demo works from the server's first hello on (hidden instead when the official site is connected).
        [el.btnDemo, document.getElementById("btn-demo-hero")].forEach((b) => { if (b) b.disabled = false; });
        break;

      case "assistant_start":
        U.messages.setThinking(false);
        U.audioQueue.begin(msg.id);
        U.messages.startStream(msg.id, msg.lang || state.lang);
        break;

      case "assistant_delta":
        U.messages.appendDelta(msg.id, msg.text || "");
        break;

      case "document_read":
        U.docs.doneReading(msg.id);
        break;

      case "assistant": {
        // The reply's language picks its voice only; the screen stays in the language the owner picked.
        U.messages.setThinking(false);
        const text = msg.text || "";
        const lang = msg.lang || state.lang;
        if (U.i18n.isSupported(msg.lang)) state.talkLang = msg.lang;
        if (!U.messages.finishStream(msg.id, text)) {
          U.messages.appendAssistantBubble(text, lang, msg.audio_b64 || null, msg.id);
        }
        // A Demo line: tell the server when it has been spoken, so the script keeps pace with the voice.
        const ack = msg.ack === true && msg.id ? () => wsSend({ type: "demo_spoken", id: msg.id }) : null;
        if (msg.audio === "stream") {
          finals.set(msg.id, { text, lang });
        } else if (state.audioEnabled) {
          window.Udyam.speech.enqueue(text, lang, msg.audio_b64 || null, ack);
        } else if (ack) {
          setTimeout(ack, Math.max(1300, (text.length / 13.5) * 1000));
        }
        break;
      }

      case "demo_state": {
        if (!state.demo) {  // The server started the Demo: mic off before the script speaks.
          U.live.pauseForDemo();
          el.llmBanner.hidden = true;
        }
        // Paused (someone cut in) or waiting on a box the AI opened: ▶ carries the script on.
        const btn = document.getElementById("btn-demo-continue");
        if (btn) btn.hidden = !(state.demo && (msg.state === "paused" || msg.state === "waiting"));
        break;
      }

      case "audio_chunk":
        U.messages.addBubbleAudio(msg.id, msg.b64);
        if (state.audioEnabled) U.audioQueue.push(msg.id, msg.seq, msg.b64);
        break;

      case "audio_end": {
        // No audio arrived (TTS failed or no Web Audio): the browser voice reads the text instead.
        const final = finals.get(msg.id);
        finals.delete(msg.id);
        U.audioQueue.end(msg.id).then((played) => {
          if (!played && final && state.audioEnabled && !U.audioQueue.isMuted(msg.id)) {
            window.Udyam.speech.enqueue(final.text, final.lang, null);
          }
        });
        break;
      }

      case "transcript":
        window.Udyam.chat.transcript(msg.text || "", msg.id);
        break;

      case "readback":
        U.readback.append(msg);
        break;

      case "live_state":
        U.live.onState(msg);
        break;

      case "live_speech":
        U.live.onSpeech(msg.on);
        break;

      case "live_partial":
        U.live.onPartial(msg);
        break;

      case "input_box":
        U.choices.show(msg);
        break;

      case "input_closed":
        U.choices.close(msg.id);
        break;

      case "input_error":
        U.choices.refused(msg.id);
        break;

      case "demo_tap_input":
        U.choices.demoTap(msg.id, msg.value);
        break;

      case "readback_confirmed":
        if (U.readback) U.readback.confirm(msg.id);
        break;

      case "demo_tap_readback":
        if (U.readback && U.readback.tap) U.readback.tap(msg.id);
        break;

      case "readback_cancelled":
        if (U.readback) U.readback.cancel(msg.id);
        break;

      case "ai_view":
        U.aiView.setText(msg.text || "");
        break;

      case "field":
        U.progress.updateFieldUI(msg.name, msg.status, msg.display);
        // Demo mode fills vault fields itself; close/lock the button once that field is confirmed.
        if (msg.status === "confirmed") {
          U.secure.markOfferedAnswered(msg.name);
          if (state.currentSecureKind === msg.name) U.secure.closeSecureSheet();
        }
        break;

      case "secure_box":
        U.secure.offer(msg.kind, msg.prompt);
        break;

      case "portal_fill":
        U.portal.postToPortal({ type: "fill", name: msg.name, value: msg.value, revision: msg.revision });
        U.portal.markPortalUpdated();
        break;

      case "portal_action":
        // Demo is per action: only the server's scripted Demo marks it, never remembered.
        const demo = msg.action === "generate_otp" && msg.demo === true;
        // The owner types the OTP on the portal; chat comes back in front once it is verified.
        if (msg.action === "generate_otp") state.awaitingOtp = true;
        U.portal.postToPortal({ type: "action", action: msg.action, demo });
        U.portal.markPortalUpdated();
        break;

      case "portal_mode":
        if (msg.target === "official" && !msg.hostname) {
          setDestination(null, "connConnecting");
          break;
        }
        U.portalView.setMode(msg.mode, msg.target, msg.window === true, msg.hostname);
        showPortalClosed(false);
        // Sent again when the official page comes back to its host after leaving it, or on a reopened page:
        // acknowledge it again.
        const first = state.portalTarget === null;
        const target = msg.target === "official" ? "official" : "practice";
        setDestination(target, target === "practice" ? "practicePortalAria" : null, msg.hostname);
        wsSend({ type: "portal_ready", target, hostname: msg.hostname });
        if (first) {
          U.live.configured();
          U.live.resume();
        }
        break;

      case "portal_closed":
        state.awaitingOtp = false;
        U.secure.closeOtpSheet();
        U.portal.switchTab("chat");  // The portal pane covers the screen; the reopen bar is above the chat.
        showPortalClosed(true);
        break;

      case "portal_relay":
        if (state.portalMode === "browser") U.portal.relay(msg.data);
        break;

      case "show_tab":
        if (state.awaitingOtp && msg.tab !== "portal") break;
        U.portal.switchTab(msg.tab === "portal" ? "portal" : "chat");
        break;

      case "thinking":
        U.messages.setThinking(Boolean(msg.on));
        break;

      case "error":
        U.messages.setThinking(false);
        // A reply cut short by the error keeps what streamed, without the typing cursor.
        U.el.transcript.querySelectorAll(".msg-row.is-streaming").forEach((row) => row.classList.remove("is-streaming"));
        U.docs.failedReading(msg.id);
        window.Udyam.chat.dropPlaceholder(msg.id);
        U.messages.appendErrorBubble(msg.message || "Something went wrong");
        break;

      default:
        break;
    }
  }

  // While the Demo runs, say when reply audio starts and stops: an answer to someone who cut in is followed by
  // a few seconds of quiet before the script carries on.
  let demoPlaying = false;
  setInterval(() => {
    if (!state.demo) {
      demoPlaying = false;
      return;
    }
    const on = U.audioQueue.isSpeaking() || window.Udyam.speech.isBusy();
    if (on !== demoPlaying) {
      demoPlaying = on;
      wsSend({ type: "demo_audio", playing: on });
    }
  }, 250);

  U.ws = { connectWebSocket, send: wsSend, emit: handleServerMessage, nextId, startDemo };
  U.config = { fetchConfig, setLang };
})();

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
    U.choices.reset();
    U.docs.cancelPending();

    U.progress.resetFieldState();
    U.progress.renderProgressCard();
    state.awaitingOtp = false;
    state.talkLang = null;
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
    clearSessionState();
    clearTranscript();
    el.llmBanner.hidden = state.config.llm;

    U.ws.send({ type: "reset" });
    // The server starts a fresh session; keep the language picked on the start screen.
    U.ws.send({ type: "set_lang", lang: state.lang });
    state.demo = false;
    document.getElementById("btn-demo-continue").hidden = true;
    U.live.configured();
    U.live.resume();
    U.portal.switchTab("chat");
  }

  function bindEvents() {
    el.btnLang.addEventListener("click", () => {
      U.picker.open(state.lang);
    });

    el.btnDemo.addEventListener("click", () => {
      window.Udyam.speech.stop();
      window.Udyam.chat.discard();
      U.ws.startDemo();
    });

    el.btnReset.addEventListener("click", handleReset);

    document.getElementById("btn-portal-reopen").addEventListener("click", (event) => {
      if (U.ws.send({ type: "portal_reopen" })) event.currentTarget.disabled = true;
    });

    document.getElementById("btn-demo-continue").addEventListener("click", (event) => {
      event.currentTarget.hidden = true;
      U.audioQueue.unlock();
      U.ws.send({ type: "demo_resume" });
    });

    el.btnAiView.addEventListener("click", U.aiView.toggle);
    el.btnAiViewClose.addEventListener("click", U.aiView.close);

    el.tabChat.addEventListener("click", () => U.portal.switchTab("chat"));
    el.tabPortal.addEventListener("click", () => U.portal.switchTab("portal"));

    el.btnProgressToggle.addEventListener("click", () => {
      const expanded = el.btnProgressToggle.getAttribute("aria-expanded") === "true";
      el.btnProgressToggle.setAttribute("aria-expanded", String(!expanded));
      el.progressBody.hidden = expanded;
    });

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
    el.secureInput.addEventListener("input", U.secure.onSecureInput);
    el.btnSecureCancel.addEventListener("click", U.secure.closeSecureSheet);
    el.secureSheet.addEventListener("click", (e) => {
      if (e.target === el.secureSheet) U.secure.closeSecureSheet();
    });

    U.portal.bindFrame();
    window.addEventListener("message", U.portal.onPortalMessage);
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (!el.secureSheet.hidden) U.secure.closeSecureSheet();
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
  }

  init();
})();
