/* Practice portal: the NIC activity picker and plant/unit locations. */
"use strict";

/* 20. NIC code: the search box, Manufacturing/Services/Trading, the 2/4/5-digit dropdowns and
   Add Activity, as on the real form. A filled nic_code is typed into the search, picked and added
   on screen. The first activity in the list is the nic_code field's value. */
let nicRows = [];
let nicSearchTimer = 0;

function nicLists() {
  return (lists && lists.nic) || { divisions: {}, classes: {}, codes: {} };
}

function nicTypeFor(code) {
  const d = Number(String(code).slice(0, 2));
  if (d >= 10 && d <= 33) return "Manufacturing";
  if (d >= 45 && d <= 47) return "Trading";
  return "Services";
}

function nicLabel(code, title) {
  return title ? code + " - " + title : code;
}

function nicOptions(sel, placeholder, entries, keep) {
  sel.textContent = "";
  const base = document.createElement("option");
  base.value = "";
  base.textContent = placeholder;
  sel.appendChild(base);
  entries.forEach(function (pair) {
    const opt = document.createElement("option");
    opt.value = pair[0];
    opt.textContent = nicLabel(pair[0], pair[1]);
    sel.appendChild(opt);
  });
  sel.value = keep || "";
}

function nicEntries(map, prefix) {
  return Object.keys(map).filter(function (c) { return c.indexOf(prefix) === 0; }).sort()
    .map(function (c) { return [c, map[c]]; });
}

function nicChosenType() {
  const r = document.querySelector('input[name="p_nic_activity"]:checked');
  return r ? r.value : "";
}

function renderDivisions(keep) {
  const type = nicChosenType();
  const all = nicEntries(nicLists().divisions, "");
  nicOptions($("p-nic-2"), "Choose 2 Digit NIC Code",
    all.filter(function (p) { return !type || nicTypeFor(p[0]) === type; }), keep);
}

function renderClasses(keep) {
  const d2 = $("p-nic-2").value;
  nicOptions($("p-nic-4"), "Choose 4 Digit NIC Code", d2 ? nicEntries(nicLists().classes, d2) : [], keep);
}

function renderCodes(keep) {
  const d4 = $("p-nic-4").value;
  nicOptions($("p-nic-5"), "Choose 5 Digit NIC Code", d4 ? nicEntries(nicLists().codes, d4) : [], keep);
}

// Make sure an option exists even when the lists did not load (a filled code still shows).
function ensureOption(sel, code, title) {
  if (!Array.prototype.some.call(sel.options, function (o) { return o.value === code; })) {
    const opt = document.createElement("option");
    opt.value = code;
    opt.textContent = nicLabel(code, title);
    sel.appendChild(opt);
  }
  sel.value = code;
}

function pickNic(code, title) {
  const n = nicLists();
  checkRadio("p_nic_activity", nicTypeFor(code));
  renderDivisions(code.slice(0, 2));
  ensureOption($("p-nic-2"), code.slice(0, 2), n.divisions[code.slice(0, 2)] || "");
  renderClasses(code.slice(0, 4));
  ensureOption($("p-nic-4"), code.slice(0, 4), n.classes[code.slice(0, 4)] || "");
  renderCodes(code);
  ensureOption($("p-nic-5"), code, n.codes[code] || title || "");
}

function showNicError(text) {
  $("nic-error").hidden = !text;
  $("nic-error").textContent = text || "";
}

function addNicRow(src) {
  const code = $("p-nic-5").value;
  if (!/^\d{5}$/.test(code)) {
    showNicError("Choose the 5 digit NIC code first.");
    return false;
  }
  if (nicRows.some(function (r) { return r.code === code; })) {
    showNicError("This activity is already added.");
    return false;
  }
  showNicError("");
  const text = function (sel) { return sel.options[sel.selectedIndex].textContent; };
  nicRows.push({
    code: code, title: (nicLists().codes[code] || text($("p-nic-5")).replace(/^\d{5} - /, "")),
    d2: text($("p-nic-2")), d4: text($("p-nic-4")), d5: text($("p-nic-5")),
    type: nicChosenType() || nicTypeFor(code), src: src
  });
  renderNicRows();
  return true;
}

function renderNicRows() {
  const body = $("nic-list");
  body.textContent = "";
  nicRows.forEach(function (row, i) {
    const tr = document.createElement("tr");
    [String(i + 1), row.d2, row.d4, row.d5, row.type].forEach(function (cell) {
      const td = document.createElement("td");
      td.textContent = cell;
      tr.appendChild(td);
    });
    const td = document.createElement("td");
    const del = document.createElement("button");
    del.type = "button";
    del.className = "link";
    del.textContent = "Delete";
    del.addEventListener("click", function () {
      nicRows = nicRows.filter(function (r) { return r !== row; });
      renderNicRows();
    });
    td.appendChild(del);
    tr.appendChild(td);
    body.appendChild(tr);
  });
  $("nic-table").hidden = nicRows.length === 0;
  const first = nicRows[0];
  const el = $("f-nic_code");
  el.dataset.raw = first ? first.code + " " + first.title : "";
  setTick("nic_code", Boolean(first));
  updateSubmit();
}

function searchNic(query) {
  const q = String(query || "").trim().toLowerCase();
  const list = $("nic-results");
  list.textContent = "";
  const codes = nicLists().codes;
  const words = q.split(/\s+/).filter(Boolean);
  const hits = q.length < 2 ? [] : Object.keys(codes).filter(function (c) {
    if (/^\d+$/.test(q)) return c.indexOf(q) === 0;
    const title = codes[c].toLowerCase();
    return words.every(function (w) { return title.indexOf(w) >= 0; });
  }).sort().slice(0, 8);
  hits.forEach(function (c) {
    const li = document.createElement("li");
    li.setAttribute("role", "option");
    li.dataset.code = c;
    li.textContent = nicLabel(c, codes[c]);
    li.addEventListener("mousedown", function (event) {
      event.preventDefault();
      pickNic(c, codes[c]);
      closeNicResults();
    });
    list.appendChild(li);
  });
  list.hidden = hits.length === 0;
  $("p-nic-search").setAttribute("aria-expanded", String(!list.hidden));
  return hits;
}

function closeNicResults() {
  $("nic-results").hidden = true;
  $("p-nic-search").setAttribute("aria-expanded", "false");
}

// fill nic_code: one to three activities, main first, separated by "|". Each code is typed into the search,
// picked and added with Add Activity, as an owner would. Replaces the activities filled before and goes ahead of
// any the owner added by hand.
async function fillNic(value, token) {
  const entries = String(value || "").split("|").map(function (part) {
    return part.trim().match(/^(\d{5})(?:\s+(?:[-–—]\s+)?(.*))?$/);
  }).filter(Boolean);
  nicRows = nicRows.filter(function (r) { return r.src !== "fill"; });
  renderNicRows();
  if (!entries.length) return false;
  const loaded = Promise.race([loadLists(), pause(1500)]);
  let added = true;  // Whether every activity went in: the acknowledgement reports it, never the codes.
  for (const m of entries) {
    await typeValue($("p-nic-search"), m[1], token);
    await loaded;
    if (token !== epoch) return false;
    searchNic(m[1]);
    await pause(450);
    if (token !== epoch) return false;
    closeNicResults();
    pickNic(m[1], m[2] || "");
    ["p-nic-2", "p-nic-4", "p-nic-5"].forEach(function (id) { flash($(id)); });
    await pause(500);
    if (token !== epoch) return false;
    await pressButton($("btn-add-activity"));
    nicRows = nicRows.filter(function (r) { return r.code !== m[1]; });
    const picked = $("p-nic-5").value === m[1];
    added = addNicRow("fill") === true && picked && added;
    $("p-nic-search").value = "";
  }
  // The assistant's activities lead, so its main one stays first over any the owner added by hand.
  nicRows = nicRows.filter(function (r) { return r.src === "fill"; })
    .concat(nicRows.filter(function (r) { return r.src !== "fill"; }));
  renderNicRows();
  return added;
}

function updateNicType() {
  if (nicChosenType()) return;
  const act = fieldEl("activity").dataset.raw || "";
  if (act) {
    checkRadio("p_nic_activity", act);
    renderDivisions("");
  }
}

function resetNic() {
  nicRows = [];
  checkRadio("p_nic_activity", null);
  $("p-nic-search").value = "";
  closeNicResults();
  showNicError("");
  renderDivisions("");
  renderClasses("");
  renderCodes("");
  renderNicRows();
}

function bindNic() {
  $("p-nic-search").addEventListener("input", function () {
    clearTimeout(nicSearchTimer);
    const q = $("p-nic-search").value;
    nicSearchTimer = setTimeout(function () { loadLists().then(function () { searchNic(q); }); }, 150);
  });
  $("p-nic-search").addEventListener("keydown", function (event) {
    if (event.key !== "Enter") return;
    event.preventDefault();
    const first = $("nic-results").querySelector("li");
    if (first) {
      pickNic(first.dataset.code, nicLists().codes[first.dataset.code]);
      closeNicResults();
    }
  });
  $("p-nic-search").addEventListener("blur", function () { setTimeout(closeNicResults, 150); });
  document.querySelectorAll('input[name="p_nic_activity"]').forEach(function (r) {
    r.addEventListener("change", function () {
      renderDivisions("");
      renderClasses("");
      renderCodes("");
    });
  });
  $("p-nic-2").addEventListener("change", function () { renderClasses(""); renderCodes(""); });
  $("p-nic-4").addEventListener("change", function () { renderCodes(""); });
  $("btn-add-activity").addEventListener("click", function () { addNicRow("owner"); });
  loadLists().then(function () { if (!$("p-nic-2").value) renderDivisions(""); });
}

/* 15. Location of Plant(s)/Unit(s): Add Unit, Choose Unit Name, the address, Add Plant.
   Nothing is copied silently: add_plant types the official address in on screen, and add_other_plant the
   separate plant address the owner confirmed in chat. */
let plants = [];
const PLANT_PARTS = ["flat", "premises", "village", "block", "road", "city", "pin"];
const OFFICE_PARTS = {
  flat: "address_flat", premises: "address_premises", village: "address_village", block: "address_block",
  road: "address_road", city: "address_city", pin: "pin"
};

function plantError(id, text) {
  $(id).hidden = !text;
  $(id).textContent = text || "";
}

function units() {
  return Array.prototype.slice.call($("p-unit-select").options, 1).map(function (o) { return o.value; });
}

function addUnit() {
  const name = $("p-unit-name").value.trim();
  if (!name) return plantError("unit-error", "Enter the Plant/Unit Name."), false;
  if (units().some(function (u) { return u.toLowerCase() === name.toLowerCase(); })) {
    return plantError("unit-error", "This unit is already added."), false;
  }
  plantError("unit-error", "");
  const opt = document.createElement("option");
  opt.value = name;
  opt.textContent = name;
  $("p-unit-select").appendChild(opt);
  $("p-unit-select").value = name;
  $("p-unit-name").value = "";
  return true;
}

function plantAddress(p) {
  return [p.flat, p.premises, p.village, p.block, p.road, p.city, p.district, p.state].filter(Boolean).join(", ") +
    (p.pin ? " - " + p.pin : "");
}

function addPlant(src) {
  const p = { unit: $("p-unit-select").value, state: $("p-plant-state").value, district: $("p-plant-district").value, src: src };
  PLANT_PARTS.forEach(function (part) { p[part] = $("p-plant-" + part).value.trim(); });
  const missing = [];
  if (!p.unit) missing.push("Choose Unit Name");
  if (!p.flat) missing.push("Flat/Door/Block No.");
  if (!p.village) missing.push("Village/Town");
  if (!p.city) missing.push("City");
  if (!/^[1-9]\d{5}$/.test(p.pin)) missing.push("Pin");
  if (!p.state) missing.push("State");
  if (!p.district) missing.push("District");
  if (missing.length) return plantError("plant-error", "Fill " + missing.join(", ") + "."), false;
  plantError("plant-error", "");
  plants.push(p);
  PLANT_PARTS.forEach(function (part) { $("p-plant-" + part).value = ""; });
  $("p-unit-select").value = "";
  $("p-plant-state").value = "";
  fillDistricts($("p-plant-district"), "", "");
  renderPlants();
  return true;
}

function renderPlants() {
  const body = $("plant-list");
  body.textContent = "";
  plants.forEach(function (p, i) {
    const tr = document.createElement("tr");
    [String(i + 1), p.unit, plantAddress(p)].forEach(function (cell) {
      const td = document.createElement("td");
      td.textContent = cell;
      tr.appendChild(td);
    });
    const td = document.createElement("td");
    const del = document.createElement("button");
    del.type = "button";
    del.className = "link";
    del.textContent = "Delete";
    del.addEventListener("click", function () {
      plants = plants.filter(function (q) { return q !== p; });
      renderPlants();
    });
    td.appendChild(del);
    tr.appendChild(td);
    body.appendChild(tr);
  });
  $("plant-table").hidden = plants.length === 0;
  updateSubmit();
}

// The add_plant action: the business name becomes the unit and the official address is typed in.
function addPlantFromOffice() {
  const office = function (name) { return (fieldEl(name).dataset.raw || "").trim(); };
  return typePlant("office", function (part) {
    return office(part === "state" || part === "district" ? part : OFFICE_PARTS[part]);
  });
}

// The add_other_plant action: the same, with the separate plant address (flat, village, ..., pin, state, district).
function addOtherPlant(unit) {
  return typePlant("other", function (part) {
    return typeof unit[part] === "string" ? unit[part].trim() : "";
  });
}

// Types one plant/unit in on screen and presses Add Plant. It replaces the one the assistant added before
// (either address), never a unit the owner added by hand.
async function typePlant(src, valueOf) {
  const token = epoch;
  const unit = (fieldEl("business_name").dataset.raw || "").trim();
  if (!unit || !valueOf("flat") || !valueOf("pin") || !valueOf("state") || !valueOf("district")) return;
  plants = plants.filter(function (p) { return p.src !== "office" && p.src !== "other"; });
  renderPlants();
  $("sec-plant").scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
  await pause(250);
  if (!units().some(function (u) { return u.toLowerCase() === unit.toLowerCase(); })) {
    await typeValue($("p-unit-name"), unit, token);
    if (token !== epoch) return;
    await pressButton($("btn-add-unit"));
    addUnit();
  }
  chooseOption($("p-unit-select"), unit, false);
  flash($("p-unit-select"));
  for (const part of PLANT_PARTS) {
    if (token !== epoch) return;
    const value = valueOf(part);
    if (value) await typeValue($("p-plant-" + part), value, token);
  }
  if (token !== epoch) return;
  chooseOption($("p-plant-state"), valueOf("state"), false);
  fillDistricts($("p-plant-district"), $("p-plant-state").value, valueOf("district"));
  flash($("p-plant-state"));
  flash($("p-plant-district"));
  await pause(400);
  if (token !== epoch) return;
  await pressButton($("btn-add-plant"));
  addPlant(src);
}

function resetPlants() {
  plants = [];
  $("p-unit-select").length = 1;
  $("p-unit-name").value = "";
  PLANT_PARTS.forEach(function (part) { $("p-plant-" + part).value = ""; });
  $("p-plant-state").value = "";
  plantError("unit-error", "");
  plantError("plant-error", "");
  renderPlants();
}

function bindPlants() {
  $("btn-add-unit").addEventListener("click", addUnit);
  $("btn-add-plant").addEventListener("click", function () { addPlant("owner"); });
}
