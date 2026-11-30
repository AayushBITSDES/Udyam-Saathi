/* Practice portal: the form markup (built into the page), field table, demo data and place lists. */
"use strict";

/* Markup for 7–15: basic details, official address, plant/unit locations. Injected before the
   other portal scripts run, so index.html stays small. Labels and placeholders follow the real form. */
(function () {
  function text(id, label, placeholder, extra) {
    const name = id.replace(/^f-/, "");
    return '<div class="row" id="row-' + name + '"><label class="l" for="' + id + '">' + label +
      '<span class="tick" data-tick="' + name + '">✓</span></label><input id="' + id + '" type="text" ' +
      'autocomplete="off" spellcheck="false" placeholder="' + placeholder + '"' + (extra || "") + "></div>";
  }
  function radios(name, label, values) {
    return '<div class="row" id="row-' + name + '"><span class="l">' + label + '<span class="tick" data-tick="' +
      name + '">✓</span></span><div class="radios" id="f-' + name + '" role="radiogroup">' +
      values.map(function (v) {
        return '<label><input type="radio" name="' + name + '" value="' + v + '"> ' + v + "</label>";
      }).join("") + "</div></div>";
  }
  function select(id, label, placeholder, tick) {
    const name = id.replace(/^[fp]-/, "");
    return '<div class="row" id="row-' + name + '"><label class="l" for="' + id + '">' + label +
      (tick ? '<span class="tick" data-tick="' + name + '">✓</span>' : "") + '</label><select id="' + id + '">' +
      '<option value="">' + placeholder + "</option></select></div>";
  }
  function plain(id, label, placeholder) {
    return '<div class="row"><label class="l" for="' + id + '">' + label + '</label><input id="' + id +
      '" type="text" autocomplete="off" spellcheck="false" placeholder="' + placeholder + '"></div>';
  }

  const basic = '<section class="step" id="sec-basic"><div class="grid2">' +
    '<div class="row"><label class="l" for="p-name-as-pan">7. Name of Entrepreneur as per PAN</label>' +
    '<input id="p-name-as-pan" type="text" readonly tabindex="-1" placeholder="Name of Entrepreneur as per PAN"></div>' +
    text("f-business_name", '8. Name of Enterprise <small class="green">(Auto filled but editable)</small>', "Name of Enterprise") +
    text("f-mobile", "9. Mobile Number +91-", "Example:- 9999999999", ' inputmode="numeric" maxlength="10"') +
    text("f-email", "10. Email", "Example:- info@gmail.com", ' inputmode="email"') +
    radios("social_category", "11. Social Category", ["General", "SC", "ST", "OBC"]) +
    radios("gender", "12. Gender", ["Male", "Female", "Others"]) +
    radios("divyang", "13. Specially Abled(DIVYANG)", ["Yes", "No"]) +
    "</div></section>";

  const address = '<section class="step" id="sec-address"><h3 class="sub-h big">14. Official Address of Enterprise</h3>' +
    '<div class="inner"><div class="grid3">' +
    text("f-address_flat", "Flat/Door/Block No.", "Flat/ Door/ Block No.") +
    text("f-address_premises", "Name of Premises/ Building", "Name of Premises/ Building") +
    text("f-address_village", "Village/Town", "Village/Town") +
    text("f-address_block", "Block", "Block") +
    text("f-address_road", "Road/ Street/ Lane", "Road/ Street/ Lane") +
    text("f-address_city", "City", "City") +
    text("f-pin", "Pin", "Pin", ' inputmode="numeric" maxlength="6"') +
    select("f-state", "State", "Choose State/UT", true) +
    select("f-district", "District", "Choose District", true) +
    select("p-dic", "District Industries Centre", "Choose DIC", false) +
    "</div></div></section>";

  const plant = '<section class="step" id="sec-plant"><h3 class="sub-h big">15. Location of Plant(s)/Unit(s) and details</h3>' +
    '<div class="inner">' +
    '<div class="unit-row"><div class="row grow"><label class="l" for="p-unit-name">Plant/Unit Name</label>' +
    '<input id="p-unit-name" type="text" autocomplete="off" spellcheck="false" placeholder="Unit Name"></div>' +
    '<button type="button" class="btn" id="btn-add-unit">Add Unit</button></div>' +
    '<p class="err" id="unit-error" hidden></p>' +
    '<div class="grid3">' +
    '<div class="row"><label class="l" for="p-unit-select">Choose Unit Name</label>' +
    '<select id="p-unit-select"><option value="">Select</option></select></div>' +
    plain("p-plant-flat", "Flat/Door/Block No.", "Flat/Door/Block No.") +
    plain("p-plant-premises", "Name of Premises/ Building", "Name of Premises/ Building") +
    plain("p-plant-village", "Village/Town", "Village/Town") +
    plain("p-plant-block", "Block", "Block") +
    plain("p-plant-road", "Road/ Street/ Lane", "Road/ Street/ Lane") +
    plain("p-plant-city", "City", "City") +
    plain("p-plant-pin", "Pin", "Pin") +
    '<div class="row"><label class="l" for="p-plant-state">State</label><select id="p-plant-state">' +
    '<option value="">Choose State/UT</option></select></div>' +
    '<div class="row"><label class="l" for="p-plant-district">District</label><select id="p-plant-district">' +
    '<option value="">Choose District</option></select></div>' +
    "</div>" +
    '<p class="err" id="plant-error" hidden></p>' +
    '<button type="button" class="btn" id="btn-add-plant">Add Plant</button>' +
    '<table class="list" id="plant-table" hidden><thead><tr><th>S.No.</th><th>Unit Name</th><th>Address</th><th></th></tr></thead>' +
    '<tbody id="plant-list"></tbody></table>' +
    "</div></section>";

  document.getElementById("more").insertAdjacentHTML("beforeend", basic + address + plant);
})();

/* Markup for 16–27, the declarations, Submit, the two confirms, the final OTP and the sample
   certificate. Injected before the other portal scripts run. */
(function () {
  function text(id, label, placeholder, extra) {
    const name = id.replace(/^f-/, "");
    return '<div class="row" id="row-' + name + '"><label class="l" for="' + id + '">' + label +
      '<span class="tick" data-tick="' + name + '">✓</span></label><input id="' + id + '" type="text" ' +
      'autocomplete="off" spellcheck="false" placeholder="' + placeholder + '"' + (extra || "") + "></div>";
  }
  function radios(group, values, checked) {
    return values.map(function (v) {
      return '<label><input type="radio" name="' + group + '" value="' + v + '"' + (v === checked ? " checked" : "") +
        "> " + v + "</label>";
    }).join("");
  }
  function survey(n, group, portal, checked) {
    return '<div class="survey-item"><span class="survey-q">' + n + ". Are you interested in getting registered on " +
      portal + '? <span class="i" aria-hidden="true">i</span></span><div class="radios">' +
      radios(group, ["Yes", "No"], checked) + "</div></div>";
  }

  const other = '<section class="step" id="sec-other">' +
    '<div class="row"><span class="l">16. Previous EM-II/UAM Registration Number, If Any EM-II/UAM</span>' +
    '<div class="radios">' + radios("p_prev_reg", ["N/A", "EM-II", "Previous UAM"], "N/A") + "</div></div>" +

    '<h3 class="sub-h">17. Status of Enterprise</h3><div class="grid3">' +
    text("f-incorporation_date", "a. Date of Incorporation/registration", "DD/MM/YYYY", ' inputmode="numeric"') +
    '<div class="row"><span class="l">b. Whether production/business commenced</span><div class="radios">' +
    radios("p_commenced", ["Yes", "No"], "Yes") + "</div></div>" +
    text("f-start_date", "Date of commencement", "DD/MM/YYYY", ' inputmode="numeric"') + "</div>" +

    '<h3 class="sub-h">18. Bank Details</h3><div class="grid3">' +
    text("f-bank_name", "Bank Name", "ENTER BANK NAME") +
    text("f-ifsc", "IFS Code", "EXAMPLE:- SBIN0001624", ' maxlength="11" autocapitalize="characters"') +
    text("f-bank_account", "Bank Account Number", "Example:- 3047845896", ' inputmode="numeric"') + "</div>" +

    '<div class="row" id="row-activity"><span class="l">19. Major Activity of Unit<span class="tick" data-tick="activity">✓</span></span>' +
    '<div class="radios" id="f-activity" role="radiogroup">' + radios("activity", ["Manufacturing", "Services"]) + "</div></div>" +

    '<h3 class="sub-h">20. National Industrial Classification (NIC) Code for Activities(One or more activities can be added)</h3>' +
    '<div class="row" id="row-nic_code"><label class="l" for="p-nic-search">Search NIC Code in Lesser Steps (To Avoid 3 Step Selection of NIC Activities)' +
    '<span class="tick" data-tick="nic_code">✓</span></label>' +
    '<div class="nic-search"><input id="p-nic-search" type="text" autocomplete="off" spellcheck="false" placeholder="Search NIC Code" ' +
    'role="combobox" aria-expanded="false" aria-controls="nic-results">' +
    '<ul id="nic-results" class="nic-results" role="listbox" hidden></ul></div>' +
    '<input type="hidden" id="f-nic_code"></div>' +
    '<div class="radios" id="nic-type">' + radios("p_nic_activity", ["Manufacturing", "Services", "Trading"]) + "</div>" +
    '<div class="nic-row">' +
    '<div class="row"><label class="l" for="p-nic-2">NIC 2 Digit Code</label><select id="p-nic-2"><option value="">Choose 2 Digit NIC Code</option></select></div>' +
    '<div class="row"><label class="l" for="p-nic-4">NIC 4 Digit Code</label><select id="p-nic-4"><option value="">Choose 4 Digit NIC Code</option></select></div>' +
    '<div class="row"><label class="l" for="p-nic-5">NIC 5 Digit Code</label><select id="p-nic-5"><option value="">Choose 5 Digit NIC Code</option></select></div>' +
    '<button type="button" class="btn" id="btn-add-activity">Add Activity</button></div>' +
    '<p class="err" id="nic-error" hidden></p>' +
    '<table class="list" id="nic-table" hidden><thead><tr><th>S.No.</th><th>NIC 2 Digit</th><th>NIC 4 Digit</th>' +
    '<th>NIC 5 Digit</th><th>Main Activity</th><th></th></tr></thead><tbody id="nic-list"></tbody></table>' +

    '<h3 class="sub-h">21. Number of persons employed</h3><div class="grid4">' +
    text("f-workers_male", "Male", "Example:- 20", ' inputmode="numeric"') +
    text("f-workers_female", "Female", "Example:- 20", ' inputmode="numeric"') +
    text("f-workers_other", "Others", "Example:- 20", ' inputmode="numeric"') +
    '<div class="row"><label class="l" for="workers-total">Total</label><input id="workers-total" type="text" readonly tabindex="-1" placeholder="Example:- 20"></div>' +
    "</div>" +

    '<label class="chk"><input type="checkbox" id="decl-child" checked><span>I hereby declare that I am fully aware of the provisions of ' +
    "Child &amp; Adolescent Labour (Prohibition and Regulation) Act, 1986 and no child is employed in my enterprise.</span></label>" +

    '<div class="survey">' +
    survey(22, "p_gem", "Government e-Market (GeM) Portal") +
    survey(23, "p_treds", "TReDS Portals") +
    survey(24, "p_ncs", "National Career Service(NCS) Portal") +
    survey(25, "p_nsic", "NSIC B2B Portal", "Yes") +
    survey(27, "p_skill", "Skill India Digital Portal") +
    "</div>" +

    '<label class="chk"><input type="checkbox" id="decl" checked><span>I hereby declare that information given above are true to ' +
    "the best of my knowledge. For any information, that may be required to be verified, proof/evidence shall be produced " +
    "immediately before the concerned authority.</span></label>" +
    '<p class="missing" id="submit-missing" hidden></p>' +
    '<button type="button" class="btn" id="btn-submit" disabled>Submit &amp; Get Final OTP</button>' +
    '<div id="final-otp-box" class="otp-panel" hidden>' +
    '<label class="l" for="final-otp">Enter One Time Password (OTP) Code</label>' +
    '<input id="final-otp" type="text" inputmode="numeric" maxlength="6" autocomplete="off" spellcheck="false" placeholder="OTP code">' +
    '<p class="note">Final OTP sent to your mobile. Practice OTP: 123456</p>' +
    '<p class="err" id="final-otp-error" hidden></p>' +
    '<button type="button" class="btn" id="btn-final-submit">Final Submit</button></div>' +
    "</section>";

  const confirmBox = '<div class="modal" id="confirm" hidden role="alertdialog" aria-modal="true" aria-labelledby="confirm-text">' +
    '<div class="modal-card"><p class="modal-site">This page says</p><p id="confirm-text"></p>' +
    '<div class="modal-actions"><button type="button" class="btn" id="confirm-ok">OK</button>' +
    '<button type="button" class="btn ghost" id="confirm-cancel">Cancel</button></div></div></div>';

  const cert = '<section id="certificate" class="card" hidden><div class="cert">' +
    '<p class="sample">SAMPLE · PRACTICE ONLY · NOT A REAL CERTIFICATE</p>' +
    '<h2>Udyam Registration Certificate</h2>' +
    '<p class="urn">UDYAM REGISTRATION NUMBER <strong id="cert-urn"></strong></p>' +
    '<table class="cert-table"><tbody>' +
    ["enterprise:Name of Enterprise", "org:Type of Organisation", "activity:Major Activity", "social:Social Category of Entrepreneur",
      "gender:Gender", "divyang:Specially Abled(DIVYANG)", "inc:Date of Incorporation", "start:Date of Commencement of Production/Business",
      "address:Official address of Enterprise", "mobile:Mobile", "email:Email", "dic:DIC", "dfo:MSME-DFO",
      "date:Date of Udyam Registration"].map(function (pair) {
      const parts = pair.split(":");
      return '<tr><th scope="row">' + parts[1] + '</th><td id="cert-' + parts[0] + '"></td></tr>';
    }).join("") + "</tbody></table>" +
    '<h3>Type of Enterprise</h3><table class="cert-table grid"><thead><tr><th>S.No.</th><th>Classification Year</th>' +
    '<th>Enterprise Type</th><th>Classification Date</th></tr></thead><tbody id="cert-etype"></tbody></table>' +
    '<h3>Unit(s) Details</h3><table class="cert-table grid"><thead><tr><th>S.No.</th><th>Unit Name</th><th>Address</th></tr></thead>' +
    '<tbody id="cert-plants"></tbody></table>' +
    '<h3>National Industry Classification Code(S)</h3><table class="cert-table grid"><thead><tr><th>S.No.</th><th>NIC 2 Digit</th>' +
    '<th>NIC 4 Digit</th><th>NIC 5 Digit</th><th>Activity</th></tr></thead><tbody id="cert-nic"></tbody></table>' +
    '<div class="qr" id="cert-qr" aria-hidden="true"></div>' +
    '<p class="hint qr-cap">QR placeholder. A practice sample, not issued by any government office.</p>' +
    "</div></section>";

  document.getElementById("more").insertAdjacentHTML("beforeend", other);
  document.body.insertAdjacentHTML("beforeend", confirmBox);
  document.getElementById("cert-slot").insertAdjacentHTML("beforeend", cert);
})();

/* Practice Udyam portal: field definitions, states, demo data, shared state.
   Accepted messages: fill, action (generate_otp | validate_pan | add_plant), reset.
   Nothing in a message can submit the form. */
const FIELD = {
  aadhaar: { id: "f-aadhaar", kind: "aadhaar" },
  name: { id: "f-name", kind: "text" },
  organisation_type: { id: "f-organisation_type", kind: "select" },
  pan: { id: "f-pan", kind: "pan" },
  pan_name: { id: "f-pan_name", kind: "text" },
  pan_dob: { id: "f-pan_dob", kind: "text" },
  itr_filed: { id: "f-itr_filed", kind: "radio" },
  gstin: { id: "f-gstin", kind: "radio" },
  investment: { id: "f-investment", kind: "money" },
  turnover: { id: "f-turnover", kind: "money" },
  mobile: { id: "f-mobile", kind: "text" },
  email: { id: "f-email", kind: "text" },
  social_category: { id: "f-social_category", kind: "radio" },
  gender: { id: "f-gender", kind: "radio" },
  divyang: { id: "f-divyang", kind: "radio" },
  business_name: { id: "f-business_name", kind: "text" },
  address_flat: { id: "f-address_flat", kind: "text" },
  address_premises: { id: "f-address_premises", kind: "text", opt: true },
  address_village: { id: "f-address_village", kind: "text" },
  address_block: { id: "f-address_block", kind: "text", opt: true },
  address_road: { id: "f-address_road", kind: "text", opt: true },
  address_city: { id: "f-address_city", kind: "text" },
  pin: { id: "f-pin", kind: "text" },
  state: { id: "f-state", kind: "select" },
  district: { id: "f-district", kind: "select" },
  incorporation_date: { id: "f-incorporation_date", kind: "text" },
  start_date: { id: "f-start_date", kind: "text" },
  bank_name: { id: "f-bank_name", kind: "text" },
  ifsc: { id: "f-ifsc", kind: "upper" },
  bank_account: { id: "f-bank_account", kind: "bank" },
  activity: { id: "f-activity", kind: "radio" },
  nic_code: { id: "f-nic_code", kind: "nic" },
  workers_male: { id: "f-workers_male", kind: "text" },
  workers_female: { id: "f-workers_female", kind: "text" },
  workers_other: { id: "f-workers_other", kind: "text", opt: true }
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
  ["pan_name", "SUNITA DEVI"],
  ["pan_dob", "12/08/1986"],
  ["itr_filed", "No"],
  ["gstin", "No"],
  ["investment", "50000"],
  ["turnover", "300000"],
  ["business_name", "Sunita Catering"],
  ["mobile", "9876543210"],
  ["email", "sunita.catering@example.com"],
  ["social_category", "OBC"],
  ["gender", "Female"],
  ["divyang", "No"],
  ["address_flat", "12"],
  ["address_village", "Kalyan"],
  ["address_road", "Station Road"],
  ["address_city", "Kalyan"],
  ["pin", "421301"],
  ["state", "Maharashtra"],
  ["district", "Thane"],
  ["incorporation_date", "15/03/2024"],
  ["start_date", "15/03/2024"],
  ["bank_name", "State Bank of India"],
  ["ifsc", "DEMO0504020"],
  ["bank_account", "123456789012"],
  ["activity", "Services"],
  ["nic_code", "56210 Event catering"],
  ["workers_male", "0"],
  ["workers_female", "2"]
];

let epoch = 0;
let stage = 0; // 0: only Aadhaar shows, 1: PAN too, 2: the whole form (as on the real site)
let otpVerified = false;
let panVerified = false;
let finalOtpSent = false;
let generating = false;
let validating = false;
let validatingPan = false;
let submitting = false;
let certIssued = false;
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

// In PORTAL_MODE=browser the server's Chromium exposes udyamPortal; otherwise the chat page is the parent.
function post(msg) {
  if (typeof window.udyamPortal === "function") window.udyamPortal(msg);
  else parent.postMessage(msg, location.origin);
}

/* The State, District and DIC dropdowns, filled from the server's PIN data (/api/portal/data).
   Without the list a filled district still shows: it is added as its own option. */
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
