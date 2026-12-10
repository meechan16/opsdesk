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
}


def extract(title: str, description: str) -> list[tuple[str, float]]:
    text = f"{title} {description}".lower()
    found = []
    for theme, pats in THEMES.items():
        for p in pats:
            if re.search(p, text):
                found.append((theme, 0.9 if re.search(p, title.lower()) else 0.7))
                break
    return found
