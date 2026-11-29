"""Turn OCR fields from a document photo into a safe note for the model."""

from datetime import datetime

from .readback import cancel_card
from .redact import LABELS
from .sarvam import IFSC_CODE, shield_ids
from .session import Send, Session

DOC_VAULT_KIND = {"aadhaar": "aadhaar", "pan": "pan", "passbook": "bank_account"}


def photo_field(name: str, value: str) -> str | None:
    value = value.strip()
    if name == "name" and any(char.isalpha() for char in value) and all(
        char.isalpha() or char in " ." for char in value
    ):
        return value
    if name == "ifsc" and IFSC_CODE.fullmatch(value):
        return value.upper()
    if name == "dob":
        for date_format in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y"):
            try:
                return datetime.strptime(value, date_format).strftime("%d/%m/%Y")
            except ValueError:
                continue
    return None


async def document_note(session: Session, send: Send, kind: str, fields: dict) -> str:
    vault_kind = DOC_VAULT_KIND[kind]
    note = [f"[Owner uploaded a {kind} photo. Read back the extracted details.]"]
    await cancel_card(session, send)

    details = {}
    for name in ("name", "dob", "ifsc"):
        if isinstance(raw := fields.get(name), str) and (value := photo_field(name, raw)):
            details[name] = value
    candidates: dict[str, set[str]] = {"aadhaar": set(), "pan": set()}
    bank_accounts = (session.vault.get("bank_account"), fields.get("bank_account"))
    if isinstance(address := fields.get("address"), str) and address.strip():
        safe_address, found = shield_ids(address.strip())
        if safe_address is None:
            note.append("[address from photo withheld — ask the owner]")
        else:
            details["address"] = safe_address
        for id_kind, secret in found:
            if id_kind in candidates and secret not in bank_accounts:
                candidates[id_kind].add(secret)

    pending = {vault_kind: fields.get(vault_kind)}
    for id_kind, values in candidates.items():
        if len(values) == 1 and not pending.get(id_kind) and (id_kind == vault_kind or id_kind not in session.vault):
            pending[id_kind] = next(iter(values))

    for id_kind, value in pending.items():
        if not value:
            continue
        try:
            field = session.store_vault(id_kind, value, confirmed=False)
        except ValueError:
            pending[id_kind] = None
            continue
        await send(field)
        note.append(f"[{LABELS[id_kind]} ✓ read from photo. The owner sees it masked on screen; "
                    "call read_back for it and ask them to check it before confirming.]")

    if not pending[vault_kind]:
        if vault_kind in session.vault_pending:  # An earlier photo's value is dropped, not silently reused.
            session.vault_pending.discard(vault_kind)
            session.vault.pop(vault_kind, None)
        note.append(f"[No {LABELS[vault_kind]} found in the photo. Ask the owner to type it in the secure box.]")
    note.extend(f"{name}: {session.mask_vault(value)}" for name, value in details.items())
    return "\n".join(note)
