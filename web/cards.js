/* Cards and panels in the chat: field progress, the read-back card, and what the AI sees. */

/* Field progress card: groups, chips, and the confirmed/pending count. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  const FIELD_GROUPS = [
    {
      id: "identity",
      title: "Identity · पहचान",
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
      title: "PAN & money · पैन और धन",
      fields: [
        { id: "organisation_type", label: "Org type" },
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
      title: "Business · व्यवसाय",
      fields: [
        { id: "business_name", label: "Enterprise name" },
        { id: "incorporation_date", label: "Inc. date" },
        { id: "start_date", label: "Start date" },
        { id: "activity", label: "Major activity" },
        { id: "nic_code", label: "NIC code" },
        { id: "workers_male", label: "Male staff" },
        { id: "workers_female", label: "Female staff" },
        { id: "workers_other", label: "Other staff" }
      ]
    },
    {
      id: "address",
      title: "Address · पता",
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
      title: "Other · बैंक व अन्य",
      fields: [
        { id: "bank_name", label: "Bank name" },
        { id: "ifsc", label: "IFSC" },
        { id: "bank_account", label: "Bank account" }
      ]
    }
  ];

  const ALL_FIELD_IDS = FIELD_GROUPS.flatMap((g) => g.fields.map((f) => f.id));
  // A plant/unit address other than the official one: shown on check cards, not counted in progress.
  const PLANT_LABELS = {
    plant_flat: "Unit flat / door", plant_premises: "Unit premises", plant_village: "Unit village / town",
    plant_block: "Unit block", plant_road: "Unit road / street", plant_city: "Unit city", plant_pin: "Unit PIN code",
    plant_state: "Unit state", plant_district: "Unit district"
  };

  function fieldLabel(name) {
    const id = String(name || "");
    if (Object.prototype.hasOwnProperty.call(PLANT_LABELS, id)) return PLANT_LABELS[id];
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
  }

  function renderProgressCard() {
    el.progressBody.innerHTML = "";
    FIELD_GROUPS.forEach((group) => {
      const groupEl = document.createElement("div");
      groupEl.className = "field-group";

      const titleEl = document.createElement("div");
      titleEl.className = "field-group-title";
      titleEl.textContent = group.title;
      groupEl.appendChild(titleEl);

      const chipsEl = document.createElement("div");
      chipsEl.className = "field-chips";

      group.fields.forEach((f) => {
        const chip = document.createElement("div");
        chip.className = "field-chip";
        chip.id = `chip-${f.id}`;

        const icon = document.createElement("span");
        icon.className = "field-status-icon";
        icon.textContent = "•";

        const meta = document.createElement("div");
        meta.className = "field-meta";

        const label = document.createElement("span");
        label.className = "field-label";
        label.textContent = f.label;

        const value = document.createElement("span");
        value.className = "field-value";
        value.textContent = "—";

        meta.appendChild(label);
        meta.appendChild(value);
        chip.appendChild(icon);
        chip.appendChild(meta);
        chipsEl.appendChild(chip);
      });

      groupEl.appendChild(chipsEl);
      el.progressBody.appendChild(groupEl);
    });
    updateProgressSummary();
  }

  function updateFieldUI(name, status, display) {
    if (!Object.prototype.hasOwnProperty.call(state.fields, name)) {
      return;
    }
    state.fields[name] = { status, display: display || "" };

    const chip = document.getElementById(`chip-${name}`);
    if (chip) {
      chip.classList.remove("status-pending", "status-confirmed");
      const icon = chip.querySelector(".field-status-icon");
      const valEl = chip.querySelector(".field-value");

      if (status === "confirmed") {
        chip.classList.add("status-confirmed");
        icon.textContent = "✓";
      } else if (status === "pending") {
        chip.classList.add("status-pending");
        icon.textContent = "…";
      } else {
        icon.textContent = "•";
      }

      valEl.textContent = display ? display : "—";
      valEl.title = display || "";
    }
    updateProgressSummary();
  }

  function updateProgressSummary() {
    let confirmed = 0;
    let pending = 0;
    ALL_FIELD_IDS.forEach((id) => {
      const st = state.fields[id]?.status;
      if (st === "confirmed") confirmed += 1;
      else if (st === "pending") pending += 1;
    });
    const total = ALL_FIELD_IDS.length;
    if (el.progressCard) {
      el.progressCard.hidden = confirmed === 0 && pending === 0;
    }
    el.progressCount.textContent = pending > 0
      ? U.tr("progressPending")
        .replaceAll("{confirmed}", String(confirmed))
        .replaceAll("{total}", String(total))
        .replaceAll("{pending}", String(pending))
      : `${confirmed} / ${total}`;
    el.progressFill.style.width = `${Math.round((confirmed / total) * 100)}%`;
  }

  U.progress = { resetFieldState, renderProgressCard, updateFieldUI, updateProgressSummary, fieldLabel };
})();

/* Interactive read-back card ("Please check" / "कृपया जाँचें") with atomic confirm button. */
(function () {
  "use strict";

  const U = window.Udyam;
  const el = U.el;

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

  function cancelOpenCards() {
    if (!el.transcript) return;
    el.transcript.querySelectorAll(".readback-card:not(.is-confirmed):not(.is-cancelled)").forEach((card) => {
      card.classList.add("is-cancelled");
      const btn = card.querySelector(".readback-yes-btn");
      if (btn) btn.disabled = true;
    });
  }

  // Id of the newest card that is still active, or null. Sent with each owner message.
  function activeId() {
    if (!el.transcript) return null;
    const open = el.transcript.querySelectorAll(".readback-card[data-card-id]:not(.is-confirmed):not(.is-cancelled)");
    return open.length ? open[open.length - 1].dataset.cardId : null;
  }

  function append(msg) {
    if (!msg || typeof msg !== "object" || !el.transcript) return;
    U.chat.hideWelcome();
    cancelOpenCards();

    const lang = U.i18n.normalize(msg.lang);
    const cardId = msg.id == null ? "" : String(msg.id);

    const row = document.createElement("div");
    row.className = "msg-row assistant";

    const card = document.createElement("section");
    card.className = "readback-card";
    if (cardId) card.dataset.cardId = cardId;
    card.dataset.lang = lang;

    const title = document.createElement("h3");
    title.className = "readback-title";
    title.textContent = U.i18n.t("pleaseCheck", lang);
    card.setAttribute("aria-label", title.textContent);
    // One card per form section ("Business details · Address"), not one per field.
    const SECTION_KEYS = { owner: "secOwner", business: "secBusiness", address: "secAddress", plant: "secPlant", money: "secMoney" };
    const sections = (Array.isArray(msg.sections) ? msg.sections : [])
      .map((key) => SECTION_KEYS[key] && U.i18n.t(SECTION_KEYS[key], lang)).filter(Boolean);
    let section = null;
    if (sections.length) {
      section = document.createElement("span");
      section.className = "readback-section";
      section.textContent = sections.join(" · ");
    }

    const list = document.createElement("dl");
    list.className = "readback-list";
    const rows = Array.isArray(msg.items) ? msg.items : [];
    rows.forEach((item) => {
      if (!item || typeof item !== "object") return;
      const name = typeof item.name === "string" ? item.name : "";
      const wrap = document.createElement("div");
      wrap.className = "readback-item";
      const label = document.createElement("dt");
      label.className = "readback-label";
      label.textContent = U.progress.fieldLabel(name);
      const value = document.createElement("dd");
      value.className = "readback-value";
      value.textContent = item.display == null ? "" : String(item.display);
      wrap.appendChild(label);
      wrap.appendChild(value);
      list.appendChild(wrap);
    });

    const actions = document.createElement("div");
    actions.className = "readback-actions";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "readback-yes-btn";
    btn.textContent = U.i18n.t("correctBtn", lang);
    btn.disabled = !cardId;
    btn.addEventListener("click", () => {
      if (btn.disabled || !cardId) return;
      if (U.ws.send({ type: "readback_yes", card: cardId })) {
        btn.disabled = true;
      }
    });
    actions.appendChild(btn);

    card.appendChild(title);
    if (section) card.appendChild(section);
    card.appendChild(list);
    card.appendChild(actions);
    row.appendChild(card);
    el.transcript.appendChild(row);
    el.transcript.scrollTop = el.transcript.scrollHeight;
  }

  function confirm(id) {
    const card = findCard(id);
    if (!card) return;
    card.classList.remove("is-cancelled");
    card.classList.add("is-confirmed");
    const btn = card.querySelector(".readback-yes-btn");
    if (btn) {
      btn.disabled = true;
      btn.textContent = U.i18n.t("confirmedBtn", card.dataset.lang);
    }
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
    const btn = card.querySelector(".readback-yes-btn");
    if (btn) btn.disabled = true;
  }

  U.readback = { append, confirm, cancel, tap, activeId, deactivateAll: cancelOpenCards };
})();

/* "What the AI sees" panel. Its copy is in base.js and follows the owner's language. */
(function () {
  "use strict";

  const U = window.Udyam;
  const el = U.el;
  let text = null; // null: nothing sent yet, so the explanation shows.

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
