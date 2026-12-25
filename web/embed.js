/* The widget loader, for another site's page:

     <script src="https://saathi.example/embed.js"></script>
     <div id="saathi" style="height: 720px"></div>
     <script>UdyamSaathi.mount("#saathi");</script>

   It opens the app in an iframe on the app's own origin. The browser then keeps the two apart: no script on the
   host page can read an ID number, use the conversation or press Submit. The host site must be in EMBED_ORIGINS. */
(function () {
  "use strict";

  const script = document.currentScript;
  if (!script || !script.src) throw new Error("Load embed.js with a plain <script src> tag, not as a module.");
  const app = new URL("./", script.src);

  /** Opens the widget inside an element (or the first match of a selector). Returns { frame, unmount }. */
  function mount(target) {
    const box = typeof target === "string" ? document.querySelector(target) : target;
    if (!(box instanceof Element)) throw new Error("UdyamSaathi.mount: no such element.");
    const frame = document.createElement("iframe");
    frame.title = "Udyam Saathi";
    frame.allow = ["microphone", "camera", "autoplay"].map((use) => `${use} ${app.origin}`).join("; ");
    Object.assign(frame.style, { display: "block", width: "100%", height: "100%", minHeight: "560px", border: "0" });
    frame.src = app.href;
    box.append(frame);
    return { frame, unmount: () => frame.remove() };
  }

  window.UdyamSaathi = Object.freeze({ mount });
})();
