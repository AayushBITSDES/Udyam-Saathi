"use strict";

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
  if (certIssued) return;
  certIssued = true;
  const urn = makeUrn();
  const shown = function (id) {
    const el = $(id);
    return (el.dataset.raw || el.value || "").trim();
  };
  const cert = {
    type: "submitted",
    urn: urn,
    enterprise: shown("f-business_name"),
    owner: shown("f-name"),
    org: $("f-organisation_type").value,
    etype: $("etype-value").textContent,
    activity: $("f-activity").value,
    nic: shown("f-nic_code"),
    date: todayDMY()
  };
  $("cert-urn").textContent = cert.urn;
  $("cert-enterprise").textContent = cert.enterprise;
  $("cert-owner").textContent = cert.owner;
  $("cert-org").textContent = cert.org;
  $("cert-etype").textContent = cert.etype;
  $("cert-activity").textContent = cert.activity;
  $("cert-nic").textContent = cert.nic;
  $("cert-date").textContent = cert.date;
  drawQr(urn);
  $("form-body").hidden = true;
  $("certificate").hidden = false;
  post(cert);
  $("certificate").scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
}

function resetAll() {
  epoch++;
  queue.length = 0;
  otpVerified = false;
  panVerified = false;
  finalOtpSent = false;
  generating = false;
  validating = false;
  validatingPan = false;
  submitting = false;
  certIssued = false;
  Object.keys(FIELD).forEach(function (name) {
    const el = fieldEl(name);
    el.value = "";
    el.dataset.raw = "";
    if (el.tagName === "SELECT") el.selectedIndex = 0;
    el.classList.remove("flash");
    setTick(name, false);
  });
  $("otp").value = "";
  $("otp-box").hidden = true;
  $("aadhaar-ok").hidden = true;
  $("aadhaar-error").hidden = true;
  $("otp-error").hidden = true;
  $("pan-ok").hidden = true;
  $("pan-error").hidden = true;
  $("final-otp").value = "";
  $("final-otp-box").hidden = true;
  $("final-otp-error").hidden = true;
  $("postback").hidden = true;
  $("sec-aadhaar").classList.remove("verified");
  $("sec-pan").classList.remove("verified");
  $("certificate").hidden = true;
  ["cert-urn", "cert-enterprise", "cert-owner", "cert-org", "cert-etype", "cert-activity", "cert-nic", "cert-date"].forEach(function (id) {
    $(id).textContent = "";
  });
  $("form-body").hidden = false;
  $("locknote").hidden = false;
  resetPortalOnly();
  enableAadhaar(true);
  setLocked(true);
  updateSubmit();
  markSteps();
  $("cert-qr").textContent = "";
}
