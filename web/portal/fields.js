"use strict";

function populateStateSelect(sel) {
  if (!sel) return;
  STATES.forEach(function (row) {
    const opt = document.createElement("option");
    opt.value = row[0];
    opt.textContent = row[0];
    sel.appendChild(opt);
  });
}

function initStates() {
  populateStateSelect($("f-state"));
  populateStateSelect($("p-plant-state"));
}

function setLocked(locked) {
  document.querySelectorAll(".lockable").forEach(function (sec) {
    sec.classList.toggle("locked", locked);
    sec.querySelectorAll("input, select, textarea, button").forEach(function (el) {
      if (!locked && el.dataset.readonly === "1") return;
      el.disabled = locked;
    });
  });
}

function enableAadhaar(on) {
  $("sec-aadhaar").querySelectorAll("input, button").forEach(function (el) {
    el.disabled = !on;
  });
}

function stepDone(i) {
  if (!otpVerified) return false;
  if (i === 0) return true;
  if (i === 1) {
    return panVerified && ["organisation_type", "pan", "pan_name", "pan_dob", "itr_filed", "investment", "turnover"].every(isFilled);
  }
  if (i === 2) {
    return ["business_name", "mobile", "email", "social_category", "gender", "divyang"].every(isFilled);
  }
  if (i === 3) {
    return ["address_flat", "address_village", "address_city", "pin", "state", "district"].every(isFilled);
  }
  if (i === 4) {
    return isFilled("business_name") && isFilled("address_flat") && isFilled("pin") && isFilled("state");
  }
  return ["incorporation_date", "start_date", "bank_name", "ifsc", "bank_account", "activity", "nic_code", "workers_male", "workers_female"].every(isFilled);
}

function markSteps() {
  const items = document.querySelectorAll("#steps li");
  items.forEach(function (li, i) {
    const done = stepDone(i);
    li.classList.toggle("done", done);
    li.classList.toggle("on", (!otpVerified && i === 0) || (otpVerified && !panVerified && i === 1));
    li.classList.toggle("open", otpVerified && !done && i > 0);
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

function panChars() {
  return ($("f-pan").dataset.raw || "").replace(/[^a-zA-Z0-9]/g, "").toUpperCase();
}

function isFilled(name) {
  const el = fieldEl(name);
  const raw = (el.dataset.raw || "").trim();
  return raw !== "";
}

function allRequiredFilled() {
  return Object.keys(FIELD).every(function (name) {
    return FIELD[name].opt || isFilled(name);
  });
}

function readyToSubmit() {
  return otpVerified && panVerified && $("decl-child").checked && $("decl").checked && allRequiredFilled();
}

function updateSubmit() {
  $("btn-submit").disabled = !readyToSubmit();
}

function chooseOption(el, text) {
  const want = String(text).trim().toLowerCase();
  const opt = Array.prototype.find.call(el.options, function (o) {
    return o.value.trim().toLowerCase() === want || o.text.trim().toLowerCase() === want;
  });
  el.value = opt ? opt.value : "";
}
