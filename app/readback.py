"""Read-back card confirmation and cancellation (Bizki-style clear yes)."""

from .session import VAULT_KINDS, Fact, Send, Session


async def cancel_card(session: Session, send: Send) -> bool:
    """Drop any active read-back card and notify the client; drafts stay as drafts."""
    card = session.readback_card
    if card is None:
        return False
    session.readback_card = None
    await send({"type": "readback_cancelled", "id": card.id})
    return True


async def confirm_card(
    session: Session,
    send: Send,
    *,
    card_id: str | None = None,
    require_last: bool = False,
    fill: bool = False,
) -> list[str] | None:
    """Atomically confirm the exact values shown on the current read-back card.

    Returns the confirmed field names if accepted, or None if stale, superseded, or changed.
    """
    card = session.readback_card
    if card is None:
        if card_id:
            await send({"type": "readback_cancelled", "id": card_id})
        return None
    if card_id is not None and card.id != card_id:
        await send({"type": "readback_cancelled", "id": card_id})
        return None
    if require_last and not session.card_is_last():
        await cancel_card(session, send)
        return None
    if not card.unchanged(session):
        await cancel_card(session, send)
        return None

    session.readback_card = None
    confirmed: list[str] = []
    for name, value in card.snapshot:
        if name in VAULT_KINDS:
            session.vault_pending.discard(name)
            await send({
                "type": "field",
                "name": name,
                "status": "confirmed",
                "display": f"XXXX XXXX {value[-4:]}",
            })
        else:
            session.facts[name] = Fact(value, "confirmed")
            await send({"type": "field", "name": name, "status": "confirmed", "display": value})
        confirmed.append(name)

    await send({"type": "readback_confirmed", "id": card.id})
    if fill:
        for name, value in card.snapshot:
            await send({"type": "portal_fill", "name": name, "value": value})
            session.filled.add(name)
    return confirmed
