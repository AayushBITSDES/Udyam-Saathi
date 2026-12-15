/* Practice portal: OTPs, the certificate, and startup (init runs last). */
"use strict";

async function postbackWait(target) {
  const bar = $("postback");
  $("__EVENTTARGET").value = target || "btn-generate-otp";
  bar.hidden = false;
  await pause(400);
  bar.hidden = true;
}

function delay(ms) {
  return new Promise(function (resolve) { setTimeout(resolve, ms); });
}

function revealBox(box, inputEl) {
  const smooth = !reduced();
  const scroller = document.scrollingElement || document.documentElement;
  return new Promise(function (resolve) {
    let done = false;
    function finish() {
      if (done) return;
      done = true;
      scroller.removeEventListener("scrollend", finish);
      resolve();
    }
    requestAnimationFrame(function () {
      if (smooth) {
        scroller.addEventListener("scrollend", finish);
        setTimeout(finish, 900);
      }
      box.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "center" });
      if (smooth) inputEl.focus({ preventScroll: true });
      else {
        inputEl.focus();
        finish();
      }
    });
  });
}

// Iframe sheets may only answer the challenge that opened them, even after a resend or reload.
let otpChallenge;

function announceOtp(box, extra) {
  otpChallenge = { box, ticket: crypto.getRandomValues(new Uint32Array(4)).join("-") };
  post({ type: "otp_sent", ...otpChallenge, ...(extra || {}) });
}

async function generateOtp(demoFill) {
  while (resending) await delay(50); // A Resend's postback first, so this press is not lost.
  if (generating || validating || otpVerified) return; // The site disables Generate while it checks a code.
  const err = $("aadhaar-error");
  if (aadhaarDigits().length !== 12) {
    err.hidden = false;
    err.textContent = "Please enter a valid 12 digit Aadhaar Number.";
    return;
  }
  if (!$("consent").checked) {
    err.hidden = false;
    err.textContent = "Please tick the Aadhaar consent to continue.";
    return;
  }
  err.hidden = true;
  const token = epoch;
  const round = otpRound;
  challengeRevisions = { ...identityRevisions };
  let issue = -1;
  function gone() { return token !== epoch || round !== otpRound || otpVerified || (issue >= 0 && issue !== otpIssues); }
  generating = true;
  await postbackWait("btn-generate-otp");
  generating = false;
  if (gone()) return;
  issueOtp("aadhaar");
  issue = otpIssues;
  $("otp-box").hidden = false;
  announceOtp("aadhaar");
  $("otp").disabled = false;
  $("btn-validate-otp").disabled = false;
  await revealBox($("otp-box"), $("otp"));
  if (gone()) return;
  if (demoFill) {
    await delay(1500);
    if (gone()) return;
    await typeValue($("otp"), "123456", token, gone); // A Resend meanwhile: stop, the box is the owner's.
    if (gone()) return;
    await delay(1000);
    if (gone()) return;
    await validateOtp();
  }
}

async function validateOtp() {
  if (validating || resending || otpVerified || $("otp-box").hidden) return; // No OTP sent for these details.
  const val = $("otp").value.trim();
  if (otpProblem("aadhaar", val) === "format") {
    rejectOtp("aadhaar", "format");
    return;
  }
  $("otp-error").hidden = true;
  const token = epoch;
  const round = otpRound;
  const issue = otpIssues;
  const sentAt = otpSentAt.aadhaar;
  validating = true;
  await postbackWait("btn-validate-otp");
  validating = false;
  if (token !== epoch || round !== otpRound) return; // The Aadhaar details changed meanwhile.
  if (issue !== otpIssues) return; // A new code was sent meanwhile: the one typed was for the old code.
  const problem = otpProblem("aadhaar", val, sentAt); // Checked as the site does, after the postback.
  if (problem) {
    rejectOtp("aadhaar", problem);
    return;
  }
  otpVerified = true;
  $("sec-aadhaar").classList.add("verified");
  $("aadhaar-ok").hidden = false;
  $("otp-box").hidden = true;
  enableAadhaar(false);
  showStage(Math.max(stage, 1));
  updateSubmit();
  post({ type: "otp_verified", revision: challengeRevisions });
  $("sec-pan").scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
}

function isValidPan(raw) {
  return /^[A-Z]{5}[0-9]{4}[A-Z]$/.test(String(raw || "").replace(/\s+/g, "").toUpperCase());
}

// What a fictional PAN record's answer says on screen. No expected name or date is ever sent or shown.
const PAN_RECORD_ERRORS = {
  name_mismatch: "Name of PAN Holder does not match the PAN record. Please check the name on the PAN card.",
  dob_mismatch: "DOB/DOI as per PAN does not match the PAN record. Please check the date on the PAN card.",
  temporary: "The PAN service is temporarily unavailable. Please try again."
};

let panAttempts = {}; // Per PAN, so the fictional temporary failure happens once per page.

function isValidDateDMY(raw) {
  const s = String(raw || "").trim();
  const m = s.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  if (!m) return false;
  const day = Number(m[1]);
  const month = Number(m[2]);
  const year = Number(m[3]);
  if (year < 1900 || year > 2100 || month < 1 || month > 12 || day < 1) return false;
  const d = new Date(year, month - 1, day);
  return d.getFullYear() === year && d.getMonth() === month - 1 && d.getDate() === day;
}

function panValidationError() {
  if (!otpVerified) return { ui: "Please verify Aadhaar with the OTP first.", code: "no_otp" };
  const missing = [];
  if (!isFilled("organisation_type")) missing.push("Type of Organisation");
  if (!isFilled("pan")) missing.push("PAN");
  if (!isFilled("pan_name")) missing.push("Name of PAN Holder");
  if (!isFilled("pan_dob")) missing.push("DOB/DOI as per PAN");
  if (missing.length) {
    return {
      ui: "Please fill " + missing.join(", ") + ".",
      code: "missing_fields"
    };
  }
  if (!isValidPan($("f-pan").dataset.raw || "")) {
    return {
      ui: "Please enter a valid PAN Number.",
      code: "pan_format"
    };
  }
  if (!isValidDateDMY($("f-pan_dob").dataset.raw || "")) {
    return {
      ui: "Please enter DOB/DOI as per PAN in DD/MM/YYYY format.",
      code: "dob_format"
    };
  }
  if (!$("pan-consent").checked) {
    return {
      ui: "Please tick the PAN consent to continue.",
      code: "no_consent"
    };
  }
  return null;
}

async function validatePan(fromAction, attempt) {
  const answer = (reply) => post(attempt ? { ...reply, attempt } : reply);
  if (validatingPan) return;
  if (panVerified) {
    if (fromAction) answer({ type: "pan_validated", ok: true });
    return;
  }
  const err = $("pan-error");
  const problem = panValidationError();
  if (problem) {
    err.hidden = false;
    err.textContent = problem.ui;
    err.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
    answer({ type: "pan_validated", ok: false, code: problem.code });
    return;
  }
  err.hidden = true;
  const token = epoch;
  validatingPan = true;
  await postbackWait("btn-validate-pan");
  validatingPan = false;
  if (token !== epoch) return;
  const recheck = panValidationError();
  if (recheck) {
    err.hidden = false;
    err.textContent = recheck.ui;
    err.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
    answer({ type: "pan_validated", ok: false, code: recheck.code });
    return;
  }
  const pan = panChars();
  panAttempts[pan] = (panAttempts[pan] || 0) + 1;
  const recordProblem = panRecordFailure(pan, $("f-pan_name").dataset.raw, $("f-pan_dob").dataset.raw,
    panAttempts[pan]);
  if (recordProblem) {
    err.hidden = false;
    err.textContent = PAN_RECORD_ERRORS[recordProblem];
    err.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
    answer({ type: "pan_validated", ok: false, code: recordProblem });
    return;
  }
  panVerified = true;
  $("sec-pan").classList.add("verified");
  $("pan-ok").hidden = false;
  lockPan(true);
  showStage(2);
  updateSubmit();
  answer({ type: "pan_validated", ok: true });
  $("pan-ok").scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
}

// Only after the owner pressed Submit and OK on both confirms (trusted clicks, see fields.js).
async function openFinalOtp(review) {
  if (submitting || !readyToSubmit()) return; // Not while a final code is being checked.
  await postbackWait("btn-submit");
  if (!checkFinalReview(review)) return;
  issueOtp("final");
  $("final-otp-box").hidden = false;
  $("final-otp").disabled = false;
  $("btn-final-submit").disabled = false;
  announceOtp("final");
  await revealBox($("final-otp-box"), $("final-otp"));
}

async function submitFinalOtp() {
  const review = finalReview;
  if (submitting || resending || certIssued || $("final-otp-box").hidden || !checkFinalReview(review)) return;
  const val = $("final-otp").value.trim();
  if (otpProblem("final", val) === "format") {
    rejectOtp("final", "format");
    return;
  }
  $("final-otp-error").hidden = true;
  const token = epoch;
  const issue = otpIssues;
  const sentAt = otpSentAt.final;
  submitting = true;
  $("btn-final-submit").disabled = true;
  await postbackWait("btn-final-submit");
  if (token !== epoch) return;
  submitting = false;
  if (certIssued || !checkFinalReview(review) || issue !== otpIssues) { // A new code meanwhile: the typed one is old.
    $("btn-final-submit").disabled = certIssued;
    return;
  }
  const problem = otpProblem("final", val, sentAt);
  if (problem) {
    $("btn-final-submit").disabled = false;
    rejectOtp("final", problem);
    return;
  }
  finalReview = null;
  showCertificate();
}

async function placeOtp({ box, ticket, value }) {
  const final = box === "final";
  const busy = resending || (final ? submitting || certIssued || !readyToSubmit() : generating || validating || otpVerified);
  if (!otpChallenge || box !== otpChallenge.box || ticket !== otpChallenge.ticket || busy ||
      $(final ? "final-otp-box" : "otp-box").hidden || typeof value !== "string" || !/^\d{6}$/.test(value)) {
    post({ type: "otp_unplaced" });
    return;
  }
  const input = $(final ? "final-otp" : "otp");
  input.value = value;
  const result = final ? submitFinalOtp() : validateOtp(); // Both read the value before waiting for postback.
  input.value = "";
  await result;
}

function stateParts(name) {
  const want = String(name || "").trim().toLowerCase();
  const row = STATES.find(function (s) { return s[0].toLowerCase() === want; });
  return row ? { code: row[1], gst: row[2] } : { code: "XX", gst: "00" };
}

function makeUrn() {
  const parts = stateParts($("f-state").value);
  let tail = "";
  for (let i = 0; i < 5; i++) tail += Math.floor(Math.random() * 10);
  return "UDYAM-" + parts.code + "-" + parts.gst + "-00" + tail;
}

function todayDMY() {
  const d = new Date();
  const p = function (n) { return String(n).padStart(2, "0"); };
  return p(d.getDate()) + "/" + p(d.getMonth() + 1) + "/" + d.getFullYear();
}

function drawQr(text) {
  const n = 21;
  const qr = $("cert-qr");
  qr.textContent = "";
  let seed = 2166136261;
  for (let i = 0; i < text.length; i++) {
    seed = Math.imul(seed ^ text.charCodeAt(i), 16777619);
  }
  function rnd() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed;
  }
  function isFinder(r, c) {
    const origins = [[0, 0], [0, n - 7], [n - 7, 0]];
    for (let i = 0; i < origins.length; i++) {
      const r0 = origins[i][0];
      const c0 = origins[i][1];
      if (r < r0 || c < c0 || r >= r0 + 7 || c >= c0 + 7) continue;
      const lr = r - r0;
      const lc = c - c0;
      const edge = lr === 0 || lc === 0 || lr === 6 || lc === 6;
      const core = lr >= 2 && lr <= 4 && lc >= 2 && lc <= 4;
      return edge || core;
    }
    return false;
  }
  function nearFinder(r, c) {
    const zones = [[0, 0], [0, n - 8], [n - 8, 0]];
    return zones.some(function (z) {
      return r >= z[0] && r < z[0] + 8 && c >= z[1] && c < z[1] + 8;
    });
  }
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) {
      const cell = document.createElement("i");
      if (isFinder(r, c) || (!nearFinder(r, c) && (rnd() & 3) === 0)) cell.className = "on";
      qr.appendChild(cell);
    }
  }
}

// Where each state's MSME Development and Facilitation Office sits (sample only; others show the state).
const DFO = {
  "Andhra Pradesh": "VISAKHAPATNAM", "Assam": "GUWAHATI", "Bihar": "PATNA", "Chhattisgarh": "RAIPUR",
  "Delhi": "NEW DELHI", "Gujarat": "AHMEDABAD", "Haryana": "KARNAL", "Jharkhand": "RANCHI",
  "Karnataka": "BENGALURU", "Kerala": "THRISSUR", "Madhya Pradesh": "INDORE", "Maharashtra": "MUMBAI",
  "Odisha": "CUTTACK", "Punjab": "LUDHIANA", "Rajasthan": "JAIPUR", "Tamil Nadu": "CHENNAI",
  "Telangana": "HYDERABAD", "Uttar Pradesh": "KANPUR", "West Bengal": "KOLKATA"
};

function raw(name) {
  return (fieldEl(name).dataset.raw || "").trim();
}

function officeAddress() {
  const parts = ["address_flat", "address_premises", "address_village", "address_block", "address_road", "address_city"]
    .map(raw).filter(Boolean);
  return parts.concat([raw("district"), raw("state")].filter(Boolean)).join(", ") + (raw("pin") ? " - " + raw("pin") : "");
}

function tableRows(body, rows) {
  body.textContent = "";
  rows.forEach(function (cells) {
    const tr = document.createElement("tr");
    cells.forEach(function (cell) {
      const td = document.createElement("td");
      td.textContent = cell;
      tr.appendChild(td);
    });
    body.appendChild(tr);
  });
}

function classificationYear() {
  const d = new Date();
  const y = d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1;
  return y + "-" + String(y + 1).slice(2);
}

function showCertificate() {
  if (certIssued) return;
  certIssued = true;
  const urn = makeUrn();
  const date = todayDMY();
  const etype = enterpriseType();
  const nic = nicRows.length ? nicRows[0].code + " " + nicRows[0].title : raw("nic_code");
  const rows = {
    enterprise: raw("business_name").toUpperCase(), org: raw("organisation_type"), activity: raw("activity"),
    social: raw("social_category"), gender: raw("gender"), divyang: raw("divyang"),
    inc: raw("incorporation_date"), start: raw("start_date"), address: officeAddress(),
    mobile: raw("mobile"), email: raw("email"), dic: $("p-dic").value,
    dfo: DFO[raw("state")] || raw("state").toUpperCase(), date: date
  };
  $("cert-urn").textContent = urn;
  Object.keys(rows).forEach(function (key) { $("cert-" + key).textContent = rows[key]; });
  tableRows($("cert-etype"), [["1", classificationYear(), etype, date]]);
  tableRows($("cert-plants"), plants.map(function (p, i) { return [String(i + 1), p.unit, plantAddress(p)]; }));
  tableRows($("cert-nic"), nicRows.map(function (r, i) { return [String(i + 1), r.d2, r.d4, r.d5, r.type]; }));
  drawQr(urn);
  $("form-body").hidden = true;
  $("certificate").hidden = false;
  post({
    type: "submitted", urn: urn, enterprise: raw("business_name"), owner: raw("name"),
    org: rows.org, etype: etype, activity: rows.activity, nic: nic, date: date
  });
  $("certificate").scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
}

function resetAll() {
  epoch++;
  showFormYear();  // A new conversation after midnight on 31 March shows the new year.
  dropQueued();  // Queued fills are answered as not taken instead of vanishing unacknowledged.
  otpRound++;
  identityRevisions = {};
  challengeRevisions = {};
  otpChallenge = null;
  finalReview = null;
  otpVerified = false;
  panVerified = false;
  panAttempts = {};
  generating = false;
  validating = false;
  validatingPan = false;
  submitting = false;
  certIssued = false;
  demoMobile = false;
  Object.keys(contactShown).forEach(function (name) { delete contactShown[name]; });
  answerConfirm(false);
  Object.keys(FIELD).forEach(function (name) {
    const el = fieldEl(name);
    el.dataset.raw = "";
    if (FIELD[name].kind === "radio") setRadio(name, "");
    else if (el.tagName === "SELECT") el.selectedIndex = 0;
    else el.value = "";
    el.classList.remove("flash");
    setTick(name, false);
  });
  ["otp", "final-otp"].forEach(function (id) { $(id).value = ""; });
  resetOtps();
  ["otp-box", "aadhaar-ok", "aadhaar-error", "otp-error", "pan-ok", "pan-error", "final-otp-box",
    "final-otp-error", "postback", "certificate"].forEach(function (id) { $(id).hidden = true; });
  $("sec-aadhaar").classList.remove("verified");
  $("sec-pan").classList.remove("verified");
  $("cert-urn").textContent = "";
  $("cert-qr").textContent = "";
  $("form-body").hidden = false;
  resetPortalOnly();
  enableAadhaar(true);
  lockPan(false);
  showStage(0);
  submitReady = null; // A new session on the chat page: tell it again, even if nothing changed here.
  updateSubmit();
  window.scrollTo(0, 0);
}

function bindManual(name) {
  const el = fieldEl(name);
  const kind = FIELD[name].kind;
  if (kind === "nic") return; // The activity list sets it (activity.js).
  if (kind === "select" || kind === "radio") {
    el.addEventListener("change", function () {
      const value = kind === "radio" ? (el.querySelector("input:checked") || {}).value || "" : el.value;
      if (value === (el.dataset.raw || "")) return;
      el.dataset.raw = value;
      setTick(name, false);
      syncDerived(name);
      updateSubmit();
    });
    return;
  }
  el.addEventListener("focus", function () {
    if (maskedKind(kind) && el.dataset.raw) el.value = el.dataset.raw;
  });
  el.addEventListener("input", function () {
    // Even replacing the Demo's placeholder with identical digits must recheck Submit.
    if (name === "mobile" && demoMobile) demoMobile = false;
    else if (el.value === (el.dataset.raw || "")) return;
    el.dataset.raw = el.value;
    setTick(name, false);
    syncDerived(name);
    updateSubmit();
  });
  el.addEventListener("blur", function () {
    const prevRaw = el.dataset.raw || "";
    const nextRaw = normalize(name);
    applyDisplay(name);
    if (name === "mobile" || name === "email") revealContactError(name);
    if (nextRaw !== prevRaw) {
      syncDerived(name);
      updateSubmit();
    }
  });
}

// The app's review sheet sends the owner here once they have checked the form. It only brings Submit into view and
// marks it for a few seconds; the owner presses it (and OK twice, and types the OTP) themselves.
function showSubmit() {
  const button = $("btn-submit");
  button.scrollIntoView({ block: "center" });
  button.classList.add("is-pointed");
  setTimeout(function () { button.classList.remove("is-pointed"); }, 4000);
}

function init() {
  initStates();
  Object.keys(FIELD).forEach(function (name) {
    fieldEl(name).dataset.raw = "";
    bindManual(name);
  });
  bindPortalOnly();
  bindConfirm();
  resetPortalOnly();
  showStage(0);
  updateSubmit();

  $("aspnetForm").addEventListener("submit", function (event) { event.preventDefault(); });
  ["input", "change"].forEach(function (type) {
    $("aspnetForm").addEventListener(type, function () { checkFinalReview(finalReview); });
  });
  $("btn-generate-otp").addEventListener("click", function () { generateOtp(); });
  $("btn-validate-otp").addEventListener("click", function () { validateOtp(); });
  bindOtps();
  $("btn-validate-pan").addEventListener("click", function () { validatePan(false); });
  $("otp").addEventListener("keydown", function (event) {
    if (event.key === "Enter" && event.isTrusted) {
      event.preventDefault();
      validateOtp();
    }
  });
  $("btn-submit").addEventListener("click", function (event) {
    if (!event.isTrusted) return;
    if ($("btn-submit").disabled || !readyToSubmit()) return;
    confirmThenSubmit();
  });
  $("btn-final-submit").addEventListener("click", function (event) {
    if (!event.isTrusted) return;
    submitFinalOtp();
  });
  $("final-otp").addEventListener("keydown", function (event) {
    if (event.key === "Enter" && event.isTrusted) {
      event.preventDefault();
      submitFinalOtp();
    }
  });

  window.addEventListener("message", function (event) {
    if (event.origin !== location.origin) return;
    const data = event.data;
    if (!data || typeof data !== "object") return;
    if (data.type === "fill") {
      enqueue(applyField, data);
      return;
    }
    if (data.type === "action" && data.action === "generate_otp") {
      const demoFill = data.demo === true;
      enqueue(function () { return generateOtp(demoFill); });
      return;
    }
    if (data.type === "action" && data.action === "validate_pan") {
      const attempt = typeof data.attempt === "string" ? data.attempt : undefined;
      enqueue(function () { return validatePan(true, attempt); });
      return;
    }
    if (data.type === "action" && data.action === "add_plant") {
      enqueue(addPlantFromOffice);
      return;
    }
    if (data.type === "show_submit") showSubmit();
    if (data.type === "otp" && window.parent !== window && event.source === window.parent) {
      enqueue(function () { return placeOtp(data); });
      return;
    }
    if (data.type === "otp_resend" && window.parent !== window && event.source === window.parent) {
      enqueue(function () { return resendOtp(data.box); });
      return;
    }
    if (data.type === "action" && data.action === "add_other_plant" && data.unit && typeof data.unit === "object") {
      const unit = data.unit;
      enqueue(function () { return addOtherPlant(unit); });
      return;
    }
    if (data.type === "reset") resetAll();
  });

}

init();
