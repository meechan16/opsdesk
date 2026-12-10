from django.db.models import Q
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import IsStaffRole
from config.pagination import StandardPagination

from .models import ActivityLog


class AuditLogView(APIView):
    """Full for managers/leads; 'limited' for agents (own actions + tickets they own)."""

    permission_classes = [IsStaffRole]

    def get(self, request):
        qs = ActivityLog.objects.select_related("actor", "ticket")
        if request.user.role == Role.AGENT:
            qs = qs.filter(Q(actor=request.user) | Q(ticket__assigned_agent=request.user))
        p = request.query_params
        if v := p.get("action"):
            qs = qs.filter(action__in=v.split(","))
        if v := p.get("entity_type"):
            qs = qs.filter(entity_type=v)
        if v := p.get("actor"):
            qs = qs.filter(Q(actor_id=v) if len(v) == 36 else Q(actor_label__icontains=v))
        if v := p.get("ticket"):
            qs = qs.filter(Q(ticket__ticket_number__iexact=v) | Q(ticket_id=v) if len(v) == 36 else Q(ticket__ticket_number__iexact=v))
        if v := p.get("search"):
            qs = qs.filter(Q(summary__icontains=v) | Q(action__icontains=v))
        if p.get("ai") == "true":
            qs = qs.filter(actor_label__startswith="ai:")
        pg = StandardPagination()
        page = pg.paginate_queryset(qs, request)
        return pg.get_paginated_response([
            {"id": str(l.id), "timestamp": l.timestamp, "actor": l.actor_label, "actor_role": l.actor.role if l.actor else None,
             "action": l.action, "entity_type": l.entity_type, "entity_id": str(l.entity_id), "summary": l.summary,
             "metadata": l.metadata, "is_internal": l.is_internal,
             "ticket_number": l.ticket.ticket_number if l.ticket else None, "ticket_id": str(l.ticket_id) if l.ticket_id else None}
            for l in page
        ])

    @staticmethod
    def actions():
        return list(ActivityLog.objects.values_list("action", flat=True).distinct())


class AuditActionsView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        return Response(sorted(set(ActivityLog.objects.values_list("action", flat=True))))
