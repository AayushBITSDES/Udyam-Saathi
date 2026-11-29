/* Field progress card: groups, chips, and the confirmed/pending count. */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;

  const FIELD_GROUPS = [
    {
      id: "identity",
      title: "Identity · पहचान",
      fields: [
        { id: "aadhaar", label: "Aadhaar" },
        { id: "name", label: "Name" },
        { id: "mobile", label: "Mobile" },
        { id: "email", label: "Email" },
        { id: "social_category", label: "Social category" },
        { id: "gender", label: "Gender" },
        { id: "divyang", label: "Divyang" }
      ]
    },
    {
      id: "pan_money",
      title: "PAN & money · पैन और धन",
      fields: [
        { id: "organisation_type", label: "Org type" },
        { id: "pan", label: "PAN" },
        { id: "pan_name", label: "PAN name" },
        { id: "pan_dob", label: "PAN DOB" },
        { id: "itr_filed", label: "ITR filed" },
        { id: "gstin", label: "GSTIN" },
        { id: "investment", label: "Investment (₹)" },
        { id: "turnover", label: "Turnover (₹)" }
      ]
    },
    {
      id: "business",
      title: "Business · व्यवसाय",
      fields: [
        { id: "business_name", label: "Enterprise name" },
        { id: "incorporation_date", label: "Inc. date" },
        { id: "start_date", label: "Start date" },
        { id: "activity", label: "Major activity" },
        { id: "nic_code", label: "NIC code" },
        { id: "workers_male", label: "Male staff" },
        { id: "workers_female", label: "Female staff" },
        { id: "workers_other", label: "Other staff" }
      ]
    },
    {
      id: "address",
      title: "Address · पता",
      fields: [
        { id: "address_flat", label: "Flat / door" },
        { id: "address_premises", label: "Premises" },
        { id: "address_village", label: "Village / town" },
        { id: "address_block", label: "Block" },
        { id: "address_road", label: "Road / street" },
        { id: "address_city", label: "City" },
        { id: "pin", label: "PIN code" },
        { id: "state", label: "State" },
        { id: "district", label: "District" }
      ]
    },
    {
      id: "other",
      title: "Other · बैंक व अन्य",
      fields: [
        { id: "bank_name", label: "Bank name" },
        { id: "ifsc", label: "IFSC" },
        { id: "bank_account", label: "Bank account" }
      ]
    }
  ];

  const ALL_FIELD_IDS = FIELD_GROUPS.flatMap((g) => g.fields.map((f) => f.id));

  function fieldLabel(name) {
    const id = String(name || "");
    for (let g = 0; g < FIELD_GROUPS.length; g += 1) {
      const fields = FIELD_GROUPS[g].fields;
      for (let i = 0; i < fields.length; i += 1) {
        if (fields[i].id === id) return fields[i].label;
      }
    }
    return id;
  }

  function resetFieldState() {
    ALL_FIELD_IDS.forEach((id) => {
      state.fields[id] = { status: "empty", display: "" };
    });
  }

  function renderProgressCard() {
    el.progressBody.innerHTML = "";
    FIELD_GROUPS.forEach((group) => {
      const groupEl = document.createElement("div");
      groupEl.className = "field-group";

      const titleEl = document.createElement("div");
      titleEl.className = "field-group-title";
      titleEl.textContent = group.title;
      groupEl.appendChild(titleEl);

      const chipsEl = document.createElement("div");
      chipsEl.className = "field-chips";

      group.fields.forEach((f) => {
        const chip = document.createElement("div");
        chip.className = "field-chip";
        chip.id = `chip-${f.id}`;

        const icon = document.createElement("span");
        icon.className = "field-status-icon";
        icon.textContent = "•";

        const meta = document.createElement("div");
        meta.className = "field-meta";

        const label = document.createElement("span");
        label.className = "field-label";
        label.textContent = f.label;

        const value = document.createElement("span");
        value.className = "field-value";
        value.textContent = "—";

        meta.appendChild(label);
        meta.appendChild(value);
        chip.appendChild(icon);
        chip.appendChild(meta);
        chipsEl.appendChild(chip);
      });

      groupEl.appendChild(chipsEl);
      el.progressBody.appendChild(groupEl);
    });
    updateProgressSummary();
  }

  function updateFieldUI(name, status, display) {
    if (!Object.prototype.hasOwnProperty.call(state.fields, name)) {
      return;
    }
    state.fields[name] = { status, display: display || "" };

    const chip = document.getElementById(`chip-${name}`);
    if (chip) {
      chip.classList.remove("status-pending", "status-confirmed");
      const icon = chip.querySelector(".field-status-icon");
      const valEl = chip.querySelector(".field-value");

      if (status === "confirmed") {
        chip.classList.add("status-confirmed");
        icon.textContent = "✓";
      } else if (status === "pending") {
        chip.classList.add("status-pending");
        icon.textContent = "…";
      } else {
        icon.textContent = "•";
      }

      valEl.textContent = display ? display : "—";
      valEl.title = display || "";
    }
    updateProgressSummary();
  }

  function updateProgressSummary() {
    let confirmed = 0;
    let pending = 0;
    ALL_FIELD_IDS.forEach((id) => {
      const st = state.fields[id]?.status;
      if (st === "confirmed") confirmed += 1;
      else if (st === "pending") pending += 1;
    });
    const total = ALL_FIELD_IDS.length;
    if (el.progressCard) {
      el.progressCard.hidden = confirmed === 0 && pending === 0;
    }
    el.progressCount.textContent = pending > 0
      ? U.i18n.t("progressPending", state.lang)
        .replaceAll("{confirmed}", String(confirmed))
        .replaceAll("{total}", String(total))
        .replaceAll("{pending}", String(pending))
      : `${confirmed} / ${total}`;
    el.progressFill.style.width = `${Math.round((confirmed / total) * 100)}%`;
  }

  U.progress = { resetFieldState, renderProgressCard, updateFieldUI, updateProgressSummary, fieldLabel };
})();
