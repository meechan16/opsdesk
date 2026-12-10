from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role, User
from accounts.permissions import IsManagerRole, IsStaffRole
from agents.insights_agent import generate_findings
from audit.models import ActivityLog
from tickets.models import ACTIVE_STATUSES, Ticket
from tickets.serializers import TicketListSerializer

from . import metrics
from .cache import cached

DASHBOARD_ACTIONS = ["ticket_created", "ticket_assigned", "ticket_reassigned", "priority_changed", "conversation_created",
                     "escalation_triggered", "ticket_resolved", "escalation_resolved", "status_changed", "message_sent"]


def _limited_scope(request):
    """Agents get 'limited' insights: scoped to their own queue."""
    return request.user.role == Role.AGENT


class DashboardOverviewView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        def compute():
            now = timezone.now()
            active = Ticket.objects.filter(status__in=ACTIVE_STATUSES)
            f = metrics.parse_filters({"days": request.query_params.get("days", 14)})
            qs = metrics.base_qs(f)
            last30 = Ticket.objects.filter(created_at__gte=now - timedelta(days=30))
            return {
                "kpis": {
                    "open": active.count(),
                    "unassigned": active.filter(assigned_agent__isnull=True).count(),
                    "at_risk": active.filter(sla__sla_status="AT_RISK").count(),
                    "breached": active.filter(sla__sla_status="BREACHED").count(),
                    "escalated": active.filter(status="ESCALATED").count(),
                    "avg_resolution_hours": metrics.avg_resolution_hours(last30),
                    "sla_compliance": metrics.sla_compliance(last30),
                    "checkin_24h": active.filter(checkin_date__gte=now, checkin_date__lte=now + timedelta(hours=24)).count(),
                },
                "series": metrics.daily_series(f, qs),
                "by_priority": metrics.distribution(active, "priority"),
                "by_status": metrics.distribution(Ticket.objects.all(), "status"),
            }

        return Response(cached("overview", {"days": request.query_params.get("days", 14)}, compute, ttl=30))


class CriticalTicketsView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        qs = Ticket.objects.filter(status__in=ACTIVE_STATUSES).select_related("agency", "sla", "assigned_agent", "supplier").order_by("-sla__risk_score", "checkin_date")[:10]
        return Response(TicketListSerializer(qs, many=True).data)


class ActivityFeedView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        qs = ActivityLog.objects.filter(action__in=DASHBOARD_ACTIONS).select_related("ticket")[:25]
        return Response([{"id": str(l.id), "action": l.action, "summary": l.summary, "actor": l.actor_label, "timestamp": l.timestamp,
                          "ticket_id": str(l.ticket_id) if l.ticket_id else None, "ticket_number": l.ticket.ticket_number if l.ticket else None} for l in qs])


class QueueHealthView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        agents = User.objects.exclude(role=Role.AGENCY).filter(is_active=True).annotate(
            active=Count("assigned_tickets", filter=Q(assigned_tickets__status__in=ACTIVE_STATUSES)),
            critical=Count("assigned_tickets", filter=Q(assigned_tickets__status__in=ACTIVE_STATUSES, assigned_tickets__priority__in=["CRITICAL", "HIGH"])),
            breached=Count("assigned_tickets", filter=Q(assigned_tickets__status__in=ACTIVE_STATUSES, assigned_tickets__sla__sla_status="BREACHED")),
        ).order_by("-active")
        teams = {}
        for a in agents:
            key = a.region or "Global"
            team = teams.setdefault(key, {"team": key, "agents": 0, "active": 0, "capacity": 0})
            team["agents"] += 1
            team["active"] += a.active
            team["capacity"] += a.max_workload
        unassigned = Ticket.objects.filter(status__in=ACTIVE_STATUSES, assigned_agent__isnull=True).count()
        return Response({
            "agents": [{"id": str(a.id), "name": a.name, "role": a.role, "region": a.region, "availability": a.availability,
                        "active": a.active, "max_workload": a.max_workload, "high_priority": a.critical, "breached": a.breached} for a in agents],
            "teams": sorted(teams.values(), key=lambda t: -t["active"]),
            "unassigned": unassigned,
        })


class DashboardInsightsView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        f = metrics.parse_filters({"days": 7})
        return Response(cached("dash-insights", {}, lambda: generate_findings(f, record_execution=False)[:4], ttl=60))


# ------------------------------------------------------------------ insights
class InsightsBase(APIView):
    permission_classes = [IsStaffRole]

    def filters(self, request):
        f = metrics.parse_filters(request.query_params)
        return f

    def scoped(self, request, f):
        qs = metrics.base_qs(f)
        if _limited_scope(request):
            qs = qs.filter(assigned_agent=request.user)
        return qs


class InsightsOverviewView(InsightsBase):
    def get(self, request):
        f = self.filters(request)
        qs = self.scoped(request, f)
        limited = _limited_scope(request)
        params = {k: str(v) for k, v in request.query_params.items()}
        params["u"] = str(request.user.id) if limited else "all"

        def compute():
            this_week = metrics.base_qs({**f, "date_from": timezone.now() - timedelta(days=7), "date_to": timezone.now()})
            top_week = this_week.values("intent").annotate(c=Count("id")).order_by("-c").first()
            return {
                "scope": "limited" if limited else "full",
                "filters": {k: str(v) for k, v in f.items()},
                "totals": {"tickets": qs.count(), "open": qs.filter(status__in=ACTIVE_STATUSES).count(),
                           "avg_resolution_hours": metrics.avg_resolution_hours(qs), "sla_compliance": metrics.sla_compliance(qs),
                           "escalated": qs.filter(escalations__isnull=False).distinct().count()},
                "most_common_this_week": top_week,
                "by_intent": metrics.distribution(qs, "intent"),
                "by_priority": metrics.distribution(qs, "priority"),
                "by_region": metrics.distribution(qs, "agency__region"),
                "by_supplier": metrics.supplier_breakdown(qs),
                "series": metrics.daily_series(f, qs),
                "themes": metrics.themes(qs),
                "region_sla": metrics.region_sla(qs),
                "findings": [] if limited else generate_findings(f),
            }

        return Response(cached("insights", params, compute, ttl=60))


class InsightsThemesView(InsightsBase):
    def get(self, request):
        return Response(metrics.themes(self.scoped(request, self.filters(request)), limit=20))


class InsightsSuppliersView(InsightsBase):
    permission_classes = [IsManagerRole]

    def get(self, request):
        return Response(metrics.supplier_breakdown(self.scoped(request, self.filters(request))))


class InsightsAgenciesView(InsightsBase):
    permission_classes = [IsManagerRole]

    def get(self, request):
        return Response(metrics.agency_breakdown(self.scoped(request, self.filters(request))))


class InsightsTrendsView(InsightsBase):
    def get(self, request):
        f = self.filters(request)
        return Response(metrics.daily_series(f, self.scoped(request, f)))
