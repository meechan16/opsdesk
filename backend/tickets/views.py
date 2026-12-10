from django.db.models import Case, IntegerField, Q, Value, When
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role, User
from accounts.permissions import IsManagerRole, IsStaffRole
from audit.models import ActivityLog
from config.exceptions import BusinessRuleError
from config.pagination import StandardPagination

from . import routing, semantic, services, sla
from .models import ACTIVE_STATUSES, AssignmentHistory, Escalation, Ticket, TicketNote
from .serializers import (
    AssignmentSerializer,
    EscalationSerializer,
    NoteSerializer,
    SLASerializer,
    TicketCreateSerializer,
    TicketDetailSerializer,
    TicketListSerializer,
    TicketUpdateSerializer,
)

PRIORITY_ORDER = Case(
    When(priority="CRITICAL", then=Value(4)), When(priority="HIGH", then=Value(3)),
    When(priority="MEDIUM", then=Value(2)), default=Value(1), output_field=IntegerField(),
)


def get_ticket(user, pk) -> Ticket:
    qs = services.visible_tickets(user)
    t = qs.filter(Q(pk=pk) if _is_uuid(pk) else Q(ticket_number__iexact=pk)).first()
    if not t:
        raise BusinessRuleError("Not found.", code="not_found", http_status=404)
    return t


def _is_uuid(v) -> bool:
    import uuid

    try:
        uuid.UUID(str(v))
        return True
    except ValueError:
        return False


def _csv(v):
    return [x for x in (v or "").split(",") if x]


def filter_tickets(qs, params, user, skip_search=False):
    if (s := params.get("search")) and not skip_search:
        qs = qs.filter(Q(ticket_number__icontains=s) | Q(title__icontains=s) | Q(tboh__icontains=s) | Q(agency__name__icontains=s) | Q(description__icontains=s))
    if v := _csv(params.get("status")):
        qs = qs.filter(status__in=v)
    elif params.get("active") == "true":
        qs = qs.filter(status__in=ACTIVE_STATUSES)
    if v := _csv(params.get("priority")):
        qs = qs.filter(priority__in=v)
    if v := _csv(params.get("intent")):
        qs = qs.filter(intent__in=v)
    if v := _csv(params.get("category")):
        qs = qs.filter(category__in=v)
    if v := params.get("agency"):
        qs = qs.filter(agency_id=v)
    if v := params.get("supplier"):
        qs = qs.filter(supplier_id=v)
    if v := params.get("tboh"):
        qs = qs.filter(tboh__iexact=v)
    if v := _csv(params.get("region")):
        qs = qs.filter(agency__region__in=v)
    # Archival: archived tickets leave live queues unless explicitly requested.
    arch = params.get("archived")
    if arch in ("true", "only"):
        qs = qs.filter(archived_at__isnull=False)
    elif arch != "all" and not params.get("tboh"):
        qs = qs.filter(archived_at__isnull=True)
    if v := params.get("assigned"):
        if v == "unassigned":
            qs = qs.filter(assigned_agent__isnull=True)
        elif v == "me":
            qs = qs.filter(assigned_agent=user)
        else:
            qs = qs.filter(assigned_agent_id=v)
    if v := _csv(params.get("sla")):
        qs = qs.filter(sla__sla_status__in=v)
    if v := params.get("urgency"):
        qs = qs.filter(sla__travel_urgency__in=_csv(v))
    if params.get("needs_review") == "true":
        qs = qs.filter(classification_status="NEEDS_REVIEW")
    ordering = params.get("ordering", "-created_at")
    mapping = {
        "created_at": ["created_at"], "-created_at": ["-created_at"],
        "priority": ["prio", "-created_at"], "-priority": ["-prio", "-created_at"],
        "checkin_date": ["checkin_date"], "-checkin_date": ["-checkin_date"],
        "risk": ["sla__risk_score"], "-risk": ["-sla__risk_score", "-prio"],
        "updated_at": ["updated_at"], "-updated_at": ["-updated_at"],
        "ticket_number": ["ticket_number"], "-ticket_number": ["-ticket_number"],
    }
    qs = qs.annotate(prio=PRIORITY_ORDER).order_by(*mapping.get(ordering, ["-created_at"]))
    return qs


class TicketListCreateView(APIView):
    def get(self, request):
        params = request.query_params
        if params.get("mode") == "smart" and (params.get("search") or "").strip():
            return self._smart(request)
        qs = filter_tickets(services.visible_tickets(request.user), params, request.user)
        p = StandardPagination()
        page = p.paginate_queryset(qs, request)
        return p.get_paginated_response(TicketListSerializer(page, many=True).data)

    def _smart(self, request):
        """Natural-language, multilingual ranking (see tickets/semantic.py)."""
        params = request.query_params
        query = params["search"].strip()[:300]
        base = filter_tickets(services.visible_tickets(request.user), params, request.user, skip_search=True)
        tickets = list(base)
        hits, parsed = semantic.rank(tickets, query, include_internal=request.user.role != Role.AGENCY)
        by_id = {str(t.pk): t for t in tickets}
        meta = parsed.as_dict()
        if hits:
            ordered = [by_id[h.ticket_id] for h in hits]
            extra = {h.ticket_id: h for h in hits}
        else:  # nothing understood: fall back to plain keyword matching
            ordered = list(filter_tickets(services.visible_tickets(request.user), params, request.user))
            extra = {}
            meta["fallback"] = "keyword"
        p = StandardPagination()
        page = p.paginate_queryset(ordered, request)
        data = TicketListSerializer(page, many=True).data
        for row in data:
            if h := extra.get(str(row["id"])):
                row["relevance"] = h.score
                row["match_reasons"] = h.reasons
        resp = p.get_paginated_response(data)
        resp.data["search"] = meta
        return resp

    def post(self, request):
        ser = TicketCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        auto = data.pop("auto_classify", False)
        if request.user.role == Role.AGENCY:
            data["agency"] = request.user.agency
        elif not data.get("agency"):
            raise BusinessRuleError("Agency is required.", code="agency_required")
        classify_fields = [f for f in ("category", "intent", "priority") if auto or not data.get(f)]
        defaults = {"category": "ACCOUNT", "intent": "GENERAL_INQUIRY", "priority": "MEDIUM"}
        for f in ("category", "intent", "priority"):
            if not data.get(f):
                data[f] = defaults[f]
        if classify_fields:
            data["classification_status"] = "NEEDS_REVIEW"
        t = services.create_ticket(data=data, actor=request.user, classify_fields=classify_fields or None)
        t = get_ticket(request.user, t.pk)
        return Response(TicketDetailSerializer(t).data, status=status.HTTP_201_CREATED)


class TicketDetailView(APIView):
    def get(self, request, pk):
        return Response(TicketDetailSerializer(get_ticket(request.user, pk)).data)

    def patch(self, request, pk):
        t = get_ticket(request.user, pk)
        ser = TicketUpdateSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        changes = dict(ser.validated_data)
        if request.user.role == Role.AGENCY:
            allowed = {"description", "checkin_date", "lcd"}
            if set(changes) - allowed:
                raise BusinessRuleError("Agency users can only update description and travel dates.", code="forbidden", http_status=403)
        services.update_ticket(t, changes, request.user)
        return Response(TicketDetailSerializer(get_ticket(request.user, pk)).data)


class AssignView(APIView):
    permission_classes = [IsStaffRole]
    mode = "assign"

    def post(self, request, pk):
        t = get_ticket(request.user, pk)
        agent_id = request.data.get("agent_id")
        if self.mode == "assign" and not agent_id:
            rec = services.auto_assign(t, actor=request.user)
            if not rec["recommended"]:
                raise BusinessRuleError(rec["explanation"], code="no_eligible_agent", http_status=409)
        else:
            agent = get_object_or_404(User, pk=agent_id)
            if self.mode == "reassign" and t.assigned_agent_id is None:
                services.assign(t, agent, request.user, method="MANUAL", reasons=[request.data.get("reason") or "Manual assignment"])
            else:
                services.reassign(t, agent, request.user, reason=request.data.get("reason", ""))
        return Response(TicketDetailSerializer(get_ticket(request.user, pk)).data)


class ResolveView(APIView):
    permission_classes = [IsStaffRole]

    def post(self, request, pk):
        t = get_ticket(request.user, pk)
        services.resolve_ticket(t, request.user, request.data.get("resolution_summary", ""))
        return Response(TicketDetailSerializer(get_ticket(request.user, pk)).data)


class CloseView(APIView):
    def post(self, request, pk):
        t = get_ticket(request.user, pk)
        services.close_ticket(t, request.user)
        return Response(TicketDetailSerializer(get_ticket(request.user, pk)).data)


class RelatedView(APIView):
    def get(self, request, pk):
        t = get_ticket(request.user, pk)
        return Response(services.related_tickets(t, user=request.user))


class LinkView(APIView):
    permission_classes = [IsStaffRole]

    def post(self, request, pk):
        t = get_ticket(request.user, pk)
        target = get_ticket(request.user, request.data.get("target") or request.data.get("target_ticket") or "")
        services.link_tickets(t, target, request.user, note=request.data.get("note", ""))
        return Response(services.related_tickets(t, user=request.user), status=201)


INTERNAL_NOTE_ACTIONS = {"internal_note", "external_message"}


class TimelineView(APIView):
    def get(self, request, pk):
        t = get_ticket(request.user, pk)
        logs = ActivityLog.objects.filter(ticket=t).exclude(action__in=INTERNAL_NOTE_ACTIONS).select_related("actor")
        notes = t.notes.select_related("author")
        if request.user.role == Role.AGENCY:
            logs = logs.filter(is_internal=False)
            notes = notes.filter(visibility=TicketNote.Visibility.EXTERNAL_MESSAGE)
        items = [
            {"id": str(l.id), "kind": "event", "action": l.action, "summary": l.summary, "actor": l.actor_label,
             "actor_role": l.actor.role if l.actor else None, "metadata": l.metadata, "is_internal": l.is_internal,
             "timestamp": l.timestamp.isoformat()}
            for l in logs
        ] + [
            {"id": str(n.id), "kind": "note", "action": "internal_note" if n.visibility == "INTERNAL_NOTE" else "external_message",
             "summary": n.content, "actor": n.author.name if n.author else "unknown", "actor_role": n.author.role if n.author else None,
             "metadata": {"visibility": n.visibility}, "is_internal": n.visibility == "INTERNAL_NOTE", "timestamp": n.created_at.isoformat()}
            for n in notes
        ]
        items.sort(key=lambda i: i["timestamp"])
        return Response(items)


class NotesView(APIView):
    def post(self, request, pk):
        t = get_ticket(request.user, pk)
        note = services.add_note(t, request.user, request.data.get("content", ""), request.data.get("visibility", "INTERNAL_NOTE"))
        return Response(NoteSerializer(note).data, status=201)


class AssignmentsView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request, pk):
        t = get_ticket(request.user, pk)
        return Response(AssignmentSerializer(t.assignments.select_related("previous_agent", "new_agent", "assigned_by"), many=True).data)


class TicketIntelligenceView(APIView):
    """Right-hand intelligence panel: summary, next actions, routing, SLA explanation."""

    permission_classes = [IsStaffRole]

    def get(self, request, pk):
        from agents import orchestrator, routing_agent

        t = get_ticket(request.user, pk)
        analysis = orchestrator.analyze_ticket(t)
        routing_result = routing_agent.recommend(t)
        ev = sla.evaluate_ticket(t)
        last_assignment = t.assignments.select_related("new_agent").first()
        from agents.models import AIExecution

        last_cls = AIExecution.objects.filter(agent_name="classifier", input_reference__ticket_id=str(t.id)).first()
        return Response({
            **analysis,
            "routing": routing_result,
            "last_assignment": AssignmentSerializer(last_assignment).data if last_assignment else None,
            "sla_explanation": {"status": ev.sla_status, "urgency": ev.travel_urgency, "risk_score": ev.risk_score, "reasons": ev.reasons,
                                "metrics": ev.metrics, "response_deadline": ev.response_deadline, "resolution_deadline": ev.resolution_deadline},
            "classification": last_cls.output if last_cls else None,
            "classification_provider": last_cls.provider if last_cls else None,
        })


class ReclassifyView(APIView):
    permission_classes = [IsStaffRole]

    def post(self, request, pk):
        from agents.orchestrator import classify_ticket

        t = get_ticket(request.user, pk)
        result = classify_ticket(t, force=True)
        return Response({"classification": result, "ticket": TicketDetailSerializer(get_ticket(request.user, pk)).data})


# ------------------------------------------------------------------ routing
class RoutingRecommendView(APIView):
    permission_classes = [IsStaffRole]

    def post(self, request):
        from agents import routing_agent

        t = get_ticket(request.user, request.data.get("ticket_id", ""))
        return Response(routing_agent.recommend(t))


class RoutingAssignView(APIView):
    permission_classes = [IsStaffRole]

    def post(self, request):
        t = get_ticket(request.user, request.data.get("ticket_id", ""))
        if request.data.get("agent_id"):
            services.reassign(t, get_object_or_404(User, pk=request.data["agent_id"]), request.user, reason=request.data.get("reason", ""))
        else:
            rec = services.auto_assign(t, actor=request.user)
            if not rec["recommended"]:
                raise BusinessRuleError(rec["explanation"], code="no_eligible_agent", http_status=409)
        return Response(TicketDetailSerializer(get_ticket(request.user, t.pk)).data)


class RoutingAgentsView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        from directory.config_service import get_setting

        return Response({"agents": [c.__dict__ for c in routing.load_candidates()], "weights": get_setting("routing_weights")})


class RoutingHistoryView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        qs = AssignmentHistory.objects.select_related("ticket", "previous_agent", "new_agent", "assigned_by")[:100]
        return Response([{**AssignmentSerializer(a).data, "ticket_number": a.ticket.ticket_number, "ticket_id": str(a.ticket_id)} for a in qs])


# ------------------------------------------------------------------ SLA
class SLAOverviewView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        now = timezone.now()
        active = Ticket.objects.filter(status__in=ACTIVE_STATUSES)
        from analytics.metrics import sla_compliance

        counts = {s: active.filter(sla__sla_status=s).count() for s in ["ON_TRACK", "AT_RISK", "BREACHED", "PAUSED"]}
        upcoming_checkins = active.filter(checkin_date__gte=now, checkin_date__lte=now + timezone.timedelta(hours=72)).select_related("agency", "sla", "assigned_agent", "supplier").order_by("checkin_date")[:25]
        upcoming_lcd = active.filter(lcd__gte=now, lcd__lte=now + timezone.timedelta(hours=72)).select_related("agency", "sla", "assigned_agent", "supplier").order_by("lcd")[:25]
        urgency = {u: active.filter(sla__travel_urgency=u).count() for u in ["CRITICAL", "HIGH", "MEDIUM", "NORMAL"]}
        last30 = Ticket.objects.filter(created_at__gte=now - timezone.timedelta(days=30))
        return Response({
            "counts": counts,
            "urgency": urgency,
            "compliance_30d": sla_compliance(last30),
            "escalation_recommended": active.filter(sla__escalation_recommended=True).count(),
            "upcoming_checkins": TicketListSerializer(upcoming_checkins, many=True).data,
            "upcoming_lcd": TicketListSerializer(upcoming_lcd, many=True).data,
        })


class SLAListView(APIView):
    permission_classes = [IsStaffRole]
    sla_state = "AT_RISK"

    def get(self, request):
        qs = Ticket.objects.filter(status__in=ACTIVE_STATUSES, sla__sla_status=self.sla_state).select_related("agency", "sla", "assigned_agent", "supplier").order_by("-sla__risk_score", "checkin_date")
        return Response(TicketListSerializer(qs[:100], many=True).data)


class SLATicketView(APIView):
    def get(self, request, pk):
        t = get_ticket(request.user, pk)
        ev = sla.evaluate_ticket(t)
        rec = sla.recalculate(t)
        data = SLASerializer(rec).data
        data["metrics"] = ev.metrics
        if request.user.role != Role.AGENCY:
            data["escalation"] = services.escalation_recommendation(t)
        return Response(data)


class SLARecalculateView(APIView):
    permission_classes = [IsStaffRole]

    def post(self, request):
        from .tasks import recalculate_all_sla

        if tid := request.data.get("ticket_id"):
            rec = sla.recalculate(get_ticket(request.user, tid))
            return Response(SLASerializer(rec).data)
        n = recalculate_all_sla.apply().get() if True else 0
        return Response({"recalculated": n})


# ------------------------------------------------------------------ escalations
class EscalationListCreateView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        qs = Escalation.objects.select_related("ticket__agency", "ticket__sla", "ticket__assigned_agent", "escalated_by", "assigned_manager", "previous_owner")
        if v := request.query_params.get("status"):
            qs = qs.filter(status__in=_csv(v))
        if request.query_params.get("mine") == "true":
            qs = qs.filter(assigned_manager=request.user)
        p = StandardPagination()
        page = p.paginate_queryset(qs, request)
        return p.get_paginated_response(EscalationSerializer(page, many=True).data)

    def post(self, request):
        t = get_ticket(request.user, request.data.get("ticket_id", ""))
        manager = None
        if mid := request.data.get("manager_id"):
            manager = get_object_or_404(User, pk=mid)
        esc = services.escalate(t, reason=request.data.get("reason", ""), details=request.data.get("details", ""), actor=request.user, manager=manager)
        return Response(EscalationSerializer(esc).data, status=201)


class EscalationDetailView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request, pk):
        return Response(EscalationSerializer(get_object_or_404(Escalation, pk=pk)).data)


class EscalationAckView(APIView):
    permission_classes = [IsManagerRole]

    def post(self, request, pk):
        esc = services.acknowledge_escalation(get_object_or_404(Escalation, pk=pk), request.user)
        return Response(EscalationSerializer(esc).data)


class EscalationResolveView(APIView):
    permission_classes = [IsManagerRole]

    def post(self, request, pk):
        esc = get_object_or_404(Escalation, pk=pk)
        esc = services.resolve_escalation(
            esc, request.user, notes=request.data.get("resolution_notes", ""),
            resolve_ticket_too=bool(request.data.get("resolve_ticket")),
            return_to_previous_owner=bool(request.data.get("return_to_previous_owner")),
        )
        esc.refresh_from_db()
        return Response(EscalationSerializer(esc).data)


class EscalationRecommendationView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request, pk):
        return Response(services.escalation_recommendation(get_ticket(request.user, pk)))
