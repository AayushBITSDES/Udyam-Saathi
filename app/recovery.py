"""Form consistency checks and a narrow vocabulary for untrusted portal errors."""

import re

from .fields import bank_names
from .lookup import book
from .session import Session


# Only these locally authored descriptions can reach the conversation, not a site's
# text (which may contain IDs, instructions or values from the form).
ISSUES = {
    "ifsc": "The portal rejected the IFSC. Ask the owner to check it on the passbook or upload a photo of it.",
    "pin": "The portal rejected the postal PIN or district. Check the locality with the owner and use find_pin.",
    "dates": "The portal flagged a business date. Check incorporation and commencement dates with the owner.",
    "temporary": "The portal reported a service problem. Check the result on screen. Never repeat a submission.",
    "other": "The portal reported an error. Ask which field is highlighted, not for any ID or OTP. Do not guess.",
}


def notice_event(text: str, step: int) -> dict | None:
    """Classify a visible validation notice, never arbitrary page text or a confirm dialog."""
    text = " ".join(text[:600].lower().split())
    if not re.search(r"invalid|incorrect|mismatch|not match|doesn't match|not valid|failed|error|"
                     r"unavailable|try again|not found|cannot be|must not|not correct", text):
        return None
    temporary = re.search(r"temporar|service unavailable|server error|timed? out|try again later", text)
    if step == 2 and (re.search(r"\bpan\b", text) or temporary):
        name = bool(re.search(r"\bname\b", text))
        dob = bool(re.search(r"\bdob\b|date of birth|birth date", text))
        code = "other"
        if temporary:
            code = "temporary"
        elif name != dob:
            code = "name_mismatch" if name else "dob_mismatch"
        return {"type": "pan_validated", "ok": False, "code": code}
    if step != 3:
        return None
    code = "other"
    if temporary:
        code = "temporary"
    elif re.search(r"\bifs(?:c| code)\b", text):
        code = "ifsc"
    elif re.search(r"\b(?:pin(?:code)?|district|postal code)\b", text):
        code = "pin"
    elif re.search(r"incorporation|commencement", text):
        code = "dates"
    return {"type": "form_issue", "code": code}


def review_warnings(session: Session) -> list[str]:
    """Same checks for spoken, photographed and typed details. Never infer a branch from a prefix."""
    values = {k: f.value for k, f in session.facts.items() if f.status == "confirmed"}
    warnings = []
    if pin := values.get("pin"):
        place = book().place(pin)
        if place and any(k in values and values[k].casefold() != place[k].casefold() for k in ("district", "state")):
            warnings.append(f"The PIN directory suggests {place['district']}, {place['state']}. "
                            "Ask whether the postal PIN or the address needs correcting.")
    if (ifsc := values.get("ifsc")) and not (session.demo and ifsc == "DEMO0504020"):
        bank = bank_names().get(ifsc[:4])
        if not bank:
            warnings.append("Unknown IFSC bank prefix. Ask the owner to check the code on the passbook.")
        elif values.get("bank_name") and values["bank_name"].casefold() != bank.casefold():
            warnings.append(f"The IFSC prefix suggests {bank}. The bank name may be abbreviated; "
                            "ask the owner to check before changing either value.")
    return warnings
