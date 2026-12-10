"""AI -> human handoff.

When the classifier is not confident enough, the AI does not guess: it flags the ticket for manual
review AND emails a human triage address with everything they need to decide. Delivery is real SMTP
when EMAIL_HOST is set, otherwise clearly labelled as simulated. Every handoff is audited and shows
on the ticket timeline."""
from django.conf import settings
from django.utils import timezone

from audit.services import record
from directory.config_service import get_setting
from ops import email as mailer
from tickets.models import Intent


def handoff_address() -> str:
    return (get_setting("automation").get("handoff_email") or settings.HANDOFF_EMAIL).strip()


def _label(intent: str) -> str:
    return str(Intent(intent).label) if intent in Intent.values else intent


def build_email(ticket, result: dict, threshold: float, reason: str) -> tuple[str, str]:
    conf = result.get("confidence") or 0
    alts = ", ".join(_label(a) for a in (result.get("alternatives") or [])) or "none"
    sla = getattr(ticket, "sla", None)
    checkin = timezone.localtime(ticket.checkin_date).strftime("%d %b %Y %H:%M") if ticket.checkin_date else "not provided"
    lcd = timezone.localtime(ticket.lcd).strftime("%d %b %Y %H:%M") if ticket.lcd else "not provided"
    subject = f"[OpsDesk handoff] {ticket.ticket_number} needs a human: AI is {conf:.0%} sure ({ticket.agency.name})"
    body = "\n".join([
        "Hello triage team,",
        "",
        f"The OpsDesk AI could not classify ticket {ticket.ticket_number} with enough confidence, so it is handing it to a human.",
        f"Reason: {reason}",
        "",
        f"Ticket:      {ticket.ticket_number} - {ticket.title}",
        f"Agency:      {ticket.agency.name} ({ticket.agency.region})",
        f"Booking:     {ticket.tboh}" + (f" with {ticket.supplier.name}" if ticket.supplier_id else ""),
        f"Check-in:    {checkin}",
        f"LCD:         {lcd}",
        f"Priority:    {ticket.priority}" + (f" | SLA {sla.sla_status.replace('_', ' ').lower()}, respond by {timezone.localtime(sla.response_deadline).strftime('%d %b %H:%M')}" if sla else ""),
        "",
        f"AI best guess: {_label(result.get('intent', ''))} at {conf:.0%} (threshold {threshold:.0%})",
        f"Other candidates: {alts}",
        f"AI reasoning: {result.get('reasoning', '')}",
        "",
        "Customer message:",
        (ticket.description or "")[:1200],
        "",
        f"Open the ticket to confirm the intent: {settings.FRONTEND_URL}/tickets/{ticket.id}",
        "",
        "Sent automatically by OpsDesk. No booking has been changed.",
    ])
    return subject, body


def hand_off(ticket, result: dict, threshold: float, *, actor=None, reason: str = "", force: bool = False):
    """Email the human triage address. Idempotent per ticket unless force=True (manual resend)."""
    cfg = get_setting("automation")
    if not force and not cfg.get("handoff_email_enabled", True):
        return None
    if not force and ticket.emails.filter(kind="ai_handoff").exists():
        return None
    to = handoff_address()
    if not to:
        return None
    reason = reason or f"Classifier confidence {result.get('confidence', 0):.0%} is below the {threshold:.0%} threshold."
    subject, body = build_email(ticket, result, threshold, reason)
    sent = mailer.send(kind="ai_handoff", to=[to], subject=subject, body=body, ticket=ticket, actor=actor)
    simulated = sent.delivery_status == "SIMULATED"
    record(
        action="ai_handoff", entity_type="ticket", entity_id=ticket.id, ticket=ticket, actor=actor,
        actor_label="" if actor else "ai:handoff",
        summary=(f"Handed off to a human: email to {to}" + (" [simulated delivery]" if simulated else f" [{sent.delivery_status.lower()}]")),
        metadata={"email_id": str(sent.id), "to": [to], "subject": subject, "delivery_status": sent.delivery_status,
                  "backend": sent.backend, "confidence": result.get("confidence"), "threshold": threshold,
                  "ai_guess": result.get("intent"), "alternatives": result.get("alternatives") or [], "manual": bool(actor)},
        is_internal=True,
    )
    return sent
