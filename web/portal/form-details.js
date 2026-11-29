/* Markup for 7–15: basic details, official address, plant/unit locations. Injected before the
   other portal scripts run, so index.html stays small. Labels and placeholders follow the real form. */
"use strict";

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
