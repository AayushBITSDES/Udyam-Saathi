/* Mock Udyam portal.
   Accepted messages: fill, action generate_otp, reset.
   generate_otp waits until fills already in the queue finish.
   demo:true types 123456 and verifies it. Nothing in a message can submit the form. */
(function () {
  "use strict";

  const FIELD = {
    aadhaar: { id: "f-aadhaar", kind: "aadhaar" },
    name: { id: "f-name", kind: "text" },
    mobile: { id: "f-mobile", kind: "text" },
    organisation_type: { id: "f-organisation_type", kind: "select" },
    pan: { id: "f-pan", kind: "pan" },
    business_name: { id: "f-business_name", kind: "text" },
    address: { id: "f-address", kind: "text" },
    district: { id: "f-district", kind: "text" },
    state: { id: "f-state", kind: "select" },
    pin: { id: "f-pin", kind: "text" },
    start_date: { id: "f-start_date", kind: "text" },
    activity: { id: "f-activity", kind: "select" },
    nic_code: { id: "f-nic_code", kind: "text" },
    workers_male: { id: "f-workers_male", kind: "text" },
    workers_female: { id: "f-workers_female", kind: "text" },
    investment: { id: "f-investment", kind: "money" },
    turnover: { id: "f-turnover", kind: "money" },
    bank_account: { id: "f-bank_account", kind: "bank" },
    ifsc: { id: "f-ifsc", kind: "upper" }
  };

  const STATES = [
    ["Andaman and Nicobar Islands", "AN", "35"],
    ["Andhra Pradesh", "AP", "37"],
    ["Arunachal Pradesh", "AR", "12"],
    ["Assam", "AS", "18"],
    ["Bihar", "BR", "10"],
    ["Chandigarh", "CH", "04"],
    ["Chhattisgarh", "CG", "22"],
    ["Dadra and Nagar Haveli and Daman and Diu", "DN", "26"],
    ["Delhi", "DL", "07"],
    ["Goa", "GA", "30"],
    ["Gujarat", "GJ", "24"],
    ["Haryana", "HR", "06"],
    ["Himachal Pradesh", "HP", "02"],
    ["Jammu and Kashmir", "JK", "01"],
    ["Jharkhand", "JH", "20"],
    ["Karnataka", "KA", "29"],
    ["Kerala", "KL", "32"],
    ["Ladakh", "LA", "38"],
    ["Lakshadweep", "LD", "31"],
    ["Madhya Pradesh", "MP", "23"],
    ["Maharashtra", "MH", "27"],
    ["Manipur", "MN", "14"],
    ["Meghalaya", "ML", "17"],
    ["Mizoram", "MZ", "15"],
    ["Nagaland", "NL", "13"],
    ["Odisha", "OD", "21"],
    ["Puducherry", "PY", "34"],
    ["Punjab", "PB", "03"],
    ["Rajasthan", "RJ", "08"],
    ["Sikkim", "SK", "11"],
    ["Tamil Nadu", "TN", "33"],
    ["Telangana", "TS", "36"],
    ["Tripura", "TR", "16"],
    ["Uttar Pradesh", "UP", "09"],
    ["Uttarakhand", "UK", "05"],
    ["West Bengal", "WB", "19"]
  ];

  const DEMO = [
    ["aadhaar", "234567890124"],
    ["name", "Sunita Devi"],
    ["organisation_type", "Proprietary"],
    ["pan", "ABCDE1234F"],
    ["investment", "50000"],
    ["turnover", "300000"],
    ["business_name", "Sunita Home Tiffin Service"],
    ["mobile", "9876543210"],
    ["address", "12, Station Road, Kalyan"],
    ["pin", "421301"],
    ["state", "Maharashtra"],
    ["district", "Kalyan"],
    ["start_date", "01/06/2024"],
    ["bank_account", "123456789012"],
    ["ifsc", "SBIN0001234"],
    ["activity", "Services"],
    ["nic_code", "56210 Event catering / outdoor food"],
    ["workers_male", "0"],
    ["workers_female", "2"]
  ];

  let epoch = 0;
  let otpVerified = false;
  let generating = false;
  let validating = false;
  let running = false;
  const queue = [];

  function reduced() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function pause(ms) {
    if (reduced() || ms <= 0) return Promise.resolve();
    return new Promise(function (resolve) { setTimeout(resolve, ms); });
  }

  function $(id) { return document.getElementById(id); }

  function post(msg) {
    parent.postMessage(msg, location.origin);
  }

  function enqueue(fn) {
    queue.push(fn);
    if (running) return;
    running = true;
    pump();
  }

  async function pump() {
    while (queue.length) {
      const fn = queue.shift();
      try { await fn(); }
      catch (err) { console.error(err); }
    }
    running = false;
    if (queue.length) {
      running = true;
      await pump();
    }
  }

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

  async function typeValue(el, text, token) {
    el.value = "";
    if (reduced() || !text) {
      el.value = text;
      return;
    }
    for (let i = 0; i < text.length; i++) {
      if (token !== epoch) return;
      el.value += text.charAt(i);
      await pause(25);
    }
  }

  async function fillField(name, value) {
    if (typeof name !== "string" || !FIELD[name]) return;
    if (typeof value !== "string" && typeof value !== "number") value = "";
    const token = epoch;
    const spec = FIELD[name];
    const el = fieldEl(name);
    const row = $("row-" + name) || el;
    row.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
    await pause(180);
    if (token !== epoch) return;

    const text = String(value);
    if (spec.kind === "select") {
      chooseOption(el, text);
      el.dataset.raw = el.value;
    } else {
      const typed = spec.kind === "money"
        ? (parseAmount(text) == null ? "" : String(parseAmount(text)))
        : text;
      await typeValue(el, typed, token);
      if (token !== epoch) return;
      el.dataset.raw = typed;
      normalize(name);
      applyDisplay(name);
    }
    if (token !== epoch) return;
    flash(el);
    if (name === "aadhaar") syncConsent();
    if (name === "investment" || name === "turnover") updateEnterprise();
    if (name === "workers_male" || name === "workers_female") updateWorkers();
    updateSubmit();
    await pause(320);
    if (token !== epoch) return;
    setTick(name, isFilled(name));
  }

  async function postbackWait() {
    const bar = $("postback");
    $("__EVENTTARGET").value = "btn-generate-otp";
    bar.hidden = false;
    await pause(400);
    bar.hidden = true;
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
    $("otp").disabled = false;
    $("btn-validate-otp").disabled = false;
    if (!reduced()) $("otp").focus();
    if (demoFill) {
      await typeValue($("otp"), "123456", token);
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

  function bindManual(name) {
    const el = fieldEl(name);
    const kind = FIELD[name].kind;
    if (kind === "select") {
      el.addEventListener("change", function () {
        el.dataset.raw = el.value;
        setTick(name, false);
        updateSubmit();
      });
      return;
    }
    el.addEventListener("focus", function () {
      if (maskedKind(kind) && el.dataset.raw) el.value = el.dataset.raw;
    });
    el.addEventListener("input", function () {
      el.dataset.raw = el.value;
      setTick(name, false);
      if (name === "aadhaar") syncConsent();
      if (name === "investment" || name === "turnover") updateEnterprise();
      if (name === "workers_male" || name === "workers_female") updateWorkers();
      updateSubmit();
    });
    el.addEventListener("blur", function () {
      normalize(name);
      applyDisplay(name);
      if (name === "aadhaar") syncConsent();
      if (name === "investment" || name === "turnover") updateEnterprise();
      updateSubmit();
    });
  }

  function init() {
    initStates();
    Object.keys(FIELD).forEach(function (name) {
      fieldEl(name).dataset.raw = "";
      bindManual(name);
    });
    setLocked(true);
    updateEnterprise();
    updateWorkers();
    updateSubmit();
    markSteps();

    $("aspnetForm").addEventListener("submit", function (event) { event.preventDefault(); });
    $("btn-generate-otp").addEventListener("click", function () { generateOtp(); });
    $("btn-validate-otp").addEventListener("click", function () { validateOtp(); });
    $("otp").addEventListener("keydown", function (event) {
      if (event.key === "Enter" && event.isTrusted) {
        event.preventDefault();
        validateOtp();
      }
    });
    $("decl").addEventListener("change", updateSubmit);
    $("btn-submit").addEventListener("click", function (event) {
      if (!event.isTrusted) return;
      if ($("btn-submit").disabled) return;
      if (!otpVerified || !$("decl").checked || !allRequiredFilled()) return;
      showCertificate();
    });

    window.addEventListener("message", function (event) {
      if (event.origin !== location.origin) return;
      const data = event.data;
      if (!data || typeof data !== "object") return;
      if (data.type === "fill") {
        enqueue(function () { return fillField(data.name, data.value); });
        return;
      }
      if (data.type === "action" && data.action === "generate_otp") {
        const demoFill = data.demo === true;
        enqueue(function () { return generateOtp(demoFill); });
        return;
      }
      if (data.type === "reset") resetAll();
    });

    window.__demoFill = function () {
      DEMO.forEach(function (pair) {
        window.postMessage({ type: "fill", name: pair[0], value: pair[1] }, location.origin);
      });
    };
  }

  init();
})();
