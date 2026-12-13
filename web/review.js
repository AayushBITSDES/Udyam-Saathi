/* R4c · Review before the portal: tap any line to edit in place, real counts, readiness gating, and Open portal. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  let editingId = null;
  let suspended = false;
  let wasReady = false;
  let portalOk = false;
  let portalGone = false;

  const VAULT = new Set(["aadhaar", "pan", "bank_account"]);
  const CARD_FIELDS = new Set(["name", "pan_name", "pan_dob", "ifsc", "business_name"]);

  function isOpen() {
    return Boolean(el.reviewSheet && !el.reviewSheet.hidden);
  }

  function fieldsReady() {
    return Boolean(U.progress && U.progress.isReadyForPortal && U.progress.isReadyForPortal());
  }

  function isReady() {
    return fieldsReady() && !portalGone && portalOk !== false;
  }

  function formatDisplay(id, raw, lang) {
    if (!raw) return "—";
    if (VAULT.has(id)) {
      const compact = String(raw).replace(/\s+/g, "");
      if (id === "pan") return `•••••${compact.slice(-5)}`;
      return `•••• ${compact.slice(-4)}`;
    }
    return U.progress && U.progress.displayValue ? U.progress.displayValue(id, raw, lang) : raw;
  }

  function render() {
    if (!el.reviewTable) return;
    const prevInput = editingId ? el.reviewTable.querySelector(".inline-edit-input") : null;
    const prevDraft = prevInput ? prevInput.value : null;
    const prevFocused = Boolean(prevInput && document.activeElement === prevInput);
    const prevSelStart = prevFocused ? prevInput.selectionStart : null;
    const prevSelEnd = prevFocused ? prevInput.selectionEnd : null;

    el.reviewTable.innerHTML = "";
    const lang = state.lang;
    const ready = fieldsReady();
    if (el.reviewTitle) {
      el.reviewTitle.textContent = U.i18n.t(ready ? "reviewTitleReady" : "reviewTitle", lang);
    }
    if (el.reviewSub) {
      el.reviewSub.textContent = U.i18n.t(ready ? "reviewSub" : "reviewSubChat", lang);
    }

    const order = U.progress.REVIEW_ORDER;
    const filled = order.filter((id) => {
      const f = state.fields[id];
      return f && f.status !== "empty" && f.display;
    });

    if (!filled.length) {
      const empty = document.createElement("p");
      empty.className = "review-empty";
      empty.textContent = U.i18n.t("reviewEmpty", lang);
      el.reviewTable.appendChild(empty);
    } else {
      filled.forEach((id) => {
        const f = state.fields[id];
        const label = U.progress.fieldLabel(id, lang);

        if (editingId === id) {
          const editWrap = document.createElement("div");
          editWrap.className = "review-edit-row";
          const helper = CARD_FIELDS.has(id) ? U.i18n.t("editCardHelper", lang) : U.i18n.t("editHelper", lang);
          editWrap.appendChild(U.readback.buildInlineEditor({
            label,
            value: prevDraft !== null ? prevDraft : f.display,
            helper,
            lang,
            skipFocus: prevDraft !== null,
            onSave: (nextValue) => {
              editingId = null;
              close();
              U.messages.sendUserText(`${U.progress.fieldLabel(id, "en")}: ${nextValue}`, null);
            },
            onCancel: () => {
              editingId = null;
              render();
            }
          }));
          el.reviewTable.appendChild(editWrap);
          if (prevFocused) {
            const nextInput = editWrap.querySelector(".inline-edit-input");
            if (nextInput) {
              nextInput.focus();
              if (prevSelStart !== null && prevSelEnd !== null) nextInput.setSelectionRange(prevSelStart, prevSelEnd);
            }
          }
          return;
        }

        const row = document.createElement("button");
        row.type = "button";
        row.className = f.status === "pending" ? "tr tap is-pending" : "tr tap";
        row.dataset.field = id;
        row.innerHTML = `<span></span><b></b>${U.icon("right", 18)}`;
        row.querySelector("span").textContent = label;
        row.querySelector("b").textContent = formatDisplay(id, f.display, lang);
        row.addEventListener("click", () => {
          if (VAULT.has(id)) {
            close();
            U.secure.openSecureSheet(id, "");
            return;
          }
          editingId = id;
          render();
        });
        el.reviewTable.appendChild(row);
      });
    }

    const { confirmed, total } = U.progress.counts();
    const tot = document.createElement("div");
    tot.className = "tr tot";
    tot.innerHTML = `<span></span><b></b>`;
    tot.querySelector("span").textContent = U.i18n.t("reviewTotal", lang);
    tot.querySelector("b").textContent = `${confirmed} / ${total}`;
    el.reviewTable.appendChild(tot);

    U.progress.renderStepBar(el.reviewStepSegs, el.reviewStepLabel, U.progress.currentStep(), lang);
  }

  function open() {
    editingId = null;
    suspended = false;
    U.recorder.cancelRecording();
    render();
    el.reviewSheet.hidden = false;
    U.modal.open(el.reviewSheet, document.getElementById("btn-menu"));
  }

  function close() {
    editingId = null;
    suspended = false;
    if (!el.reviewSheet) return;
    el.reviewSheet.hidden = true;
    U.modal.close(el.reviewSheet);
  }

  // The language picker opens over Review: step aside, keeping any edit draft, and come back after.
  function suspend() {
    if (!isOpen()) return;
    suspended = true;
    el.reviewSheet.hidden = true;
    U.modal.sync();  // Still open underneath (same opener); the picker is live meanwhile.
  }

  function resume() {
    if (!suspended) return;
    suspended = false;
    el.reviewSheet.hidden = false;
    U.modal.sync();
    render();
  }

  // Chat card offering the Review screen once every required field is confirmed and Submit is unlocked.
  function prompt() {
    if (!el.transcript) return;
    U.chat.hideWelcome();
    const row = document.createElement("div");
    row.className = "msg-row assistant";
    const card = document.createElement("section");
    card.className = "readback-card review-prompt";
    const title = document.createElement("p");
    title.className = "rb-label";
    title.dataset.i18n = "reviewReady";
    title.textContent = U.tr("reviewReady");
    const text = document.createElement("p");
    text.className = "rb-q";
    text.dataset.i18n = "reviewReadyText";
    text.textContent = U.tr("reviewReadyText");
    const pair = document.createElement("div");
    pair.className = "pair";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "yes review-open";
    btn.dataset.i18n = "reviewOpen";
    btn.textContent = U.tr("reviewOpen");
    btn.addEventListener("click", open);
    pair.appendChild(btn);
    card.append(title, text, pair);
    row.appendChild(card);
    el.transcript.appendChild(row);
    el.transcript.scrollTop = el.transcript.scrollHeight;
  }

  function update() {
    const ready = isReady();
    if (ready && !wasReady) prompt();
    wasReady = ready;
    if (isOpen()) render();
  }

  function portalState(ready) {
    if (portalGone) return;
    portalOk = ready;
    update();
  }

  function portalAvailable(target, available) {
    portalGone = !available;
    portalOk = available && target === "official" ? null : false;
    if (portalGone) close();
    update();
  }

  function reset() {
    wasReady = false;
    if (portalOk !== null) portalOk = false;
    close();
  }

  // Opens the portal and scrolls Submit into view when ready (practice form only). Only scrolls: the owner presses Submit.
  function goToSubmit() {
    close();
    U.portal.switchTab("portal");
    if (!isReady()) return;
    if (state.portalMode !== "browser") U.portal.postToPortal({ type: "show_submit" });
    else if (state.portalTarget !== "official") U.ws.send({ type: "portal_input", kind: "show_submit" });
  }

  document.addEventListener("keydown", (e) => {
    if (!isOpen() || e.key !== "Tab") return;
    const items = Array.from(el.reviewSheet.querySelectorAll(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )).filter((n) => !n.hidden && n.getClientRects().length > 0);
    if (!items.length) return;
    const first = items[0], last = items[items.length - 1];
    if (e.shiftKey && (document.activeElement === first || !el.reviewSheet.contains(document.activeElement))) {
      e.preventDefault();
      last.focus({ preventScroll: true });
    } else if (!e.shiftKey && (document.activeElement === last || !el.reviewSheet.contains(document.activeElement))) {
      e.preventDefault();
      first.focus({ preventScroll: true });
    }
  });

  U.review = { open, close, render, isOpen, isReady, update, reset, portalState, portalAvailable, goToSubmit, suspend, resume };
})();
