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

async function typeValue(el, text, token) {
  el.value = "";
  if (reduced() || !text) {
    el.value = text;
    return;
  }
  for (let i = 0; i < text.length; i++) {
    if (token !== epoch) return;
    el.value += text.charAt(i);
    await pause(25);
  }
}

async function fillField(name, value) {
  if (typeof name !== "string" || !FIELD[name]) return;
  if (typeof value !== "string" && typeof value !== "number") value = "";
  const token = epoch;
  const spec = FIELD[name];
  const el = fieldEl(name);
  const prevRaw = el.dataset.raw || "";
  const row = $("row-" + name) || el;
  row.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
  await pause(180);
  if (token !== epoch) return;

  const text = String(value);
  if (spec.kind === "select") {
    let pick = text;
    if (name === "activity") {
      lastActivityRaw = text.trim();
      if (lastActivityRaw.toLowerCase() === "trading") pick = "Services";
    }
    chooseOption(el, pick);
    el.dataset.raw = el.value;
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
  flash(el);
  if ((el.dataset.raw || "") !== prevRaw) syncDerived(name);
  updateSubmit();
  await pause(320);
  if (token !== epoch) return;
  setTick(name, isFilled(name));
}
