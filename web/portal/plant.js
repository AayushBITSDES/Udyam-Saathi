/* 15. Location of Plant(s)/Unit(s): Add Unit, Choose Unit Name, the address, Add Plant.
   Nothing is copied silently: the add_plant action types the official address in on screen. */
"use strict";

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
async function addPlantFromOffice() {
  const token = epoch;
  const office = function (name) { return (fieldEl(name).dataset.raw || "").trim(); };
  const unit = office("business_name");
  if (!unit || !office("address_flat") || !office("pin") || !office("state") || !office("district")) return;
  plants = plants.filter(function (p) { return p.src !== "office"; });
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
    const value = office(OFFICE_PARTS[part]);
    if (value) await typeValue($("p-plant-" + part), value, token);
  }
  if (token !== epoch) return;
  chooseOption($("p-plant-state"), office("state"), false);
  fillDistricts($("p-plant-district"), $("p-plant-state").value, office("district"));
  flash($("p-plant-state"));
  flash($("p-plant-district"));
  await pause(400);
  if (token !== epoch) return;
  await pressButton($("btn-add-plant"));
  addPlant("office");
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
