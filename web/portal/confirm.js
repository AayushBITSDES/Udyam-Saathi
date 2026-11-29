/* The two confirms the real site shows after "Submit & Get Final OTP". Only the owner's own clicks
   (trusted events) answer them; a script cannot press OK, so it cannot reach Final Submit either. */
"use strict";

const CONFIRMS = [
  "Are you sure that you have entered correct data? Click OK to continue, or Cancel to check the form again.",
  "Once you get the final OTP, the application is submitted. Do you want to continue?"
];
let confirmAnswer = null;

function askConfirm(text) {
  return new Promise(function (resolve) {
    confirmAnswer = resolve;
    $("confirm-text").textContent = text;
    $("confirm").hidden = false;
    $("confirm-ok").focus();
  });
}

function answerConfirm(yes) {
  const resolve = confirmAnswer;
  confirmAnswer = null;
  $("confirm").hidden = true;
  if (resolve) resolve(yes);
}

async function confirmThenSubmit() {
  if (confirmAnswer || !readyToSubmit()) return;
  const token = epoch;
  for (const text of CONFIRMS) {
    const yes = await askConfirm(text);
    if (!yes || token !== epoch || !readyToSubmit()) return;
  }
  openFinalOtp();
}

function bindConfirm() {
  $("confirm-ok").addEventListener("click", function (event) {
    if (event.isTrusted) answerConfirm(true);
  });
  $("confirm-cancel").addEventListener("click", function () { answerConfirm(false); });
  $("confirm").addEventListener("keydown", function (event) {
    if (event.key === "Escape") answerConfirm(false);
  });
}
