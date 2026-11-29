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
  queue.length = 0;
  otpVerified = false;
  panVerified = false;
  finalOtpSent = false;
  generating = false;
  validating = false;
  validatingPan = false;
  submitting = false;
  certIssued = false;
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
  updateSubmit();
  window.scrollTo(0, 0);
}
