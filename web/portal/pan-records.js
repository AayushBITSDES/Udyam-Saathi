/* Practice portal: the only made-up PAN records it checks. Every other valid PAN passes as before. */
"use strict";

const PAN_RECORDS = {
  // Sunita Devi's PAN, the demo's owner. Aadhaar says "Sunita Devi", the PAN says her full name.
  "DEMOX0042Z": { name: "SUNITA KUMARI DEVI", dob: "12/08/1986" },
  // A second fictional record whose first validation fails with a retryable service problem.
  "DEMOX0043T": { name: "ARJUN KUMAR", dob: "05/02/1991", temporaryOnce: true }
};

function panNameKey(value) {
  return String(value || "").toUpperCase().replace(/[.\s]+/g, "");
}

/* Null when the record matches (or the PAN has no record, so any valid PAN still passes), otherwise one code:
   temporary on the record's first attempt, then name_mismatch before dob_mismatch. */
function panRecordFailure(pan, name, dob, attempt) {
  const record = PAN_RECORDS[String(pan || "").replace(/\s+/g, "").toUpperCase()];
  if (!record) return null;
  if (record.temporaryOnce && attempt <= 1) return "temporary";
  if (panNameKey(name) !== panNameKey(record.name)) return "name_mismatch";
  if (String(dob || "").trim() !== record.dob) return "dob_mismatch";
  return null;
}
