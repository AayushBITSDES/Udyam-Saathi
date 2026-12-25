/* The portal tab: the iframe bridge, or in browser mode the server Chromium's frames and the owner's taps. */

/* Chat/portal tabs and the iframe postMessage bridge. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  // From this width the form sits beside the phone (base.css), so both are on screen at once.
  const SIDE_BY_SIDE = window.matchMedia("(min-width: 1080px)");

  function pulsePortal() {
    el.panePortal.classList.add("highlight-pulse");
    setTimeout(() => el.panePortal.classList.remove("highlight-pulse"), 900);
  }

  function switchTab(tab) {
    if (state.portalWindow) tab = "chat"; // The form is in its own window beside the phone.
    // Side by side, "Form" only points at the form: the chat stays the active tab, so hands-free keeps
    // listening and nothing is left without a way back (there is no Back button at this width).
    if (tab === "portal" && SIDE_BY_SIDE.matches) {
      tab = "chat";
      el.portalBadge.hidden = true;
      if (U.portalView && U.portalView.isOn()) requestAnimationFrame(U.portalView.resize);
      pulsePortal();
    }
    state.activeTab = tab === "portal" ? "portal" : "chat";
    const isChat = state.activeTab === "chat";

    el.tabChat.classList.toggle("active", isChat);
    el.tabChat.setAttribute("aria-selected", String(isChat));
    el.tabPortal.classList.toggle("active", !isChat);
    el.tabPortal.setAttribute("aria-selected", String(!isChat));

    el.paneChat.classList.toggle("active", isChat);
    el.panePortal.classList.toggle("active", !isChat);

    if (!isChat) {
      if (U.review && U.review.isOpen()) U.review.close();
      U.recorder.cancelRecording();
      if (U.portalView && U.portalView.isOn()) requestAnimationFrame(U.portalView.resize);
      el.portalBadge.hidden = true;
      pulsePortal();
    } else if (document.activeElement === el.portalFrame) {
      // Typing in the form (say, the OTP) pauses hands-free listening. Back on the chat, take focus
      // out of the form so listening resumes instead of staying on "Mic paused".
      el.portalFrame.blur();
    }
    if (U.live) U.live.render();
  }

  // Widening the window while the form tab is open: go back to the chat, which now has the form beside it.
  SIDE_BY_SIDE.addEventListener("change", (e) => {
    if (!e.matches) return;
    el.portalBadge.hidden = true;  // The form is on screen now.
    if (state.activeTab === "portal") switchTab("chat");
  });

  function markPortalUpdated() {
    if (state.activeTab !== "portal" && !SIDE_BY_SIDE.matches) {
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
    if (state.portalMode === "browser") return; // The server drives its own portal page (below).
    if (!state.portalReady || !el.portalFrame.contentWindow) {
      state.portalQueue.push(message);
      return;
    }
    el.portalFrame.contentWindow.postMessage(message, getTargetOrigin());
  }

  function sendIframeOtp(box, ticket, value) {
    // Never queue a code for a frame that has not loaded or has moved away from the practice form.
    if (state.portalMode !== "iframe" || !state.portalReady || !frameIsPortal()) {
      U.showToast(U.tr("otpUnplaced"), 6000);
      return false;
    }
    el.portalFrame.contentWindow.postMessage({ type: "otp", box, ticket, value }, window.location.origin);
    return true;
  }

  function sendIframeResend(box) {
    if (state.portalMode !== "iframe" || !state.portalReady || !frameIsPortal()) return false;
    el.portalFrame.contentWindow.postMessage({ type: "otp_resend", box }, window.location.origin);
    return true;
  }

  function flushPortalQueue() {
    if (!state.portalReady || !el.portalFrame.contentWindow) return;
    while (state.portalQueue.length > 0) {
      const msg = state.portalQueue.shift();
      el.portalFrame.contentWindow.postMessage(msg, getTargetOrigin());
    }
  }

  function frameIsPortal() {
    try {
      const doc = el.portalFrame.contentDocument;
      if (!doc || doc.readyState !== "complete") return false;
      const path = String(el.portalFrame.contentWindow.location.pathname || "");
      return path.indexOf("/portal") === 0;
    } catch (_) {
      return false;
    }
  }

  let frameBound = false;

  function onFrameLoad() {
    if (!frameIsPortal()) return;
    // Wide layouts also let the owner enter the iframe directly from chat.
    const doc = el.portalFrame.contentDocument;
    doc.addEventListener("focusin", cancelPortalRecording);
    doc.addEventListener("pointerdown", cancelPortalRecording, true);
    state.portalReady = true;
    flushPortalQueue();
  }

  function cancelPortalRecording() {
    U.recorder.cancelRecording();
  }

  function bindFrame() {
    if (frameBound) return;
    frameBound = true;
    el.portalFrame.addEventListener("load", onFrameLoad);
    // The form is a frame inside this page, so a partner's site must be allowed to show it as well.
    el.portalFrame.src = "/portal/" + (U.host.partner ? "?partner=" + encodeURIComponent(U.host.partner) : "");
    el.panePortal.addEventListener("focusin", cancelPortalRecording);
    el.panePortal.addEventListener("pointerdown", cancelPortalRecording, true);
    window.addEventListener("blur", () => {
      if (state.portalWindow) cancelPortalRecording();
    });
    onFrameLoad();
  }

  // Only these codes reach the model; anything else from the form becomes "other" (never a raw error).
  const PAN_CODES = ["missing_fields", "pan_format", "dob_format", "no_consent", "no_otp",
                     "name_mismatch", "dob_mismatch", "temporary", "other"];
  // The certificate and next-steps cards show once per session, until the portal is reset.
  let certShown = false;
  const officialShown = new Set();  // Udyam numbers from the official site already shown in the chat.

  function resetPortal() {
    certShown = false;
    officialShown.clear();
    if (state.portalMode === "browser") {
      if (U.portalView) U.portalView.resetFrame();
      return;
    }
    postToPortal({ type: "reset" });
  }

  function onPortalMessage(event) {
    if (event.source !== el.portalFrame.contentWindow) return;
    if (window.location.origin !== "null" && event.origin !== window.location.origin) {
      return;
    }
    if (state.portalMode === "browser") return;
    handlePortalData(event.data);
  }

  // The portal's events, from the iframe or (browser mode) relayed by the server from its page.
  function handlePortalData(data) {
    if (!data || typeof data !== "object") return;
    if (U.otpRetry) U.otpRetry.update(data);  // The note above the form: a refused code, or a new one sent.

    if (data.type === "fill_applied") {  // The portal finished one dispatched fill: settle that attempt only.
      U.ws.sendFillAck({ type: "portal_fill_ack", fill: data.fill, name: data.name, ok: data.ok === true });
    } else if (data.type === "otp_sent") {
      U.ws.send({ type: "portal_event", event: "otp_sent" });
      state.otpTicket = data.ticket;
      // Demo types the Aadhaar OTP itself; the final one is always the owner's.
      if (data.box === "final" || !state.demo) {
        if (state.portalMode === "iframe" && !(data.resent && state.activeTab === "portal")) switchTab("chat");
        if (state.portalMode !== "iframe" || state.activeTab !== "portal") U.secure.openOtpSheet(data.box, data.ticket);
      }
      if (U.otpRetry && data.resent === true) U.otpRetry.resent(data);
    } else if (data.type === "otp_rejected") {  // Which box refused a code and why; never the code, never the AI.
      if (U.otpRetry) U.otpRetry.rejected(data);
    } else if (data.type === "otp_cleared") {  // The Aadhaar details changed: the old OTP no longer counts.
      state.awaitingOtp = false;
      state.otpTicket = null;
      U.secure.closeOtpSheet();
      U.ws.sendFormResult("otp", { type: "portal_event", event: "otp_cleared", revision: data.revision });
    } else if (data.type === "final_otp_cleared") {
      state.otpTicket = null;
      U.secure.closeOtpSheet("final");
      U.showToast(U.tr("finalOtpCleared"), 6000);
    } else if (data.type === "otp_unplaced") {  // The code from the sheet did not reach an active form box.
      U.showToast(U.tr("otpUnplaced"), 6000);
    } else if (data.type === "otp_verified") {
      U.secure.closeOtpSheet();
      U.ws.sendFormResult("otp", { type: "portal_event", event: "otp_verified", revision: data.revision });
      if (state.awaitingOtp) {
        state.awaitingOtp = false;
        switchTab("chat");
      }
    } else if (data.type === "pan_validated") {
      const ok = data.ok === true;
      const msg = { type: "portal_event", event: "pan_validated", ok };
      if (!ok) msg.code = PAN_CODES.includes(data.code) ? data.code : "other";
      if (typeof data.attempt === "string") {
        msg.attempt = data.attempt;
        U.ws.sendFormResult("pan", msg);  // Sent again after a drop; the server settles each ask once.
      } else {
        U.ws.send(msg);  // The owner pressed Validate on the form: no ask to settle.
      }
    } else if (data.type === "form_issue") {
      U.ws.send({ type: "portal_event", event: "form_issue", code: data.code });
    } else if (data.type === "dialog") {
      // The official site's own alert or "are you sure?": the owner answers it here, and only the owner.
      const text = typeof data.text === "string" ? data.text : "";
      let ok = true;
      if (data.kind === "confirm") ok = window.confirm(text);
      else window.alert(text);
      U.ws.send({ type: "portal_input", kind: "dialog", ok });
    } else if (data.type === "submit_state") {  // Whether the practice form's Submit button is unlocked.
      if (U.review) U.review.portalState(data.ready === true);
    } else if (data.type === "submitted" && data.official === true) {
      // A number read off the official site, most likely this submission's but not provably: shown in the chat
      // to check on the site's own receipt. Nothing is marked done, and the owner stays on the site.
      if (typeof data.urn === "string" && !officialShown.has(data.urn)) {
        officialShown.add(data.urn);
        U.messages.showOfficialNumber(data.urn);
      }
    } else if (data.type === "submitted") {
      U.secure.closeOtpSheet();
      if (U.review) U.review.close();
      if (certShown) return;
      certShown = true;
      U.messages.showSubmitted(data);
      switchTab("chat");
      U.ws.send({ type: "portal_event", event: "submitted" });
    }
  }

  U.portal = { switchTab, markPortalUpdated, postToPortal, sendIframeOtp, sendIframeResend, resetPortal, bindFrame,
    onPortalMessage, relay: handlePortalData };
  bindFrame();
})();

/* PORTAL_MODE=browser: the portal runs in a Chromium on the server. This shows its screencast frames
   in place of the iframe and sends the owner's own taps, scrolls and keys back (portal_input), so the
   owner types the OTPs and presses Submit themselves. A hidden text box brings up the phone keyboard.
   Frames arrive as binary messages (12-byte header: width, height, scroll y; then a JPEG). Each one is
   acked only after it is drawn, so the server never sends faster than this phone can show them, and
   the view tells the server when the portal is out of sight so it stops sending altogether.
   The frames are only pixels: the image, region and typing box get translated names and instructions
   that say a screen reader cannot read the form's fields or buttons from the picture (see SPEC). */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  const view = {
    on: false, w: 0, h: 0, box: null, img: null, keys: null, down: null, moved: 0, lastY: 0,
    seen: false, reported: null, held: null, url: null, gen: 0, live: false, waiting: false
  };
  const HEADER = 12;
  // Tab stays local so keyboard users can leave the typing box; Shift+Tab goes back to the chat (below).
  const KEYS = new Set(["Backspace", "Enter", "Escape", "ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown", "Delete"]);

  function send(msg) {
    // Direct edits need not trigger a server-side field event.
    if (["click", "key", "text"].includes(msg.kind)) U.reviewShots?.invalidate();
    U.ws.send(Object.assign({ type: "portal_input" }, msg));
  }

  function build() {
    view.box = document.createElement("div");
    view.box.className = "portal-view";
    view.box.tabIndex = 0;
    // A group, not an application: pixels have no widget semantics to hand a screen reader.
    view.box.setAttribute("role", "group");
    view.box.dataset.i18nAria = "practicePortalAria"; // setTarget() clears this for the official host.
    view.box.setAttribute("aria-label", U.tr("practicePortalAria"));
    view.box.setAttribute("aria-describedby", "portal-view-instructions");
    view.img = document.createElement("img");
    // Alt text names the picture honestly; it cannot describe the form's fields or buttons.
    view.img.alt = U.tr("portalViewImageAlt");
    view.img.dataset.i18nAlt = "portalViewImageAlt";
    view.img.draggable = false;
    const help = document.createElement("p");
    help.id = "portal-view-instructions";
    help.className = "portal-view-help";
    help.dataset.i18n = "portalViewInstructions";
    help.textContent = U.tr("portalViewInstructions");
    view.keys = document.createElement("textarea");
    view.keys.className = "portal-keys";
    view.keys.dataset.i18nAria = "portalKeysAria";
    view.keys.setAttribute("aria-label", U.tr("portalKeysAria"));
    view.keys.setAttribute("aria-describedby", "portal-view-instructions");
    view.keys.setAttribute("aria-keyshortcuts", "Shift+Tab");  // The keyboard way back to the chat (and the mic).
    view.keys.autocapitalize = "off";
    view.keys.spellcheck = false;
    view.box.appendChild(view.img);
    view.box.appendChild(help);
    view.box.appendChild(view.keys);
    el.portalFrame.insertAdjacentElement("afterend", view.box);
    view.box.addEventListener("keydown", scrollPicture);
    bind();
  }

  function scrollPicture(e) {
    if (e.target !== view.box || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
    if (!shown() || !view.img.naturalWidth || !view.img.complete) return;
    const dy = { ArrowDown: 260, ArrowUp: -260, PageDown: view.h, PageUp: -view.h }[e.key];
    if (!Number.isFinite(dy) || !dy) return;
    e.preventDefault();
    send({ kind: "scroll", x: Math.round(view.w / 2), y: Math.round(view.h / 2), dy });
  }

  // Where on the page (CSS pixels of the server's viewport) the owner touched.
  function point(e) {
    const rect = view.img.getBoundingClientRect();
    const scale = view.w / (rect.width || 1);
    return { x: Math.round((e.clientX - rect.left) * scale), y: Math.round((e.clientY - rect.top) * scale) };
  }

  function bind() {
    // Only the owner's own touch and typing go to the form: an event made by a script has isTrusted false.
    view.img.addEventListener("pointerdown", (e) => {
      if (!e.isTrusted || !usable()) return;
      view.down = point(e);
      view.moved = 0;
      view.lastY = e.clientY;
      view.img.setPointerCapture(e.pointerId);
    });
    view.img.addEventListener("pointermove", (e) => {
      if (!view.down) return;
      const dy = view.lastY - e.clientY;
      view.moved += Math.abs(dy);
      view.lastY = e.clientY;
      if (view.moved > 8 && dy) send({ kind: "scroll", x: view.down.x, y: view.down.y, dy: dy * (view.w / view.img.clientWidth) });
    });
    view.img.addEventListener("pointerup", (e) => {
      const start = view.down;
      view.down = null;
      if (!e.isTrusted || !start || view.moved > 8) return;
      send(Object.assign({ kind: "click" }, point(e)));
      view.keys.value = "";
      view.keys.focus({ preventScroll: true }); // Phone keyboard for whatever field was tapped.
    });
    view.img.addEventListener("wheel", (e) => {
      if (!usable()) return;
      e.preventDefault();
      send(Object.assign({ kind: "scroll", dy: e.deltaY }, point(e)));
    }, { passive: false });
    view.keys.addEventListener("input", (e) => {
      const text = view.keys.value.replace(/\n/g, "");
      view.keys.value = "";
      if (e.isTrusted && text && usable()) send({ kind: "text", text });
    });
    view.keys.addEventListener("keydown", (e) => {
      if (e.key === "Tab" && e.shiftKey) {
        // Leave the form: hands-free listening pauses while focus is here, so this must always work.
        e.preventDefault();
        U.portal.switchTab("chat");
        // Whichever way the owner is talking: the mic, or the text box in Type mode (the mic is hidden then).
        const typing = el.textInput && el.textInput.closest(".dock[data-mode='text']");
        (typing ? el.textInput : el.btnMic).focus({ preventScroll: true });
        return;
      }
      if (!e.isTrusted || !KEYS.has(e.key) || !usable()) return;
      e.preventDefault();
      send({ kind: "key", key: e.key });
    });
    window.addEventListener("resize", resize);
    document.addEventListener("visibilitychange", report);
    if ("IntersectionObserver" in window) {
      new IntersectionObserver((entries) => {
        view.seen = entries.some((entry) => entry.isIntersecting);
        report();
      }).observe(view.box);
    } else {
      view.seen = true;
    }
  }

  function shown() {
    return view.on && view.seen && !document.hidden;
  }

  function usable() {
    return shown() && view.live;
  }

  // Drop the picture and everything tied to it: the frame on screen, a held one, a tap in progress and
  // typed text. Bumping the generation invalidates load callbacks and late reset acknowledgements.
  function clearFrame() {
    view.gen += 1;
    view.waiting = false;
    view.live = false;
    view.held = null;
    view.down = null;
    view.moved = 0;
    view.lastY = 0;
    view.w = 0;
    view.h = 0;
    if (view.img) {
      view.img.onload = view.img.onerror = null;
      if (view.url) URL.revokeObjectURL(view.url);
      view.img.removeAttribute("src");
    }
    view.url = null;
    if (view.keys) {
      view.keys.value = "";
      if (document.activeElement === view.keys) view.keys.blur();
    }
  }

  // The reset message goes out in the same click handler, after local cleanup. Send the view request
  // after it; only the driver's reply for this reset can let the next picture through.
  function resetFrame() {
    clearFrame();
    if (!view.on) return;
    view.waiting = true;
    const gen = view.gen;
    queueMicrotask(() => {
      if (view.waiting && gen === view.gen) send({ kind: "view", on: false, sync: gen });
    });
  }

  function frameReady(sync) {
    if (!view.waiting || sync !== view.gen) return;
    view.waiting = false;
    view.reported = false;
    report(); // Request a fresh snapshot if the portal is visible.
  }

  // The page is gone (closed, socket dropped, reopening, off its origin): also stop accepting frames
  // until the next portal_mode turns the view back on, so a late frame cannot resurrect the old form.
  function closeFrame() {
    clearFrame();
    view.on = false;
  }

  // Tell the server whether anyone is looking; a held frame is drawn the moment the portal shows.
  function report() {
    if (view.waiting || !view.on) return;
    const on = shown();
    if (on !== view.reported) {
      view.reported = on;
      send({ kind: "view", on });
    }
    if (on && view.held) draw(view.held);
  }

  function resize() {
    if (!view.on || !view.box.clientWidth) return;
    send({ kind: "resize", w: Math.round(view.box.clientWidth), h: Math.round(view.box.clientHeight) });
  }

  // PORTAL_TARGET=official: the picture is the real registration site, so the bar names it like a browser would.
  // Set both ways on every mode change: after a fallback the practice form must never wear the official name.
  function setTarget(official, hostname) {
    document.getElementById("portal-title").hidden = official;
    const title = document.getElementById("official-portal-title");
    title.hidden = !official;
    title.textContent = official ? hostname : "";
    const label = official ? hostname : U.tr("practicePortalAria");
    for (const node of [el.panePortal, view.box]) {
      if (!node) continue;
      if (official) delete node.dataset.i18nAria;  // A language change must not put the practice name back.
      else node.dataset.i18nAria = "practicePortalAria";
      node.setAttribute("aria-label", label);
    }
  }

  // The Android frame's status-bar clock (window mode only).
  let clockTimer = null;
  function startClock() {
    const clock = document.getElementById("phone-clock");
    if (!clock || clockTimer) return;
    const tick = () => {
      const now = new Date();
      clock.textContent = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    };
    tick();
    clockTimer = setInterval(tick, 15000);
  }

  // windowed: PORTAL_WINDOW=1, the server's Chromium is its own window, so the phone shows no portal at all.
  function setMode(mode, target, windowed, hostname) {
    const browser = mode === "browser";
    const external = browser && windowed === true;
    if (browser && !view.box) build();
    setTarget(browser && target === "official", hostname);
    view.on = browser && !external;
    state.portalMode = browser ? "browser" : "iframe";
    state.portalWindow = external;
    document.body.classList.toggle("portal-window", external);
    el.panePortal.classList.toggle("is-remote", browser);
    if (view.box) view.box.hidden = !view.on;
    el.portalFrame.hidden = browser;
    if (external && state.activeTab === "portal") U.portal.switchTab("chat");
    if (external) startClock();
    // Every portal_mode opens a page (or takes it away): the previous page's picture must not stand in
    // for this one while its first frame is still coming.
    clearFrame();
    if (view.on) {
      view.reported = null; // Ask again, so the server sends this page's first frame as a fresh snapshot.
      const gen = view.gen;
      requestAnimationFrame(() => { if (gen === view.gen) { resize(); report(); } });
    }
  }

  function frame(buf) {
    if (!view.on || view.waiting || !(buf instanceof ArrayBuffer) || buf.byteLength <= HEADER) return;
    if (shown()) draw(buf);
    else view.held = buf; // Not acked: the server sends nothing more until the portal is seen.
  }

  function draw(buf) {
    view.held = null;
    const gen = view.gen;
    const head = new DataView(buf, 0, HEADER);
    view.w = head.getUint32(0) || view.w;
    view.h = head.getUint32(4) || view.h;
    if (view.url) URL.revokeObjectURL(view.url);
    const url = URL.createObjectURL(new Blob([new Uint8Array(buf, HEADER)], { type: "image/jpeg" }));
    view.url = url;
    const settled = (loaded) => () => {
      if (gen !== view.gen || view.url !== url) return; // Cleared or replaced while loading: stay silent.
      view.live = loaded;
      if (!loaded) view.down = null;
      send({ kind: "ack" });
    };
    view.img.onload = settled(true);
    view.img.onerror = settled(false);
    view.img.src = url;
  }

  U.portalView = { setMode, frame, resize, resetFrame, frameReady, closeFrame, isOn: () => view.on };
})();
