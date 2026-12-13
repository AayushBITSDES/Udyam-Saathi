/* 6-step form progress, bubble-free read-back (C2) with inline edit (C3), and "What the AI sees". */

/* Form fields, real-count progress, and 6-step progress mapping. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  const FIELD_GROUPS = [
    {
      id: "identity",
      fields: [
        { id: "aadhaar", label: "Aadhaar" },
        { id: "name", label: "Name" },
        { id: "mobile", label: "Mobile" },
        { id: "email", label: "Email" },
        { id: "social_category", label: "Social category" },
        { id: "gender", label: "Gender" },
        { id: "divyang", label: "Divyang" }
      ]
    },
    {
      id: "pan_money",
      fields: [
        { id: "organisation_type", label: "Organisation type" },
        { id: "pan", label: "PAN" },
        { id: "pan_name", label: "PAN name" },
        { id: "pan_dob", label: "PAN DOB" },
        { id: "itr_filed", label: "ITR filed" },
        { id: "gstin", label: "GSTIN" },
        { id: "investment", label: "Investment (₹)" },
        { id: "turnover", label: "Turnover (₹)" }
      ]
    },
    {
      id: "business",
      fields: [
        { id: "business_name", label: "Business" },
        { id: "incorporation_date", label: "Inc. date" },
        { id: "start_date", label: "Start date" },
        { id: "activity", label: "Activity" },
        { id: "nic_code", label: "NIC code" },
        { id: "workers_male", label: "Male staff" },
        { id: "workers_female", label: "Female staff" },
        { id: "workers_other", label: "Other staff" }
      ]
    },
    {
      id: "address",
      fields: [
        { id: "address_flat", label: "Flat / door" },
        { id: "address_premises", label: "Premises" },
        { id: "address_village", label: "Village / town" },
        { id: "address_block", label: "Block" },
        { id: "address_road", label: "Road / street" },
        { id: "address_city", label: "City" },
        { id: "pin", label: "PIN code" },
        { id: "state", label: "State" },
        { id: "district", label: "District" }
      ]
    },
    {
      id: "other",
      fields: [
        { id: "bank_name", label: "Bank" },
        { id: "ifsc", label: "IFSC" },
        { id: "bank_account", label: "Bank account" }
      ]
    }
  ];

  // Ordered field IDs for Review table (most important first, then full details).
  const REVIEW_ORDER = [
    "name", "aadhaar", "pan", "pan_name", "pan_dob", "organisation_type",
    "business_name", "activity", "nic_code", "mobile", "email",
    "social_category", "gender", "divyang", "itr_filed", "gstin",
    "investment", "turnover", "address_flat", "address_premises",
    "address_village", "address_block", "address_road", "address_city",
    "pin", "state", "district", "incorporation_date", "start_date",
    "bank_name", "ifsc", "bank_account", "workers_male", "workers_female", "workers_other"
  ];

  const ALL_FIELD_IDS = FIELD_GROUPS.flatMap((g) => g.fields.map((f) => f.id));

  /* 6-step mapping from the 35 Udyam fields (31 required + 4 optional):
     Step 1: Aadhaar & Name (aadhaar, name)
     Step 2: PAN & Entity (organisation_type, pan, pan_name, pan_dob, itr_filed, gstin)
     Step 3: About you & Enterprise (mobile, email, social_category, gender, divyang, business_name)
     Step 4: Address (address_*, pin, state, district; premises/block/road optional)
     Step 5: Bank & Work (investment, turnover, dates, bank_*, ifsc, activity, nic_code, workers_*; workers_other optional)
     Step 6: Review (all required fields confirmed; ready for the portal) */
  const STEPS = [
    { n: 1, key: "step1Label", required: ["aadhaar", "name"] },
    { n: 2, key: "step2Label", required: ["organisation_type", "pan", "pan_name", "pan_dob", "itr_filed", "gstin"] },
    { n: 3, key: "step3Label", required: ["mobile", "email", "social_category", "gender", "divyang", "business_name"] },
    { n: 4, key: "step4Label", required: ["address_flat", "address_village", "address_city", "pin", "state", "district"] },
    { n: 5, key: "step5Label", required: ["investment", "turnover", "incorporation_date", "start_date", "bank_name", "ifsc", "bank_account", "activity", "nic_code", "workers_male", "workers_female"] },
    { n: 6, key: "step6Label", required: [] }
  ];

  function fieldLabel(name) {
    const id = String(name || "");
    for (let g = 0; g < FIELD_GROUPS.length; g += 1) {
      const fields = FIELD_GROUPS[g].fields;
      for (let i = 0; i < fields.length; i += 1) {
        if (fields[i].id === id) return fields[i].label;
      }
    }
    return id;
  }

  function resetFieldState() {
    ALL_FIELD_IDS.forEach((id) => {
      state.fields[id] = { status: "empty", display: "" };
    });
    updateProgressSummary();
  }

  function currentStep() {
    for (let i = 0; i < 5; i += 1) {
      const step = STEPS[i];
      const missing = step.required.some((id) => state.fields[id]?.status !== "confirmed");
      if (missing) return step;
    }
    return STEPS[5];
  }

  function stepForKind(kind) {
    if (kind === "aadhaar") return STEPS[0];
    if (kind === "pan") return STEPS[1];
    if (kind === "bank_account") return STEPS[4];
    if (kind === "otp") return state.otpBox === "final" ? STEPS[5] : STEPS[0];
    if (kind === "mobile" || kind === "email") return STEPS[2];
    if (kind === "pin") return STEPS[3];
    if (kind === "ifsc") return STEPS[4];
    return currentStep();
  }

  function renderStepBar(segsEl, labelEl, step, lang) {
    if (!segsEl || !labelEl || !step) return;
    const code = lang || state.lang;
    const bars = segsEl.querySelectorAll("i");
    bars.forEach((bar, idx) => bar.classList.toggle("on", idx < step.n));
    const name = U.i18n.t(step.key, code);
    labelEl.textContent = U.i18n.t("stepOf", code)
      .replace("{n}", String(step.n))
      .replace("{label}", name);
  }

  function counts() {
    let confirmed = 0;
    let pending = 0;
    ALL_FIELD_IDS.forEach((id) => {
      const st = state.fields[id]?.status;
      if (st === "confirmed") confirmed += 1;
      else if (st === "pending") pending += 1;
    });
    return { confirmed, pending, total: ALL_FIELD_IDS.length };
  }

  function updateFieldUI(name, status, display) {
    if (!Object.prototype.hasOwnProperty.call(state.fields, name)) return;
    state.fields[name] = { status, display: display || "" };
    if (el.stepBar && el.stepBar.hidden && (status === "confirmed" || status === "pending")) {
      el.stepBar.hidden = false;
    }
    updateProgressSummary();
    if (U.review && U.review.isOpen()) U.review.render();
  }

  function updateProgressSummary() {
    const step = currentStep();
    renderStepBar(el.stepSegs, el.stepLabel, step);
    if (U.review) {
      renderStepBar(el.reviewStepSegs, el.reviewStepLabel, STEPS[5]);
    }
  }

  function renderProgressCard() {
    updateProgressSummary();
  }

  U.progress = {
    resetFieldState, renderProgressCard, updateFieldUI, updateProgressSummary,
    fieldLabel, currentStep, stepForKind, renderStepBar, counts,
    ALL_FIELD_IDS, REVIEW_ORDER, STEPS
  };
})();

/* Bubble-free Read-back (C2) and inline edit-in-place (C3). */
(function () {
  "use strict";

  const U = window.Udyam;
  const el = U.el;
  const CARD_FIELDS = new Set(["name", "pan_name", "pan_dob", "ifsc", "business_name"]);

  function findCard(id) {
    if (!el.transcript) return null;
    if (id) {
      const cards = el.transcript.querySelectorAll(".readback-card[data-card-id]");
      for (let i = cards.length - 1; i >= 0; i -= 1) {
        if (cards[i].dataset.cardId === String(id)) return cards[i];
      }
      return null;
    }
    const open = el.transcript.querySelectorAll(".readback-card:not(.is-confirmed):not(.is-cancelled)");
    return open.length ? open[open.length - 1] : null;
  }

  function setEditHint(active, lang) {
    if (!U.live || !U.live.setHintOverride) return;
    if (active === "edit") U.live.setHintOverride(U.i18n.t("editHint", lang));
    else if (active === "readback") U.live.setHintOverride(U.i18n.t("readbackHint", lang));
    else U.live.setHintOverride("");
  }

  function cancelOpenCards() {
    if (!el.transcript) return;
    let hadOpen = false;
    el.transcript.querySelectorAll(".readback-card:not(.is-confirmed):not(.is-cancelled)").forEach((card) => {
      hadOpen = true;
      card.classList.add("is-cancelled");
      card.querySelectorAll("button").forEach((btn) => { btn.disabled = true; });
    });
    if (hadOpen) setEditHint("", U.state.lang);
  }

  function activeId() {
    if (!el.transcript) return null;
    const open = el.transcript.querySelectorAll(".readback-card[data-card-id]:not(.is-confirmed):not(.is-cancelled)");
    return open.length ? open[open.length - 1].dataset.cardId : null;
  }

  // Shared C3 inline editor used by both Read-back Change and Review table rows.
  function buildInlineEditor({ label, value, helper, lang, onSave, onCancel }) {
    const code = lang || U.state.lang;
    const wrap = document.createElement("div");
    wrap.className = "inline-edit-wrap";

    if (label) {
      const lbl = document.createElement("p");
      lbl.className = "rb-label";
      lbl.textContent = label;
      wrap.appendChild(lbl);
    }

    const box = document.createElement("div");
    box.className = "inline-edit";
    const input = document.createElement("input");
    input.type = "text";
    input.className = "inline-edit-input";
    input.value = value || "";
    input.setAttribute("aria-label", label || U.i18n.t("changeBtn", code));

    const clearBtn = document.createElement("button");
    clearBtn.type = "button";
    clearBtn.className = "inline-edit-clear";
    clearBtn.setAttribute("aria-label", U.i18n.t("clearField", code));
    clearBtn.innerHTML = U.icon("x", 18);
    clearBtn.addEventListener("click", () => {
      input.value = "";
      input.focus();
    });

    box.appendChild(input);
    box.appendChild(clearBtn);
    wrap.appendChild(box);

    if (helper) {
      const help = document.createElement("p");
      help.className = "inline-edit-helper";
      help.textContent = helper;
      wrap.appendChild(help);
    }

    const pair = document.createElement("div");
    pair.className = "pair";

    const saveBtn = document.createElement("button");
    saveBtn.type = "button";
    saveBtn.className = "yes inline-edit-save";
    saveBtn.innerHTML = `${U.icon("check", 18)}<span></span>`;
    saveBtn.querySelector("span").textContent = U.i18n.t("saveBtn", code);

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "no inline-edit-cancel";
    cancelBtn.textContent = U.i18n.t("cancel", code);

    const submit = () => {
      const next = input.value.trim();
      if (!next) {
        input.focus();
        return;
      }
      onSave(next);
    };

    saveBtn.addEventListener("click", submit);
    cancelBtn.addEventListener("click", onCancel);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); submit(); }
      else if (e.key === "Escape") { e.preventDefault(); onCancel(); }
    });

    pair.appendChild(saveBtn);
    pair.appendChild(cancelBtn);
    wrap.appendChild(pair);
    setTimeout(() => {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }, 20);
    return wrap;
  }

  function append(msg) {
    if (!msg || typeof msg !== "object" || !el.transcript) return;
    U.chat.hideWelcome();
    cancelOpenCards();

    const lang = U.i18n.normalize(msg.lang);
    const cardId = msg.id == null ? "" : String(msg.id);
    const rows = Array.isArray(msg.items) ? msg.items.filter((i) => i && typeof i === "object") : [];

    const row = document.createElement("div");
    row.className = "msg-row assistant";

    const card = document.createElement("section");
    card.className = "readback-card";
    if (cardId) card.dataset.cardId = cardId;
    card.dataset.lang = lang;
    card.setAttribute("aria-label", U.i18n.t("pleaseCheck", lang));

    const who = document.createElement("span");
    who.className = "who acc";
    who.innerHTML = `${U.icon("wave", 16)}<span></span>`;
    who.querySelector("span").textContent = U.i18n.t("saathiName", lang);
    card.appendChild(who);

    const bodySlot = document.createElement("div");
    bodySlot.className = "rb-body-slot";
    bodySlot.style.width = "100%";
    card.appendChild(bodySlot);

    function labelFor(item) {
      if (item.name === "name") return U.i18n.t("nameOnAadhaarLabel", lang);
      return U.progress.fieldLabel(item.name);
    }

    function renderConfirmView() {
      bodySlot.innerHTML = "";
      card.classList.remove("is-editing");
      setEditHint(card.classList.contains("is-confirmed") || card.classList.contains("is-cancelled") ? "" : "readback", lang);

      if (rows.length === 1) {
        const item = rows[0];
        const lbl = document.createElement("p");
        lbl.className = "rb-label";
        lbl.textContent = labelFor(item);
        const big = document.createElement("p");
        big.className = "rb-big";
        big.textContent = item.display == null ? "" : String(item.display);
        const q = document.createElement("p");
        q.className = "rb-q";
        q.textContent = item.name === "name"
          ? U.i18n.t("readbackMatchCardQ", lang)
          : U.i18n.t("readbackConfirmQ", lang);
        bodySlot.appendChild(lbl);
        bodySlot.appendChild(big);
        bodySlot.appendChild(q);
      } else {
        const SECTION_KEYS = { owner: "secOwner", business: "secBusiness", address: "secAddress", money: "secMoney" };
        const sections = (Array.isArray(msg.sections) ? msg.sections : [])
          .map((key) => SECTION_KEYS[key] && U.i18n.t(SECTION_KEYS[key], lang)).filter(Boolean);
        if (sections.length) {
          const secLbl = document.createElement("p");
          secLbl.className = "rb-label";
          secLbl.textContent = sections.join(" · ");
          bodySlot.appendChild(secLbl);
        }
        const multi = document.createElement("div");
        multi.className = "rb-multi";
        rows.forEach((item) => {
          const itemBtn = document.createElement("button");
          itemBtn.type = "button";
          itemBtn.className = "rb-item-btn";
          itemBtn.innerHTML = `<span></span><b></b>${U.icon("pencil", 15)}`;
          itemBtn.querySelector("span").textContent = labelFor(item);
          itemBtn.querySelector("b").textContent = item.display == null ? "" : String(item.display);
          itemBtn.addEventListener("click", () => {
            if (card.classList.contains("is-confirmed") || card.classList.contains("is-cancelled")) return;
            renderEditView(item);
          });
          multi.appendChild(itemBtn);
        });
        const q = document.createElement("p");
        q.className = "rb-q";
        q.textContent = U.i18n.t("readbackConfirmQ", lang);
        bodySlot.appendChild(multi);
        bodySlot.appendChild(q);
      }

      const pair = document.createElement("div");
      pair.className = "pair";

      const yesBtn = document.createElement("button");
      yesBtn.type = "button";
      yesBtn.className = "yes readback-yes-btn";
      yesBtn.innerHTML = `${U.icon("check", 18)}<span></span>`;
      yesBtn.querySelector("span").textContent = U.i18n.t("correctBtn", lang);
      yesBtn.disabled = !cardId || card.classList.contains("is-confirmed") || card.classList.contains("is-cancelled");
      yesBtn.addEventListener("click", () => {
        if (yesBtn.disabled || !cardId) return;
        if (U.ws.send({ type: "readback_yes", card: cardId })) {
          yesBtn.disabled = true;
        }
      });

      const changeBtn = document.createElement("button");
      changeBtn.type = "button";
      changeBtn.className = "no readback-change-btn";
      changeBtn.innerHTML = `${U.icon("pencil", 16)}<span></span>`;
      changeBtn.querySelector("span").textContent = U.i18n.t("changeBtn", lang);
      changeBtn.disabled = card.classList.contains("is-confirmed") || card.classList.contains("is-cancelled");
      changeBtn.addEventListener("click", () => {
        if (rows.length) renderEditView(rows[0]);
      });

      pair.appendChild(yesBtn);
      pair.appendChild(changeBtn);
      bodySlot.appendChild(pair);

      const replayBtn = document.createElement("button");
      replayBtn.type = "button";
      replayBtn.className = "ghost rb-replay";
      replayBtn.innerHTML = `${U.icon("vol", 17)}<span></span>`;
      replayBtn.querySelector("span").textContent = U.i18n.t("playAgain", lang);
      replayBtn.addEventListener("click", () => U.messages.replayLast());
      bodySlot.appendChild(replayBtn);
    }

    function renderEditView(item) {
      if (!item) return;
      if (item.name === "aadhaar" || item.name === "pan" || item.name === "bank_account") {
        U.secure.openSecureSheet(item.name, "");
        return;
      }
      bodySlot.innerHTML = "";
      card.classList.add("is-editing");
      setEditHint("edit", lang);
      const lbl = labelFor(item);
      const helper = CARD_FIELDS.has(item.name) ? U.i18n.t("editCardHelper", lang) : U.i18n.t("editHelper", lang);
      const editor = buildInlineEditor({
        label: lbl,
        value: item.display == null ? "" : String(item.display),
        helper,
        lang,
        onSave: (nextValue) => {
          setEditHint("", lang);
          // Same path as a typed correction so only confirmed values reach the portal.
          U.messages.sendUserText(`${U.progress.fieldLabel(item.name)}: ${nextValue}`, cardId || null);
          renderConfirmView();
        },
        onCancel: () => renderConfirmView()
      });
      bodySlot.appendChild(editor);
    }

    renderConfirmView();
    row.appendChild(card);
    const listen = document.getElementById("listen-live");
    if (listen && listen.parentElement === el.transcript) el.transcript.insertBefore(row, listen);
    else el.transcript.appendChild(row);
    U.chat.markOlder();
    el.transcript.scrollTop = el.transcript.scrollHeight;
  }

  function confirm(id) {
    const card = findCard(id);
    if (!card) return;
    card.classList.remove("is-cancelled", "is-editing");
    card.classList.add("is-confirmed");
    setEditHint("", U.state.lang);
    const btn = card.querySelector(".readback-yes-btn");
    if (btn) {
      btn.disabled = true;
      const span = btn.querySelector("span");
      if (span) span.textContent = U.i18n.t("confirmedBtn", card.dataset.lang);
      else btn.textContent = U.i18n.t("confirmedBtn", card.dataset.lang);
    }
    const chg = card.querySelector(".readback-change-btn");
    if (chg) chg.disabled = true;
  }

  function tap(id) {
    const card = findCard(id);
    if (!card || card.classList.contains("is-confirmed") || card.classList.contains("is-cancelled")) return;
    const btn = card.querySelector(".readback-yes-btn");
    if (!btn || btn.disabled) return;
    btn.classList.add("is-pressed");
    setTimeout(() => {
      btn.classList.remove("is-pressed");
      if (!btn.disabled && !card.classList.contains("is-confirmed") && !card.classList.contains("is-cancelled")) {
        btn.click();
      }
    }, 180);
  }

  function cancel(id) {
    const card = findCard(id);
    if (!card || card.classList.contains("is-confirmed")) return;
    card.classList.add("is-cancelled");
    setEditHint("", U.state.lang);
    card.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  }

  U.readback = { append, confirm, cancel, tap, activeId, deactivateAll: cancelOpenCards, buildInlineEditor };
})();

/* "What the AI sees" panel. */
(function () {
  "use strict";

  const U = window.Udyam;
  const el = U.el;
  let text = null;

  function render() {
    el.aiViewText.textContent = text === null ? U.tr("aiViewEmpty") : (text || U.tr("aiViewBlank"));
  }

  function reset() {
    text = null;
    render();
  }

  function setText(value) {
    text = typeof value === "string" ? value : "";
    render();
  }

  function toggle() {
    const open = el.aiViewPanel.hidden;
    el.aiViewPanel.hidden = !open;
    el.btnAiView.setAttribute("aria-expanded", String(open));
  }

  function close() {
    el.aiViewPanel.hidden = true;
    el.btnAiView.setAttribute("aria-expanded", "false");
  }

  U.aiView = { setText, reset, toggle, close, render };
})();
