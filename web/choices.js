/* Answers under the assistant's question (input_box): WhatsApp-style reply buttons for up to three
   options, a "Choose" list sheet for more, IFSC as passbook photo or typed, and a chip that reopens
   the mobile/PIN/email box. A tap is the owner's answer and confirmation. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  const MAX_BUTTONS = 3;
  const OPTION_KEYS = { Yes: "optYes", No: "optNo", Male: "optMale", Female: "optFemale", Others: "optOthers", Exempted: "optExempted" };
  let list = null; // { backdrop, box } while the list sheet is open

  function tr(key) {
    return U.i18n.t(key, state.lang);
  }

  // Buttons speak the reply's language, like the read-back card; the value sent stays the form's English.
  function optionLabel(option, lang) {
    const key = option.label === option.value ? OPTION_KEYS[option.value] : null;
    return key ? U.i18n.t(key, lang || state.lang) : option.label;
  }

  function widget(id) {
    return el.transcript ? el.transcript.querySelector(`.choice-row[data-box="${CSS.escape(String(id))}"]`) : null;
  }

  function button(text, className, onClick) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = className;
    btn.textContent = text;
    btn.addEventListener("click", onClick);
    return btn;
  }

  function show(box) {
    if (!box || !box.id || !el.transcript) return;
    closeAll();
    state.inputBox = box;
    const row = document.createElement("div");
    row.className = "msg-row assistant choice-row";
    row.dataset.box = box.id;
    const wrap = document.createElement("div");
    wrap.className = "choice-wrap";
    wrap.setAttribute("role", "group");
    wrap.setAttribute("aria-label", box.prompt || "");
    const options = Array.isArray(box.options) ? box.options : [];

    if (box.kind === "choice" && options.length <= MAX_BUTTONS) {
      options.forEach((option) => {
        const btn = button(optionLabel(option, box.lang), "choice-btn", () => answer(box, option.value, btn));
        btn.dataset.value = option.value;
        wrap.appendChild(btn);
      });
    } else if (box.kind === "choice") {
      wrap.appendChild(button(`${tr("choose")} ▾`, "choice-btn choice-open", () => openList(box)));
    } else if (box.kind === "ifsc") {
      wrap.appendChild(button(`📷 ${tr("passbookPhoto")}`, "choice-btn", () => U.docs.pickFor("passbook")));
      wrap.appendChild(button(`⌨ ${tr("typeIfsc")}`, "choice-btn", () => U.inputSheet.open(box)));
    } else {
      wrap.appendChild(button(`⌨ ${tr(`${box.kind}Title`) || tr("typeIt")}`, "choice-btn choice-open",
        () => U.inputSheet.open(box)));
    }
    row.appendChild(wrap);
    el.transcript.appendChild(row);
    el.transcript.scrollTop = el.transcript.scrollHeight;
    // The +91, PIN and email boxes open straight away, like the secure box.
    if (U.inputSheet.kinds[box.kind] && box.kind !== "ifsc") U.inputSheet.open(box);
  }

  function answer(box, value, btn) {
    if (!state.inputBox || state.inputBox.id !== box.id) return;
    U.speech.stop();
    U.audioQueue.unlock();
    if (!U.ws.send({ type: "input_value", box: box.id, value })) return;
    answered(box.id, value);
    if (btn) btn.classList.add("is-chosen");
  }

  // Lock the widget once an answer is on its way; the server echoes it as the owner's bubble.
  function answered(id, value) {
    const row = widget(id);
    if (row) {
      row.classList.add("is-answered");
      row.querySelectorAll("button").forEach((btn) => {
        btn.disabled = true;
        if (value != null && btn.dataset.value === value) btn.classList.add("is-chosen");
      });
    }
    closeList();
  }

  function openList(box) {
    closeList();
    const backdrop = document.createElement("div");
    backdrop.className = "sheet-backdrop choice-sheet";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    const card = document.createElement("form");
    card.className = "sheet-card";
    const title = document.createElement("h2");
    title.className = "sheet-title";
    title.textContent = box.prompt || tr("choose");
    card.appendChild(title);
    const group = document.createElement("div");
    group.className = "choice-list";
    const send = button(tr("send"), "secure-submit choice-send", () => {});
    send.type = "submit";
    send.disabled = true;
    box.options.forEach((option, index) => {
      const label = document.createElement("label");
      label.className = "choice-radio";
      const input = document.createElement("input");
      input.type = "radio";
      input.name = `choice-${box.id}`;
      input.value = option.value;
      input.id = `choice-${box.id}-${index}`;
      input.addEventListener("change", () => { send.disabled = false; });
      const text = document.createElement("span");
      text.textContent = optionLabel(option, box.lang);
      label.appendChild(input);
      label.appendChild(text);
      group.appendChild(label);
    });
    card.appendChild(group);
    card.appendChild(send);
    card.appendChild(button(tr("cancel"), "sheet-cancel", closeList));
    card.addEventListener("submit", (e) => {
      e.preventDefault();
      const picked = card.querySelector("input[type=radio]:checked");
      if (picked) answer(box, picked.value, null);
    });
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) closeList();
    });
    backdrop.appendChild(card);
    (el.docSheet && el.docSheet.parentElement ? el.docSheet.parentElement : document.body).appendChild(backdrop);
    list = { backdrop, box };
    const first = group.querySelector("input");
    if (first) setTimeout(() => first.focus(), 50);
  }

  function closeList() {
    if (list && list.backdrop.parentElement) list.backdrop.remove();
    list = null;
  }

  function close(id) {
    const row = widget(id);
    if (row && !row.classList.contains("is-answered")) {
      row.classList.add("is-closed");
      row.querySelectorAll("button").forEach((btn) => { btn.disabled = true; });
    }
    if (list && list.box.id === id) closeList();
    if (U.inputSheet.isOpenFor(id)) U.secure.closeSecureSheet();
    if (state.inputBox && state.inputBox.id === id) state.inputBox = null;
  }

  function closeAll() {
    if (state.inputBox) close(state.inputBox.id);
    closeList();
  }

  // input_error: unlock the widget so the owner can try again.
  function refused(id) {
    const box = state.inputBox;
    const row = widget(id);
    if (!box || box.id !== id) return;
    if (row) {
      row.classList.remove("is-answered");
      row.querySelectorAll("button").forEach((btn) => {
        btn.disabled = false;
        btn.classList.remove("is-chosen");
      });
    }
    if (U.inputSheet.kinds[box.kind] || box.kind === "ifsc") U.inputSheet.refused(box);
  }

  // Demo mode: show the scripted tap; the server saves the answer itself.
  function demoTap(id, value) {
    const row = widget(id);
    const btn = row && Array.from(row.querySelectorAll(".choice-btn")).find((b) => b.dataset.value === value);
    if (btn) btn.classList.add("is-pressed");
    setTimeout(() => {
      if (btn) btn.classList.remove("is-pressed");
      answered(id, value);
      if (state.inputBox && state.inputBox.id === id) state.inputBox = null;
    }, 180);
  }

  function reset() {
    closeAll();
    state.inputBox = null;
  }

  U.choices = { show, close, closeAll, closeList, answered, refused, demoTap, reset };
})();
