/* Cards and panels in the chat: field progress, the read-back card, and what the AI sees. */

/* Field progress card: groups, chips, and the confirmed/pending count. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  // Field ids by group. Names come from i18n-fields.js: "grp..." for a group, "f_" plus the id for a field.
  const FIELD_GROUPS = [
    { title: "grpIdentity", fields: ["aadhaar", "name", "mobile", "email", "social_category", "gender", "divyang"] },
    {
      title: "grpPanMoney",
      fields: ["organisation_type", "pan", "pan_name", "pan_dob", "itr_filed", "gstin", "investment", "turnover"]
    },
    {
      title: "grpBusiness",
      fields: ["business_name", "incorporation_date", "start_date", "activity", "nic_code",
        "workers_male", "workers_female", "workers_other"]
    },
    {
      title: "grpAddress",
      fields: ["address_flat", "address_premises", "address_village", "address_block", "address_road",
        "address_city", "pin", "state", "district"]
    },
    { title: "grpOther", fields: ["bank_name", "ifsc", "bank_account"] }
  ];

  const ALL_FIELD_IDS = FIELD_GROUPS.flatMap((g) => g.fields);

  // A field's name in the given language (the owner's when omitted), English when it has no translation.
  function fieldLabel(name, lang) {
    const id = String(name || "");
    if (!ALL_FIELD_IDS.includes(id)) return id;
    return U.i18n.t(`f_${id}`, lang || state.lang) || id;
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
      titleEl.dataset.i18n = group.title; // applyLang re-labels it when the language changes.
      titleEl.textContent = U.tr(group.title);
      groupEl.appendChild(titleEl);

      const chipsEl = document.createElement("div");
      chipsEl.className = "field-chips";

      group.fields.forEach((id) => {
        const chip = document.createElement("div");
        chip.className = "field-chip";
        chip.id = `chip-${id}`;

        const icon = document.createElement("span");
        icon.className = "field-status-icon";
        icon.textContent = "•";

        const meta = document.createElement("div");
        meta.className = "field-meta";

        const label = document.createElement("span");
        label.className = "field-label";
        label.dataset.i18n = `f_${id}`;
        label.textContent = fieldLabel(id);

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

  // The form keeps English values ("Yes", "05/03/2020" or "5 March 2020"); the screen shows them in the owner's
  // language. Display only: what goes to the form and the portal stays as it is.
  const VALUE_KEYS = { Yes: "optYes", No: "optNo", Male: "optMale", Female: "optFemale", Others: "optOthers", Exempted: "optExempted" };
  const CHOICE_FIELDS = ["itr_filed", "gstin", "gender", "divyang"];
  const DATE_FIELDS = ["pan_dob", "incorporation_date", "start_date"];
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
    "November", "December"];

  function parseDate(text) {
    const numeric = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(text);
    if (numeric) return [Number(numeric[3]), Number(numeric[2]) - 1, Number(numeric[1])];
    const named = /^(\d{1,2}) ([A-Z][a-z]+) (\d{4})$/.exec(text);
    const month = named ? MONTHS.indexOf(named[2]) : -1;
    return month < 0 ? null : [Number(named[3]), month, Number(named[1])];
  }

  function displayValue(name, text, lang) {
    const code = lang || state.lang;
    if (CHOICE_FIELDS.includes(name) && VALUE_KEYS[text]) return U.i18n.t(VALUE_KEYS[text], code);
    const date = DATE_FIELDS.includes(name) ? parseDate(text) : null;
    const when = date && new Date(Date.UTC(date[0], date[1], date[2]));
    if (!when || when.getUTCMonth() !== date[1] || when.getUTCDate() !== date[2]) return text; // Not a real date.
    const locale = U.i18n.bcp47(code);
    try {
      if (Intl.DateTimeFormat.supportedLocalesOf([locale]).length) {
        // English digits in every language, as a PAN card prints them; the month in the owner's language.
        const format = new Intl.DateTimeFormat(locale, {
          day: "numeric", month: "long", year: "numeric", timeZone: "UTC", numberingSystem: "latn"
        });
        const month = format.formatToParts(when).find((part) => part.type === "month");
        if (month && !/^M?\d+$/.test(month.value)) return format.format(when);
      }
    } catch (err) {
      // Fall through to the month names in i18n-fields.js.
    }
    // A browser without this language's date data (some Chromium builds lack Punjabi): "5 <month> 2020".
    const months = U.i18n.t("months", code).split(", ");
    return months.length === 12 ? `${date[2]} ${months[date[1]]} ${date[0]}` : text;
  }

  function showValue(name) {
    const valEl = document.querySelector(`#chip-${name} .field-value`);
    if (!valEl) return;
    const display = state.fields[name] ? state.fields[name].display : "";
    valEl.textContent = display ? displayValue(name, display) : "—";
    valEl.title = valEl.textContent === "—" ? "" : valEl.textContent;
  }

  // After a language change: every chip's value in the new language.
  function refreshValues() {
    ALL_FIELD_IDS.forEach(showValue);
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

      if (status === "confirmed") {
        chip.classList.add("status-confirmed");
        icon.textContent = "✓";
      } else if (status === "pending") {
        chip.classList.add("status-pending");
        icon.textContent = "…";
      } else {
        icon.textContent = "•";
      }

      showValue(name);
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

  U.progress = {
    groups: FIELD_GROUPS, resetFieldState, renderProgressCard, updateFieldUI, updateProgressSummary, fieldLabel, displayValue, refreshValues
  };
})();

/* Interactive read-back card ("Please check" / "कृपया जाँचें") with atomic confirm button. */
(function () {
  "use strict";

  const U = window.Udyam;
  const el = U.el;

  // Read-back cards still waiting for "Correct". Other chat cards share the look (the review prompt, document cards)
  // but carry no data-readback, so closing read-back cards never touches them.
  const OPEN = ".readback-card[data-readback]:not(.is-confirmed):not(.is-cancelled)";

  function findCard(id) {
    if (!el.transcript) return null;
    if (id) {
      const cards = el.transcript.querySelectorAll(".readback-card[data-card-id]");
      for (let i = cards.length - 1; i >= 0; i -= 1) {
        if (cards[i].dataset.cardId === String(id)) return cards[i];
      }
      return null;
    }
    const open = el.transcript.querySelectorAll(OPEN);
    return open.length ? open[open.length - 1] : null;
  }

  function cancelOpenCards() {
    if (!el.transcript) return;
    el.transcript.querySelectorAll(OPEN).forEach((card) => {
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

  const messages = new WeakMap(); // card -> the server's readback message, to re-label it later.
  // One card per form section ("Business details · Address"), not one per field.
  const SECTION_KEYS = { owner: "secOwner", business: "secBusiness", address: "secAddress", money: "secMoney" };

  // Write the card's title, section, rows and button in this language. The button is kept, with its handler.
  function fill(card, btn, msg, lang) {
    card.dataset.lang = lang;
    const title = document.createElement("h3");
    title.className = "readback-title";
    title.textContent = U.i18n.t("pleaseCheck", lang);
    card.setAttribute("aria-label", title.textContent);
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
      label.textContent = U.progress.fieldLabel(name, lang);
      const value = document.createElement("dd");
      value.className = "readback-value";
      value.textContent = item.display == null ? "" : U.progress.displayValue(name, String(item.display), lang);
      wrap.appendChild(label);
      wrap.appendChild(value);
      list.appendChild(wrap);
    });

    const actions = document.createElement("div");
    actions.className = "readback-actions";
    btn.textContent = U.i18n.t("correctBtn", lang);
    actions.appendChild(btn);

    card.replaceChildren(...[title, section, list, actions].filter(Boolean));
  }

  // After a language change: the card still waiting for "Correct" in the new language. Settled cards stay as
  // they were, like the chat bubbles around them.
  function relabel(lang) {
    if (!el.transcript) return;
    const code = U.i18n.normalize(lang);
    el.transcript.querySelectorAll(OPEN).forEach((card) => {
      const msg = messages.get(card);
      const btn = card.querySelector(".readback-yes-btn");
      if (msg && btn && card.dataset.lang !== code) fill(card, btn, msg, code);
    });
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
    card.dataset.readback = "";
    if (cardId) card.dataset.cardId = cardId;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "readback-yes-btn";
    btn.disabled = !cardId;
    btn.addEventListener("click", () => {
      if (btn.disabled || !cardId) return;
      if (U.ws.send({ type: "readback_yes", card: cardId })) {
        btn.disabled = true;
      }
    });

    messages.set(card, msg);
    fill(card, btn, msg, lang);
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

  U.readback = { append, relabel, confirm, cancel, tap, activeId, deactivateAll: cancelOpenCards };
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
