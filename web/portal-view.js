/* PORTAL_MODE=browser: the portal runs in a Chromium on the server. This shows its screencast frames
   in place of the iframe and sends the owner's own taps, scrolls and keys back (portal_input), so the
   owner types the OTPs and presses Submit themselves. A hidden text box brings up the phone keyboard.
   Frames arrive as binary messages (12-byte header: width, height, scroll y; then a JPEG). Each one is
   acked only after it is drawn, so the server never sends faster than this phone can show them, and
   the view tells the server when the portal is out of sight so it stops sending altogether. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  const view = {
    on: false, w: 0, h: 0, box: null, img: null, keys: null, down: null, moved: 0, lastY: 0,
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
    view.box.setAttribute("role", "application");
    view.box.setAttribute("aria-label", "Practice portal");
    view.img = document.createElement("img");
    view.img.alt = "";
    view.img.draggable = false;
    view.keys = document.createElement("textarea");
    view.keys.className = "portal-keys";
    view.keys.setAttribute("aria-label", "Type into the portal");
    view.keys.autocapitalize = "off";
    view.keys.spellcheck = false;
    view.box.appendChild(view.img);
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

  function setMode(mode) {
    const browser = mode === "browser";
    if (browser && !view.box) build();
    view.on = browser;
    state.portalMode = browser ? "browser" : "iframe";
    el.panePortal.classList.toggle("is-remote", browser);
    if (view.box) view.box.hidden = !browser;
    el.portalFrame.hidden = browser;
    if (browser) requestAnimationFrame(() => { resize(); report(); });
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
