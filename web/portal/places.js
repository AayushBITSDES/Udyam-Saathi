/* The State, District and DIC dropdowns, filled from the server's PIN data (/api/portal/data).
   Without the list a filled district still shows: it is added as its own option. */
"use strict";

let listsPromise = null;
let lists = null;

function loadLists() {
  if (!listsPromise) {
    listsPromise = fetch("/api/portal/data")
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (data) {
        lists = data && typeof data === "object" ? data : null;
        if (!lists) listsPromise = null; // Try again next time.
        return lists;
      });
  }
  return listsPromise;
}

function districtsFor(state) {
  const all = lists && lists.districts;
  return (all && state && all[state]) || [];
}

function setOptions(sel, placeholder, values, keep) {
  sel.textContent = "";
  const base = document.createElement("option");
  base.value = "";
  base.textContent = placeholder;
  sel.appendChild(base);
  values.forEach(function (v) {
    const opt = document.createElement("option");
    opt.value = v;
    opt.textContent = v;
    sel.appendChild(opt);
  });
  if (keep) chooseOption(sel, keep, true);
  else sel.value = "";
}

// A district already chosen stays chosen, even if the list spells it differently.
function fillDistricts(sel, state, keep) {
  sel.dataset.state = state;
  setOptions(sel, "Choose District", districtsFor(state), keep);
  if (state && !lists) {
    loadLists().then(function () {
      if (lists && sel.dataset.state === state) setOptions(sel, "Choose District", districtsFor(state), sel.value);
    });
  }
}

function updateDistricts() {
  const el = $("f-district");
  fillDistricts(el, $("f-state").value, el.dataset.raw || "");
}

function dicName(district) {
  return district ? "DIC " + district.toUpperCase() : "";
}

function updateDic() {
  const district = ($("f-district").dataset.raw || "").trim();
  const name = dicName(district);
  setOptions($("p-dic"), "Choose DIC", name ? [name] : [], name);
  updateSubmit();
}

function resetPlaces() {
  setOptions($("f-district"), "Choose District", [], "");
  setOptions($("p-dic"), "Choose DIC", [], "");
  setOptions($("p-plant-district"), "Choose District", [], "");
}

function bindPlaces() {
  $("p-plant-state").addEventListener("change", function () {
    fillDistricts($("p-plant-district"), $("p-plant-state").value, "");
  });
  loadLists();
}
