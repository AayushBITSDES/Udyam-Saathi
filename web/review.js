/* The review sheet: once every required field is confirmed, the owner checks the whole form in their own language
   before they press Submit on the portal themselves. The Udyam form is English only, so this is where a Kannada or
   Tamil speaker reads it. Display only: it sends no value anywhere and presses nothing. "Looks right" opens the
   portal and scrolls its Submit button into view; the owner still presses it, and OK twice, and types the OTP.
   "Change" puts a line in the chat box for the owner to finish and send. Labels and values come from cards.js
   (U.progress), so they match the Form card. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  // May stay empty on the real form (SPEC.md, Fields: "opt").
  const OPTIONAL = new Set(["address_premises", "address_block", "address_road", "workers_other"]);
  // Sensitive numbers never enter the chat input; tapping Change opens the secure box instead.
  const SECURE_FIELDS = new Set(["aadhaar", "pan", "bank_account"]);
  const SECTIONS = U.progress.groups;
  const REQUIRED = SECTIONS.flatMap((group) => group.fields).filter((id) => !OPTIONAL.has(id));

  let wasReady = false;
  // Whether the form's Submit can be reached. The practice portal says if its Submit is unlocked (plant/unit, OTP,
  // PAN and the rest): false until it says true, again after every (re)open. null: the official site, on its own
  // host, which never says, so the fields alone decide. portalGone: the form is closed or off its host.
  let portalOk = false;
  let portalGone = false;
  let sheet = null;
  let parts = null;
  let lastFocused = null;

  function status(id) {
    return state.fields[id] ? state.fields[id].status : "empty";
  }

  // Every required field is confirmed and nothing is waiting on a check.
  function fieldsReady() {
    const all = SECTIONS.flatMap((group) => group.fields);
    return REQUIRED.every((id) => status(id) === "confirmed") && all.every((id) => status(id) !== "pending");
  }

  // ...and the form's own Submit is unlocked, so "Looks right" never leads to a disabled button.
  function isReady() {
    return fieldsReady() && !portalGone && portalOk !== false;
  }

  function node(tag, className, i18nKey) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (i18nKey) {
      item.dataset.i18n = i18nKey; // applyLang re-labels it when the language changes.
      item.textContent = U.tr(i18nKey);
    }
    return item;
  }

  function build() {
    sheet = node("div", "review-sheet");
    sheet.id = "review-sheet";
    sheet.hidden = true;
    sheet.setAttribute("role", "dialog");
    sheet.setAttribute("aria-modal", "true");
    sheet.setAttribute("aria-labelledby", "review-title");

    const header = node("header", "secure-header");
    const back = node("button", "secure-back-btn review-back");
    back.type = "button";
    back.dataset.i18nAria = "backLabel";
    back.setAttribute("aria-label", U.tr("backLabel"));
    const arrow = document.createElement("img");
    arrow.className = "secure-back-img";
    arrow.src = "assets/figma/icon-arrow-back.svg";
    arrow.alt = "";
    arrow.width = 24;
    arrow.height = 24;
    back.appendChild(arrow);
    back.addEventListener("click", close);
    header.appendChild(back);

    const body = node("div", "review-body");
    const title = node("h2", "review-title", "reviewTitle");
    title.id = "review-title";
    const sub = node("p", "review-sub", "reviewSub");
    const list = node("div", "review-list");
    body.append(title, sub, list);

    const foot = node("div", "review-foot");
    const wait = node("p", "review-wait", "reviewNotReady");
    wait.setAttribute("role", "status");
    const note = node("p", "review-note", "reviewSubmitNote");
    const go = node("button", "review-go", "reviewLooksRight");
    go.type = "button";
    go.addEventListener("click", goToSubmit);
    foot.append(wait, note, go);

    sheet.append(header, body, foot);
    document.getElementById("phone").appendChild(sheet);
    parts = { list, wait, go };
  }

  // The rows: each section's filled fields, in the owner's language, with a Change button each.
  function render() {
    if (!sheet || sheet.hidden) return;
    parts.list.innerHTML = "";
    SECTIONS.forEach((group) => {
      const filled = group.fields.filter((id) => state.fields[id] && state.fields[id].display);
      if (!filled.length) return;
      const section = node("section", "review-section");
      section.appendChild(node("h3", "review-section-title", group.title));
      const rows = document.createElement("dl");
      rows.className = "review-rows";
      filled.forEach((id) => {
        const row = node("div", "review-row");
        row.dataset.field = id;
        if (status(id) !== "confirmed") row.classList.add("is-pending");
        const text = node("div", "review-text");
        const label = node("dt", "review-label", `f_${id}`);
        const value = node("dd", "review-value");
        value.textContent = U.progress.displayValue(id, state.fields[id].display);
        text.append(label, value);
        const change = node("button", "review-change", "reviewChange");
        change.type = "button";
        change.addEventListener("click", () => askChange(id));
        row.append(text, change);
        rows.appendChild(row);
      });
      section.appendChild(rows);
      parts.list.appendChild(section);
    });
    const ready = isReady();
    parts.wait.hidden = ready;
    // Fields done but the form still wants a step (a plant/unit, a fresh OTP or PAN check): say so, not "checking".
    const key = portalGone ? "reviewPortalGone" : fieldsReady() ? "reviewPortalStep" : "reviewNotReady";
    parts.wait.dataset.i18n = key;
    parts.wait.textContent = U.tr(key);
    parts.go.disabled = !ready;
  }

  function focusables() {
    if (!sheet) return [];
    const selector = 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), ' +
      'textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    return Array.from(sheet.querySelectorAll(selector))
      .filter((el) => !el.hidden && el.getClientRects().length > 0);
  }

  function trapFocus(e) {
    const items = focusables();
    if (!items.length) {
      e.preventDefault();
      return;
    }
    const first = items[0];
    const last = items[items.length - 1];
    const current = document.activeElement;
    if (e.shiftKey) {
      if (current === first || !sheet.contains(current)) {
        e.preventDefault();
        last.focus({ preventScroll: true });
      }
    } else if (current === last || !sheet.contains(current)) {
      e.preventDefault();
      first.focus({ preventScroll: true });
    }
  }

  function open() {
    if (!sheet) build();
    const active = document.activeElement;
    if (active && !sheet.contains(active)) lastFocused = active;
    U.ui.closeMenu();
    U.portal.switchTab("chat");
    sheet.hidden = false;
    render();
    parts.list.scrollTop = 0;
    sheet.querySelector(".review-back").focus({ preventScroll: true });
  }

  function close(restoreFocus = true) {
    const wasOpen = isOpen();
    if (sheet) sheet.hidden = true;
    const prev = lastFocused;
    lastFocused = null;
    if (restoreFocus && wasOpen && prev && prev.isConnected && !prev.disabled && typeof prev.focus === "function") {
      prev.focus({ preventScroll: true });
    }
  }

  function isOpen() {
    return Boolean(sheet && !sheet.hidden);
  }

  // Private IDs open the secure box so a new number never enters chat; other fields pre-fill the chat box.
  function askChange(id) {
    close(false);
    if (SECURE_FIELDS.has(id) && U.secure && U.secure.openSecureSheet) {
      U.secure.openSecureSheet(id, "");
      return;
    }
    U.ui.setMode("text");
    const input = U.el.textInput;
    input.value = U.tr("reviewChangeText").replace("{field}", U.progress.fieldLabel(id));
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
  }

  // Opens the portal at its Submit button. Only scrolls: the owner presses Submit, OK twice, and types the OTP.
  function goToSubmit() {
    if (!isReady()) return;
    close(false);
    U.portal.switchTab("portal");
    if (state.portalMode !== "browser") U.portal.postToPortal({ type: "show_submit" });
    else if (state.portalTarget !== "official") U.ws.send({ type: "portal_input", kind: "show_submit" });
  }

  // "Your form is filled" in the chat, with the button that opens the sheet. Shown each time the form becomes ready.
  function prompt() {
    if (!U.el.transcript) return;
    U.chat.hideWelcome();
    const row = node("div", "msg-row assistant");
    const card = node("section", "readback-card review-prompt");
    const title = node("h3", "readback-title", "reviewReady");
    const text = node("p", "review-prompt-text", "reviewReadyText");
    const actions = node("div", "readback-actions");
    const btn = node("button", "readback-yes-btn review-open", "reviewOpen");
    btn.type = "button";
    btn.addEventListener("click", open);
    actions.appendChild(btn);
    card.append(title, text, actions);
    row.appendChild(card);
    U.el.transcript.appendChild(row);
    U.el.transcript.scrollTop = U.el.transcript.scrollHeight;
  }

  // After every "field" message: offer the sheet when the form has just become ready, and keep an open sheet current.
  function update() {
    const ready = isReady();
    if (ready && !wasReady) prompt();
    wasReady = ready;
    render();
  }

  // From the practice portal (portal.js): whether its Submit button is unlocked.
  function portalState(ready) {
    if (portalGone) return; // A closed page's last word: the reopened one must say it again.
    portalOk = ready;
    update();
  }

  // From app.js: the form came up (portal_mode on its host) or went away (closed, or the official page left its
  // host). Gone closes the sheet, so "Looks right" can never send the owner to a dead page.
  function portalAvailable(target, available) {
    portalGone = !available;
    portalOk = available && target === "official" ? null : false;
    if (portalGone) close();
    update();
  }

  // New conversation on the same connection: the form stays where it is (the server sends no new portal_mode), so
  // the official site keeps field-only gating and a closed form stays closed. The practice form is emptied and
  // says again whether its Submit is unlocked.
  function reset() {
    wasReady = false;
    if (portalOk !== null) portalOk = false;
    close();
  }

  document.addEventListener("keydown", (e) => {
    if (!isOpen()) return;
    if (e.key === "Escape") close();
    else if (e.key === "Tab") trapFocus(e);
  });

  document.addEventListener("focusin", (e) => {
    if (!isOpen() || !sheet || sheet.contains(e.target)) return;
    const target = focusables()[0] || sheet.querySelector(".review-back");
    if (target) target.focus({ preventScroll: true });
  });

  U.review = { update, open, close, isOpen, isReady, render, reset, portalState, portalAvailable };
})();
