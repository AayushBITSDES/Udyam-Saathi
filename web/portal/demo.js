"use strict";

function bindManual(name) {
  const el = fieldEl(name);
  const kind = FIELD[name].kind;
  if (kind === "select") {
    el.addEventListener("change", function () {
      el.dataset.raw = el.value;
      setTick(name, false);
      updateSubmit();
    });
    return;
  }
  el.addEventListener("focus", function () {
    if (maskedKind(kind) && el.dataset.raw) el.value = el.dataset.raw;
  });
  el.addEventListener("input", function () {
    el.dataset.raw = el.value;
    setTick(name, false);
    if (name === "aadhaar") syncConsent();
    if (name === "investment" || name === "turnover") updateEnterprise();
    if (name === "workers_male" || name === "workers_female") updateWorkers();
    updateSubmit();
  });
  el.addEventListener("blur", function () {
    normalize(name);
    applyDisplay(name);
    if (name === "aadhaar") syncConsent();
    if (name === "investment" || name === "turnover") updateEnterprise();
    updateSubmit();
  });
}

function init() {
  initStates();
  Object.keys(FIELD).forEach(function (name) {
    fieldEl(name).dataset.raw = "";
    bindManual(name);
  });
  setLocked(true);
  updateEnterprise();
  updateWorkers();
  updateSubmit();
  markSteps();

  $("aspnetForm").addEventListener("submit", function (event) { event.preventDefault(); });
  $("btn-generate-otp").addEventListener("click", function () { generateOtp(); });
  $("btn-validate-otp").addEventListener("click", function () { validateOtp(); });
  $("otp").addEventListener("keydown", function (event) {
    if (event.key === "Enter" && event.isTrusted) {
      event.preventDefault();
      validateOtp();
    }
  });
  $("decl").addEventListener("change", updateSubmit);
  $("btn-submit").addEventListener("click", function (event) {
    if (!event.isTrusted) return;
    if ($("btn-submit").disabled) return;
    if (!otpVerified || !$("decl").checked || !allRequiredFilled()) return;
    showCertificate();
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
    if (data.type === "reset") resetAll();
  });

  window.__demoFill = function () {
    DEMO.forEach(function (pair) {
      window.postMessage({ type: "fill", name: pair[0], value: pair[1] }, location.origin);
    });
  };
}

init();
