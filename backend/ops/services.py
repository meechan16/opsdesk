"""Macros (canned replies), CSAT and the supplier/agency portal."""
import re

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from accounts.models import Role
from audit.services import record
from config.exceptions import BusinessRuleError
from tickets.models import Status

from .models import CSATResponse, Macro

PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")


# ---------------------------------------------------------------- macros
def macro_context(ticket, user) -> dict:
    return {
        "agency": ticket.agency.name, "tboh": ticket.tboh, "ticket": ticket.ticket_number, "title": ticket.title,
        "agent": user.name if user else "TBO Operations",
        "supplier": ticket.supplier.name if ticket.supplier_id else "the supplier",
        "checkin": timezone.localtime(ticket.checkin_date).strftime("%d %b %Y") if ticket.checkin_date else "the check-in date",
    }


def render(body: str, ctx: dict) -> str:
    return PLACEHOLDER.sub(lambda m: str(ctx.get(m.group(1), m.group(0))), body)


def suggest_macros(ticket, user) -> list[dict]:
    """Intent-aware ranking: macros tagged with the ticket's intent first, then generic ones, then the rest."""
    ctx = macro_context(ticket, user)
    rows = []
    for m in Macro.objects.filter(is_active=True):
        if ticket.intent in (m.intents or []):
            rank, why = 0, "Matches this ticket's intent"
        elif not m.intents:
            rank, why = 1, "General purpose"
        else:
            rank, why = 2, ""
        rows.append((rank, -m.usage_count, m.title, {
            "id": str(m.id), "title": m.title, "visibility": m.visibility, "set_status": m.set_status, "intents": m.intents,
            "usage_count": m.usage_count, "suggested": rank == 0, "reason": why, "rendered": render(m.body, ctx),
        }))
    rows.sort(key=lambda r: r[:3])
    return [r[3] for r in rows]


def use_macro(macro: Macro, ticket, user) -> dict:
    Macro.objects.filter(pk=macro.pk).update(usage_count=F("usage_count") + 1)
    record(action="macro_used", entity_type="ticket", entity_id=ticket.id, ticket=ticket, actor=user,
           summary=f"Macro '{macro.title}' inserted", metadata={"macro_id": str(macro.id)})
    return {"rendered": render(macro.body, macro_context(ticket, user)), "visibility": macro.visibility, "set_status": macro.set_status}


# ---------------------------------------------------------------- CSAT
@transaction.atomic
def submit_csat(ticket, user, rating, comment: str = "") -> CSATResponse:
    if user.role != Role.AGENCY or ticket.agency_id != user.agency_id:
        raise BusinessRuleError("Only the requesting agency can rate this ticket.", code="forbidden", http_status=403)
    if ticket.status not in (Status.RESOLVED, Status.CLOSED):
        raise BusinessRuleError("You can rate a ticket once it is resolved.", code="not_resolved")
    try:
        rating = int(rating)
    except (TypeError, ValueError):
        rating = 0
    if not 1 <= rating <= 5:
        raise BusinessRuleError("Rating must be between 1 and 5.", code="invalid_rating")
    if CSATResponse.objects.filter(ticket=ticket).exists():
        raise BusinessRuleError("This ticket has already been rated.", code="already_rated", http_status=409)
    c = CSATResponse.objects.create(ticket=ticket, rating=rating, comment=(comment or "")[:2000], submitted_by=user,
                                    agent=ticket.assigned_agent, created_at=timezone.now())
    record(action="csat_submitted", entity_type="ticket", entity_id=ticket.id, ticket=ticket, actor=user,
           summary=f"Agency rated the resolution {rating}/5" + (f": {comment[:120]}" if comment else ""),
           metadata={"rating": rating}, is_internal=False)
    if comment:
        from agents.themes import record_themes

        record_themes(ticket, comment, "CONVERSATION")
    return c


def csat_summary(qs_tickets) -> dict:
    from django.db.models import Avg, Count

    from tickets.models import Ticket

    resp = CSATResponse.objects.filter(ticket__in=qs_tickets)
    agg = resp.aggregate(avg=Avg("rating"), n=Count("id"))
    resolved = qs_tickets.filter(status__in=[Status.RESOLVED, Status.CLOSED]).count()
    dist = {i: 0 for i in range(1, 6)}
    for r in resp.values("rating").annotate(c=Count("id")):
        dist[r["rating"]] = r["c"]
    by_agent = [
        {"agent": r["agent__name"], "avg": round(r["avg"], 2), "count": r["c"]}
        for r in resp.filter(agent__isnull=False).values("agent__name").annotate(avg=Avg("rating"), c=Count("id")).order_by("-c")[:8]
    ]
    low = [
        {"ticket_id": str(c.ticket_id), "ticket_number": c.ticket.ticket_number, "title": c.ticket.title, "agency": c.ticket.agency.name,
         "rating": c.rating, "comment": c.comment, "created_at": c.created_at}
        for c in resp.filter(rating__lte=2).select_related("ticket", "ticket__agency")[:6]
    ]
    n = agg["n"] or 0
    return {
        "average": round(agg["avg"], 2) if agg["avg"] else None, "responses": n, "resolved": resolved,
        "response_rate": round(n / resolved, 3) if resolved else None,
        "satisfied_pct": round(sum(dist[i] for i in (4, 5)) / n, 3) if n else None,
        "distribution": [{"rating": k, "count": v} for k, v in dist.items()], "by_agent": by_agent, "low_scores": low,
    }


# ---------------------------------------------------------------- portal
def portal_view(recipient) -> dict:
    from conversations.models import Message

    conv = recipient.conversation
    msgs = conv.messages.filter(visibility=Message.Visibility.EXTERNAL_MESSAGE).order_by("created_at")
    t = conv.ticket
    return {
        "conversation": {
            "subject": conv.subject, "status": conv.status, "type": conv.conversation_type,
            "ticket_number": t.ticket_number if t else None, "tboh": t.tboh if t else None,
            "checkin_date": t.checkin_date if t else None, "supplier": conv.supplier.name if conv.supplier_id else None,
            "agency": t.agency.name if t else None,
        },
        "recipient": {"name": recipient.name, "email": recipient.email},
        "messages": [
            {"id": str(m.id), "from": ("TBO Operations" + (f" · {m.sender.name}" if m.sender else "")) if m.direction == "OUTBOUND" else (m.sender_label or "Supplier"),
             "direction": m.direction, "content": m.content, "created_at": m.created_at}
            for m in msgs
        ],
        "can_reply": conv.status != "CLOSED",
    }


def portal_reply(recipient, content: str):
    from conversations.services import log_inbound

    conv = recipient.conversation
    if conv.status == "CLOSED":
        raise BusinessRuleError("This conversation is closed.", code="closed", http_status=409)
    content = (content or "").strip()
    if not content:
        raise BusinessRuleError("Please write a reply.", code="content_required")
    if len(content) > 5000:
        raise BusinessRuleError("Reply is too long (5000 characters max).", code="too_long")
    label = recipient.name or recipient.email
    return log_inbound(conv, None, content=content, sender_label=label, via="portal")
