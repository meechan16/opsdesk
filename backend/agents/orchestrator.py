"""Central AI orchestration.

Runs specialized agents in a fixed order, enforces confidence thresholds, stores outputs,
records audit metadata, and prevents duplicate processing (idempotency via AIExecution keys
and a per-ticket cache lock)."""
import logging

from django.core.cache import cache
from django.db import transaction

from audit.services import record
from directory.config_service import get_setting
from tickets import sla
from tickets.models import ClassificationStatus, IssueTheme, Ticket

from . import classifier, context_agent, handoff, routing_agent, themes

logger = logging.getLogger("opsdesk.orchestrator")


def _ai_log(ticket, agent, summary, metadata):
    record(action=f"ai_{agent}", entity_type="ticket", entity_id=ticket.id, ticket=ticket,
           actor_label=f"ai:{agent}", summary=summary, metadata=metadata, is_internal=True)


def classify_ticket(ticket: Ticket, force: bool = False, fill_fields: list[str] | None = None, defer_handoff: bool = False) -> dict:
    history = {"open_same_intent": 0}
    result = classifier.classify(ticket.title, ticket.description, history, ticket_id=ticket.id, use_cache=not force)
    threshold = get_setting("automation")["ai_confidence_threshold"]
    confident = result["confidence"] >= threshold
    with transaction.atomic():
        t = Ticket.objects.select_for_update().get(pk=ticket.pk)
        t.classification_confidence = result["confidence"]
        if fill_fields is None:
            fill_fields = ["category", "intent", "priority"] if force else (["category", "intent"] if t.classification_status != ClassificationStatus.MANUAL else [])
        for f in fill_fields:
            setattr(t, f, result[f])
        if fill_fields:
            t.classification_status = ClassificationStatus.AI_CONFIRMED if confident else ClassificationStatus.NEEDS_REVIEW
        t.save()
    if fill_fields:
        msg = f"Classified as {result['intent']} / {result['priority']} (confidence {result['confidence']:.0%})" + (
            "" if confident else " — below threshold, flagged for manual review")
    else:
        agrees = result["intent"] == t.intent
        msg = f"AI check: {result['intent']} ({result['confidence']:.0%}) " + ("agrees with the submitted intent" if agrees else f"differs from submitted {t.intent}")
    _ai_log(ticket, "classifier", msg,
            {**{k: result.get(k) for k in ("category", "intent", "priority", "confidence", "reasoning", "provider")}, "threshold": threshold, "needs_review": not confident})
    result["handoff_needed"] = bool(fill_fields and not confident)
    result["threshold"] = threshold
    if result["handoff_needed"] and not defer_handoff:
        # The AI could not classify: pass the ticket to a human by email instead of guessing.
        t.refresh_from_db()
        handoff.hand_off(t, result, threshold)
    return result


def process_new_ticket(ticket: Ticket, actor=None, classify_fields: list[str] | None = None) -> dict:
    """Pipeline: classify (if requested) → link related → context → themes → SLA → routing."""
    lock = f"orchestrate:{ticket.pk}"
    if not cache.add(lock, 1, timeout=60):
        logger.info("Skipping duplicate orchestration for %s", ticket.pk)
        return {"skipped": True}
    try:
        out: dict = {}
        if classify_fields:
            out["classification"] = classify_ticket(ticket, fill_fields=classify_fields, defer_handoff=True)
            ticket.refresh_from_db()
        else:
            # Still record an advisory classification so agents can see AI agreement/disagreement
            out["classification"] = classify_ticket(ticket, fill_fields=[])
        from tickets.services import auto_assign, sync_auto_links

        links = sync_auto_links(ticket)
        ctx = context_agent.build_context(ticket)
        Ticket.objects.filter(pk=ticket.pk).update(context_summary=ctx["summary"])
        _ai_log(ticket, "context", "Context retrieved: " + ctx["summary"][:240],
                {"same_tboh": len(ctx["facts"]["same_tboh"]), "links_created": links, "unresolved": len(ctx["facts"]["unresolved_related"])})
        for theme, conf in themes.extract(ticket.title, ticket.description):
            IssueTheme.objects.get_or_create(ticket=ticket, theme=theme, defaults={"confidence": conf})
        rec = sla.recalculate(ticket)
        out["sla"] = rec.sla_status
        if get_setting("automation")["auto_assign_on_create"] and ticket.assigned_agent_id is None:
            ticket.refresh_from_db()
            routing_result = routing_agent.recommend(ticket)
            auto_assign(ticket, actor=None)  # assigns, or records a no-candidate event
            out["routing"] = routing_result["recommended"]
        ticket.refresh_from_db()
        sla.recalculate(ticket)
        cls = out["classification"]
        if cls.get("handoff_needed"):
            ticket.refresh_from_db()
            sent = handoff.hand_off(ticket, cls, cls["threshold"])
            out["handoff"] = sent.delivery_status if sent else None
        out["context"] = ctx["summary"]
        return out
    finally:
        cache.delete(lock)


def analyze_ticket(ticket: Ticket) -> dict:
    """On-demand: summary + suggested next actions, derived from stored facts."""
    from tickets.services import escalation_recommendation

    ctx = context_agent.build_context(ticket)
    ev = sla.evaluate_ticket(ticket)
    esc = escalation_recommendation(ticket)
    actions = []
    if ticket.classification_status == ClassificationStatus.NEEDS_REVIEW:
        actions.append({"code": "review_classification", "label": "Confirm the intent classification (AI confidence below threshold)"})
    if not ticket.assigned_agent_id:
        actions.append({"code": "assign", "label": "Assign an owner using the routing recommendation"})
    if ticket.supplier_id and not ticket.conversations.filter(conversation_type="SUPPLIER").exists() and ticket.intent in ("REFUND_DELAY", "CHECKIN_ISSUE", "OVERBOOKING", "BOOKING_CONFIRMATION", "CANCELLATION_REQUEST", "RATE_DISCREPANCY"):
        actions.append({"code": "contact_supplier", "label": f"Open a supplier conversation with {ticket.supplier.name}"})
    if esc["recommended"]:
        actions.append({"code": "escalate", "label": f"Escalate to {esc['manager']['name'] if esc['manager'] else 'an escalation manager'}: {esc['reason_label'] or 'travel urgency'}"})
    if ctx["facts"]["unresolved_related"]:
        actions.append({"code": "review_related", "label": f"Review {len(ctx['facts']['unresolved_related'])} unresolved related ticket(s) before responding"})
    if not ticket.first_response_at and ticket.is_active:
        actions.append({"code": "respond", "label": "Send a first response to the agency"})
    summary = (
        f"{ticket.agency.name} reports: {ticket.title}. Booking {ticket.tboh}"
        + (f" with {ticket.supplier.name}" if ticket.supplier_id else "")
        + f". Status {ticket.status}, priority {ticket.priority}, SLA {ev.sla_status.replace('_', ' ').lower()}"
        + (f", travel urgency {ev.travel_urgency.lower()}" if ev.travel_urgency != "NORMAL" else "")
        + "."
    )
    Ticket.objects.filter(pk=ticket.pk).update(ai_summary=summary, context_summary=ctx["summary"])
    return {"summary": summary, "context": ctx["summary"], "next_actions": actions, "escalation": esc}
