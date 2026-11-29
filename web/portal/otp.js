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

async function validatePan() {
  if (panVerified) return;
  const err = $("pan-error");
  const missing = [];
  if (!isFilled("organisation_type")) missing.push("Type of Organisation");
  if (!isFilled("pan")) missing.push("PAN");
  if (!isFilled("pan_name")) missing.push("Name of PAN Holder");
  if (!isFilled("pan_dob")) missing.push("DOB/DOI as per PAN");
  if (missing.length) {
    err.hidden = false;
    err.textContent = "Fill " + missing.join(", ") + " before PAN validation. / पैन सत्यापन से पहले सभी आवश्यक पैन विवरण भरें।";
    err.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
    return;
  }
  err.hidden = true;
  const token = epoch;
  await postbackWait("btn-validate-pan");
  if (token !== epoch) return;
  $("pan-consent").checked = true;
  setTick("pan-consent", true);
  panVerified = true;
  $("pan-ok").hidden = false;
  $("pan-ok").scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
  updateSubmit();
  markSteps();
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
  if (!readyToSubmit()) return;
  const err = $("final-otp-error");
  const val = $("final-otp").value.trim();
  if (val !== "123456") {
    err.hidden = false;
    err.textContent = "Incorrect OTP / गलत OTP";
    return;
  }
  err.hidden = true;
  const token = epoch;
  await postbackWait("btn-final-submit");
  if (token !== epoch || !readyToSubmit()) return;
  showCertificate();
}
