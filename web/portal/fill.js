"use strict";

function enqueue(fn) {
  queue.push(fn);
  if (running) return;
  running = true;
  pump();
}

async function pump() {
  while (queue.length) {
    const fn = queue.shift();
    try { await fn(); }
    catch (err) { console.error(err); }
  }
  running = false;
  if (queue.length) {
    running = true;
    await pump();
  }
}

// Fields in a step the real site has not shown yet get their value without the typing animation.
function onScreen(el) {
  return !el.closest("[hidden]");
}

async function typeValue(el, text, token) {
  el.value = "";
  if (reduced() || !text || !onScreen(el)) {
    el.value = text;
    return;
  }
  for (let i = 0; i < text.length; i++) {
    if (token !== epoch) return;
    el.value += text.charAt(i);
    await pause(25);
  }
}

// A visible press for buttons the assistant uses (Add Unit, Add Plant, Add Activity). Never Submit.
async function pressButton(btn) {
  if (btn.id === "btn-submit" || btn.id === "btn-final-submit") return;
  btn.classList.add("pressing");
  await pause(260);
  btn.classList.remove("pressing");
}

async function fillField(name, value) {
  if (typeof name !== "string" || !Object.prototype.hasOwnProperty.call(FIELD, name)) return;
  if (typeof value !== "string" && typeof value !== "number") value = "";
  const token = epoch;
  const spec = FIELD[name];
  const el = fieldEl(name);
  const prevRaw = el.dataset.raw || "";
  const row = $("row-" + name) || el;
  const visible = onScreen(row);
  if (visible) row.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
  await pause(visible ? 180 : 0);
  if (token !== epoch) return;

  const text = String(value).trim();
  if (spec.kind === "select") {
    el.dataset.raw = chooseOption(el, text, name === "district");
  } else if (spec.kind === "radio") {
    el.dataset.raw = setRadio(name, text);
  } else if (spec.kind === "nic") {
    await fillNic(text, token);
  } else {
    const typed = spec.kind === "money"
      ? (parseAmount(text) == null ? "" : String(parseAmount(text)))
      : text;
    await typeValue(el, typed, token);
    if (token !== epoch) return;
    el.dataset.raw = typed;
    normalize(name);
    applyDisplay(name);
  }
  if (token !== epoch) return;
  if (spec.kind !== "nic") flash(spec.kind === "radio" ? row : el);
  if ((el.dataset.raw || "") !== prevRaw) syncDerived(name);
  updateSubmit();
  await pause(visible ? 320 : 0);
  if (token !== epoch) return;
  setTick(name, isFilled(name));
}
