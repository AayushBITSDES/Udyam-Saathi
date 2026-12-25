/* The widget loader, for another site's page:

     <script src="https://saathi.example/embed.js"></script>
     <div id="saathi" style="height: 720px"></div>
     <script>UdyamSaathi.mount("#saathi");</script>

   With a partner account, the page also says who it is and how to get a token from its own server, which swaps the
   partner's secret for one at POST /api/partner/token. Never put the secret itself in a page.

     UdyamSaathi.mount("#saathi", {
       partner: "acme",
       getToken: () => fetch("/my-server/saathi-token").then((r) => r.json()).then((r) => r.token),
     });

   It opens the app in an iframe on the app's own origin. The browser then keeps the two apart: no script on the
   host page can read an ID number, use the conversation or press Submit. The host site must be in EMBED_ORIGINS, or among
   the partner's sites. */
(function () {
  "use strict";

  const script = document.currentScript;
  if (!script || !script.src) throw new Error("Load embed.js with a plain <script src> tag, not as a module.");
  const app = new URL("./", script.src);

  /** Opens the widget inside an element (or the first match of a selector). Returns { frame, unmount }.
      getToken is called for each new conversation, and may return a promise. */
  function mount(target, { partner, getToken } = {}) {
    const box = typeof target === "string" ? document.querySelector(target) : target;
    if (!(box instanceof Element)) throw new Error("UdyamSaathi.mount: no such element.");
    if (partner && typeof getToken !== "function") throw new Error("UdyamSaathi.mount: a partner needs getToken.");
    const frame = document.createElement("iframe");
    frame.title = "Udyam Saathi";
    frame.allow = ["microphone", "camera", "autoplay"].map((use) => `${use} ${app.origin}`).join("; ");
    Object.assign(frame.style, { display: "block", width: "100%", height: "100%", minHeight: "560px", border: "0" });
    const page = new URL(app);
    if (partner) page.searchParams.set("partner", partner);
    frame.src = page.href;

    const answer = async (event) => {
      if (event.source !== frame.contentWindow || event.origin !== app.origin) return;
      if (!event.data || event.data.type !== "udyam:token_request" || !partner) return;
      let token = "";
      try {
        token = await getToken();
      } catch (error) {
        console.error("UdyamSaathi: getToken failed.", error);
      }
      if (frame.contentWindow) {
        frame.contentWindow.postMessage({ type: "udyam:token", id: event.data.id, token }, app.origin);
      }
    };
    window.addEventListener("message", answer);
    box.append(frame);
    return {
      frame,
      unmount: () => {
        window.removeEventListener("message", answer);
        frame.remove();
      },
    };
  }

  window.UdyamSaathi = Object.freeze({ mount });
})();
