/* Bubble-free Read-back (C2), inline edit-in-place (C3), and "What the AI sees". */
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
      card.classList.remove("is-editing");
      card.classList.add("is-cancelled");
      card.querySelectorAll("button").forEach((btn) => { btn.disabled = true; });
    });
    if (hadOpen) setEditHint("", U.state.lang);
  }

  function activeId() {
    if (!el.transcript) return null;
    // Exclude cards in inline edit mode so hands-free audio cannot confirm the pre-edit value.
    const open = el.transcript.querySelectorAll(
      ".readback-card[data-card-id]:not(.is-confirmed):not(.is-cancelled):not(.is-editing)"
    );
    return open.length ? open[open.length - 1].dataset.cardId : null;
  }

  // Shared C3 inline editor used by both Read-back Change and Review table rows.
  function buildInlineEditor({ label, value, helper, lang, onSave, onCancel, skipFocus }) {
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
    input.value = value == null ? "" : String(value);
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
    if (!skipFocus) {
      setTimeout(() => {
        input.focus();
        input.setSelectionRange(input.value.length, input.value.length);
      }, 20);
    }
    return wrap;
  }

  function append(msg) {
    if (!msg || typeof msg !== "object" || !el.transcript) return;
    U.chat.hideWelcome();
    cancelOpenCards();

    let cardLang = U.i18n.normalize(msg.lang || U.state.lang);
    const cardId = msg.id == null ? "" : String(msg.id);
    const rows = Array.isArray(msg.items) ? msg.items.filter((i) => i && typeof i === "object") : [];
    let editingItem = null;

    const row = document.createElement("div");
    row.className = "msg-row assistant";

    const card = document.createElement("section");
    card.className = "readback-card";
    if (cardId) card.dataset.cardId = cardId;
    card.dataset.lang = cardLang;
    card.setAttribute("aria-label", U.i18n.t("pleaseCheck", cardLang));

    const who = document.createElement("span");
    who.className = "who acc";
    who.innerHTML = `${U.icon("wave", 16)}<span></span>`;
    who.querySelector("span").textContent = U.i18n.t("saathiName", cardLang);
    card.appendChild(who);

    const bodySlot = document.createElement("div");
    bodySlot.className = "rb-body-slot";
    bodySlot.style.width = "100%";
    card.appendChild(bodySlot);

    function labelFor(item) {
      if (item.name === "name") return U.i18n.t("nameOnAadhaarLabel", cardLang);
      return U.progress.fieldLabel(item.name, cardLang);
    }

    function renderConfirmView() {
      editingItem = null;
      bodySlot.innerHTML = "";
      card.classList.remove("is-editing");
      setEditHint(card.classList.contains("is-confirmed") || card.classList.contains("is-cancelled") ? "" : "readback", cardLang);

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
          ? U.i18n.t("readbackMatchCardQ", cardLang)
          : U.i18n.t("readbackConfirmQ", cardLang);
        bodySlot.appendChild(lbl);
        bodySlot.appendChild(big);
        bodySlot.appendChild(q);
      } else {
        const SECTION_KEYS = { owner: "secOwner", business: "secBusiness", address: "secAddress", money: "secMoney" };
        const sections = (Array.isArray(msg.sections) ? msg.sections : [])
          .map((key) => SECTION_KEYS[key] && U.i18n.t(SECTION_KEYS[key], cardLang)).filter(Boolean);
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
        q.textContent = U.i18n.t("readbackConfirmQ", cardLang);
        bodySlot.appendChild(multi);
        bodySlot.appendChild(q);
      }

      const pair = document.createElement("div");
      pair.className = "pair";

      const yesBtn = document.createElement("button");
      yesBtn.type = "button";
      yesBtn.className = "yes readback-yes-btn";
      yesBtn.innerHTML = `${U.icon("check", 18)}<span></span>`;
      yesBtn.querySelector("span").textContent = U.i18n.t("correctBtn", cardLang);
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
      changeBtn.querySelector("span").textContent = U.i18n.t("changeBtn", cardLang);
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
      replayBtn.querySelector("span").textContent = U.i18n.t("playAgain", cardLang);
      replayBtn.addEventListener("click", () => U.messages.replayLast());
      bodySlot.appendChild(replayBtn);
    }

    function renderEditView(item, draftValue, keepFocus) {
      if (!item) return;
      if (item.name === "aadhaar" || item.name === "pan" || item.name === "bank_account") {
        U.secure.openSecureSheet(item.name, "");
        return;
      }
      editingItem = item;
      bodySlot.innerHTML = "";
      card.classList.add("is-editing");
      setEditHint("edit", cardLang);
      const lbl = labelFor(item);
      const helper = CARD_FIELDS.has(item.name) ? U.i18n.t("editCardHelper", cardLang) : U.i18n.t("editHelper", cardLang);
      const initialVal = draftValue !== undefined ? draftValue : (item.display == null ? "" : String(item.display));
      const editor = buildInlineEditor({
        label: lbl,
        value: initialVal,
        helper,
        lang: cardLang,
        skipFocus: Boolean(keepFocus),
        onSave: (nextValue) => {
          editingItem = null;
          setEditHint("", cardLang);
          // Cancel this card structurally (card: null) so Save cannot confirm the old value.
          cancelOpenCards();
          U.messages.sendUserText(`${U.progress.fieldLabel(item.name, "en")}: ${nextValue}`, null);
          renderConfirmView();
        },
        onCancel: () => renderConfirmView()
      });
      bodySlot.appendChild(editor);
    }

    card._relabel = (nextLang) => {
      if (card.classList.contains("is-confirmed") || card.classList.contains("is-cancelled")) return;
      cardLang = U.i18n.normalize(nextLang);
      card.dataset.lang = cardLang;
      card.setAttribute("aria-label", U.i18n.t("pleaseCheck", cardLang));
      who.querySelector("span").textContent = U.i18n.t("saathiName", cardLang);
      if (editingItem) {
        const existing = bodySlot.querySelector(".inline-edit-input");
        const draft = existing ? existing.value : undefined;
        const wasFocused = existing && document.activeElement === existing;
        const selStart = wasFocused ? existing.selectionStart : null;
        const selEnd = wasFocused ? existing.selectionEnd : null;
        renderEditView(editingItem, draft, true);
        if (wasFocused) {
          const nextInput = bodySlot.querySelector(".inline-edit-input");
          if (nextInput) {
            nextInput.focus();
            if (selStart !== null && selEnd !== null) nextInput.setSelectionRange(selStart, selEnd);
          }
        }
      } else {
        renderConfirmView();
      }
    };

    renderConfirmView();
    row.appendChild(card);
    const listen = document.getElementById("listen-live");
    if (listen && listen.parentElement === el.transcript) el.transcript.insertBefore(row, listen);
    else el.transcript.appendChild(row);
    U.chat.markOlder();
    el.transcript.scrollTop = el.transcript.scrollHeight;
  }

  function relabelOpen(nextLang) {
    if (!el.transcript) return;
    el.transcript.querySelectorAll(".readback-card:not(.is-confirmed):not(.is-cancelled)").forEach((card) => {
      if (typeof card._relabel === "function") card._relabel(nextLang);
    });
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
    card.classList.remove("is-editing");
    card.classList.add("is-cancelled");
    setEditHint("", U.state.lang);
    card.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  }

  U.readback = { append, confirm, cancel, tap, activeId, deactivateAll: cancelOpenCards, buildInlineEditor, relabelOpen };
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
