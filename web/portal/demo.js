"use strict";

function bindManual(name) {
  const el = fieldEl(name);
  const kind = FIELD[name].kind;
  if (kind === "nic") return; // The activity list sets it (nic.js).
  if (kind === "select" || kind === "radio") {
    el.addEventListener("change", function () {
      const value = kind === "radio" ? (el.querySelector("input:checked") || {}).value || "" : el.value;
      if (value === (el.dataset.raw || "")) return;
      el.dataset.raw = value;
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

function init() {
  initStates();
  Object.keys(FIELD).forEach(function (name) {
    fieldEl(name).dataset.raw = "";
    bindManual(name);
  });
  bindPortalOnly();
  bindConfirm();
  resetPortalOnly();
  showStage(0);
  updateSubmit();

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
  $("btn-submit").addEventListener("click", function (event) {
    if (!event.isTrusted) return;
    if ($("btn-submit").disabled || !readyToSubmit()) return;
    confirmThenSubmit();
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
    if (data.type === "action" && data.action === "add_plant") {
      enqueue(addPlantFromOffice);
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
