/* Markup for 16–27, the declarations, Submit, the two confirms, the final OTP and the sample
   certificate. Injected before the other portal scripts run. */
"use strict";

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
