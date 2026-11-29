"use strict";

function bindManual(name) {
  const el = fieldEl(name);
  const kind = FIELD[name].kind;
  if (kind === "select") {
    el.addEventListener("change", function () {
      if (el.value === (el.dataset.raw || "") && (name !== "activity" || el.value === lastActivityRaw)) return;
      if (name === "activity") lastActivityRaw = el.value;
      el.dataset.raw = el.value;
      setTick(name, false);
      syncDerived(name);
      updateSubmit();
    });
    return;
  }
  el.addEventListener("focus", function () {
    if (maskedKind(kind) && el.dataset.raw) el.value = el.dataset.raw;
  });
  el.addEventListener("input", function () {
    if (el.value === (el.dataset.raw || "")) return;
    el.dataset.raw = el.value;
    setTick(name, false);
    syncDerived(name);
    updateSubmit();
  });
  el.addEventListener("blur", function () {
    const prevRaw = el.dataset.raw || "";
    const nextRaw = normalize(name);
    applyDisplay(name);
    if (nextRaw !== prevRaw) {
      syncDerived(name);
      updateSubmit();
    }
  });
}

function bindSteps() {
  const ids = ["sec-aadhaar", "sec-pan", "sec-basic", "sec-address", "sec-plant", "sec-other"];
  document.querySelectorAll("#steps li").forEach(function (li, i) {
    li.addEventListener("click", function () {
      const sec = $(ids[i]);
      if (sec) sec.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
    });
  });
}

function init() {
  initStates();
  Object.keys(FIELD).forEach(function (name) {
    fieldEl(name).dataset.raw = "";
    bindManual(name);
  });
  bindPortalOnly();
  bindSteps();
  setLocked(true);
  resetPortalOnly();
  updateSubmit();
  markSteps();

  $("aspnetForm").addEventListener("submit", function (event) { event.preventDefault(); });
  $("btn-generate-otp").addEventListener("click", function () { generateOtp(); });
  $("btn-validate-otp").addEventListener("click", function () { validateOtp(); });
  $("btn-validate-pan").addEventListener("click", function () { validatePan(false); });
  $("otp").addEventListener("keydown", function (event) {
    if (event.key === "Enter" && event.isTrusted) {
      event.preventDefault();
      validateOtp();
    }
  });
  $("decl-child").addEventListener("change", updateSubmit);
  $("decl").addEventListener("change", updateSubmit);
  $("btn-submit").addEventListener("click", function (event) {
    if (!event.isTrusted) return;
    if ($("btn-submit").disabled || !readyToSubmit()) return;
    openFinalOtp();
  });
  $("btn-final-submit").addEventListener("click", function (event) {
    if (!event.isTrusted) return;
    submitFinalOtp();
  });
  $("final-otp").addEventListener("keydown", function (event) {
    if (event.key === "Enter" && event.isTrusted) {
      event.preventDefault();
      submitFinalOtp();
    }
  });

  window.addEventListener("message", function (event) {
    if (event.origin !== location.origin) return;
    const data = event.data;
    if (!data || typeof data !== "object") return;
    if (data.type === "fill") {
      enqueue(function () { return fillField(data.name, data.value); });
      return;
    }
    if (data.type === "action" && data.action === "generate_otp") {
      const demoFill = data.demo === true;
      enqueue(function () { return generateOtp(demoFill); });
      return;
    }
    if (data.type === "action" && data.action === "validate_pan") {
      enqueue(function () { return validatePan(true); });
      return;
    }
    if (data.type === "reset") resetAll();
  });

  window.__demoFill = function () {
    DEMO.forEach(function (pair) {
      window.postMessage({ type: "fill", name: pair[0], value: pair[1] }, location.origin);
    });
  };
}

init();
