/* Bubble-free conversation: owner turns, Saathi turns, S2 secure shield chip, C1 live listening meter, and certificate. */

/* Owner turns (server transcripts, in send order) and C1 live listening display. */
(function () {
  "use strict";

  const pending = [];
  const MARKER_KEYS = { aadhaar: "aadhaarShort", pan: "panShort", bank_account: "bankShort" };
  const SECRET_TRANSCRIPTS = {
    "[AADHAAR ✓]": "aadhaar",
    "[PAN ✓]": "pan",
    "[BANK ACCOUNT ✓]": "bank_account"
  };
  let listenEl = null;
  let meterBars = [];

  function U() { return window.Udyam; }
  function currentLang() { return (U() && U().state && U().state.lang) || "en"; }
  function transcriptEl() { return document.getElementById("transcript"); }
  function tr(key) { return U() && U().i18n ? U().i18n.t(key, currentLang()) : key; }
  function icon(name, size) { return U() && U().icon ? U().icon(name, size) : ""; }

  function hideWelcome() {
    const welcome = document.getElementById("welcome-card");
    if (welcome && !welcome.hidden) welcome.hidden = true;
    const stepBar = document.getElementById("step-bar");
    if (stepBar && stepBar.hidden) stepBar.hidden = false;
  }

  function markOlder() {
    const root = transcriptEl();
    if (!root) return;
    const rows = Array.from(root.querySelectorAll(".msg-row.owner, .msg-row.assistant"));
    rows.forEach((row, idx) => {
      row.classList.toggle("is-older", idx < rows.length - 2);
    });
  }

  function scroll() {
    const el = transcriptEl();
    if (el) el.scrollTop = el.scrollHeight;
  }

  function ownerRow(contentNode) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row owner";
    const who = document.createElement("span");
    who.className = "who";
    who.textContent = tr("youLabel");
    row.appendChild(who);
    row.appendChild(contentNode);
    const root = transcriptEl();
    if (listenEl && listenEl.parentElement === root) {
      root.insertBefore(row, listenEl);
    } else {
      root.appendChild(row);
    }
    markOlder();
    scroll();
    return row;
  }

  function appendOwner(text) {
    const secretKind = SECRET_TRANSCRIPTS[text];
    if (secretKind) {
      appendSecureMarker(secretKind, currentLang());
      return null;
    }
    const body = document.createElement("p");
    body.className = "msg-text";
    body.textContent = text;
    return ownerRow(body);
  }

  function maskedSuffix(kind) {
    const disp = U() && U().state && U().state.fields && U().state.fields[kind] && U().state.fields[kind].display;
    if (!disp) return "";
    const compact = String(disp).replace(/\s+/g, "");
    const tail = compact.slice(-4);
    if (!tail) return "";
    if (kind === "pan") return ` •••••${compact.slice(-5)}`;
    return ` •••• ${tail}`;
  }

  function appendSecureMarker(kind, lang) {
    const name = U().i18n.t(MARKER_KEYS[kind] || "aadhaarShort", lang);
    const chip = document.createElement("div");
    chip.className = "sent-chip";
    chip.innerHTML = `${icon("shield", 20)}<div><b></b><span></span></div>`;
    chip.querySelector("b").textContent = `${name}${maskedSuffix(kind)}`;
    chip.querySelector("span").textContent = U().i18n.t("sentSecureSub", lang);
    ownerRow(chip);
  }

  function placeholder(id) {
    const row = appendOwner("…");
    if (row) row.setAttribute("aria-busy", "true");
    pending.push({ id: id == null ? null : String(id), row });
  }

  function findPendingIndex(id) {
    if (id == null) return -1;
    const key = String(id);
    return pending.findIndex((entry) => entry.id === key);
  }

  function transcript(text, id) {
    hideListening();
    const idx = id == null
      ? pending.findIndex((entry) => entry.id == null)
      : findPendingIndex(id);
    const secretKind = SECRET_TRANSCRIPTS[text];
    if (secretKind) {
      if (idx >= 0) {
        const [{ row }] = pending.splice(idx, 1);
        if (row && row.parentElement) row.parentElement.remove();
      }
      appendSecureMarker(secretKind, currentLang());
      return;
    }
    if (idx >= 0) {
      const [{ row }] = pending.splice(idx, 1);
      if (row && row.isConnected) {
        const body = row.querySelector(".msg-text");
        if (body) body.textContent = text || "";
        row.removeAttribute("aria-busy");
        row.classList.remove("is-live");
        markOlder();
        scroll();
        return;
      }
    }
    appendOwner(text || "");
  }

  // C1 · Live listening block with large right-aligned transcript + thin blue meter.
  function ensureListening() {
    const root = transcriptEl();
    if (!root) return null;
    hideWelcome();
    if (!listenEl) {
      listenEl = document.createElement("div");
      listenEl.className = "listen-live";
      listenEl.id = "listen-live";
      const bars = Array.from({ length: 34 }, (_, i) => {
        const op = (0.35 + (0.65 * i) / 34).toFixed(2);
        return `<i style="height:6px;opacity:${op}"></i>`;
      }).join("");
      listenEl.innerHTML = `<span class="who"></span><p class="live-transcript"></p>` +
        `<div class="meter" aria-hidden="true">${bars}</div><p class="listen-caption"></p>`;
      meterBars = Array.from(listenEl.querySelectorAll(".meter i"));
    }
    listenEl.querySelector(".who").textContent = tr("youLabel");
    listenEl.querySelector(".listen-caption").textContent = tr("listeningLabel");
    if (listenEl.parentElement !== root) root.appendChild(listenEl);
    scroll();
    return listenEl;
  }

  function updateListening(finalText, interimText) {
    const node = ensureListening();
    if (!node) return;
    const p = node.querySelector(".live-transcript");
    p.textContent = "";
    if (finalText) {
      p.appendChild(document.createTextNode(finalText + (interimText ? " " : "")));
    }
    if (interimText) {
      const span = document.createElement("span");
      span.className = "fade";
      span.textContent = interimText;
      p.appendChild(span);
    }
    scroll();
  }

  function setMeterLevel(rms) {
    if (!meterBars.length) return;
    const t = Date.now() / 160;
    const gain = Math.min(1, Math.max(0.08, rms * 8));
    meterBars.forEach((bar, i) => {
      const wave = 0.45 + 0.55 * Math.abs(Math.sin(t + i * 0.42));
      const h = Math.max(6, Math.round(6 + wave * gain * 36));
      bar.style.height = `${h}px`;
    });
  }

  function hideListening() {
    if (listenEl && listenEl.parentElement) {
      listenEl.parentElement.removeChild(listenEl);
    }
  }

  // Hands-free partial transcripts update C1 live view instead of creating a premature bubble.
  function partial(id, text, done) {
    if (id == null) return;
    if (done && !text) {
      hideListening();
      return;
    }
    updateListening("", text || "");
  }

  function dropPlaceholder(id) {
    if (id == null) return;
    const idx = findPendingIndex(id);
    if (idx < 0) return;
    const [{ row }] = pending.splice(idx, 1);
    if (row && row.parentElement) row.parentElement.remove();
  }

  function discard() {
    hideListening();
    while (pending.length) {
      const { row } = pending.shift();
      if (row && row.parentElement) row.parentElement.remove();
    }
  }

  function formatTime() {
    return new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }

  window.Udyam = window.Udyam || {};
  window.Udyam.chat = {
    placeholder, partial, transcript, dropPlaceholder, discard, appendSecureMarker,
    formatTime, hideWelcome, markOlder, ensureListening, updateListening, setMeterLevel, hideListening
  };
})();

/* Saathi turns, system/error notes, certificate, and text composer. */
(function () {
  "use strict";

  const U = window.Udyam;
  const el = U.el;
  const { hideWelcome, markOlder } = U.chat;

  function scrollTranscript() {
    el.transcript.scrollTop = el.transcript.scrollHeight;
  }

  function appendInTranscript(node) {
    const listen = document.getElementById("listen-live");
    if (listen && listen.parentElement === el.transcript) {
      el.transcript.insertBefore(node, listen);
    } else {
      el.transcript.appendChild(node);
    }
  }

  function appendAssistantBubble(text, lang, audioB64, replyId) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row assistant";
    row.udyamAudio = audioB64 || null;
    row.udyamChunks = [];
    row.udyamText = text;
    if (replyId) row.dataset.replyId = replyId;

    const who = document.createElement("span");
    who.className = "who acc";
    who.innerHTML = `${U.icon("wave", 16)}<span></span>`;
    who.querySelector("span").textContent = U.i18n.t("saathiName", lang);

    const body = document.createElement("p");
    body.className = "msg-text";
    body.textContent = text;

    const replayBtn = document.createElement("button");
    replayBtn.type = "button";
    replayBtn.className = "ghost replay-btn";
    replayBtn.setAttribute("aria-label", U.i18n.t("listenAgain", lang));
    replayBtn.innerHTML = `${U.icon("vol", 16)}<span></span>`;
    replayBtn.querySelector("span").textContent = U.i18n.t("playAgain", lang);
    replayBtn.addEventListener("click", () => replay(row, lang));

    row.appendChild(who);
    row.appendChild(body);
    row.appendChild(replayBtn);
    row.udyamBody = body;
    appendInTranscript(row);
    markOlder();
    scrollTranscript();
    return row;
  }

  let replays = 0;
  function replay(row, lang) {
    const speech = window.Udyam.speech;
    if (row.udyamChunks.length && U.audioQueue.supported()) {
      speech.stop();
      replays += 1;
      const id = `replay-${replays}`;
      row.udyamChunks.forEach((b64, seq) => U.audioQueue.push(id, seq, b64));
      U.audioQueue.end(id).then((played) => {
        if (played || U.audioQueue.isMuted(id)) return;
        row.udyamChunks = [];
        speech.playNow(row.udyamText, lang, row.udyamAudio);
      });
      return;
    }
    speech.playNow(row.udyamText, lang, row.udyamAudio);
  }

  function replayLast() {
    const rows = el.transcript ? Array.from(el.transcript.querySelectorAll(".msg-row.assistant[data-reply-id]")) : [];
    const last = rows.length ? rows[rows.length - 1] : null;
    if (last) replay(last, U.state.talkLang || U.state.lang);
  }

  function rowFor(replyId) {
    if (!replyId) return null;
    return Array.from(el.transcript.querySelectorAll(".msg-row.assistant"))
      .find((node) => node.dataset.replyId === replyId) || null;
  }

  function startStream(replyId, lang) {
    const row = rowFor(replyId) || appendAssistantBubble("", lang, null, replyId);
    row.classList.add("is-streaming");
    return row;
  }

  function appendDelta(replyId, text) {
    const row = rowFor(replyId) || startStream(replyId, U.state.lang);
    row.udyamText += text;
    row.udyamBody.textContent = row.udyamText;
    scrollTranscript();
  }

  function finishStream(replyId, text) {
    const row = rowFor(replyId);
    if (!row) return false;
    row.udyamText = text;
    row.udyamBody.textContent = text;
    row.classList.remove("is-streaming");
    return true;
  }

  function addBubbleAudio(replyId, b64) {
    const row = rowFor(replyId);
    if (row && b64) row.udyamChunks.push(b64);
  }

  function tile(list, label, value, wide) {
    if (value == null || value === "") return;
    const wrap = document.createElement("div");
    wrap.className = wide ? "cert-item span-2" : "cert-item";
    const dt = document.createElement("dt");
    dt.className = "cert-label";
    dt.textContent = label;
    const dd = document.createElement("dd");
    dd.className = "cert-value";
    dd.textContent = value == null ? "" : String(value);
    wrap.appendChild(dt);
    wrap.appendChild(dd);
    list.appendChild(wrap);
  }

  function cardRow(title, build) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row assistant";
    const card = document.createElement("section");
    card.className = "cert-card";
    const heading = document.createElement("h3");
    heading.className = "cert-title";
    heading.textContent = title;
    card.setAttribute("aria-label", title);
    card.appendChild(heading);
    build(card);
    row.appendChild(card);
    appendInTranscript(row);
  }

  function showSubmitted(data) {
    const lang = U.state.lang;
    const t = (key) => U.i18n.t(key, lang);
    const info = data && typeof data === "object" ? data : {};
    cardRow(t("certTitle"), (card) => {
      if (info.official !== true) {
        const sample = document.createElement("p");
        sample.className = "cert-kicker";
        sample.textContent = t("certSample");
        card.appendChild(sample);
      }
      const list = document.createElement("dl");
      list.className = "cert-list";
      tile(list, t("certUrn"), info.urn, true);
      tile(list, t("certEnterprise"), info.enterprise);
      tile(list, t("certOwner"), info.owner);
      tile(list, t("certOrg"), info.org);
      tile(list, t("certType"), info.etype);
      tile(list, t("certActivity"), info.activity);
      tile(list, t("certNic"), info.nic);
      tile(list, t("certDate"), info.date);
      card.appendChild(list);
    });
    cardRow(t("nextTitle"), (card) => {
      const list = document.createElement("ol");
      list.className = "next-steps";
      ["nextKeep", "nextUpdate", "nextItr", "nextLoans"].forEach((key) => {
        const item = document.createElement("li");
        item.textContent = t(key);
        list.appendChild(item);
      });
      card.appendChild(list);
    });
    scrollTranscript();
  }

  function appendSystemRow(text, className) {
    hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row system";
    const bubble = document.createElement("div");
    bubble.className = className;
    bubble.textContent = text;
    row.appendChild(bubble);
    appendInTranscript(row);
    scrollTranscript();
  }

  const appendSystemNote = (text) => appendSystemRow(text, "bubble-system");
  const appendErrorBubble = (text) => appendSystemRow(text, "bubble-error");

  function setThinking(on) {
    el.typingIndicator.hidden = !on;
    if (on) scrollTranscript();
  }

  function sendUserText(rawText, card) {
    const text = (rawText || "").trim();
    if (!text) return;
    const id = U.ws.nextId();
    const cardId = card === undefined ? U.readback.activeId() : card;
    window.Udyam.speech.stop();
    U.audioQueue.unlock();
    if (!U.ws.send({ type: "user_text", text, id, card: cardId })) return;
    window.Udyam.chat.placeholder(id);
  }

  function handleSendClick() {
    const val = el.textInput.value;
    if (!val.trim()) return;
    el.textInput.value = "";
    sendUserText(val);
  }

  U.messages = {
    appendAssistantBubble,
    startStream,
    appendDelta,
    finishStream,
    addBubbleAudio,
    showSubmitted,
    appendSystemNote,
    appendErrorBubble,
    setThinking,
    sendUserText,
    handleSendClick,
    replayLast
  };
})();
