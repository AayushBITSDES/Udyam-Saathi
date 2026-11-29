"use strict";

function initStates() {
  const sel = $("f-state");
  STATES.forEach(function (row) {
    const opt = document.createElement("option");
    opt.value = row[0];
    opt.textContent = row[0];
    sel.appendChild(opt);
  });
}

function setLocked(locked) {
  document.querySelectorAll(".lockable").forEach(function (sec) {
    sec.classList.toggle("locked", locked);
    sec.querySelectorAll("input, select, textarea, button").forEach(function (el) {
      el.disabled = locked;
    });
  });
}

function enableAadhaar(on) {
  $("sec-aadhaar").querySelectorAll("input, button").forEach(function (el) {
    el.disabled = !on;
  });
}

function markSteps() {
  const items = document.querySelectorAll("#steps li");
  items.forEach(function (li, i) {
    li.classList.toggle("done", otpVerified && i === 0);
    li.classList.toggle("on", !otpVerified && i === 0);
    li.classList.toggle("open", otpVerified && i > 0);
  });
}

function setTick(name, on) {
  const tick = document.querySelector('[data-tick="' + name + '"]');
  if (tick) tick.classList.toggle("on", !!on);
}

function flash(el) {
  el.classList.remove("flash");
  void el.offsetWidth;
  el.classList.add("flash");
}

function parseAmount(v) {
  if (v == null) return null;
  const s = String(v).replace(/₹/g, "").replace(/,/g, "").trim();
  if (!/^\d+(\.\d+)?$/.test(s)) return null;
  const n = Number(s);
  return Number.isFinite(n) ? Math.round(n) : null;
}

function formatINR(n) {
  const num = typeof n === "number" ? n : parseAmount(n);
  if (num == null) return "";
  const s = String(Math.abs(Math.round(num)));
  if (s.length <= 3) return "₹" + s;
  const head = s.slice(0, -3);
  const tail = s.slice(-3);
  return "₹" + head.replace(/\B(?=(\d{2})+(?!\d))/g, ",") + "," + tail;
}

function maskAadhaar(raw) {
  const d = String(raw).replace(/\D/g, "");
  if (d.length < 4) return d;
  return "XXXX XXXX " + d.slice(-4);
}

function maskPan(raw) {
  const s = String(raw).replace(/[^a-zA-Z0-9]/g, "").toUpperCase();
  if (s.length < 10) return s;
  return s.slice(0, 5) + "****" + s.slice(-1);
}

function maskBank(raw) {
  const s = String(raw).replace(/\s/g, "");
  if (s.length <= 4) return s;
  const masked = "X".repeat(s.length - 4) + s.slice(-4);
  return masked.replace(/(.{4})/g, "$1 ").trim();
}

function classify(inv, turn) {
  const bands = [
    ["Micro", 25000000, 100000000],
    ["Small", 250000000, 1000000000],
    ["Medium", 1250000000, 5000000000]
  ];
  for (let i = 0; i < bands.length; i++) {
    if (inv <= bands[i][1] && turn <= bands[i][2]) return bands[i][0];
  }
  return "Above Medium";
}

function fieldEl(name) { return $(FIELD[name].id); }

function normalize(name) {
  const el = fieldEl(name);
  const kind = FIELD[name].kind;
  let raw = el.dataset.raw != null ? el.dataset.raw : el.value;
  if (kind === "aadhaar") raw = String(raw).replace(/\D/g, "");
  else if (kind === "pan") raw = String(raw).replace(/[^a-zA-Z0-9]/g, "").toUpperCase();
  else if (kind === "bank") raw = String(raw).replace(/\s/g, "");
  else if (kind === "money") {
    const n = parseAmount(raw);
    raw = n == null ? "" : String(n);
  } else if (kind === "upper") raw = String(raw).replace(/\s/g, "").toUpperCase();
  else raw = raw == null ? "" : String(raw);
  el.dataset.raw = raw;
  return raw;
}

function applyDisplay(name) {
  const el = fieldEl(name);
  const kind = FIELD[name].kind;
  const raw = el.dataset.raw || "";
  if (!raw) { el.value = ""; return; }
  if (kind === "aadhaar") el.value = maskAadhaar(raw);
  else if (kind === "pan") el.value = maskPan(raw);
  else if (kind === "bank") el.value = maskBank(raw);
  else if (kind === "money") el.value = formatINR(raw);
  else if (kind === "upper") el.value = raw.toUpperCase();
  else if (kind !== "select") el.value = raw;
}

function maskedKind(kind) {
  return kind === "aadhaar" || kind === "pan" || kind === "bank" || kind === "money";
}

function aadhaarDigits() {
  return ($("f-aadhaar").dataset.raw || "").replace(/\D/g, "");
}

function syncConsent() {
  const box = $("consent");
  const digits = aadhaarDigits();
  if (digits.length >= 12) {
    box.checked = true;
    setTick("consent", true);
  } else if (!digits) {
    box.checked = false;
    setTick("consent", false);
  }
}

function updateEnterprise() {
  const inv = parseAmount($("f-investment").dataset.raw || "");
  const turn = parseAmount($("f-turnover").dataset.raw || "");
  $("etype-value").textContent = (inv == null || turn == null) ? "—" : classify(inv, turn);
}

function parseCount(id) {
  const raw = ($(id).dataset.raw || "").trim();
  if (raw === "") return null;
  const n = parseInt(raw, 10);
  return Number.isFinite(n) ? n : null;
}

function updateWorkers() {
  const m = parseCount("f-workers_male");
  const f = parseCount("f-workers_female");
  $("workers-total").textContent = (m == null && f == null) ? "—" : String((m || 0) + (f || 0));
}

function isFilled(name) {
  const el = fieldEl(name);
  const raw = (el.dataset.raw || "").trim();
  return raw !== "";
}

function allRequiredFilled() {
  return Object.keys(FIELD).every(isFilled);
}

function updateSubmit() {
  const ready = otpVerified && $("decl").checked && allRequiredFilled();
  $("btn-submit").disabled = !ready;
}

function chooseOption(el, text) {
  const want = String(text).trim().toLowerCase();
  const opt = Array.prototype.find.call(el.options, function (o) {
    return o.value.trim().toLowerCase() === want || o.text.trim().toLowerCase() === want;
  });
  el.value = opt ? opt.value : "";
}
