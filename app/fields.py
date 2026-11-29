"""Field registry, choices, and format validators matching SPEC.md."""

import re
from datetime import datetime

from .nic import NicError, check_nic
from .session import VAULT_KINDS

ORGANISATIONS = (
    "Proprietary", "Hindu Undivided Family", "Partnership", "Co-Operative",
    "Private Limited Company", "Public Limited Company", "Self Help Group",
    "Limited Liability Partnership", "Society", "Trust", "Others",
)
ACTIVITIES = ("Manufacturing", "Services")
YES_NO = ("Yes", "No")
SOCIAL_CATEGORIES = ("General", "SC", "ST", "OBC")
GENDERS = ("Male", "Female", "Others")
CHOICES = {
    "organisation_type": ORGANISATIONS,
    "itr_filed": YES_NO,
    "social_category": SOCIAL_CATEGORIES,
    "gender": GENDERS,
    "divyang": YES_NO,
    "activity": ACTIVITIES,
}
WORKERS = ("workers_male", "workers_female", "workers_other")
AMOUNTS = ("investment", "turnover")
COUNTS = (*WORKERS, *AMOUNTS)
DATES = ("pan_dob", "incorporation_date", "start_date")
# Adapted from Bizki's skills/formats.py. These checks preserve the owner's string.
PHONE = re.compile(r"\+?[0-9 -]+")
AMOUNT = re.compile(r"[0-9]+(?:,[0-9]+)*")
EMAIL = re.compile(r"[^\s@]+@(?:[^\s@.]+\.)+[^\s@.]{2,}")
# Must match the mock portal's state dropdown (web/portal/data.js STATES).
STATES = (
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
    "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
    "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal",
)
PIN = re.compile(r"[1-9][0-9]{5}")
TEXT_FIELDS = (
    "name", "pan_name", "pan_dob", "mobile", "email", "business_name",
    "address_flat", "address_premises", "address_village", "address_block", "address_road", "address_city",
    "district", "state", "pin", "incorporation_date", "start_date", "bank_name", "nic_code", "ifsc",
)
OPTIONAL_FIELDS = frozenset({"address_premises", "address_block", "address_road", "workers_other"})
FIELDS = (*TEXT_FIELDS, *CHOICES, *COUNTS, *VAULT_KINDS)


class Refused(ValueError):
    """A short, model-safe reason a tool could not run."""


def clean_field(name: str, value: str) -> str:
    """Validate and normalize one non-vault field value according to SPEC."""
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise Refused("Provide a nonempty string without surrounding whitespace.")
    if name in CHOICES:
        choices = CHOICES[name]
        if value not in choices:
            raise Refused(f"Use the exact spelling of an allowed option: {', '.join(choices)}.")
    if name in WORKERS and not (value.isascii() and value.isdigit()):
        raise Refused("Use a whole number, like 0 or 3.")
    if name in AMOUNTS and not AMOUNT.fullmatch(value):
        raise Refused("Use whole rupees in digits, like 50000 or 50,000.")
    if name == "state":
        match = next((state for state in STATES if state.casefold() == value.casefold()), None)
        if match is None:
            raise Refused("Use the state's English name, like Maharashtra.")
        value = match
    if name in DATES:
        try:
            if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", value):
                raise ValueError
            if not 1900 <= datetime.strptime(value, "%d/%m/%Y").year <= 2100:
                raise ValueError
        except ValueError:
            raise Refused("Use a valid date in DD/MM/YYYY format.") from None
    if name == "email" and not EMAIL.fullmatch(value):
        raise Refused("Use a valid email address, like name@example.com.")
    if name == "pin" and not PIN.fullmatch(value):
        raise Refused("Use a six-digit PIN code, like 421301.")
    if name == "mobile" and not (
        PHONE.fullmatch(value) and 10 <= sum(char.isdigit() for char in value) <= 13
    ):
        raise Refused("Use a phone number with 10 to 13 digits.")
    if name == "ifsc" and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", value):
        raise Refused("Use an 11-character uppercase IFSC with zero in the fifth position.")
    if name == "nic_code":
        try:
            check_nic(value)
        except NicError as exc:
            raise Refused(str(exc)) from None
    return value
