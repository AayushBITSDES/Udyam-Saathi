/* The portal tab: the iframe bridge, or in browser mode the server Chromium's frames and the owner's taps. */

/* Chat/portal tabs and the iframe postMessage bridge. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  function switchTab(tab) {
    if (state.portalWindow) tab = "chat"; // The form is in its own window beside the phone.
    state.activeTab = tab === "portal" ? "portal" : "chat";
    const isChat = state.activeTab === "chat";

    el.tabChat.classList.toggle("active", isChat);
    el.tabChat.setAttribute("aria-selected", String(isChat));
    el.tabPortal.classList.toggle("active", !isChat);
    el.tabPortal.setAttribute("aria-selected", String(!isChat));

    el.paneChat.classList.toggle("active", isChat);
    el.panePortal.classList.toggle("active", !isChat);

    if (!isChat) {
      U.recorder.cancelRecording();
      if (U.portalView && U.portalView.isOn()) requestAnimationFrame(U.portalView.resize);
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
    if (state.portalMode === "browser") return; // The server drives its own portal page (below).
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
    el.panePortal.addEventListener("focusin", cancelPortalRecording);
    el.panePortal.addEventListener("pointerdown", cancelPortalRecording, true);
    window.addEventListener("blur", () => {
      if (state.portalWindow) cancelPortalRecording();
    });
    onFrameLoad();
  }

  const PAN_CODES = ["missing_fields", "pan_format", "dob_format", "no_consent", "no_otp", "other"];
  // The certificate and next-steps cards show once per session, until the portal is reset.
  let certShown = false;

  function resetPortal() {
    certShown = false;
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

    if (data.type === "otp_sent") {
      U.ws.send({ type: "portal_event", event: "otp_sent" });
      // Demo types the Aadhaar OTP itself; the final one is always the owner's.
      if (state.portalMode === "browser" && (data.box === "final" || !state.demo)) U.secure.openOtpSheet(data.box);
    } else if (data.type === "otp_cleared") {  // The Aadhaar details changed: the old OTP no longer counts.
      U.secure.closeOtpSheet();
      U.ws.send({ type: "portal_event", event: "otp_cleared", revision: data.revision });
    } else if (data.type === "otp_unplaced") {  // Official site: the code from the sheet did not reach the form.
      U.showToast(U.tr("otpUnplaced"), 6000);
    } else if (data.type === "otp_verified") {
      U.secure.closeOtpSheet();
      U.ws.send({ type: "portal_event", event: "otp_verified", revision: data.revision });
      if (state.awaitingOtp) {
        state.awaitingOtp = false;
        switchTab("chat");
      }
    } else if (data.type === "pan_validated") {
      const ok = data.ok === true;
      const msg = { type: "portal_event", event: "pan_validated", ok };
      if (!ok) msg.code = PAN_CODES.includes(data.code) ? data.code : "other";
      U.ws.send(msg);
    } else if (data.type === "dialog") {
      // The official site's own alert or "are you sure?": the owner answers it here, and only the owner.
      const text = typeof data.text === "string" ? data.text : "";
      let ok = true;
      if (data.kind === "confirm") ok = window.confirm(text);
      else window.alert(text);
      U.ws.send({ type: "portal_input", kind: "dialog", ok });
    } else if (data.type === "submitted") {
      U.secure.closeOtpSheet();
      if (certShown) return;
      certShown = true;
      U.messages.showSubmitted(data);
      switchTab("chat");
      U.ws.send({ type: "portal_event", event: "submitted" });
    }
  }

  U.portal = { switchTab, markPortalUpdated, postToPortal, resetPortal, bindFrame, onPortalMessage, relay: handlePortalData };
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
    on: false, w: 0, h: 0, box: null, img: null, help: null, keys: null, down: null, moved: 0, lastY: 0,
    seen: false, reported: null, held: null, url: null
  };
  const HEADER = 12;
  const KEYS = new Set(["Backspace", "Tab", "Enter", "Escape", "ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown", "Delete"]);

  function send(msg) {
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
    view.help = document.createElement("p");
    view.help.id = "portal-view-instructions";
    view.help.className = "portal-view-help";
    view.help.dataset.i18n = "portalViewInstructions";
    view.help.textContent = U.tr("portalViewInstructions");
    view.keys = document.createElement("textarea");
    view.keys.className = "portal-keys";
    view.keys.dataset.i18nAria = "portalViewKeysLabel";
    view.keys.setAttribute("aria-label", U.tr("portalViewKeysLabel"));
    view.keys.setAttribute("aria-describedby", "portal-view-instructions");
    view.keys.autocapitalize = "off";
    view.keys.spellcheck = false;
    view.box.appendChild(view.img);
    view.box.appendChild(view.help);
    view.box.appendChild(view.keys);
    el.portalFrame.insertAdjacentElement("afterend", view.box);
    bind();
  }

  // Where on the page (CSS pixels of the server's viewport) the owner touched.
  function point(e) {
    const rect = view.img.getBoundingClientRect();
    const scale = view.w / (rect.width || 1);
    return { x: Math.round((e.clientX - rect.left) * scale), y: Math.round((e.clientY - rect.top) * scale) };
  }

  function bind() {
    view.img.addEventListener("pointerdown", (e) => {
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
      if (!start || view.moved > 8) return;
      send(Object.assign({ kind: "click" }, point(e)));
      view.keys.value = "";
      view.keys.focus({ preventScroll: true }); // Phone keyboard for whatever field was tapped.
    });
    view.img.addEventListener("wheel", (e) => {
      e.preventDefault();
      send(Object.assign({ kind: "scroll", dy: e.deltaY }, point(e)));
    }, { passive: false });
    // Keyboard on the region itself scrolls the picture only. Tab, Enter, Space and typing are not
    // intercepted here: Tab moves on (to the typing box), and no key presses a button for the owner.
    // Keys typed in the typing box keep their own handler below and never reach this one.
    view.box.addEventListener("keydown", (e) => {
      if (e.target !== view.box || e.metaKey || e.ctrlKey || e.altKey) return;
      const page = view.img.clientHeight || view.h || 600;
      const dy = e.key === "ArrowDown" ? 260 : e.key === "ArrowUp" ? -260
        : e.key === "PageDown" ? page : e.key === "PageUp" ? -page : 0;
      if (!dy) return;
      e.preventDefault();
      send({
        kind: "scroll",
        x: Math.round((view.w || view.img.clientWidth || 0) / 2),
        y: Math.round((view.h || view.img.clientHeight || 0) / 2),
        dy
      });
    });
    view.keys.addEventListener("input", () => {
      if (view.keys.value) send({ kind: "text", text: view.keys.value.replace(/\n/g, "") });
      view.keys.value = "";
    });
    view.keys.addEventListener("keydown", (e) => {
      if (!KEYS.has(e.key)) return;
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

  // Tell the server whether anyone is looking; a held frame is drawn the moment the portal shows.
  function report() {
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
    if (view.on) requestAnimationFrame(() => { resize(); report(); });
  }

  function frame(buf) {
    if (!view.on || !(buf instanceof ArrayBuffer) || buf.byteLength <= HEADER) return;
    if (shown()) draw(buf);
    else view.held = buf; // Not acked: the server sends nothing more until the portal is seen.
  }

  function draw(buf) {
    view.held = null;
    const head = new DataView(buf, 0, HEADER);
    view.w = head.getUint32(0) || view.w;
    view.h = head.getUint32(4) || view.h;
    const old = view.url;
    view.url = URL.createObjectURL(new Blob([new Uint8Array(buf, HEADER)], { type: "image/jpeg" }));
    view.img.onload = view.img.onerror = () => {
      if (old) URL.revokeObjectURL(old);
      send({ kind: "ack" });
    };
    view.img.src = view.url;
  }

  U.portalView = { setMode, frame, resize, isOn: () => view.on };
})();
