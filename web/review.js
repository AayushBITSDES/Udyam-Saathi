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
    el.reviewTable.innerHTML = "";
    const lang = state.lang;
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
        const label = U.progress.fieldLabel(id);

        if (editingId === id) {
          const editWrap = document.createElement("div");
          editWrap.className = "review-edit-row";
          const helper = CARD_FIELDS.has(id) ? U.i18n.t("editCardHelper", lang) : U.i18n.t("editHelper", lang);
          editWrap.appendChild(U.readback.buildInlineEditor({
            label,
            value: f.display,
            helper,
            lang,
            onSave: (nextValue) => {
              editingId = null;
              close();
              U.messages.sendUserText(`${label}: ${nextValue}`);
            },
            onCancel: () => {
              editingId = null;
              render();
            }
          }));
          el.reviewTable.appendChild(editWrap);
          return;
        }

        const row = document.createElement("button");
        row.type = "button";
        row.className = "tr tap";
        row.dataset.field = id;
        row.innerHTML = `<span></span><b></b>${U.icon("right", 18)}`;
        row.querySelector("span").textContent = label;
        row.querySelector("b").textContent = formatDisplay(id, f.display);
        row.addEventListener("click", () => {
          if (VAULT.has(id)) {
            if (id === "aadhaar" && state.otpVerified && !state.demo) {
              U.showToast(U.i18n.t("aadhaarLockedNote", lang));
              return;
            }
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

    U.progress.renderStepBar(el.reviewStepSegs, el.reviewStepLabel, U.progress.STEPS[5], lang);
  }

  function open() {
    editingId = null;
    U.recorder.cancelRecording();
    render();
    el.reviewSheet.hidden = false;
  }

  function close() {
    editingId = null;
    if (el.reviewSheet) el.reviewSheet.hidden = true;
  }

  U.review = { open, close, render, isOpen };
})();
