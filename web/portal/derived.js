/* Portal-only values worked out from the filled fields (never in FIELD), plus reset and bindings. */
"use strict";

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

function netAmounts() {
  const invA = parseAmount($("f-investment").dataset.raw || "");
  const invB = parseAmount($("p-inv-exclusion").value) || 0;
  const turnA = parseAmount($("f-turnover").dataset.raw || "");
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
  $("p-name-as-pan").value = ($("f-pan_name").dataset.raw || "").trim();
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
  $("workers-total").value = (m == null && f == null && o == null) ? "" : String((m || 0) + (f || 0) + (o || 0));
}

function syncDerived(name) {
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
