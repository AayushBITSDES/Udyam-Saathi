/* Portal-only derived fields and live computations (never in FIELD). */
"use strict";

const PLANT_LINKS = [
  ["f-business_name", "p-plant-name"],
  ["f-address_flat", "p-plant-flat"],
  ["f-address_premises", "p-plant-premises"],
  ["f-address_village", "p-plant-village"],
  ["f-address_block", "p-plant-block"],
  ["f-address_road", "p-plant-road"],
  ["f-address_city", "p-plant-city"],
  ["f-pin", "p-plant-pin"],
  ["f-state", "p-plant-state"],
  ["f-district", "p-plant-district"]
];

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
}

function updateEnterprise() {
  const invA = parseAmount($("f-investment").dataset.raw || "");
  const invB = parseAmount($("p-inv-exclusion").value) || 0;
  const netInv = invA == null ? null : Math.max(0, invA - invB);
  $("p-net-investment").value = netInv == null ? "" : formatINR(netInv);

  const turnA = parseAmount($("f-turnover").dataset.raw || "");
  const turnB = parseAmount($("p-export-turnover").value) || 0;
  const netTurn = turnA == null ? null : Math.max(0, turnA - turnB);
  $("p-net-turnover").value = netTurn == null ? "" : formatINR(netTurn);

  $("etype-value").textContent = (netInv == null || netTurn == null) ? "—" : classify(netInv, netTurn);
}

function updateNameAsPan() {
  $("p-name-as-pan").value = ($("f-pan_name").dataset.raw || "").trim();
}

function updateDic() {
  const d = ($("f-district").dataset.raw || "").trim();
  $("p-dic").value = d ? "DIC " + d : "";
}

function updatePlantDefaults() {
  PLANT_LINKS.forEach(function (pair) {
    const src = $(pair[0]);
    const dst = $(pair[1]);
    if (!src || !dst || dst.dataset.manual === "1") return;
    dst.value = src.tagName === "SELECT" ? src.value : (src.dataset.raw || src.value || "");
  });
}

function updateCommenced() {
  const started = ($("f-start_date").dataset.raw || "").trim() !== "";
  const yes = document.querySelector('input[name="p_commenced"][value="Yes"]');
  if (started && yes) yes.checked = true;
}

function setSelectSingle(sel, label, placeholder) {
  sel.textContent = "";
  const base = document.createElement("option");
  base.value = "";
  base.textContent = placeholder;
  sel.appendChild(base);
  if (!label) {
    sel.selectedIndex = 0;
    return;
  }
  const opt = document.createElement("option");
  opt.value = label;
  opt.textContent = label;
  sel.appendChild(opt);
  sel.value = label;
}

function updateNic() {
  const act = lastActivityRaw || $("f-activity").value;
  if (act) {
    const radio = document.querySelector('input[name="p_nic_activity"][value="' + act + '"]');
    if (radio) radio.checked = true;
  } else {
    document.querySelectorAll('input[name="p_nic_activity"]').forEach(function (r) {
      r.checked = false;
    });
  }

  const raw = ($("f-nic_code").dataset.raw || "").trim();
  const m = raw.match(/^(\d{5})(?:\s+(.*))?$/);
  if (!m) {
    setSelectSingle($("p-nic-2"), "", "Choose 2 Digit NIC Code");
    setSelectSingle($("p-nic-4"), "", "Choose 4 Digit NIC Code");
    setSelectSingle($("p-nic-5"), "", "Choose 5 Digit NIC Code");
    return;
  }
  const code = m[1];
  const desc = (m[2] || "").trim();
  const d2 = code.slice(0, 2);
  const d4 = code.slice(0, 4);
  const divLabel = NIC_DIVISIONS[d2] || (d2 + " - NIC Division " + d2);
  const classLabel = d4 + " - NIC Class " + d4;
  const fullLabel = desc ? code + " - " + desc : code;
  setSelectSingle($("p-nic-2"), divLabel, "Choose 2 Digit NIC Code");
  setSelectSingle($("p-nic-4"), classLabel, "Choose 4 Digit NIC Code");
  setSelectSingle($("p-nic-5"), fullLabel, "Choose 5 Digit NIC Code");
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
  const o = parseCount("f-workers_other");
  $("workers-total").textContent = (m == null && f == null && o == null)
    ? "—"
    : String((m || 0) + (f || 0) + (o || 0));
}

function syncDerived(name) {
  if (name === "aadhaar") syncConsent();
  if (name === "pan") syncPanConsent();
  if (name === "organisation_type" || name === "pan" || name === "pan_name" || name === "pan_dob") {
    clearPanVerified();
  }
  if (name === "pan_name") updateNameAsPan();
  if (name === "investment" || name === "turnover") updateEnterprise();
  if (name === "district") updateDic();
  if (name === "start_date") updateCommenced();
  if (name === "activity" || name === "nic_code") updateNic();
  if (name === "workers_male" || name === "workers_female" || name === "workers_other") updateWorkers();
  updatePlantDefaults();
  markSteps();
}

function resetPortalOnly() {
  lastActivityRaw = "";
  $("consent").checked = false;
  setTick("consent", false);
  $("pan-consent").checked = false;
  setTick("pan-consent", false);
  $("p-inv-exclusion").value = "0";
  $("p-export-turnover").value = "0";
  $("p-name-as-pan").value = "";
  $("p-dic").value = "";
  PLANT_LINKS.forEach(function (pair) {
    const dst = $(pair[1]);
    if (!dst) return;
    delete dst.dataset.manual;
    dst.value = "";
    if (dst.tagName === "SELECT") dst.selectedIndex = 0;
  });
  const na = document.querySelector('input[name="p_prev_reg"][value="N/A"]');
  if (na) na.checked = true;
  document.querySelectorAll('input[name="p_commenced"]').forEach(function (r) { r.checked = false; });
  ["p_gem", "p_treds", "p_ncs", "p_nsic", "p_skill"].forEach(function (g) {
    const no = document.querySelector('input[name="' + g + '"][value="No"]');
    if (no) no.checked = true;
  });
  $("decl-child").checked = false;
  $("decl").checked = false;
  updateEnterprise();
  updateNic();
  updateWorkers();
}

function bindPortalOnly() {
  ["p-inv-exclusion", "p-export-turnover"].forEach(function (id) {
    $(id).addEventListener("input", updateEnterprise);
    $(id).addEventListener("blur", function () {
      const n = parseAmount($(id).value);
      $(id).value = n == null ? "0" : String(n);
      updateEnterprise();
    });
  });
  PLANT_LINKS.forEach(function (pair) {
    const dst = $(pair[1]);
    if (!dst) return;
    const ev = dst.tagName === "SELECT" ? "change" : "input";
    dst.addEventListener(ev, function () { dst.dataset.manual = "1"; });
  });
  $("pan-consent").addEventListener("change", function () {
    setTick("pan-consent", $("pan-consent").checked);
    if (!$("pan-consent").checked) clearPanVerified();
    updateSubmit();
    markSteps();
  });
  $("consent").addEventListener("change", function () {
    setTick("consent", $("consent").checked);
  });
}
