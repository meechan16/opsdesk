import os
from datetime import timedelta

from django.contrib.auth import authenticate
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.services import record
from config.exceptions import BusinessRuleError
from tickets.models import ACTIVE_STATUSES

from .models import Availability, Role, User
from .permissions import IsStaffRole
from .serializers import TeamMemberSerializer, UserSerializer


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "login"

    def post(self, request):
        email = (request.data.get("email") or "").strip().lower()
        password = request.data.get("password") or ""
        user = authenticate(request, username=email, password=password)
        if not user or not user.is_active:
            return Response({"error": {"code": "invalid_credentials", "message": "Invalid email or password."}}, status=401)
        token, _ = Token.objects.get_or_create(user=user)
        record(action="user_login", entity_type="user", entity_id=user.id, actor=user, summary=f"{user.name} signed in")
        return Response({"token": token.key, "user": UserSerializer(user).data})


class LogoutView(APIView):
    def post(self, request):
        # With the baked demo DB (no shared Postgres) tokens must stay identical on every instance.
        if not os.environ.get("OPSDESK_STATIC_DEMO_DB"):
            Token.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        avail = request.data.get("availability")
        if avail and avail in Availability.values and request.user.role != Role.AGENCY:
            request.user.availability = avail
            request.user.save(update_fields=["availability"])
            record(action="availability_changed", entity_type="user", entity_id=request.user.id, actor=request.user,
                   summary=f"{request.user.name} set availability to {avail}")
        return Response(UserSerializer(request.user).data)


class DemoAccountsView(APIView):
    """Seeded demo accounts for the login screen (disable with DEMO_MODE=false)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        if os.environ.get("DEMO_MODE", "true").lower() != "true":
            return Response([])
        emails = ["priya.sharma@opsdesk.demo", "arjun.mehta@opsdesk.demo", "vikram.rao@opsdesk.demo",
                  "rahul.kapoor@opsdesk.demo", "ops@skylinetravels.demo", "ops@horizonholidays.demo"]
        users = {u.email: u for u in User.objects.filter(email__in=emails).select_related("agency")}
        return Response([
            {"email": e, "name": users[e].name, "role": users[e].role, "agency": users[e].agency.name if users[e].agency_id else None, "password": "demo1234"}
            for e in emails if e in users
        ])


def team_queryset():
    week = timezone.now() - timedelta(days=7)
    return User.objects.exclude(role=Role.AGENCY).annotate(
        active_tickets=Count("assigned_tickets", filter=Q(assigned_tickets__status__in=ACTIVE_STATUSES), distinct=True),
        resolved_7d=Count("assigned_tickets", filter=Q(assigned_tickets__resolved_at__gte=week), distinct=True),
        breached_open=Count("assigned_tickets", filter=Q(assigned_tickets__status__in=ACTIVE_STATUSES, assigned_tickets__sla__sla_status="BREACHED"), distinct=True),
    ).order_by("role", "name")


class TeamListView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        return Response(TeamMemberSerializer(team_queryset(), many=True).data)


class TeamMemberView(APIView):
    permission_classes = [IsStaffRole]

    def patch(self, request, pk):
        member = team_queryset().filter(pk=pk).first()
        if not member:
            raise BusinessRuleError("Not found.", code="not_found", http_status=404)
        is_self = member.pk == request.user.pk
        if request.user.role != Role.LEAD:
            if not (is_self and set(request.data.keys()) <= {"availability"}):
                raise BusinessRuleError("Only the Operations Lead can manage agents.", code="forbidden", http_status=403)
        ser = TeamMemberSerializer(member, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        before = {k: getattr(member, k) for k in ser.validated_data}
        ser.save()
        record(action="agent_updated", entity_type="user", entity_id=member.id, actor=request.user,
               summary=f"{member.name} updated: " + ", ".join(f"{k}={v}" for k, v in ser.validated_data.items()),
               metadata={"before": {k: str(v) for k, v in before.items()}, "after": {k: str(v) for k, v in ser.validated_data.items()}})
        return Response(TeamMemberSerializer(team_queryset().get(pk=pk)).data)
