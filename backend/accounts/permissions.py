"""Backend-enforced role-based access control."""
from rest_framework.permissions import BasePermission

from .models import Role

STAFF_ROLES = {Role.AGENT, Role.ESCALATION_MANAGER, Role.LEAD}
MANAGER_ROLES = {Role.ESCALATION_MANAGER, Role.LEAD}


class IsStaffRole(BasePermission):
    """Agent, Escalation Manager or Lead (organization queue access)."""

    message = "This action requires an operations role."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role in STAFF_ROLES)


class IsManagerRole(BasePermission):
    message = "This action requires an Escalation Manager or Operations Lead."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role in MANAGER_ROLES)


class IsLead(BasePermission):
    message = "This action requires the Operations Lead role."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role == Role.LEAD)


def capabilities_for(user) -> dict:
    role = user.role
    staff = role in STAFF_ROLES
    return {
        "create_tickets": True,
        "view_org_queue": staff,
        "assign_tickets": staff,
        "reassign_tickets": staff,
        "initiate_escalation": staff,
        "manage_escalations": role in MANAGER_ROLES,
        "view_insights": "full" if role in MANAGER_ROLES else ("limited" if role == Role.AGENT else "none"),
        "manage_agents": role == Role.LEAD,
        "view_audit_logs": "full" if role in MANAGER_ROLES else ("limited" if role == Role.AGENT else "none"),
        "manage_settings": role == Role.LEAD,
        "view_conversations": staff,
    }
