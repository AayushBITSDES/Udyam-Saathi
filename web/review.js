/* R4c · Review before the portal: tap any line to edit in place, real counts, and Open portal. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  let editingId = null;

  const VAULT = new Set(["aadhaar", "pan", "bank_account"]);
  const CARD_FIELDS = new Set(["name", "pan_name", "pan_dob", "ifsc", "business_name"]);

  function isOpen() {
    return Boolean(el.reviewSheet && !el.reviewSheet.hidden);
  }

  function formatDisplay(id, raw) {
    if (!raw) return "—";
    if (VAULT.has(id)) {
      const compact = String(raw).replace(/\s+/g, "");
      if (id === "pan") return `•••••${compact.slice(-5)}`;
      return `•••• ${compact.slice(-4)}`;
    }
    return raw;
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
    const ready = U.progress.isReadyForPortal ? U.progress.isReadyForPortal() : false;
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
        row.querySelector("b").textContent = formatDisplay(id, f.display);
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

  let suspended = false;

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

  U.review = { open, close, render, isOpen, suspend, resume };
})();
