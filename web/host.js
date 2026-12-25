/* The page the widget sits in, when a partner shows it (/?partner=name in an iframe, opened by embed.js). The
   partner's page hands over a token that opens one conversation; nothing else is taken from it. */
(function () {
  "use strict";

  const U = window.Udyam;
  const partner = new URLSearchParams(window.location.search).get("partner") || "";
  const ANSWER_MS = 20000;
  let asked = 0;

  /** Asks the host page for a token. Resolves to "" when it has none to give, or does not answer. */
  function token() {
    if (window.parent === window) return Promise.resolve("");
    asked += 1;
    const id = asked;
    return new Promise((resolve) => {
      const done = (value) => {
        window.removeEventListener("message", answer);
        clearTimeout(timer);
        resolve(value);
      };
      const answer = (event) => {
        const data = event.data;
        if (event.source !== window.parent || !data || data.type !== "udyam:token" || data.id !== id) return;
        done(typeof data.token === "string" && /^[\w.-]{1,1000}$/.test(data.token) ? data.token : "");
      };
      const timer = setTimeout(() => done(""), ANSWER_MS);
      window.addEventListener("message", answer);
      // The question says nothing private. Only the partner's own sites can be the page around this one: the
      // server's frame-ancestors policy names them.
      window.parent.postMessage({ type: "udyam:token_request", id }, "*");
    });
  }

  U.host = { partner, token };
})();
