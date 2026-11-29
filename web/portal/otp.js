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

async function generateOtp(demoFill) {
  if (generating || otpVerified) return;
  const err = $("aadhaar-error");
  if (aadhaarDigits().length !== 12) {
    err.hidden = false;
    err.textContent = "Enter a 12-digit Aadhaar number. / 12 अंकों का आधार दर्ज करें।";
    return;
  }
  if (!$("consent").checked) {
    err.hidden = false;
    err.textContent = "Tick Aadhaar consent to continue. / आगे बढ़ने के लिए सहमति दें।";
    return;
  }
  err.hidden = true;
  const token = epoch;
  generating = true;
  await postbackWait("btn-generate-otp");
  generating = false;
  if (token !== epoch || otpVerified) return;
  $("otp-box").hidden = false;
  post({ type: "otp_sent" });
  $("otp").disabled = false;
  $("btn-validate-otp").disabled = false;
  await revealBox($("otp-box"), $("otp"));
  if (token !== epoch || otpVerified) return;
  if (demoFill) {
    await delay(1500);
    if (token !== epoch || otpVerified) return;
    await typeValue($("otp"), "123456", token);
    if (token !== epoch || otpVerified) return;
    await delay(1000);
    if (token !== epoch || otpVerified) return;
    await validateOtp();
  }
}

async function validateOtp() {
  if (validating || otpVerified) return;
  const err = $("otp-error");
  const val = $("otp").value.trim();
  if (val !== "123456") {
    err.hidden = false;
    err.textContent = "Incorrect OTP / गलत OTP";
    return;
  }
  err.hidden = true;
  const token = epoch;
  validating = true;
  await postbackWait("btn-validate-otp");
  validating = false;
  if (token !== epoch) return;
  otpVerified = true;
  $("sec-aadhaar").classList.add("verified");
  $("aadhaar-ok").hidden = false;
  enableAadhaar(false);
  $("locknote").hidden = true;
  setLocked(false);
  updateSubmit();
  markSteps();
  post({ type: "otp_verified" });
}

function isValidPan(raw) {
  return /^[A-Z]{5}[0-9]{4}[A-Z]$/.test(String(raw || "").replace(/\s+/g, "").toUpperCase());
}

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
  const missing = [];
  if (!isFilled("organisation_type")) missing.push("Type of Organisation");
  if (!isFilled("pan")) missing.push("PAN");
  if (!isFilled("pan_name")) missing.push("Name of PAN Holder");
  if (!isFilled("pan_dob")) missing.push("DOB/DOI as per PAN");
  if (missing.length) {
    return {
      ui: "Fill " + missing.join(", ") + " before PAN validation. / पैन सत्यापन से पहले सभी आवश्यक पैन विवरण भरें।",
      code: "missing_fields"
    };
  }
  if (!isValidPan($("f-pan").dataset.raw || "")) {
    return {
      ui: "Enter a valid 10-character PAN (ABCDE1234F). / सही 10-अक्षर का पैन दर्ज करें (ABCDE1234F)।",
      code: "pan_format"
    };
  }
  if (!isValidDateDMY($("f-pan_dob").dataset.raw || "")) {
    return {
      ui: "Enter a valid DOB/DOI in DD/MM/YYYY format. / सही जन्म या निगमन तिथि (DD/MM/YYYY) दर्ज करें।",
      code: "dob_format"
    };
  }
  if (!$("pan-consent").checked) {
    return {
      ui: "Tick PAN consent to continue. / आगे बढ़ने के लिए पैन सहमति दें।",
      code: "no_consent"
    };
  }
  return null;
}

async function validatePan(fromAction) {
  if (validatingPan) return;
  if (panVerified) {
    if (fromAction) post({ type: "pan_validated", ok: true });
    return;
  }
  const err = $("pan-error");
  const problem = panValidationError();
  if (problem) {
    err.hidden = false;
    err.textContent = problem.ui;
    err.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
    post({ type: "pan_validated", ok: false, code: problem.code });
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
    post({ type: "pan_validated", ok: false, code: recheck.code });
    return;
  }
  panVerified = true;
  $("sec-pan").classList.add("verified");
  $("pan-ok").hidden = false;
  $("pan-ok").scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
  updateSubmit();
  markSteps();
  post({ type: "pan_validated", ok: true });
}

async function openFinalOtp() {
  if (!readyToSubmit()) return;
  const token = epoch;
  await postbackWait("btn-submit");
  if (token !== epoch || !readyToSubmit()) return;
  finalOtpSent = true;
  $("final-otp-error").hidden = true;
  $("final-otp-box").hidden = false;
  $("final-otp").disabled = false;
  $("btn-final-submit").disabled = false;
  post({ type: "otp_sent" });
  await revealBox($("final-otp-box"), $("final-otp"));
}

async function submitFinalOtp() {
  if (submitting || certIssued || !readyToSubmit()) return;
  const err = $("final-otp-error");
  const val = $("final-otp").value.trim();
  if (val !== "123456") {
    err.hidden = false;
    err.textContent = "Incorrect OTP / गलत OTP";
    return;
  }
  err.hidden = true;
  const token = epoch;
  submitting = true;
  $("btn-final-submit").disabled = true;
  await postbackWait("btn-final-submit");
  if (token !== epoch) return;
  submitting = false;
  if (certIssued || !readyToSubmit()) {
    $("btn-final-submit").disabled = certIssued;
    return;
  }
  showCertificate();
}
