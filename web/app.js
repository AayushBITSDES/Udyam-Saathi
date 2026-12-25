/* The socket and server message dispatch. The wiring and startup for the page are in page.js. */

/* Socket, reconnect, config, language, and server message dispatch. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  let nextTurnId = 0;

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
      live_duplex: cfg.live_duplex === true,
      model: cfg.model || "",
      fallback: cfg.fallback || "",
      switches: cfg.switches === true
    };
    el.llmBanner.hidden = state.config.llm;
    // The official site is connected: Demo's made-up details must not be typed into it, so there is no Demo.
    [el.btnDemo, document.getElementById("btn-demo-hero")].forEach((b) => { if (b) b.hidden = cfg.official === true || cfg.demo === false; });
    if (U.switches) U.switches.render(); // Shown or hidden only: what is switched off belongs to the socket.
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
    } else if (sendToServer) {
      state.langUnsent = true; // Sent when the phone is back.
    }
  }

  function showPortalClosed(closed) {
    document.getElementById("portal-closed").hidden = !closed;
    document.getElementById("btn-portal-reopen").disabled = false;
  }

  function setDestination(target, statusKey, hostname) {
    state.portalTarget = target;
    U.modal.sync();  // Chat and form stay inert until the destination is known.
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

  // index.html stripped the link before loading resources. Keep the handshake offer in memory for
  // reconnects. Only the public protocol can be selected; base64url is encoding, not encryption.
  const authProtocols = (() => {
    const code = window.UdyamAccessCode;
    delete window.UdyamAccessCode;
    if (!code) return [];
    let bytes = "";
    for (const byte of new TextEncoder().encode(code)) bytes += String.fromCharCode(byte);
    const token = btoa(bytes).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    return [`udyam-auth.${token}`];
  })();

  // The resume token opens this conversation, private numbers included, so it is offered here like the access
  // code and never put in the URL, which proxies log.
  function wsProtocols(partnerToken) {
    const offers = [...authProtocols];
    if (partnerToken) offers.push(`udyam-partner.${partnerToken}`);
    if (state.resumeToken) offers.push(`udyam-resume.${state.resumeToken}`);
    return offers.length ? ["udyam1", ...offers] : [];
  }

  function getWsUrl() {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const params = new URLSearchParams();
    if (U.audioQueue.opus) params.set("audio", "opus"); // Smaller replies when this browser decodes Opus.
    if (state.resumeToken) {
      params.set("seen", String(state.seen));
      if (state.resetPending) params.set("fresh", "1"); // The old conversation ends; the screen already has.
    }
    const query = params.toString();
    return `${proto}//${window.location.host}/ws${query ? `?${query}` : ""}`;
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

  // In a partner's widget each new conversation needs a token from the page around it. Coming back to one after a
  // drop does not: the resume token is enough.
  let connectNumber = 0;
  let turnedAway = 0; // Times in a row that no token came, or the server refused the one that did.

  function connectWebSocket() {
    if (state.reconnectTimer) {
      clearTimeout(state.reconnectTimer);
      state.reconnectTimer = null;
    }
    setConnStatus("connecting");
    connectNumber += 1;
    if (!U.host.partner || state.resumeToken) {
      openSocket("");
      return;
    }
    const number = connectNumber;
    U.host.token().then((token) => {
      if (number !== connectNumber) return; // Another connection was started meanwhile.
      if (token) openSocket(token);
      else retryWithNewToken();
    });
  }

  function retryWithNewToken() {
    setConnStatus("closed");
    state.resumeToken = null; // That conversation is over, or the server would have taken the phone back.
    turnedAway += 1;
    if (turnedAway < 3) scheduleReconnect();
    else U.messages.appendSystemNote(U.tr("errGeneric"));
  }

  function openSocket(partnerToken) {
    let ws;
    try {
      ws = new WebSocket(getWsUrl(), wsProtocols(partnerToken));
      ws.binaryType = "arraybuffer"; // Browser-portal frames; everything else is JSON text.
    } catch (_) {
      scheduleReconnect();
      return;
    }

    state.ws = ws;
    let joined = false; // This socket's hello has come: from here on every message counts.
    let left = false; // This socket brought back a conversation the owner had reset: nothing from it is shown.

    ws.addEventListener("open", () => {
      if (state.ws !== ws) return;
      state.wsConnected = true;
      state.wsJoined = false;
      setConnStatus("open");
    });

    ws.addEventListener("message", (event) => {
      if (state.ws !== ws || left) return;
      if (typeof event.data !== "string") {
        if (U.portalView) U.portalView.frame(event.data);
        return;
      }
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch (_) {
        return; // Ignore malformed server payload
      }
      // In a widget there is no code for the owner to fix: the close that follows asks for a new token.
      if (U.host.partner && msg && msg.type === "error" && msg.message === U.strings.en.errAccess) return;
      const resumed = Boolean(msg && msg.type === "hello" && msg.resumed === true);
      if (resumed && state.resetPending) {
        // The owner pressed Reset before this socket's hello came (or before it had connected), so the server
        // brought back the conversation the screen cleared. End it and come back to a new one.
        left = true;
        ws.close(1000);
        return;
      }
      if (msg && msg.type === "hello") {
        joined = state.wsJoined = true;
        turnedAway = 0;
        if (!resumed) {
          // A new conversation: after a drop the old one was gone, so drop what the browser kept from it (unless
          // a Reset already did).
          state.seen = 0;
          if (state.hasConnectedOnce && !state.resetPending) restartedSession();
          state.resetPending = false;
        }
        state.resumeToken = typeof msg.resume === "string" ? msg.resume : null;
        state.hasConnectedOnce = true;
        // The form's recent fill answers go again to a resumed conversation: one given while the phone was away,
        // or lost on the dropped socket, still settles its field. The server ignores ids it already settled.
        if (resumed) fillAcks.forEach(wsSend);
        else fillAcks.length = 0;
        // So does the practice form's last OTP result (its identity revision, never the code): a verification
        // that finished while the phone was away would otherwise never count, and the form asks for no new OTP.
        if (resumed) Object.values(formResults).forEach(wsSend);
        else formResults = {};
        // A new conversation starts in the picked language. A resumed one keeps the language the owner moved it
        // to by speaking (sending the pick again would undo that), unless they picked one while away.
        if (!resumed || state.langUnsent) {
          state.langUnsent = false;
          wsSend({ type: "set_lang", lang: state.lang });
        }
      }
      // The server numbers every message but a resumed hello; the count says what to send again after a drop.
      if (joined && !resumed) state.seen += 1;
      try {
        handleServerMessage(msg);
      } catch (_) {
        // Ignore a payload this page cannot handle
      }
    });

    ws.addEventListener("close", (event) => {
      if (state.ws !== ws) return;
      state.wsConnected = state.wsJoined = false;
      if (U.portalView) U.portalView.closeFrame(); // The next socket may be a new session and a new form.
      setDestination(null, "connReconnecting");
      U.messages.setThinking(false);
      setConnStatus("closed");
      if (event.code === 4401) { // Wrong or missing access code: retrying won't help. A partner can send a new token.
        if (U.host.partner) retryWithNewToken();
        return;
      }
      scheduleReconnect();
    });

    ws.addEventListener("error", () => {
      if (state.ws !== ws) return;
      setConnStatus("closed");
    });
  }

  // The server no longer had the conversation (gone too long, or restarted): drop what the browser kept from it.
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

  // The server's error text in the owner's language: the err* key whose English matches it, else the text as sent.
  function errorText(message) {
    if (!message) return U.tr("errGeneric");
    const en = U.strings.en;
    const key = Object.keys(en).find((k) => k.startsWith("err") && en[k] === message);
    return key ? U.tr(key) : message;
  }

  // The form's answer to one fill: an id and ok, never the value. The server keeps that field unconfirmed
  // until an answer arrives, so the recent ones are kept to send again after a drop.
  const fillAcks = [];
  function sendFillAck(payload) {
    fillAcks.push(payload);
    if (fillAcks.length > 64) fillAcks.shift();
    if (state.wsJoined && state.ws && state.ws.readyState === WebSocket.OPEN) wsSend(payload);
  }

  // The practice form's last OTP result. The official one is only ever settled on its own page. The form shown
  // last is remembered here: the destination itself is cleared the moment the socket drops.
  // Also its last answer to a PAN validation ask (with the ask's id: the server settles each one once).
  let formResults = {};
  let onPractice = false;
  function sendFormResult(kind, payload) {
    if (onPractice) formResults[kind] = payload;
    else delete formResults[kind];
    if (state.wsJoined && state.ws && state.ws.readyState === WebSocket.OPEN) wsSend(payload);
  }

  function wsSend(payload) {
    if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
      U.showToast(U.tr("toastOffline"));
      return false;
    }
    state.ws.send(JSON.stringify(payload));
    return true;
  }

  function handleServerMessage(msg) {
    if (!msg || typeof msg !== "object") return;

    switch (msg.type) {
      case "hello":
        // Transport open is not acceptance: the server may still turn the socket away (4429 busy) after
        // accepting it, so only its hello proves this session landed and the backoff can start over.
        state.reconnectAttempt = 0;
        setDestination(msg.config?.official ? null : "practice", msg.config?.official ? "connConnecting" : null);
        onPractice = !msg.config?.official;
        if (msg.config?.portal === "iframe") U.portalView.setMode("iframe");
        // A new server session starts with nothing switched off; a resumed one keeps its switches.
        if (U.switches && msg.resumed !== true) U.switches.newSession();
        if (msg.config) applyConfig(msg.config);
        if (state.portalTarget) U.live.resume();
        // Demo works from the server's first hello on (hidden instead when the official site is connected).
        [el.btnDemo, document.getElementById("btn-demo-hero")].forEach((b) => { if (b) b.disabled = false; });
        break;

      case "reset_done":
        state.resetPending = false;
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
        if (msg.audio === "live") {
          // Duplex: the words arrive as live_out_audio (web/liveplayer.js); nothing to speak here.
        } else if (msg.audio === "stream") {
          // Each sentence arrives as its own clip, or as audio_fallback for the browser voice to read in place.
        } else if (state.audioEnabled) {
          window.Udyam.speech.enqueue(text, lang, msg.audio_b64 || null, ack);
        } else if (ack) {
          setTimeout(ack, Math.max(1300, (text.length / 13.5) * 1000));
        }
        break;
      }

      case "demo_state": {
        if (!state.demo) {  // The server accepted the Demo: leave the old chat and form behind, then start clean.
          U.session.clearSessionState();
          U.session.clearTranscript();
          U.live.pauseForDemo();
          el.llmBanner.hidden = true;
        }
        // Paused (someone cut in) or waiting on a box the AI opened: ▶ carries the script on.
        const btn = document.getElementById("btn-demo-continue");
        if (btn) btn.hidden = !(state.demo && (msg.state === "paused" || msg.state === "waiting"));
        break;
      }

      case "live_out_audio":
        if (state.audioEnabled) U.livePlayer.push(msg.id, msg.seq, msg.b64, msg.rate);
        break;

      case "live_out_clear":
        U.livePlayer.clear(msg.id);
        break;

      case "live_out_duck":
        U.livePlayer.duck(Boolean(msg.on));
        break;

      case "live_out_done":
        U.livePlayer.done(msg.id);
        break;

      case "audio_chunk":
      case "audio_fallback":
        if (state.audioEnabled) {
          U.audioQueue.push(msg.id, msg.seq, msg.b64, msg.text || "", msg.lang || state.lang);
        }
        break;

      case "audio_end":
        U.audioQueue.end(msg.id);
        break;

      case "transcript":
        U.chat.transcript(U.progress.displayValue(msg.input, msg.text || "", state.lang), msg.id);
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
        U.choices.refused(msg.id, msg.code);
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

      case "ai_stats":
        U.aiView.setStats(msg);
        break;

      case "test_switches":
        U.switches.onState(msg);
        break;

      case "privacy_receipt":
        U.receipt.show(msg);
        break;

      case "field":
        if (U.reviewShots) U.reviewShots.invalidate();
        U.progress.updateFieldUI(msg.name, msg.status, msg.display);
        U.review.update();  // Offers the review sheet once every required field is confirmed.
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
        if (U.reviewShots) U.reviewShots.invalidate();
        U.portal.postToPortal({ ...msg, type: "fill" });
        U.portal.markPortalUpdated();
        break;

      case "portal_action":
        if (msg.action === "review_form") {
          // Both browser drivers answer with review_images. Never forward a review request as a form action.
          if (state.portalMode === "browser") U.reviewShots?.begin(msg.request);
          else U.reviewShots?.manual("manual");
          break;
        }
        if (U.reviewShots) U.reviewShots.invalidate();
        // Demo is per action: only the server's scripted Demo marks it, never remembered.
        const demo = msg.action === "generate_otp" && msg.demo === true;
        // The secure OTP sheet opens once the form has actually requested the code.
        if (msg.action === "generate_otp") state.awaitingOtp = true;
        const action = { type: "action", action: msg.action, demo };
        if (msg.action === "add_other_plant" && msg.unit && typeof msg.unit === "object") action.unit = msg.unit;
        if (msg.action === "validate_pan" && typeof msg.attempt === "string") action.attempt = msg.attempt;
        U.portal.postToPortal(action);
        U.portal.markPortalUpdated();
        break;

      case "review_images":
        if (U.reviewShots) U.reviewShots.show(msg);
        break;

      case "portal_mode":
        if (U.reviewShots) U.reviewShots.invalidate();
        if (msg.target === "official" && !msg.hostname) {
          if (U.portalView) U.portalView.closeFrame(); // Off the form's origin: no form picture stands in.
          setDestination(null, "connConnecting");
          U.review.portalAvailable("official", false);
          break;
        }
        U.portalView.setMode(msg.mode, msg.target, msg.window === true, msg.hostname);
        showPortalClosed(false);
        if (U.otpRetry) U.otpRetry.clear();
        // Sent again when the official page comes back to its host after leaving it, or on a reopened page:
        // acknowledge it again.
        const first = state.portalTarget === null;
        const target = msg.target === "official" ? "official" : "practice";
        onPractice = target === "practice";
        U.review.portalAvailable(target, true);
        setDestination(target, target === "practice" ? "practicePortalAria" : null, msg.hostname);
        wsSend({ type: "portal_ready", target, hostname: msg.hostname });
        if (first) {
          U.live.configured();
          U.live.resume();
        }
        break;

      case "portal_frame_ready":
        U.portalView.frameReady(msg.sync);
        break;

      case "portal_closed":
        formResults = {};  // They were that page's.
        if (U.reviewShots) U.reviewShots.invalidate();
        state.awaitingOtp = false;
        if (U.portalView) U.portalView.closeFrame();
        U.secure.closeOtpSheet();
        if (U.otpRetry) U.otpRetry.clear();
        U.portal.switchTab("chat");  // The portal pane covers the screen; the reopen bar is above the chat.
        showPortalClosed(true);
        U.review.portalAvailable(state.portalTarget, false);
        break;

      case "portal_relay":
        if (U.reviewShots) U.reviewShots.invalidate();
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
        U.messages.appendErrorBubble(errorText(msg.message));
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
    const on = U.audioQueue.isSpeaking() || U.livePlayer.isSpeaking() || window.Udyam.speech.isBusy();
    if (on !== demoPlaying) {
      demoPlaying = on;
      wsSend({ type: "demo_audio", playing: on });
    }
  }, 250);

  U.ws = { connectWebSocket, send: wsSend, sendFillAck, sendFormResult, emit: handleServerMessage, nextId, startDemo };
  U.config = { fetchConfig, setLang };
})();
