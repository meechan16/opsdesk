"""Ticket domain services. All multi-step state changes run inside DB transactions and
emit audit events. API views stay thin and delegate here."""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

from accounts.models import Role, User
from audit.services import record
from config.exceptions import BusinessRuleError

from . import routing, sla
from .models import (
    ACTIVE_STATUSES,
    AssignmentHistory,
    Escalation,
    Status,
    Ticket,
    TicketNote,
    TicketRelationship,
)

# ---------------------------------------------------------------- status machine
TRANSITIONS: dict[str, set[str]] = {
    Status.NEW: {Status.OPEN, Status.PENDING, Status.ESCALATED, Status.RESOLVED, Status.CLOSED},
    Status.OPEN: {Status.PENDING, Status.ESCALATED, Status.RESOLVED},
    Status.PENDING: {Status.OPEN, Status.ESCALATED, Status.RESOLVED},
    Status.ESCALATED: {Status.OPEN, Status.PENDING, Status.RESOLVED},
    Status.RESOLVED: {Status.CLOSED, Status.OPEN},
    Status.CLOSED: set(),
}


def allowed_transitions(status: str) -> list[str]:
    return sorted(TRANSITIONS.get(status, set()))


def validate_transition(current: str, new: str):
    if new not in TRANSITIONS.get(current, set()):
        raise BusinessRuleError(
            f"Invalid status transition {current} → {new}. Allowed: {', '.join(allowed_transitions(current)) or 'none'}.",
            code="invalid_transition",
        )


# ---------------------------------------------------------------- visibility
def visible_tickets(user):
    qs = Ticket.objects.select_related("agency", "supplier", "assigned_agent", "sla")
    if user.role == Role.AGENCY:
        return qs.filter(agency_id=user.agency_id)
    return qs


def assert_can_view(user, ticket):
    if user.role == Role.AGENCY and ticket.agency_id != user.agency_id:
        # 404 rather than 403 so ticket existence is not leaked across agencies
        raise BusinessRuleError("Not found.", code="not_found", http_status=404)


# ---------------------------------------------------------------- creation
def _next_ticket_number() -> str:
    last = Ticket.objects.aggregate(m=Max("ticket_number"))["m"]
    n = int(last.split("-")[1]) + 1 if last else 10001
    return f"OPS-{n}"


def create_ticket(*, data: dict, actor: User, run_intelligence: bool = True, created_at=None, classify_fields: list[str] | None = None) -> Ticket:
    if actor.role == Role.AGENCY:
        data["agency"] = actor.agency
    for attempt in range(5):
        try:
            with transaction.atomic():
                ticket = Ticket.objects.create(
                    ticket_number=_next_ticket_number(),
                    created_by=actor,
                    created_at=created_at or timezone.now(),
                    **data,
                )
                record(
                    action="ticket_created",
                    entity_type="ticket",
                    entity_id=ticket.id,
                    ticket=ticket,
                    actor=actor,
                    summary=f"{ticket.ticket_number} created: {ticket.title}",
                    metadata={"tboh": ticket.tboh, "priority": ticket.priority, "intent": ticket.intent},
                    is_internal=False,
                    timestamp=ticket.created_at,
                )
            break
        except IntegrityError:
            if attempt == 4:
                raise
    if run_intelligence:
        from agents.orchestrator import process_new_ticket

        process_new_ticket(ticket, actor=actor, classify_fields=classify_fields)
    else:
        sync_auto_links(ticket)
        sla.recalculate(ticket)
    ticket.refresh_from_db()
    return ticket


# ---------------------------------------------------------------- updates
EDITABLE_FIELDS = ["title", "description", "category", "intent", "priority", "tboh", "supplier", "checkin_date", "lcd", "product_link"]


@transaction.atomic
def update_ticket(ticket: Ticket, changes: dict, actor: User) -> Ticket:
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    new_status = changes.pop("status", None)
    diffs = {}
    for f in EDITABLE_FIELDS:
        if f in changes:
            old = getattr(ticket, f)
            new = changes[f]
            if old != new:
                diffs[f] = (old, new)
                setattr(ticket, f, new)
    if "intent" in diffs or "category" in diffs:
        from .models import ClassificationStatus

        ticket.classification_status = ClassificationStatus.MANUAL
    if diffs:
        ticket.save()
        for f, (old, new) in diffs.items():
            label = lambda v: getattr(v, "name", None) or (v.isoformat() if hasattr(v, "isoformat") else v)
            action = "priority_changed" if f == "priority" else "ticket_updated"
            record(
                action=action,
                entity_type="ticket",
                entity_id=ticket.id,
                ticket=ticket,
                actor=actor,
                summary=f"{f.replace('_', ' ').title()} changed from {label(old) or '—'} to {label(new) or '—'}",
                metadata={"field": f, "old": str(label(old)), "new": str(label(new))},
                is_internal=f not in ("priority",),
            )
        if "tboh" in diffs or "intent" in diffs:
            sync_auto_links(ticket)
    if new_status and new_status != ticket.status:
        transition(ticket, new_status, actor)
    sla.recalculate(ticket)
    return ticket


@transaction.atomic
def transition(ticket: Ticket, new_status: str, actor: User, note: str = "") -> Ticket:
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    if new_status == Status.ESCALATED:
        raise BusinessRuleError("Use the escalation workflow to escalate a ticket (a reason is required).", code="use_escalation")
    validate_transition(ticket.status, new_status)
    old = ticket.status
    ticket.status = new_status
    now = timezone.now()
    if new_status == Status.RESOLVED:
        ticket.resolved_at = now
        if note:
            ticket.resolution_summary = note
    if new_status == Status.OPEN and old in (Status.RESOLVED,):
        ticket.resolved_at = None
    if old == Status.NEW and actor.role != Role.AGENCY and not ticket.first_response_at:
        ticket.first_response_at = now
    ticket.save()
    action = {"RESOLVED": "ticket_resolved", "CLOSED": "ticket_closed"}.get(new_status, "status_changed")
    record(
        action=action,
        entity_type="ticket",
        entity_id=ticket.id,
        ticket=ticket,
        actor=actor,
        summary=f"Status {old} → {new_status}" + (f": {note}" if note else ""),
        metadata={"from": old, "to": new_status, "note": note},
        is_internal=False,
    )
    sla.recalculate(ticket)
    return ticket


def resolve_ticket(ticket, actor, summary: str):
    if not summary.strip():
        raise BusinessRuleError("A resolution summary is required.", code="resolution_required")
    t = transition(ticket, Status.RESOLVED, actor, note=summary)
    # close any open escalations
    for esc in t.escalations.exclude(status=Escalation.State.RESOLVED):
        resolve_escalation(esc, actor, notes=f"Ticket resolved: {summary}", resolve_ticket_too=False)
    return t


def close_ticket(ticket, actor):
    return transition(ticket, Status.CLOSED, actor)


# ---------------------------------------------------------------- assignment
@transaction.atomic
def assign(ticket: Ticket, agent: User | None, actor: User | None, *, method: str = "MANUAL", score=None, reasons=None, actor_label="") -> Ticket:
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    if agent is not None:
        if agent.role not in (Role.AGENT, Role.ESCALATION_MANAGER, Role.LEAD) or not agent.is_active:
            raise BusinessRuleError("Tickets can only be assigned to active operations staff.", code="invalid_assignee")
        if method == "MANUAL" and agent.availability in ("AWAY", "OFFLINE"):
            raise BusinessRuleError(f"{agent.name} is {agent.availability.lower()} and cannot receive tickets.", code="agent_unavailable")
    if not ticket.is_active:
        raise BusinessRuleError("Resolved or closed tickets cannot be reassigned.", code="inactive_ticket")
    previous = ticket.assigned_agent
    if previous == agent:
        return ticket
    ticket.assigned_agent = agent
    if ticket.status == Status.NEW and agent is not None:
        ticket.status = Status.OPEN
    ticket.save()
    now = timezone.now()
    AssignmentHistory.objects.create(
        ticket=ticket,
        previous_agent=previous,
        new_agent=agent,
        assigned_by=actor,
        method=method,
        routing_score=score,
        routing_reason=reasons or [],
        assigned_at=now,
    )
    verb = "reassigned" if previous else "assigned"
    if agent is None:
        action = "ticket_unassigned"
    else:
        action = "ticket_reassigned" if previous else "ticket_assigned"
    record(
        action=action,
        entity_type="ticket",
        entity_id=ticket.id,
        ticket=ticket,
        actor=actor,
        actor_label=actor_label or (actor.name if actor else "routing-engine"),
        summary=(f"Ticket unassigned (was {previous.name}); back in triage" + (f": {reasons[0]}" if reasons else "")) if agent is None else
                f"Ticket {verb} to {agent.name}" + (f" (from {previous.name})" if previous else "") + f" [{method.lower()}]",
        metadata={
            "previous_agent": previous.name if previous else None,
            "new_agent": agent.name if agent else None,
            "method": method,
            "score": score,
            "reasons": reasons or [],
        },
        is_internal=True,
    )
    return ticket


def auto_assign(ticket: Ticket, actor: User | None = None) -> dict:
    rec = routing.recommend(ticket)
    best = rec["recommended"]
    if not best:
        record(
            action="routing_no_candidate",
            entity_type="ticket",
            entity_id=ticket.id,
            ticket=ticket,
            actor=actor,
            actor_label="routing-engine",
            summary="No eligible agent available; ticket left unassigned",
            metadata={"candidates": rec["candidates"]},
        )
        return rec
    agent = User.objects.get(pk=best["agent_id"])
    assign(ticket, agent, actor, method="AUTO", score=best["score"], reasons=best["reasons"], actor_label="routing-engine")
    return rec


def reassign(ticket, agent, actor, reason: str = ""):
    """Manual transfer. Conversation recipients are intentionally untouched."""
    t = assign(ticket, agent, actor, method="MANUAL", reasons=[reason] if reason else ["Manual reassignment"])
    return t


def unassign(ticket, actor, reason: str = ""):
    """Clear ownership: the ticket returns to the triage (unassigned) queue. Recipients are untouched."""
    if ticket.assigned_agent_id is None:
        raise BusinessRuleError("Ticket is already unassigned.", code="already_unassigned")
    return assign(ticket, None, actor, method="MANUAL", reasons=[reason] if reason else ["Returned to triage"])


# ---------------------------------------------------------------- escalation
def choose_manager(ticket) -> User | None:
    managers = (
        User.objects.filter(role=Role.ESCALATION_MANAGER, is_active=True)
        .exclude(availability="OFFLINE")
        .annotate(open_esc=Count("escalations_managed", filter=~Q(escalations_managed__status="RESOLVED")))
    )
    if not managers:
        return User.objects.filter(role=Role.LEAD, is_active=True).first()
    return sorted(managers, key=lambda m: (m.region != ticket.agency.region, m.open_esc, m.name))[0]


def escalation_recommendation(ticket) -> dict:
    ev = sla.evaluate_ticket(ticket)
    reason = None
    if ev.metrics.get("hours_to_checkin") is not None and ev.metrics["hours_to_checkin"] <= 24:
        reason = Escalation.Reason.UPCOMING_CHECKIN
    elif ev.metrics.get("hours_to_lcd") is not None and ev.metrics["hours_to_lcd"] <= 12:
        reason = Escalation.Reason.UPCOMING_LCD
    elif ev.sla_status == "BREACHED":
        reason = Escalation.Reason.SLA_BREACH
    else:
        repeat = Ticket.objects.filter(agency=ticket.agency, intent=ticket.intent, status__in=ACTIVE_STATUSES).exclude(pk=ticket.pk).count()
        if repeat >= 2:
            reason = Escalation.Reason.REPEATED_COMPLAINT
    manager = choose_manager(ticket)
    return {
        "recommended": ev.escalation_recommended,
        "reason": reason,
        "reason_label": Escalation.Reason(reason).label if reason else None,
        "explanation": ev.reasons,
        "travel_urgency": ev.travel_urgency,
        "sla_status": ev.sla_status,
        "manager": {"id": str(manager.id), "name": manager.name, "region": manager.region} if manager else None,
    }


@transaction.atomic
def escalate(ticket: Ticket, *, reason: str, details: str, actor: User, manager: User | None = None) -> Escalation:
    if actor.role not in (Role.AGENT, Role.ESCALATION_MANAGER, Role.LEAD):
        raise BusinessRuleError("You are not allowed to escalate tickets.", code="forbidden", http_status=403)
    if reason not in Escalation.Reason.values:
        raise BusinessRuleError("A valid escalation reason is required.", code="reason_required")
    ticket = Ticket.objects.select_for_update(of=("self",)).select_related("agency").get(pk=ticket.pk)
    if ticket.status == Status.ESCALATED or ticket.escalations.exclude(status=Escalation.State.RESOLVED).exists():
        raise BusinessRuleError("Ticket is already escalated.", code="already_escalated")
    validate_transition(ticket.status, Status.ESCALATED)
    manager = manager or choose_manager(ticket)
    if manager is None:
        raise BusinessRuleError("No escalation manager is available.", code="no_manager")
    if manager.role not in (Role.ESCALATION_MANAGER, Role.LEAD):
        raise BusinessRuleError("Escalations can only be assigned to an Escalation Manager or Lead.", code="invalid_manager")
    previous_owner = ticket.assigned_agent
    old_status = ticket.status
    now = timezone.now()
    esc = Escalation.objects.create(
        ticket=ticket,
        reason=reason,
        details=details,
        escalated_by=actor,
        previous_owner=previous_owner,
        assigned_manager=manager,
        created_at=now,
    )
    ticket.status = Status.ESCALATED
    ticket.assigned_agent = manager
    if not ticket.first_response_at:
        ticket.first_response_at = now
    ticket.save()
    AssignmentHistory.objects.create(
        ticket=ticket, previous_agent=previous_owner, new_agent=manager, assigned_by=actor,
        method="ESCALATION", routing_reason=[f"Escalated: {Escalation.Reason(reason).label}"], assigned_at=now,
    )
    record(
        action="escalation_triggered",
        entity_type="ticket",
        entity_id=ticket.id,
        ticket=ticket,
        actor=actor,
        summary=f"Escalated to {manager.name} — {Escalation.Reason(reason).label}" + (f": {details}" if details else ""),
        metadata={
            "escalation_id": str(esc.id),
            "reason": reason,
            "from_status": old_status,
            "previous_owner": previous_owner.name if previous_owner else None,
            "manager": manager.name,
        },
        is_internal=False,
    )
    sla.recalculate(ticket)
    return esc


@transaction.atomic
def acknowledge_escalation(esc: Escalation, actor: User) -> Escalation:
    if esc.status != Escalation.State.OPEN:
        raise BusinessRuleError("Only open escalations can be acknowledged.", code="invalid_escalation_state")
    esc.status = Escalation.State.IN_REVIEW
    esc.save()
    record(action="escalation_acknowledged", entity_type="ticket", entity_id=esc.ticket_id, ticket=esc.ticket,
           actor=actor, summary=f"{actor.name} is reviewing the escalation", metadata={"escalation_id": str(esc.id)})
    return esc


@transaction.atomic
def resolve_escalation(esc: Escalation, actor: User, *, notes: str, resolve_ticket_too: bool = False, return_to_previous_owner: bool = False) -> Escalation:
    if esc.status == Escalation.State.RESOLVED:
        raise BusinessRuleError("Escalation already resolved.", code="invalid_escalation_state")
    if not notes.strip():
        raise BusinessRuleError("Resolution notes are required.", code="resolution_required")
    esc.status = Escalation.State.RESOLVED
    esc.resolution_notes = notes
    esc.resolved_at = timezone.now()
    esc.save()
    record(action="escalation_resolved", entity_type="ticket", entity_id=esc.ticket_id, ticket=esc.ticket,
           actor=actor, summary=f"Escalation resolved: {notes}", metadata={"escalation_id": str(esc.id)}, is_internal=False)
    ticket = Ticket.objects.get(pk=esc.ticket_id)
    if resolve_ticket_too and ticket.is_active:
        transition(ticket, Status.RESOLVED, actor, note=notes)
    elif ticket.status == Status.ESCALATED:
        transition(ticket, Status.OPEN, actor, note="De-escalated")
        if return_to_previous_owner and esc.previous_owner:
            assign(ticket, esc.previous_owner, actor, method="MANUAL", reasons=["Returned to previous owner after escalation"])
    return esc


# ---------------------------------------------------------------- notes / first response
@transaction.atomic
def add_note(ticket: Ticket, actor: User, content: str, visibility: str) -> TicketNote:
    if actor.role == Role.AGENCY:
        visibility = TicketNote.Visibility.EXTERNAL_MESSAGE
    if not content.strip():
        raise BusinessRuleError("Note content is required.", code="content_required")
    note = TicketNote.objects.create(ticket=ticket, author=actor, content=content, visibility=visibility)
    internal = visibility == TicketNote.Visibility.INTERNAL_NOTE
    if actor.role != Role.AGENCY and not internal and not ticket.first_response_at:
        ticket.first_response_at = note.created_at
        ticket.save(update_fields=["first_response_at", "updated_at"])
        sla.recalculate(ticket)
    from agents.themes import record_themes

    record_themes(ticket, content, "NOTE")
    record(
        action="internal_note" if internal else "external_message",
        entity_type="ticket",
        entity_id=ticket.id,
        ticket=ticket,
        actor=actor,
        summary=content[:280],
        metadata={"note_id": str(note.id), "visibility": visibility},
        is_internal=internal,
    )
    return note


# ---------------------------------------------------------------- relationships
def sync_auto_links(ticket: Ticket) -> int:
    """Create SAME_TBOH links (never merges tickets)."""
    created = 0
    others = Ticket.objects.filter(tboh=ticket.tboh).exclude(pk=ticket.pk)
    for other in others:
        a, b = sorted([ticket, other], key=lambda t: t.created_at)
        _, was_created = TicketRelationship.objects.get_or_create(
            source_ticket=b, target_ticket=a, relationship_type=TicketRelationship.Type.SAME_TBOH,
            defaults={"confidence": 1.0, "note": f"Both tickets reference {ticket.tboh}"},
        )
        created += int(was_created)
    return created


@transaction.atomic
def link_tickets(source: Ticket, target: Ticket, actor: User, note: str = "", relationship_type: str = "MANUAL") -> TicketRelationship:
    if source.pk == target.pk:
        raise BusinessRuleError("A ticket cannot be linked to itself.", code="self_link")
    if TicketRelationship.objects.filter(
        Q(source_ticket=source, target_ticket=target) | Q(source_ticket=target, target_ticket=source),
        relationship_type=relationship_type,
    ).exists():
        raise BusinessRuleError("These tickets are already linked.", code="duplicate_link")
    rel = TicketRelationship.objects.create(
        source_ticket=source, target_ticket=target, relationship_type=relationship_type,
        confidence=1.0, note=note, created_by=actor,
    )
    for t, other in ((source, target), (target, source)):
        record(action="ticket_linked", entity_type="ticket", entity_id=t.id, ticket=t, actor=actor,
               summary=f"Linked to {other.ticket_number}" + (f": {note}" if note else ""),
               metadata={"other": other.ticket_number, "type": relationship_type})
    return rel


def related_tickets(ticket: Ticket, user=None, limit: int = 15) -> list[dict]:
    """Stored links + deterministic suggestions, each with a relationship reason."""
    items: dict[str, dict] = {}

    def add(t: Ticket, reason_code: str, reason: str, confidence: float, stored: bool):
        if t.pk == ticket.pk:
            return
        if user is not None and user.role == Role.AGENCY and t.agency_id != user.agency_id:
            return
        key = str(t.pk)
        if key in items:
            items[key]["reasons"].append(reason)
            items[key]["confidence"] = max(items[key]["confidence"], confidence)
            return
        items[key] = {
            "id": key,
            "ticket_number": t.ticket_number,
            "title": t.title,
            "status": t.status,
            "intent": t.intent,
            "priority": t.priority,
            "tboh": t.tboh,
            "created_at": t.created_at.isoformat(),
            "agency_name": t.agency.name,
            "relationship_type": reason_code,
            "reasons": [reason],
            "confidence": confidence,
            "stored": stored,
        }

    links = TicketRelationship.objects.filter(Q(source_ticket=ticket) | Q(target_ticket=ticket)).select_related(
        "source_ticket__agency", "target_ticket__agency"
    )
    for l in links:
        other = l.target_ticket if l.source_ticket_id == ticket.pk else l.source_ticket
        label = TicketRelationship.Type(l.relationship_type).label
        add(other, l.relationship_type, f"{label}" + (f" — {l.note}" if l.note else ""), l.confidence, True)

    since = ticket.created_at - timedelta(days=60)
    similar = Ticket.objects.filter(agency=ticket.agency, intent=ticket.intent, created_at__gte=since).exclude(pk=ticket.pk).select_related("agency")[:8]
    for t in similar:
        add(t, "SIMILAR_INTENT", f"Same agency and intent ({ticket.intent.replace('_', ' ').lower()})", 0.7, False)
    if ticket.supplier_id:
        sup = Ticket.objects.filter(supplier_id=ticket.supplier_id, intent=ticket.intent, created_at__gte=since).exclude(pk=ticket.pk).select_related("agency")[:6]
        for t in sup:
            add(t, "SAME_SUPPLIER_ISSUE", f"Same supplier and intent ({ticket.supplier.name})", 0.55, False)
    order = {"SAME_TBOH": 0, "MANUAL": 1, "SIMILAR_INTENT": 2, "SAME_SUPPLIER_ISSUE": 3, "SAME_AGENCY": 4}
    return sorted(items.values(), key=lambda i: (order.get(i["relationship_type"], 9), i["created_at"]))[:limit]
