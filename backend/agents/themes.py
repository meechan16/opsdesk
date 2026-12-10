"""Deterministic theme extraction for recurring-issue analytics."""
import re

THEMES = {
    "Refund delay": [r"refund"],
    "Reservation not found at check-in": [r"reservation not found|no record|not found at (the )?hotel|denied check-?in"],
    "Supplier overbooking": [r"overbook|no rooms? available|relocat"],
    "Rate mismatch": [r"rate (mismatch|discrepancy)|charged (more|extra|higher)|price (difference|mismatch)"],
    "Payment gateway failure": [r"payment (failed|failure|declined)|deducted|double charg"],
    "Cancellation charges dispute": [r"cancellation (fee|charge|penalt)|waive"],
    "Confirmation pending": [r"not confirmed|on request|confirmation (pending|number)"],
    "Amendment request": [r"amend|modif|name correction|change (the )?date"],
    "Invoice / tax query": [r"\b(gst|vat) invoice\b|invoice (required|copy|query)|\bgst\b|\bvat\b"],
    "API / integration error": [r"\bapi\b|timeout|xml|integration"],
    "Inventory / availability sync": [r"inventory|availability (sync|mismatch|not updated)|allotment|stop[- ]sell|sold out|showing available"],
    "Special request": [r"special request|early check-?in|late check-?out|honeymoon|wheelchair|adjoining|extra bed|cot\b|dietary|airport (pickup|transfer)"],
}

SOURCES = ("TICKET", "CONVERSATION", "NOTE")


def extract(title: str, description: str) -> list[tuple[str, float]]:
    text = f"{title} {description}".lower()
    found = []
    for theme, pats in THEMES.items():
        for p in pats:
            if re.search(p, text):
                found.append((theme, 0.9 if re.search(p, title.lower()) else 0.7))
                break
    return found


def record_themes(ticket, text: str, source: str = "TICKET") -> list[str]:
    """Mine themes from any ticket-linked text (ticket body, conversation message, note).

    A theme is stored once per ticket; `source` keeps where it was first found, so Insights can
    show how much signal comes from conversations rather than the original ticket text.
    """
    from tickets.models import IssueTheme

    if ticket is None or not (text or "").strip():
        return []
    found = []
    for theme, conf in extract("", text):
        _, created = IssueTheme.objects.get_or_create(ticket=ticket, theme=theme, defaults={"confidence": conf, "source": source})
        if created:
            found.append(theme)
    return found
