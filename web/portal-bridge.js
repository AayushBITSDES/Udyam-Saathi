/* Chat/portal tabs and the iframe postMessage bridge. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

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
    if (state.portalMode === "browser") return; // The server drives its own portal page (portal-view.js).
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
    state.portalReady = true;
    flushPortalQueue();
  }

  function bindFrame() {
    if (frameBound) return;
    frameBound = true;
    el.portalFrame.addEventListener("load", onFrameLoad);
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
    } else if (data.type === "otp_verified") {
      U.ws.send({ type: "portal_event", event: "otp_verified" });
      if (state.awaitingDemoOtp) {
        state.awaitingDemoOtp = false;
        switchTab("chat");
      }
    } else if (data.type === "pan_validated") {
      const ok = data.ok === true;
      const msg = { type: "portal_event", event: "pan_validated", ok };
      if (!ok) msg.code = PAN_CODES.includes(data.code) ? data.code : "other";
      U.ws.send(msg);
    } else if (data.type === "submitted") {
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
