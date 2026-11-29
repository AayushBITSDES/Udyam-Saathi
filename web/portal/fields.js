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

// The real site shows Aadhaar first, PAN once the OTP is verified, and the rest once PAN is verified.
function showStage(n) {
  stage = n;
  $("sec-pan").hidden = n < 1;
  $("sec-rest").hidden = n < 2;
}

const PAN_INPUTS = ["f-organisation_type", "f-pan", "f-pan_name", "f-pan_dob", "pan-consent", "btn-validate-pan"];

function lockPan(locked) {
  PAN_INPUTS.forEach(function (id) { $(id).disabled = locked; });
}

function enableAadhaar(on) {
  ["f-aadhaar", "f-name", "consent", "btn-generate-otp"].forEach(function (id) { $(id).disabled = !on; });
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

function formatAmount(n) {
  return n == null ? "" : String(n) + ".00";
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

function radios(name) {
  return Array.prototype.slice.call(fieldEl(name).querySelectorAll('input[type="radio"]'));
}

// Ticks the radio whose value matches (any case) and returns its value, or "" with none ticked.
function setRadio(name, value) {
  const want = String(value || "").trim().toLowerCase();
  let picked = "";
  radios(name).forEach(function (r) {
    r.checked = want !== "" && r.value.toLowerCase() === want;
    if (r.checked) picked = r.value;
  });
  return picked;
}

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
  if (kind === "radio") { setRadio(name, raw); return; }
  if (kind === "select" || kind === "nic") return;
  if (!raw) { el.value = ""; return; }
  if (kind === "aadhaar") el.value = maskAadhaar(raw);
  else if (kind === "pan") el.value = maskPan(raw);
  else if (kind === "bank") el.value = maskBank(raw);
  else if (kind === "money") el.value = formatAmount(parseAmount(raw));
  else if (kind === "upper") el.value = raw.toUpperCase();
  else el.value = raw;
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
  return (fieldEl(name).dataset.raw || "").trim() !== "";
}

function fieldLabel(name) {
  if (name === "nic_code") return "20. NIC Code (Add Activity)";
  const row = $("row-" + name);
  const label = row && row.querySelector(".l");
  return label ? label.firstChild.textContent.trim() : name;
}

// What still stops Submit, in form order, for the note under the button.
function missingItems() {
  const items = [];
  if (!otpVerified) items.push("Aadhaar OTP");
  if (!panVerified) items.push("PAN Validate");
  Object.keys(FIELD).forEach(function (name) {
    if (!FIELD[name].opt && !isFilled(name)) items.push(fieldLabel(name));
  });
  if (!$("p-dic").value) items.push("District Industries Centre");
  if (!plants.length) items.push("15. Location of Plant(s)/Unit(s): Add Plant");
  if (!$("decl-child").checked) items.push("Child labour declaration");
  if (!$("decl").checked) items.push("Declaration");
  return items;
}

function readyToSubmit() {
  return missingItems().length === 0;
}

function updateSubmit() {
  const missing = missingItems();
  $("btn-submit").disabled = missing.length > 0;
  const note = $("submit-missing");
  note.hidden = missing.length === 0 || stage < 2;
  note.textContent = missing.length ? "Still needed: " + missing.join(", ") : "";
}

// Picks the option whose value or text matches (any case). With add, a missing value becomes an option.
function chooseOption(el, text, add) {
  const want = String(text).trim().toLowerCase();
  let opt = Array.prototype.find.call(el.options, function (o) {
    return o.value.trim().toLowerCase() === want || o.text.trim().toLowerCase() === want;
  });
  if (!opt && add && want) {
    opt = document.createElement("option");
    opt.value = String(text).trim();
    opt.textContent = opt.value;
    el.appendChild(opt);
  }
  el.value = opt ? opt.value : "";
  return el.value;
}
