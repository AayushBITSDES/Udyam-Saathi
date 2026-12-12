/* Practice portal: a wrong OTP, an expired OTP and Resend OTP, for both OTP boxes. The real form checks the code
   texted to the owner; here 000000 stands in for a wrong code and any other 6 digits for the right one. A code
   counts for 10 minutes from when it was sent, as Aadhaar OTPs do. The app hears only which box refused a code
   and why ("format", "wrong" or "expired"), never the code. */
"use strict";

const OTP_VALID_MS = 10 * 60 * 1000;
const PRACTICE_WRONG_OTP = "000000";
const OTP_IDS = {
  aadhaar: { box: "otp-box", input: "otp", error: "otp-error", resent: "otp-resent", resend: "btn-resend-otp" },
  final: {
    box: "final-otp-box", input: "final-otp", error: "final-otp-error", resent: "final-otp-resent",
    resend: "btn-resend-final-otp"
  }
};
const OTP_MESSAGES = {
  format: "Invalid OTP. Please enter the correct OTP.",
  wrong: "Invalid OTP. Please enter the correct OTP.",
  expired: "OTP has expired. Please click Resend OTP to get a new OTP."
};
const otpSentAt = { aadhaar: 0, final: 0 };
let resending = false;
let otpIssues = 0; // Counts codes sent, so the Demo stops typing an old one after a Resend.

// A new code for this box: the time it was sent, and an empty box with no old message.
function issueOtp(box) {
  const ids = OTP_IDS[box];
  otpSentAt[box] = Date.now();
  otpIssues++;
  $(ids.input).value = "";
  $(ids.error).hidden = true;
  $(ids.resent).hidden = true;
}

// sentAt: when the code being checked was sent. A check that waits on a postback passes the time it read before
// waiting, so a code sent meanwhile cannot make an old, expired one count.
function otpProblem(box, value, sentAt = otpSentAt[box]) {
  if (!/^\d{6}$/.test(value)) return "format";
  if (!sentAt || Date.now() - sentAt > OTP_VALID_MS) return "expired";
  if (value === PRACTICE_WRONG_OTP) return "wrong";
  return "";
}

function rejectOtp(box, reason) {
  const ids = OTP_IDS[box];
  const err = $(ids.error);
  err.textContent = OTP_MESSAGES[reason];
  err.hidden = false;
  $(ids.resent).hidden = true;
  post({ type: "otp_rejected", box: box, reason: reason });
}

function canResend(box) {
  if ($(OTP_IDS[box].box).hidden) return false;
  if (box === "aadhaar") return !generating && !validating && !otpVerified;
  return !submitting && !certIssued; // Final Submit itself checks that the form is still complete.
}

async function resendOtp(box) {
  const ids = OTP_IDS[box];
  if (!ids || resending || !canResend(box)) return;
  const token = epoch;
  const round = otpRound;
  resending = true;
  $(ids.resend).disabled = true;
  await postbackWait(ids.resend);
  resending = false;
  $(ids.resend).disabled = false;
  if (token !== epoch || round !== otpRound || !canResend(box)) return;
  issueOtp(box);
  $(ids.resent).hidden = false;
  post({ type: "otp_sent", box: box, resent: true });
  $(ids.input).focus();
}

function resetOtps() {
  otpSentAt.aadhaar = otpSentAt.final = 0;
  ["otp-resent", "final-otp-resent"].forEach(function (id) { $(id).hidden = true; });
}

function bindOtps() {
  $("btn-resend-otp").addEventListener("click", function () { resendOtp("aadhaar"); });
  $("btn-resend-final-otp").addEventListener("click", function () { resendOtp("final"); });
}
