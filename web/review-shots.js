/* Chat review: masked practice sections or individual official fields, for this session only.
   The pictures live as blob URLs in this page's memory — never stored, never sent back to the server or
   the model — and are revoked as soon as the review is replaced, goes stale, or the conversation resets.
   The iframe portal and any unavailable fields are reviewed directly on the form. */
(function () {
  "use strict";

  const U = window.Udyam;
  const el = U.el;

  const TEXT = {
    en: {
      title: "Check your form",
      note: "Pictures of the practice form just now. Private numbers (Aadhaar, PAN, bank account, OTP) are hidden.",
      stale: "This review is out of date because the form changed. Please check the Portal tab, or ask for a fresh review.",
      manualTitle: "Please check the form yourself",
      manual: "Automatic pictures are not available here, so nothing was taken. Open the Portal tab and go through each section before you press Submit.",
      unavailable: "The pictures could not be made safely, so nothing was taken. Open the Portal tab and go through each section before you press Submit.",
      tapEnlarge: "Tap a picture to see it bigger",
      openPortal: "Open Portal",
      close: "Close",
      selected: "Preview of selected values read back from the official form, not a screenshot of the site. Check the full form there before submitting.",
      pictureOf: "Form section"
    },
    hi: {
      title: "अपना फ़ॉर्म देखें",
      note: "अभी भरे गए प्रैक्टिस फ़ॉर्म की तस्वीरें। निजी नंबर (आधार, पैन, बैंक खाता, OTP) छिपे हैं।",
      stale: "यह समीक्षा पुरानी हो गई है क्योंकि फ़ॉर्म बदल गया है। कृपया Portal टैब देखें, या नई समीक्षा माँगें।",
      manualTitle: "कृपया फ़ॉर्म खुद जाँचें",
      manual: "यहाँ अपने-आप तस्वीरें उपलब्ध नहीं हैं, इसलिए कुछ नहीं लिया गया। Portal टैब खोलकर Submit दबाने से पहले हर हिस्सा देखें।",
      unavailable: "तस्वीरें सुरक्षित रूप से नहीं बन सकीं, इसलिए कुछ नहीं लिया गया। Portal टैब खोलकर Submit दबाने से पहले हर हिस्सा देखें।",
      tapEnlarge: "बड़ी तस्वीर देखने के लिए तस्वीर पर टैप करें",
      openPortal: "Portal खोलें",
      close: "बंद करें",
      selected: "सरकारी फ़ॉर्म की कुछ जानकारी का पूर्वावलोकन, वेबसाइट की तस्वीर नहीं। जमा करने से पहले पूरा फ़ॉर्म पोर्टल पर जाँच लें।",
      pictureOf: "फ़ॉर्म का हिस्सा"
    }
  };

  let pending = null;
  let current = null; // {card, generation, urls[]} — the only review holding live blob URLs.

  function text(key) {
    const lang = U.state.lang === "hi" ? "hi" : "en";
    return TEXT[lang][key];
  }

  function hideWelcome() {
    const welcome = document.getElementById("welcome-card");
    if (welcome && !welcome.hidden) welcome.hidden = true;
  }

  function scroll() {
    if (el.transcript) el.transcript.scrollTop = el.transcript.scrollHeight;
  }

  function revoke(entry) {
    if (!entry) return;
    (entry.urls || []).forEach((url) => URL.revokeObjectURL(url));
    entry.urls = [];
  }

  function closeLightbox() {
    const box = document.getElementById("review-lightbox");
    if (box) box.remove();
  }

  function openLightbox(url, title) {
    closeLightbox();
    const box = document.createElement("div");
    box.id = "review-lightbox";
    box.className = "review-lightbox";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.setAttribute("aria-label", title || text("pictureOf"));
    const img = document.createElement("img");
    img.className = "review-lightbox-img";
    img.src = url;
    img.alt = title || text("pictureOf");
    const close = document.createElement("button");
    close.type = "button";
    close.className = "review-lightbox-close";
    close.textContent = text("close");
    close.setAttribute("aria-label", text("close"));
    close.addEventListener("click", closeLightbox);
    box.addEventListener("click", (event) => { if (event.target === box) closeLightbox(); });
    box.appendChild(img);
    box.appendChild(close);
    (document.getElementById("phone") || document.body).appendChild(box);
    close.focus();
  }

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeLightbox();
  });

  function cardRow(build) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row assistant review-row";
    const card = document.createElement("section");
    card.className = "review-card";
    build(card);
    row.appendChild(card);
    el.transcript.appendChild(row);
    scroll();
    return card;
  }

  function heading(card, title) {
    const h = document.createElement("h3");
    h.className = "review-card-title";
    h.textContent = title;
    card.appendChild(h);
  }

  function note(card, value, className) {
    const p = document.createElement("p");
    p.className = className || "review-note";
    p.textContent = value;
    card.appendChild(p);
    return p;
  }

  function openPortalButton(card) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "review-open-portal";
    btn.textContent = text("openPortal");
    btn.addEventListener("click", () => U.portal.switchTab("portal"));
    card.appendChild(btn);
  }

  // The form moved on (a fill, an action, the portal closing): drop the pictures, keep the warning.
  function invalidate() {
    pending = null;
    if (!current || !current.card || current.card.classList.contains("is-stale")) return;
    if (current.generation === null) { // A manual fallback holds no pictures: supersede it quietly.
      revoke(current);
      current.card.closest(".review-row")?.remove();
      current = null;
      return;
    }
    const staleCard = current.card;
    revoke(current);
    closeLightbox();
    staleCard.querySelectorAll("img").forEach((img) => img.remove());
    staleCard.querySelectorAll(".review-thumb").forEach((node) => node.remove());
    staleCard.classList.add("is-stale");
    note(staleCard, text("stale"), "review-note review-stale-note");
    current = null;
    scroll();
  }

  function reset() {
    pending = null;
    revoke(current);
    current = null;
    closeLightbox();
    el.transcript.querySelectorAll(".review-row").forEach((row) => row.remove());
  }

  // Screenshots could not be taken (or must not be): say so plainly and hand the check to the owner.
  function manual(reason) {
    invalidate();
    const card = cardRow((node) => {
      heading(node, text("manualTitle"));
      note(node, reason === "manual" ? text("manual") : text("unavailable"));
      openPortalButton(node);
    });
    current = { card, generation: null, urls: [] };
    return card;
  }

  function blobFromBase64(b64, mime) {
    const binary = atob(b64 || "");
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
    return new Blob([bytes], { type: mime || "image/jpeg" });
  }

  function begin(request) {
    invalidate();
    if (typeof request === "string" && request) pending = request;
  }

  // A later edit or review request invalidates the earlier request, even before its image arrives.
  function show(msg) {
    if (!pending || msg?.request !== pending) return;
    pending = null;
    const sections = msg && Array.isArray(msg.sections) ? msg.sections : [];
    if (!msg || msg.ok !== true || !sections.length) {
      manual(msg && msg.reason === "manual" ? "manual" : "unavailable");
      return;
    }
    invalidate();
    const entry = { card: null, generation: msg.generation, urls: [] };
    const card = cardRow((node) => {
      heading(node, text("title"));
      note(node, text(U.state.portalTarget === "official" ? "selected" : "note"));
      sections.forEach((section) => {
        if (!section || typeof section.image !== "string" || !section.image) return;
        const url = URL.createObjectURL(blobFromBase64(section.image, section.mime));
        entry.urls.push(url);
        const figure = document.createElement("figure");
        figure.className = "review-section";
        const caption = document.createElement("figcaption");
        caption.className = "review-section-title";
        caption.textContent = section.title || text("pictureOf");
        const thumb = document.createElement("button");
        thumb.type = "button";
        thumb.className = "review-thumb";
        thumb.setAttribute("aria-label", `${caption.textContent} — ${text("tapEnlarge")}`);
        const img = document.createElement("img");
        img.className = "review-img";
        img.src = url;
        img.alt = `${text("pictureOf")}: ${caption.textContent}`;
        img.loading = "lazy";
        thumb.addEventListener("click", () => {
          if (entry.urls.includes(url)) openLightbox(url, caption.textContent);
        });
        thumb.appendChild(img);
        figure.appendChild(caption);
        figure.appendChild(thumb);
        node.appendChild(figure);
      });
      note(node, text("tapEnlarge"), "review-note review-hint");
      if (!U.state.portalWindow) openPortalButton(node);
    });
    entry.card = card;
    current = entry;
    if (!card.querySelector(".review-img")) manual("unavailable");
  }

  U.reviewShots = { begin, show, manual, invalidate, reset };
})();
