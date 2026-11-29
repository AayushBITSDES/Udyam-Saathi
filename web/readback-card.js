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
    if (el.welcomeCard && !el.welcomeCard.hidden) el.welcomeCard.hidden = true;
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
    const SECTION_KEYS = { owner: "secOwner", business: "secBusiness", address: "secAddress", money: "secMoney" };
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
