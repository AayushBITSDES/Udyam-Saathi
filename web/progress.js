/* 6-step form progress, real field counts, and localized field labels. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  const FIELD_GROUPS = [
    { id: "identity", fields: ["aadhaar", "name", "mobile", "email", "social_category", "gender", "divyang"] },
    { id: "pan_money", fields: ["organisation_type", "pan", "pan_name", "pan_dob", "itr_filed", "gstin", "investment", "turnover"] },
    { id: "business", fields: ["business_name", "incorporation_date", "start_date", "activity", "nic_code", "workers_male", "workers_female", "workers_other"] },
    { id: "address", fields: ["address_flat", "address_premises", "address_village", "address_block", "address_road", "address_city", "pin", "state", "district"] },
    { id: "other", fields: ["bank_name", "ifsc", "bank_account"] }
  ];

  const REVIEW_ORDER = [
    "name", "aadhaar", "pan", "pan_name", "pan_dob", "organisation_type",
    "business_name", "activity", "nic_code", "mobile", "email",
    "social_category", "gender", "divyang", "itr_filed", "gstin",
    "investment", "turnover", "address_flat", "address_premises",
    "address_village", "address_block", "address_road", "address_city",
    "pin", "state", "district", "incorporation_date", "start_date",
    "bank_name", "ifsc", "bank_account", "workers_male", "workers_female", "workers_other"
  ];

  const ALL_FIELD_IDS = FIELD_GROUPS.flatMap((g) => g.fields);

  /* 6-step mapping from the 35 Udyam fields (31 required + 4 optional):
     Step 1: Aadhaar & Name (aadhaar, name)
     Step 2: PAN & Entity (organisation_type, pan, pan_name, pan_dob, itr_filed, gstin)
     Step 3: About you & Enterprise (mobile, email, social_category, gender, divyang, business_name)
     Step 4: Address (address_*, pin, state, district; premises/block/road optional)
     Step 5: Bank & Work (investment, turnover, dates, bank_*, ifsc, activity, nic_code, workers_*; workers_other optional)
     Step 6: Review (all 31 required fields confirmed and no value still pending) */
  const STEPS = [
    { n: 1, key: "step1Label", required: ["aadhaar", "name"] },
    { n: 2, key: "step2Label", required: ["organisation_type", "pan", "pan_name", "pan_dob", "itr_filed", "gstin"] },
    { n: 3, key: "step3Label", required: ["mobile", "email", "social_category", "gender", "divyang", "business_name"] },
    { n: 4, key: "step4Label", required: ["address_flat", "address_village", "address_city", "pin", "state", "district"],
      optional: ["address_premises", "address_block", "address_road"] },
    { n: 5, key: "step5Label", required: ["investment", "turnover", "incorporation_date", "start_date", "bank_name", "ifsc", "bank_account", "activity", "nic_code", "workers_male", "workers_female"],
      optional: ["workers_other"] },
    { n: 6, key: "step6Label", required: [] }
  ];

  function fieldLabel(name, lang) {
    let id = String(name || "");
    // A plant/unit away from the official address uses the address labels; its card is titled "Work address".
    if (id.startsWith("plant_")) {
      const part = id.slice("plant_".length);
      id = ["pin", "state", "district"].includes(part) ? part : `address_${part}`;
    }
    const code = U.i18n ? U.i18n.normalize(lang || state.lang) : "en";
    const table = (U.fieldLabels && (U.fieldLabels[code] || U.fieldLabels.en)) || {};
    return table[id] || (U.fieldLabels && U.fieldLabels.en && U.fieldLabels.en[id]) || id;
  }

  // The form keeps English values ("Yes", "05/03/2020" or "5 March 2020"); the screen shows them in the owner's
  // language. Display only: what goes to the form and the portal stays as it is.
  const VALUE_KEYS = { Yes: "optYes", No: "optNo", Male: "optMale", Female: "optFemale", Others: "optOthers", Exempted: "optExempted" };
  const CHOICE_FIELDS = ["itr_filed", "gstin", "gender", "divyang", "organisation_type", "activity", "social_category"];
  const DATE_FIELDS = ["pan_dob", "incorporation_date", "start_date"];
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
    "November", "December"];

  function parseDate(text) {
    const numeric = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(text);
    if (numeric) return [Number(numeric[3]), Number(numeric[2]) - 1, Number(numeric[1])];
    const named = /^(\d{1,2}) ([A-Z][a-z]+) (\d{4})$/.exec(text);
    const month = named ? MONTHS.indexOf(named[2]) : -1;
    return month < 0 ? null : [Number(named[3]), month, Number(named[1])];
  }

  function displayValue(name, text, lang) {
    const code = lang || state.lang;
    if (CHOICE_FIELDS.includes(name)) {
      if (Object.hasOwn(VALUE_KEYS, text)) return U.i18n.t(VALUE_KEYS[text], code);
      const labels = U.choiceLabels[U.i18n.normalize(code)];
      return labels && Object.hasOwn(labels, text) ? labels[text] : text;
    }
    const date = DATE_FIELDS.includes(name) ? parseDate(text) : null;
    const when = date && new Date(Date.UTC(date[0], date[1], date[2]));
    if (!when || when.getUTCMonth() !== date[1] || when.getUTCDate() !== date[2]) return text;
    const locale = U.i18n.bcp47(code);
    try {
      if (Intl.DateTimeFormat.supportedLocalesOf([locale]).length) {
        const format = new Intl.DateTimeFormat(locale, {
          day: "numeric", month: "long", year: "numeric", timeZone: "UTC", numberingSystem: "latn"
        });
        const month = format.formatToParts(when).find((part) => part.type === "month");
        if (month && !/^M?\d+$/.test(month.value)) return format.format(when);
      }
    } catch (_) {
      // Fall through to the month names in i18n-fields.js.
    }
    const months = U.i18n.t("months", code).split(", ");
    return months.length === 12 ? `${date[2]} ${months[date[1]]} ${date[0]}` : text;
  }

  function resetFieldState() {
    ALL_FIELD_IDS.forEach((id) => {
      state.fields[id] = { status: "empty", display: "" };
    });
    updateProgressSummary();
  }

  function currentStep() {
    for (let i = 0; i < 5; i += 1) {
      const step = STEPS[i];
      const missing = step.required.some((id) => state.fields[id]?.status !== "confirmed");
      // An optional value heard but not yet confirmed also holds its step: it is not portal-ready.
      const unconfirmed = (step.optional || []).some((id) => state.fields[id]?.status === "pending");
      if (missing || unconfirmed) return step;
    }
    return STEPS[5];
  }

  // Ready only when every required field is confirmed and nothing heard is still unconfirmed.
  function isReadyForPortal() {
    return currentStep().n === 6 && counts().pending === 0;
  }

  function stepForKind(kind) {
    if (kind === "aadhaar") return STEPS[0];
    if (kind === "pan") return STEPS[1];
    if (kind === "bank_account") return STEPS[4];
    if (kind === "otp") return state.otpBox === "final" ? STEPS[5] : STEPS[0];
    if (kind === "mobile" || kind === "email") return STEPS[2];
    if (kind === "pin") return STEPS[3];
    if (kind === "ifsc") return STEPS[4];
    return currentStep();
  }

  function renderStepBar(segsEl, labelEl, step, lang) {
    if (!segsEl || !labelEl || !step) return;
    const code = lang || state.lang;
    const bars = segsEl.querySelectorAll("i");
    bars.forEach((bar, idx) => bar.classList.toggle("on", idx < step.n));
    const name = U.i18n.t(step.key, code);
    labelEl.textContent = U.i18n.t("stepOf", code)
      .replace("{n}", String(step.n))
      .replace("{label}", name);
  }

  function counts() {
    let confirmed = 0;
    let pending = 0;
    ALL_FIELD_IDS.forEach((id) => {
      const st = state.fields[id]?.status;
      if (st === "confirmed") confirmed += 1;
      else if (st === "pending") pending += 1;
    });
    return { confirmed, pending, total: ALL_FIELD_IDS.length };
  }

  function updateFieldUI(name, status, display) {
    if (!Object.prototype.hasOwnProperty.call(state.fields, name)) return;
    state.fields[name] = { status, display: display || "" };
    if (el.stepBar && el.stepBar.hidden && (status === "confirmed" || status === "pending")) {
      el.stepBar.hidden = false;
    }
    updateProgressSummary();
    if (U.review && U.review.isOpen()) U.review.render();
  }

  function updateProgressSummary() {
    const step = currentStep();
    renderStepBar(el.stepSegs, el.stepLabel, step);
    if (U.review) {
      renderStepBar(el.reviewStepSegs, el.reviewStepLabel, step);
    }
  }

  function renderProgressCard() {
    updateProgressSummary();
  }

  U.progress = {
    groups: FIELD_GROUPS, resetFieldState, renderProgressCard, updateFieldUI, updateProgressSummary,
    fieldLabel, displayValue, currentStep, isReadyForPortal, stepForKind, renderStepBar, counts,
    ALL_FIELD_IDS, REVIEW_ORDER, STEPS
  };
})();
