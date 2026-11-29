"use strict";

async function postbackWait() {
  const bar = $("postback");
  $("__EVENTTARGET").value = "btn-generate-otp";
  bar.hidden = false;
  await pause(400);
  bar.hidden = true;
}

function delay(ms) {
  return new Promise(function (resolve) { setTimeout(resolve, ms); });
}

function revealOtp() {
  const box = $("otp-box");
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
      if (smooth) $("otp").focus({ preventScroll: true });
      else finish();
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
  await postbackWait();
  generating = false;
  if (token !== epoch || otpVerified) return;
  $("otp-box").hidden = false;
  post({ type: "otp_sent" }); // Tells the server an OTP is due, so it stays hidden even if typed in chat.
  $("otp").disabled = false;
  $("btn-validate-otp").disabled = false;
  await revealOtp();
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
  await postbackWait();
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

function showCertificate() {
  const urn = makeUrn();
  const shown = function (id) {
    const el = $(id);
    return (el.dataset.raw || el.value || "").trim();
  };
  $("cert-urn").textContent = urn;
  $("cert-enterprise").textContent = shown("f-business_name");
  $("cert-owner").textContent = shown("f-name");
  $("cert-org").textContent = $("f-organisation_type").value;
  $("cert-etype").textContent = $("etype-value").textContent;
  $("cert-activity").textContent = $("f-activity").value;
  $("cert-nic").textContent = shown("f-nic_code");
  $("cert-date").textContent = todayDMY();
  drawQr(urn);
  $("form-body").hidden = true;
  $("certificate").hidden = false;
  post({ type: "submitted", urn: urn });
  $("certificate").scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
}

function resetAll() {
  epoch++;
  queue.length = 0;
  otpVerified = false;
  generating = false;
  validating = false;
  Object.keys(FIELD).forEach(function (name) {
    const el = fieldEl(name);
    el.value = "";
    el.dataset.raw = "";
    if (el.tagName === "SELECT") el.selectedIndex = 0;
    el.classList.remove("flash");
    setTick(name, false);
  });
  $("consent").checked = false;
  setTick("consent", false);
  $("decl").checked = false;
  $("otp").value = "";
  $("otp-box").hidden = true;
  $("aadhaar-ok").hidden = true;
  $("aadhaar-error").hidden = true;
  $("otp-error").hidden = true;
  $("postback").hidden = true;
  $("sec-aadhaar").classList.remove("verified");
  $("certificate").hidden = true;
  ["cert-urn", "cert-enterprise", "cert-owner", "cert-org", "cert-etype", "cert-activity", "cert-nic", "cert-date"].forEach(function (id) {
    $(id).textContent = "";
  });
  $("form-body").hidden = false;
  $("locknote").hidden = false;
  enableAadhaar(true);
  setLocked(true);
  updateEnterprise();
  updateWorkers();
  updateSubmit();
  markSteps();
  $("cert-qr").textContent = "";
}
