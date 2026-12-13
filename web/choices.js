/* Inline tap answers under Saathi's question (input_box). */
(function () {
  "use strict";

  const U = window.Udyam;
  const state = U.state;
  const el = U.el;
  const MAX_BUTTONS = 3;
  const FILTER_AFTER = 12;
  const OPTION_KEYS = { Yes: "optYes", No: "optNo", Male: "optMale", Female: "optFemale", Others: "optOthers", Exempted: "optExempted" };
  const FILTER_TEXT = {
    en: "Type to filter…", hi: "खोजने के लिए लिखें…", gu: "શોધવા માટે લખો…",
    bn: "খুঁজতে লিখুন…", mr: "शोधण्यासाठी लिहा…", pa: "ਲੱਭਣ ਲਈ ਲਿਖੋ…",
    kn: "ಹುಡುಕಲು ಟೈಪ್ ಮಾಡಿ…", te: "వెతకడానికి టైప్ చేయండి…",
    ta: "தேட தட்டச்சு செய்யவும்…", ml: "തിരയാൻ ടൈപ്പ് ചെയ്യുക…"
  };
  const NO_MATCH_TEXT = {
    en: "No matching options", hi: "कोई विकल्प नहीं मिला", gu: "કોઈ વિકલ્પ મળ્યો નથી",
    bn: "কোনো বিকল্প মেলেনি", mr: "कोणताही पर्याय सापडला नाही", pa: "ਕੋਈ ਵਿਕਲਪ ਨਹੀਂ ਮਿਲਿਆ",
    kn: "ಯಾವುದೇ ಆಯ್ಕೆ ಕಂಡುಬಂದಿಲ್ಲ", te: "సరిపోయే ఎంపిక లేదు",
    ta: "பொருந்தும் விருப்பம் இல்லை", ml: "പൊരുത്തപ്പെടുന്ന ഓപ്ഷനുകളൊന്നുമില്ല"
  };

  function localStr(table, lang) {
    const code = U.i18n ? U.i18n.normalize(lang || state.lang) : "en";
    return table[code] || table.en;
  }

  function optionLabel(option, lang) {
    const key = option.label === option.value ? OPTION_KEYS[option.value] : null;
    return key ? U.i18n.t(key, lang || state.lang) : option.label;
  }

  function widget(id) {
    return el.transcript ? el.transcript.querySelector(`.choice-row[data-box="${CSS.escape(String(id))}"]`) : null;
  }

  function button(text, className, onClick, iconName) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = className;
    if (iconName) {
      btn.innerHTML = `${U.icon(iconName, 16)}<span></span>`;
      btn.querySelector("span").textContent = text;
    } else {
      btn.textContent = text;
    }
    btn.addEventListener("click", onClick);
    return btn;
  }

  function buildChoiceList(box, options, wrap) {
    wrap.classList.add("is-list");
    const card = document.createElement("div");
    card.className = "choice-card";

    const items = [];
    let emptyNote = null;

    if (options.length > FILTER_AFTER) {
      const filterWrap = document.createElement("div");
      filterWrap.className = "choice-filter-wrap";
      const search = document.createElement("input");
      search.type = "search";
      search.className = "choice-filter";
      search.autocomplete = "off";
      search.spellcheck = false;
      const placeholder = localStr(FILTER_TEXT, box.lang);
      search.placeholder = placeholder;
      search.setAttribute("aria-label", placeholder);
      filterWrap.appendChild(search);
      card.appendChild(filterWrap);

      emptyNote = document.createElement("p");
      emptyNote.className = "choice-empty";
      emptyNote.textContent = localStr(NO_MATCH_TEXT, box.lang);
      emptyNote.hidden = true;

      search.addEventListener("input", () => {
        const q = search.value.trim().toLowerCase();
        let visible = 0;
        items.forEach(({ btn, label, value }) => {
          const match = !q || label.toLowerCase().includes(q) || value.toLowerCase().includes(q);
          btn.hidden = !match;
          if (match) visible += 1;
        });
        emptyNote.hidden = visible > 0;
      });
    }

    const stack = document.createElement("div");
    stack.className = "choice-stack";
    options.forEach((option) => {
      const label = optionLabel(option, box.lang);
      const btn = button(label, "choice-btn choice-item", () => answer(box, option.value, btn));
      btn.dataset.value = option.value;
      items.push({ btn, label, value: String(option.value || "") });
      stack.appendChild(btn);
    });
    card.appendChild(stack);
    if (emptyNote) card.appendChild(emptyNote);
    wrap.appendChild(card);
  }

  function show(box) {
    if (!box || !box.id || !el.transcript) return;
    closeAll();
    state.inputBox = box;
    const row = document.createElement("div");
    row.className = "msg-row assistant choice-row";
    row.dataset.box = box.id;
    const wrap = document.createElement("div");
    wrap.className = "choice-wrap";
    wrap.setAttribute("role", "group");
    wrap.setAttribute("aria-label", box.prompt || "");
    const options = Array.isArray(box.options) ? box.options : [];

    if (box.kind === "choice" && options.length <= MAX_BUTTONS) {
      options.forEach((option) => {
        const btn = button(optionLabel(option, box.lang), "choice-btn", () => answer(box, option.value, btn));
        btn.dataset.value = option.value;
        btn.dataset.origLabel = option.label == null ? "" : String(option.label);
        wrap.appendChild(btn);
      });
    } else if (box.kind === "choice") {
      buildChoiceList(box, options, wrap);
    } else if (box.kind === "photo") {
      row.classList.add("has-capture");
      wrap.appendChild(U.docs.captureCard(box.name));
    } else if (box.kind === "ifsc") {
      wrap.appendChild(button(U.tr("passbookPhoto"), "choice-btn choice-ifsc-photo", () => U.docs.pickFor("passbook"), "camera"));
      wrap.appendChild(button(U.tr("typeIfsc"), "choice-btn choice-ifsc-type", () => U.inputSheet.open(box), "keyboard"));
    } else {
      wrap.appendChild(button(U.tr(`${box.kind}Title`) || U.tr("typeIt"), "choice-btn choice-open",
        () => U.inputSheet.open(box), "keyboard"));
    }
    row.appendChild(wrap);
    el.transcript.appendChild(row);
    const prev = row.previousElementSibling;
    if (box.kind === "choice" && options.length > MAX_BUTTONS && prev &&
        row.offsetHeight + prev.offsetHeight > el.transcript.clientHeight - 24) {
      el.transcript.scrollTop = Math.max(0, prev.offsetTop - el.transcript.offsetTop - 12);
    } else {
      el.transcript.scrollTop = el.transcript.scrollHeight;
    }
  }

  function answer(box, value, btn) {
    if (!state.inputBox || state.inputBox.id !== box.id) return;
    U.speech.stop();
    U.audioQueue.unlock();
    if (!U.ws.send({ type: "input_value", box: box.id, value })) return;
    answered(box.id, value);
    if (btn) btn.classList.add("is-chosen");
  }

  function answered(id, value) {
    const row = widget(id);
    if (row) {
      row.classList.add("is-answered");
      row.querySelectorAll("button, input").forEach((node) => {
        node.disabled = true;
        if (node.tagName === "BUTTON" && value != null && node.dataset.value === value) {
          node.classList.add("is-chosen");
        }
      });
    }
  }

  function close(id) {
    const row = widget(id);
    if (row && !row.classList.contains("is-answered")) {
      row.classList.add("is-closed");
      row.querySelectorAll("button, input").forEach((node) => { node.disabled = true; });
    }
    if (U.inputSheet.isOpenFor(id)) U.secure.closeSecureSheet();
    if (state.inputBox && state.inputBox.id === id) state.inputBox = null;
  }

  function closeAll() {
    if (state.inputBox) close(state.inputBox.id);
  }

  function refused(id) {
    const box = state.inputBox;
    const row = widget(id);
    if (!box || box.id !== id) return;
    if (row) {
      row.classList.remove("is-answered");
      row.querySelectorAll("button, input").forEach((node) => {
        node.disabled = false;
        node.classList.remove("is-chosen");
      });
    }
    if (U.inputSheet.kinds[box.kind] || box.kind === "ifsc") U.inputSheet.refused(box);
  }

  function demoTap(id, value) {
    const row = widget(id);
    const btn = row && Array.from(row.querySelectorAll(".choice-btn")).find((b) => b.dataset.value === value);
    if (btn) btn.classList.add("is-pressed");
    setTimeout(() => {
      if (btn) btn.classList.remove("is-pressed");
      answered(id, value);
      if (state.inputBox && state.inputBox.id === id) state.inputBox = null;
    }, 180);
  }

  function relabelOpen(lang) {
    const box = state.inputBox;
    if (!box || !box.id) return;
    const row = widget(box.id);
    if (!row || row.classList.contains("is-answered") || row.classList.contains("is-closed")) return;
    const code = U.i18n.normalize(lang || state.lang);
    box.lang = code;
    if (box.kind === "choice") {
      const opts = Array.isArray(box.options) ? box.options : [];
      const optMap = new Map(opts.map((o) => [String(o.value), o]));
      row.querySelectorAll(".choice-btn").forEach((btn) => {
        const opt = optMap.get(btn.dataset.value);
        if (opt) btn.textContent = optionLabel(opt, code);
      });
      const filter = row.querySelector(".choice-filter");
      if (filter) {
        const placeholder = localStr(FILTER_TEXT, code);
        filter.placeholder = placeholder;
        filter.setAttribute("aria-label", placeholder);
      }
      const empty = row.querySelector(".choice-empty");
      if (empty) empty.textContent = localStr(NO_MATCH_TEXT, code);
    } else if (box.kind === "ifsc") {
      const photoSpan = row.querySelector(".choice-ifsc-photo span");
      if (photoSpan) photoSpan.textContent = U.i18n.t("passbookPhoto", code);
      const typeSpan = row.querySelector(".choice-ifsc-type span");
      if (typeSpan) typeSpan.textContent = U.i18n.t("typeIfsc", code);
    } else if (box.kind !== "photo") {
      const openSpan = row.querySelector(".choice-open span");
      if (openSpan) openSpan.textContent = U.i18n.t(`${box.kind}Title`, code) || U.i18n.t("typeIt", code);
    }
  }

  function reset() {
    closeAll();
    state.inputBox = null;
  }

  U.choices = { show, close, closeAll, answered, refused, demoTap, reset, relabelOpen };
})();
