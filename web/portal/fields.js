/* Practice portal: field behaviour, derived fields, fill messages from the app, and the final confirm dialog. */
"use strict";

/* What each box holds, unmasked. It stays in this closure, never in the page itself, where a browser
   extension, a session recorder or another script on this site could read an ID number. These, and the
   functions that return such values, are consts: unlike a function declaration, a const is not on window. */
const { keep, kept } = (function () {
  const values = new Map();
  return {
    keep: function (el, value) { values.set(el.id, value == null ? "" : String(value)); },
    kept: function (el, untouched) { return values.has(el.id) ? values.get(el.id) : untouched || ""; }
  };
})();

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
  if (tick) tick.classList.toggle("on", !!on && !contactError(name));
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

// Synchronous mirror of app/tools.py for standalone use. Checked by tests/test_classification.py.
const CLASSIFICATION_BANDS = [
  ["Micro", 25000000, 100000000],
  ["Small", 250000000, 1000000000],
  ["Medium", 1250000000, 5000000000]
];

function classify(inv, turn) {
  for (const [name, maxInvestment, maxTurnover] of CLASSIFICATION_BANDS) {
    if (inv <= maxInvestment && turn <= maxTurnover) return name;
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

const normalize = function (name) {
  const el = fieldEl(name);
  const kind = FIELD[name].kind;
  let raw = kept(el, el.value);
  if (name === "mobile") raw = mobileDigits(raw);
  else if (name === "email") raw = raw.trim();
  else if (kind === "aadhaar") raw = String(raw).replace(/\D/g, "");
  else if (kind === "pan") raw = String(raw).replace(/[^a-zA-Z0-9]/g, "").toUpperCase();
  else if (kind === "bank") raw = String(raw).replace(/\s/g, "");
  else if (kind === "money") {
    const n = parseAmount(raw);
    raw = n == null ? "" : String(n);
  } else if (kind === "upper") raw = String(raw).replace(/\s/g, "").toUpperCase();
  else raw = raw == null ? "" : String(raw);
  keep(el, raw);
  return raw;
};

function applyDisplay(name) {
  const el = fieldEl(name);
  const kind = FIELD[name].kind;
  const raw = kept(el);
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

const aadhaarDigits = function () {
  return kept($("f-aadhaar")).replace(/\D/g, "");
};

const panChars = function () {
  return kept($("f-pan")).replace(/[^a-zA-Z0-9]/g, "").toUpperCase();
};

function isFilled(name) {
  return kept(fieldEl(name)).trim() !== "";
}

function fieldLabel(name) {
  if (name === "nic_code") return "20. NIC Code (Add Activity)";
  const row = $("row-" + name);
  const label = row && row.querySelector(".l");
  return label ? label.firstChild.textContent.trim() : name;
}

// Mobile and email edited straight on the portal get the checked boxes' rules (app/fields.py): a mobile
// number is 10 digits starting 6 to 9 (spaces, hyphens and a leading +91 do not count), an email matches
// the same shape the checked email box accepts. An empty field is simply missing, not malformed.
const CONTACT_MESSAGES = {
  mobile: "Enter a mobile number with 10 digits starting with 6, 7, 8 or 9, like 9876543210.",
  email: "Enter a valid email address, like name@example.com."
};
const contactShown = {}; // Fields whose error is on screen: shown on blur or a fill, then kept live while fixing.

function mobileDigits(value) {
  let digits = String(value || "").replace(/[\s-]/g, "");
  if (digits.startsWith("+91") && digits.length === 13) digits = digits.slice(3);
  return digits;
}

function contactError(name) {
  if (name !== "mobile" && name !== "email") return "";
  const value = kept(fieldEl(name)).trim();
  if (!value) return "";
  if (name === "mobile") {
    const digits = mobileDigits(value);
    if (/^[6-9]\d{9}$/.test(digits)) return "";
    if (demoMobile && digits === "0000000042") return ""; // The Demo's placeholder, only when the Demo filled it.
    return CONTACT_MESSAGES.mobile;
  }
  return /^[^\s@]+@(?:[^\s@.]+\.)+[^\s@.]{2,}$/.test(value) ? "" : CONTACT_MESSAGES.email;
}

function refreshContactError(name) {
  const err = $(name + "-error");
  if (!err) return;
  const message = contactError(name);
  const show = message !== "" && !!contactShown[name];
  err.hidden = !show;
  if (show) err.textContent = message;
  const el = fieldEl(name);
  if (show) {
    el.setAttribute("aria-invalid", "true");
    el.setAttribute("aria-describedby", name + "-error");
  } else {
    el.removeAttribute("aria-invalid");
    el.removeAttribute("aria-describedby");
  }
}

function revealContactError(name) {
  if (contactError(name)) contactShown[name] = true;
  refreshContactError(name);
}

// What still stops Submit, in form order, for the note under the button.
function missingItems() {
  const items = [];
  if (!otpVerified) items.push("Aadhaar OTP");
  if (!panVerified) items.push("PAN Validate");
  Object.keys(FIELD).forEach(function (name) {
    if (!FIELD[name].opt && !isFilled(name)) items.push(fieldLabel(name));
    else if (contactError(name)) items.push(CONTACT_MESSAGES[name]);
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

let submitReady = null; // What the chat page last heard: it offers the review sheet only once Submit unlocks.

function updateSubmit() {
  checkFinalReview(finalReview);
  const missing = missingItems();
  ["mobile", "email"].forEach(refreshContactError);
  $("btn-submit").disabled = missing.length > 0;
  const note = $("submit-missing");
  note.hidden = missing.length === 0 || stage < 2;
  note.textContent = missing.length ? "Still needed: " + missing.join(", ") : "";
  if (submitReady !== (missing.length === 0)) {
    submitReady = missing.length === 0;
    post({ type: "submit_state", ready: submitReady });
  }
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

/* Portal-only values worked out from the filled fields (never in FIELD), plus reset and bindings. */
function syncPanConsent() {
  const box = $("pan-consent");
  const chars = panChars();
  if (/^[A-Z]{5}[0-9]{4}[A-Z]$/.test(chars)) {
    box.checked = true;
    setTick("pan-consent", true);
  } else if (!chars) {
    box.checked = false;
    setTick("pan-consent", false);
  }
}

function clearPanVerified() {
  if (!panVerified) return;
  panVerified = false;
  $("pan-ok").hidden = true;
  $("sec-pan").classList.remove("verified");
  lockPan(false);
}

// An OTP checks the Aadhaar number and name as they were when it was sent. A correction to either drops a
// verified or pending OTP (one being sent, in the box, or being checked), so only a new OTP verifies them.
function clearOtp() {
  otpRound++;
  if (!otpVerified && !generating && !validating && $("otp-box").hidden) return;
  otpVerified = false;
  $("aadhaar-ok").hidden = true;
  $("sec-aadhaar").classList.remove("verified");
  $("otp").value = "";
  $("otp").disabled = true;
  $("btn-validate-otp").disabled = true;
  $("otp-error").hidden = true;
  $("otp-box").hidden = true;
  enableAadhaar(true);
  updateSubmit();
  post({ type: "otp_cleared", revision: challengeRevisions });
}

function netAmounts() {
  const invA = parseAmount(kept($("f-investment")));
  const invB = parseAmount($("p-inv-exclusion").value) || 0;
  const turnA = parseAmount(kept($("f-turnover")));
  const turnB = parseAmount($("p-export-turnover").value) || 0;
  return {
    investment: invA == null ? null : Math.max(0, invA - invB),
    turnover: turnA == null ? null : Math.max(0, turnA - turnB)
  };
}

function enterpriseType() {
  const net = netAmounts();
  return net.investment == null || net.turnover == null ? "" : classify(net.investment, net.turnover);
}

function updateEnterprise() {
  const net = netAmounts();
  $("p-net-investment").value = formatAmount(net.investment);
  $("p-net-turnover").value = formatAmount(net.turnover);
}

function updateNameAsPan() {
  $("p-name-as-pan").value = kept($("f-pan_name")).trim();
}

function parseCount(id) {
  const raw = kept($(id)).trim();
  if (raw === "") return null;
  const n = parseInt(raw, 10);
  return Number.isFinite(n) ? n : null;
}

function updateWorkers() {
  const m = parseCount("f-workers_male");
  const f = parseCount("f-workers_female");
  const o = parseCount("f-workers_other");
  $("workers-total").value = (m == null && f == null && o == null) ? "" : String((m || 0) + (f || 0) + (o || 0));
}

function syncDerived(name, revision) {
  if (name === "aadhaar" || name === "name") {
    clearOtp();
    if (revision) identityRevisions[name] = revision;
    else delete identityRevisions[name];
  }
  if (name === "pan") syncPanConsent();
  if (name === "organisation_type" || name === "pan" || name === "pan_name" || name === "pan_dob") {
    clearPanVerified();
  }
  if (name === "pan_name") updateNameAsPan();
  if (name === "investment" || name === "turnover") updateEnterprise();
  if (name === "state") updateDistricts();
  if (name === "district") updateDic();
  if (name === "activity" || name === "nic_code") updateNicType();
  if (name === "workers_male" || name === "workers_female" || name === "workers_other") updateWorkers();
}

function checkRadio(group, value) {
  document.querySelectorAll('input[name="' + group + '"]').forEach(function (r) {
    r.checked = value != null && r.value === value;
  });
}

// The real form's defaults: consent and both declarations ticked, business commenced, NSIC B2B yes.
function resetPortalOnly() {
  $("consent").checked = true;
  $("pan-consent").checked = false;
  setTick("pan-consent", false);
  $("p-inv-exclusion").value = "";
  $("p-export-turnover").value = "0";
  $("p-name-as-pan").value = "";
  checkRadio("p_prev_reg", "N/A");
  checkRadio("p_commenced", "Yes");
  ["p_gem", "p_treds", "p_ncs", "p_skill"].forEach(function (g) { checkRadio(g, null); });
  checkRadio("p_nsic", "Yes");
  $("decl-child").checked = true;
  $("decl").checked = true;
  resetPlaces();
  resetNic();
  resetPlants();
  updateEnterprise();
  updateWorkers();
}

function bindPortalOnly() {
  $("p-inv-exclusion").addEventListener("input", updateEnterprise);
  $("p-inv-exclusion").addEventListener("blur", function () {
    const n = parseAmount($("p-inv-exclusion").value);
    $("p-inv-exclusion").value = n == null ? "" : formatAmount(n);
    updateEnterprise();
  });
  $("pan-consent").addEventListener("change", function () {
    setTick("pan-consent", $("pan-consent").checked);
    if (!$("pan-consent").checked) clearPanVerified();
    updateSubmit();
  });
  ["decl-child", "decl", "consent"].forEach(function (id) { $(id).addEventListener("change", updateSubmit); });
  $("p-dic").addEventListener("change", updateSubmit);
  bindPlaces();
  bindNic();
  bindPlants();
}

function enqueue(fn, data) {
  queue.push({ fn, data });
  if (running) return;
  running = true;
  pump();
}

async function pump() {
  while (queue.length) {
    const { fn, data } = queue.shift();
    try { await fn(data); }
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

async function typeValue(el, text, token, stop) {
  el.value = "";
  if (reduced() || !text || !onScreen(el)) {
    el.value = text;
    return;
  }
  for (let i = 0; i < text.length; i++) {
    if (token !== epoch || (stop && stop())) return;
    el.value += text.charAt(i);
    await pause(25);
  }
}

function dropQueued() {
  for (const { fn, data } of queue.splice(0)) {
    if (fn === applyField) ackFill(data.fill, data.name, false);
  }
}

// The value as normalize() keeps it, worked out before anything is typed: the acknowledgement compares
// what landed with this, so a fill the form did not take is never reported as taken.
function wantedRaw(name, text) {
  const kind = FIELD[name].kind;
  if (kind === "aadhaar") return String(text).replace(/\D/g, "");
  if (kind === "pan") return String(text).replace(/[^a-zA-Z0-9]/g, "").toUpperCase();
  if (kind === "bank") return String(text).replace(/\s/g, "");
  if (kind === "money") { const n = parseAmount(text); return n == null ? "" : String(n); }
  if (kind === "upper") return String(text).replace(/\s/g, "").toUpperCase();
  return String(text);
}

function ackFill(fill, name, ok) {
  if (typeof fill === "string" && fill) post({ type: "fill_applied", fill: fill, name: name, ok: ok === true });
}

// A visible press for buttons the assistant uses (Add Unit, Add Plant, Add Activity). Never Submit.
async function pressButton(btn) {
  if (btn.id === "btn-submit" || btn.id === "btn-final-submit") return;
  btn.classList.add("pressing");
  await pause(260);
  btn.classList.remove("pressing");
}

async function applyField(data) {
  let { name, value, revision } = data;
  if (typeof value !== "string" && typeof value !== "number") value = "";
  let applied = false;
  try {
    if (typeof name !== "string" || !Object.prototype.hasOwnProperty.call(FIELD, name)) return;
    applied = await fillField({ ...data, name, value, revision });
  } finally {
    ackFill(data.fill, name, applied);
  }
}

async function fillField(data) {
  const { name, value, revision } = data;
  const token = epoch;
  if (typeof name !== "string" || !Object.prototype.hasOwnProperty.call(FIELD, name)) return;
  const spec = FIELD[name];
  const el = fieldEl(name);
  const prevRaw = kept(el);
  const row = $("row-" + name) || el;
  const visible = onScreen(row);
  if (visible) row.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
  await pause(visible ? 180 : 0);
  if (token !== epoch) return;

  const text = String(value).trim();
  let taken = false;
  if (spec.kind === "select") {
    keep(el, chooseOption(el, text, name === "district"));
    taken = kept(el) !== "" &&
      kept(el).trim().toLowerCase() === text.trim().toLowerCase();
  } else if (spec.kind === "radio") {
    keep(el, setRadio(name, text));
    taken = kept(el).trim().toLowerCase() === text.trim().toLowerCase() && text !== "";
  } else if (spec.kind === "nic") {
    taken = (await fillNic(text, token)) === true;
    keep(el, taken ? text : kept(el));
  } else {
    const typed = spec.kind === "money"
      ? (parseAmount(text) == null ? "" : String(parseAmount(text)))
      : text;
    await typeValue(el, typed, token);
    if (token !== epoch) return;
    keep(el, typed);
    normalize(name);
    applyDisplay(name);
    taken = kept(el) === wantedRaw(name, text) && kept(el) !== "";
  }
  if (token !== epoch) return;
  const landed = kept(el);
  if (spec.kind !== "nic") flash(spec.kind === "radio" ? row : el);
  if (kept(el) !== prevRaw || (revision && revision !== identityRevisions[name])) {
    syncDerived(name, revision);
  }
  // The Demo's placeholder number passes only when the Demo itself filled it (demo:true on the fill);
  // any other fill, like a hand edit, is judged by the same rule as every mobile number.
  if (name === "mobile") {
    demoMobile = data.demo === true && text === "0000000042";
  }
  if (name === "mobile" || name === "email") revealContactError(name);
  updateSubmit();
  await pause(visible ? 320 : 0);
  if (token !== epoch) return;
  setTick(name, isFilled(name));
  return taken && fieldEl(name) === el && kept(el) === landed;
}

/* The two confirms the real site shows after "Submit & Get Final OTP". Only the owner's own clicks
   (trusted events) answer them; a script cannot press OK, so it cannot reach Final Submit either. */
const CONFIRMS = [
  "Are you sure that you have entered correct data? Click OK to continue, or Cancel to check the form again.",
  "Do you want to get the final OTP?"
];
let confirmAnswer = null;
let finalReview = null;

// Read the submitted data, not transient controls such as the OTP, search box, or draft plant.
const submissionState = function () {
  return JSON.stringify([
    Object.keys(FIELD).map(raw), plants, nicRows,
    $("p-dic").value, parseAmount($("p-inv-exclusion").value) || 0, parseAmount($("p-export-turnover").value) || 0,
    $("consent").checked, $("pan-consent").checked, $("decl-child").checked, $("decl").checked,
    ...Array.from(document.querySelectorAll('input[name^="p_"]:checked'))
      .filter(function (radio) { return radio.name !== "p_nic_activity"; })
      .map(function (radio) { return [radio.name, radio.value]; })
  ]);
};

function checkFinalReview(review) {
  if (!review || review !== finalReview) return false;
  if (readyToSubmit() && review.snapshot === submissionState()) return true;
  finalReview = null;
  answerConfirm(false);
  $("final-otp-box").hidden = true;
  $("final-otp").value = "";
  $("btn-final-submit").disabled = true;
  post({ type: "final_otp_cleared" });
  return false;
}

function askConfirm(text) {
  return new Promise(function (resolve) {
    confirmAnswer = resolve;
    $("confirm-text").textContent = text;
    $("confirm").hidden = false;
    $("confirm-ok").focus();
  });
}

function answerConfirm(yes) {
  const resolve = confirmAnswer;
  confirmAnswer = null;
  $("confirm").hidden = true;
  if (resolve) resolve(yes);
}

async function confirmThenSubmit() {
  if (confirmAnswer || submitting || certIssued || !readyToSubmit()) return;
  $("final-otp-box").hidden = true;
  $("final-otp").value = "";
  const review = finalReview = { snapshot: submissionState() };
  for (const text of CONFIRMS) {
    const yes = await askConfirm(text);
    if (!yes || !checkFinalReview(review)) {
      if (finalReview === review) finalReview = null;
      return;
    }
  }
  openFinalOtp(review);
}

function bindConfirm() {
  $("confirm-ok").addEventListener("click", function (event) {
    if (event.isTrusted) answerConfirm(true);
  });
  $("confirm-cancel").addEventListener("click", function () { answerConfirm(false); });
  $("confirm").addEventListener("keydown", function (event) {
    if (event.key === "Escape") answerConfirm(false);
  });
}
