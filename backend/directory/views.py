from collections import Counter
from datetime import timedelta

from django.db.models.functions import TruncDate
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Max, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import IsLead, IsStaffRole
from analytics.metrics import sla_compliance
from audit.models import ActivityLog
from audit.services import record
from config.exceptions import BusinessRuleError
from conversations.models import Conversation
from tickets.models import ACTIVE_STATUSES, Escalation, Ticket, TicketRelationship
from tickets.serializers import EscalationSerializer, TicketListSerializer

from .config_service import DEFAULTS, all_settings, set_setting
from .models import Agency, Supplier
from .serializers import AgencySerializer, SupplierSerializer


def agency_qs():
    return Agency.objects.annotate(
        total_tickets=Count("tickets", distinct=True),
        open_tickets=Count("tickets", filter=Q(tickets__status__in=ACTIVE_STATUSES), distinct=True),
        last_activity=Max("tickets__updated_at"),
    )


def _avg_res(qs):
    a = qs.filter(resolved_at__isnull=False).annotate(d=ExpressionWrapper(F("resolved_at") - F("created_at"), output_field=DurationField())).aggregate(a=Avg("d"))["a"]
    return round(a.total_seconds() / 3600, 1) if a else None


def check_agency_access(user, agency_id):
    if user.role == Role.AGENCY and str(user.agency_id) != str(agency_id):
        raise BusinessRuleError("Not found.", code="not_found", http_status=404)


class AgencyListCreateView(APIView):
    def get(self, request):
        qs = agency_qs()
        if request.user.role == Role.AGENCY:
            qs = qs.filter(pk=request.user.agency_id)
        if s := request.query_params.get("search"):
            qs = qs.filter(Q(name__icontains=s) | Q(agency_code__icontains=s) | Q(country__icontains=s))
        if r := request.query_params.get("region"):
            qs = qs.filter(region=r)
        data = AgencySerializer(qs, many=True).data
        for row in data:
            row["avg_resolution_hours"] = _avg_res(Ticket.objects.filter(agency_id=row["id"]))
        return Response(data)

    def post(self, request):
        if request.user.role != Role.LEAD:
            raise BusinessRuleError("Only the Operations Lead can create agencies.", code="forbidden", http_status=403)
        ser = AgencySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        a = ser.save()
        record(action="agency_created", entity_type="agency", entity_id=a.id, actor=request.user, summary=f"Agency {a.name} created")
        return Response(AgencySerializer(a).data, status=201)


class AgencyDetailView(APIView):
    def get(self, request, pk):
        check_agency_access(request.user, pk)
        a = get_object_or_404(agency_qs(), pk=pk)
        data = AgencySerializer(a).data
        t = Ticket.objects.filter(agency=a)
        data["avg_resolution_hours"] = _avg_res(t)
        data["sla_compliance"] = sla_compliance(t)
        data["escalations"] = Escalation.objects.filter(ticket__agency=a).count()
        data["breached_open"] = t.filter(status__in=ACTIVE_STATUSES, sla__sla_status="BREACHED").count()
        return Response(data)


class AgencyTicketsView(APIView):
    def get(self, request, pk):
        check_agency_access(request.user, pk)
        qs = Ticket.objects.filter(agency_id=pk).select_related("agency", "supplier", "assigned_agent", "sla").order_by("-created_at")
        return Response(TicketListSerializer(qs[:200], many=True).data)


class AgencyHistoryView(APIView):
    def get(self, request, pk):
        check_agency_access(request.user, pk)
        logs = ActivityLog.objects.filter(ticket__agency_id=pk).select_related("ticket")
        if request.user.role == Role.AGENCY:
            logs = logs.filter(is_internal=False)
        convs = Conversation.objects.filter(ticket__agency_id=pk)
        if request.user.role == Role.AGENCY:
            convs = convs.filter(conversation_type="AGENCY")
        resolved = Ticket.objects.filter(agency_id=pk, status__in=["RESOLVED", "CLOSED"]).exclude(resolution_summary="").order_by("-resolved_at")[:10]
        return Response({
            "activity": [{"id": str(l.id), "action": l.action, "summary": l.summary, "actor": l.actor_label, "timestamp": l.timestamp,
                          "ticket_number": l.ticket.ticket_number if l.ticket else None, "ticket_id": str(l.ticket_id) if l.ticket_id else None} for l in logs[:60]],
            "conversations": [{"id": str(c.id), "subject": c.subject, "type": c.conversation_type, "status": c.status, "created_at": c.created_at,
                               "ticket_number": c.ticket.ticket_number if c.ticket else None, "message_count": c.messages.count()} for c in convs.select_related("ticket")[:30]],
            "escalations": EscalationSerializer(Escalation.objects.filter(ticket__agency_id=pk).select_related("ticket__agency", "ticket__sla", "assigned_manager", "escalated_by")[:20], many=True).data if request.user.role != Role.AGENCY else [],
            "resolutions": [{"ticket_number": t.ticket_number, "ticket_id": str(t.id), "title": t.title, "resolution_summary": t.resolution_summary, "resolved_at": t.resolved_at} for t in resolved],
        })


class AgencyIntelligenceView(APIView):
    """Agency memory: frequent issues, recurring suppliers, response time, repeat complaints, relationship graph."""

    def get(self, request, pk):
        check_agency_access(request.user, pk)
        a = get_object_or_404(Agency, pk=pk)
        t = Ticket.objects.filter(agency=a).select_related("supplier")
        now = timezone.now()
        intents = list(t.values("intent").annotate(count=Count("id"), open=Count("id", filter=Q(status__in=ACTIVE_STATUSES))).order_by("-count"))
        suppliers = list(t.filter(supplier__isnull=False).values("supplier_id", "supplier__name").annotate(count=Count("id"), open=Count("id", filter=Q(status__in=ACTIVE_STATUSES))).order_by("-count"))
        resp = t.filter(first_response_at__isnull=False).annotate(d=ExpressionWrapper(F("first_response_at") - F("created_at"), output_field=DurationField())).aggregate(a=Avg("d"))["a"]
        c = Counter(t.filter(created_at__gte=now - timedelta(days=30)).values_list("intent", flat=True))
        repeats = {k: v for k, v in c.items() if v >= 3}
        monthly = list(t.filter(created_at__gte=now - timedelta(days=60)).annotate(d=TruncDate("created_at")).values("d").annotate(c=Count("id")).order_by("d"))
        # Relationship graph: Agency → TBOH → Tickets → Suppliers → Conversations
        nodes, edges = [{"id": f"agency:{a.id}", "type": "agency", "label": a.name}], []
        tbohs = {}
        for tk in t.order_by("-created_at")[:24]:
            tb = f"tboh:{tk.tboh}"
            if tb not in tbohs:
                tbohs[tb] = True
                nodes.append({"id": tb, "type": "tboh", "label": tk.tboh})
                edges.append({"source": f"agency:{a.id}", "target": tb})
            nodes.append({"id": f"ticket:{tk.id}", "type": "ticket", "label": tk.ticket_number, "status": tk.status, "intent": tk.intent, "title": tk.title, "ref": str(tk.id)})
            edges.append({"source": tb, "target": f"ticket:{tk.id}"})
            if tk.supplier_id:
                sid = f"supplier:{tk.supplier_id}"
                if not any(n["id"] == sid for n in nodes):
                    nodes.append({"id": sid, "type": "supplier", "label": tk.supplier.name})
                edges.append({"source": f"ticket:{tk.id}", "target": sid})
        convs = Conversation.objects.filter(ticket__agency=a).select_related("ticket")
        if request.user.role == Role.AGENCY:
            convs = convs.filter(conversation_type="AGENCY")
        for cv in convs[:30]:
            if any(n["id"] == f"ticket:{cv.ticket_id}" for n in nodes):
                nodes.append({"id": f"conv:{cv.id}", "type": "conversation", "label": cv.subject[:40], "conv_type": cv.conversation_type, "ref": str(cv.id)})
                edges.append({"source": f"ticket:{cv.ticket_id}", "target": f"conv:{cv.id}"})
        links = TicketRelationship.objects.filter(source_ticket__agency=a, relationship_type="MANUAL")
        for l in links:
            edges.append({"source": f"ticket:{l.source_ticket_id}", "target": f"ticket:{l.target_ticket_id}", "kind": "link"})
        top_intent = intents[0] if intents else None
        top_sup = suppliers[0] if suppliers else None
        summary_bits = [f"{a.name} has {t.count()} tickets on record ({t.filter(status__in=ACTIVE_STATUSES).count()} open)."]
        if top_intent:
            summary_bits.append(f"Most frequent issue: {top_intent['intent'].replace('_', ' ').lower()} ({top_intent['count']}).")
        if top_sup:
            summary_bits.append(f"Most frequent supplier: {top_sup['supplier__name']} ({top_sup['count']} tickets, {top_sup['open']} open).")
        if repeats:
            summary_bits.append("Repeat complaints in last 30 days: " + ", ".join(f"{k.replace('_', ' ').lower()} ×{v}" for k, v in repeats.items()) + ".")
        return Response({
            "summary": " ".join(summary_bits),
            "frequent_issues": intents,
            "recurring_suppliers": [{"id": str(s["supplier_id"]), "name": s["supplier__name"], "count": s["count"], "open": s["open"]} for s in suppliers],
            "avg_first_response_minutes": round(resp.total_seconds() / 60) if resp else None,
            "repeat_complaints": repeats,
            "repeat_complaint_frequency": round(sum(v - 1 for v in repeats.values()) / max(1, sum(c.values())), 2),
            "volume": [{"date": str(m["d"]), "count": m["c"]} for m in monthly],
            "graph": {"nodes": nodes, "edges": edges},
        })


class SupplierListView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        return Response(SupplierSerializer(Supplier.objects.prefetch_related("contacts"), many=True).data)


class SettingsView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        from django.conf import settings as dj

        return Response({
            "settings": all_settings(),
            "defaults": DEFAULTS,
            "ai": {"provider": "openai-compatible" if dj.LLM_API_KEY else "local-rules (no LLM_API_KEY configured)",
                   "model": dj.LLM_MODEL if dj.LLM_API_KEY else "keyword-v1 / template-v1", "configured": bool(dj.LLM_API_KEY)},
            "gateway": {"supplier_messaging": "mock (simulated delivery)", "real": False},
            "email": {"backend": "smtp" if dj.EMAIL_HOST else "simulated (no EMAIL_HOST configured)", "real": bool(dj.EMAIL_HOST),
                      "handoff_default": dj.HANDOFF_EMAIL},
        })

    def put(self, request):
        if request.user.role != Role.LEAD:
            raise BusinessRuleError("Only the Operations Lead can change settings.", code="forbidden", http_status=403)
        key = request.data.get("key")
        value = request.data.get("value")
        if key not in DEFAULTS or not isinstance(value, dict):
            raise BusinessRuleError("Unknown setting or invalid value.", code="invalid_setting")
        new = set_setting(key, value)
        record(action="settings_changed", entity_type="setting", entity_id="00000000-0000-0000-0000-000000000000", actor=request.user,
               summary=f"Setting '{key}' updated", metadata={"key": key, "value": value})
        if key in ("sla_policy", "urgency_thresholds", "regional_calendar"):
            from tickets.tasks import recalculate_all_sla

            recalculate_all_sla.apply()
        return Response({"key": key, "value": new})
