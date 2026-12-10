"""Supplier Coordination Agent. Produces DRAFTS only; a human must approve before any
external message is sent (enforced in conversations.services.send_message)."""
from django.utils import timezone

from conversations.models import Conversation, Message

from .base import ExecutionRecorder
from .llm import LLMError, LLMUnavailable, get_client

ASKS = {
    "REFUND_DELAY": "Please confirm the refund status for this booking, the amount processed, and the expected credit date.",
    "CANCELLATION_REQUEST": "Please process the cancellation and confirm any applicable charges against the last cancellation date.",
    "BOOKING_MODIFICATION": "Please confirm whether the requested amendment can be applied and any rate difference.",
    "BOOKING_CONFIRMATION": "Please share the hotel confirmation number for this reservation.",
    "CHECKIN_ISSUE": "The guest is unable to check in. Please urgently confirm the reservation with the property and share the confirmation number.",
    "OVERBOOKING": "Please confirm the relocation arrangement of equal or higher category at no extra cost to the guest.",
    "RATE_DISCREPANCY": "Please verify the contracted rate against the amount charged and confirm the correction.",
}


def draft_message(ticket, conversation: Conversation | None = None, tone: str = "professional") -> dict:
    rec = ExecutionRecorder("supplier_agent", {"ticket_id": str(ticket.id), "conversation_id": str(conversation.id) if conversation else None})
    checkin = ticket.checkin_date.strftime("%d %b %Y %H:%M UTC") if ticket.checkin_date else "n/a"
    lcd = ticket.lcd.strftime("%d %b %Y %H:%M UTC") if ticket.lcd else "n/a"
    urgency = ""
    if ticket.checkin_date:
        hrs = (ticket.checkin_date - timezone.now()).total_seconds() / 3600
        if 0 < hrs <= 24:
            urgency = f"\n\nThis is time-sensitive: guest check-in is in approximately {int(hrs)} hours."
    followup = ""
    if conversation:
        last_out = conversation.messages.filter(visibility=Message.Visibility.EXTERNAL_MESSAGE, direction="OUTBOUND").last()
        last_in = conversation.messages.filter(direction="INBOUND").last()
        if last_out and (not last_in or last_in.created_at < last_out.created_at):
            hrs = int((timezone.now() - last_out.created_at).total_seconds() / 3600)
            followup = f"Following up on our message sent {hrs} hour(s) ago, which has not yet received a response. "
    supplier = ticket.supplier.name if ticket.supplier_id else "Supplier team"
    body = (
        f"Dear {supplier} team,\n\n{followup}We are writing regarding booking reference {ticket.tboh} "
        f"(our case {ticket.ticket_number}).\n\nIssue: {ticket.title}.\nCheck-in: {checkin}. Last cancellation date: {lcd}.\n\n"
        f"{ASKS.get(ticket.intent, 'Please review and advise on next steps.')}{urgency}\n\nKind regards,\nTBO Operations"
    )
    subject = f"[{ticket.tboh}] {ticket.title}"[:200]
    provider, model, status, err = "local-rules", "template-v1", "FALLBACK", ""
    try:
        res = get_client().complete_json(
            system="Polish this supplier email for a B2B travel operations team. Keep every booking reference, date and request exactly. Do not add facts. Return keys: subject, body.",
            user=f"Subject: {subject}\n\n{body}",
            required_keys=["subject", "body"],
            temperature=0.3,
        )
        subject, body = res.data["subject"], res.data["body"]
        provider, model, status = res.provider, res.model, "SUCCESS"
    except LLMUnavailable:
        pass
    except LLMError as e:
        err = str(e)
    ex = rec.save(output={"subject": subject, "body": body}, status=status, provider=provider, model=model, confidence=None, error=err)
    return {"subject": subject, "body": body, "requires_approval": True, "provider": provider, "execution_id": str(ex.id)}


def unanswered_requests(conversation: Conversation) -> dict:
    msgs = list(conversation.messages.exclude(visibility=Message.Visibility.INTERNAL_NOTE))
    last_out = next((m for m in reversed(msgs) if m.direction == "OUTBOUND"), None)
    last_in = next((m for m in reversed(msgs) if m.direction == "INBOUND"), None)
    awaiting = bool(last_out and (not last_in or last_in.created_at < last_out.created_at))
    hours = int((timezone.now() - last_out.created_at).total_seconds() / 3600) if awaiting else 0
    return {
        "awaiting_response": awaiting,
        "hours_waiting": hours,
        "recommend_follow_up": awaiting and hours >= 4,
        "summary": (
            f"{len(msgs)} external message(s). "
            + (f"Awaiting supplier reply for {hours} h since last outbound message." if awaiting else "No outstanding requests.")
        ),
    }
