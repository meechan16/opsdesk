"""Configurable business policy (SLA targets, urgency thresholds, routing weights).

Values are stored in SystemSetting so the Operations Lead can change them from the
Settings page; defaults below are proposed demo defaults, not official TBO commitments.
"""
import copy

from .models import SystemSetting

DEFAULTS: dict[str, dict] = {
    "sla_policy": {
        # minutes
        "CRITICAL": {"response": 15, "resolution": 120},
        "HIGH": {"response": 30, "resolution": 240},
        "MEDIUM": {"response": 120, "resolution": 1440},
        "LOW": {"response": 480, "resolution": 4320},
    },
    "urgency_thresholds": {
        # hours, fractions of SLA remaining
        "critical_checkin_hours": 6,
        "high_checkin_hours": 24,
        "high_lcd_hours": 12,
        "high_sla_remaining_fraction": 0.2,
        "medium_checkin_hours": 72,
        "medium_sla_remaining_fraction": 0.5,
    },
    "routing_weights": {
        "region": 30,
        "country": 10,
        "availability": 20,
        "expertise": 25,
        "priority_fit": 15,
        "workload_penalty": 30,
        "shift": 10,
    },
    "routing_shifts": {
        # Time-of-day routing: agents outside their shift window are not auto-assigned.
        "enabled": True,
        # Inside the last N minutes of a shift the agent gets only 30% of the shift weight,
        # so new work lands on someone who will still be there to finish it.
        "ending_soon_minutes": 60,
        # If nobody eligible is on shift, fall back to off-shift agents instead of leaving
        # the ticket unassigned (an "after-hours" assignment, flagged in the reasons).
        "after_hours_fallback": True,
    },
    "retention": {
        # CLOSED tickets older than this are archived (never deleted; still searchable/exportable).
        "archive_after_days": 90,
    },
    "regional_calendar": {
        # Optional region calendar flag: a public holiday in the agency's region between now and
        # check-in raises travel urgency (supplier and ops desks are thin on holidays).
        "enabled": True,
        "holidays": {},  # {"Middle East": ["2026-12-11"], ...}
    },
    "automation": {
        "auto_assign_on_create": True,
        "ai_confidence_threshold": 0.6,
        # Below the threshold the AI hands the ticket to a human by email (and flags it for review).
        "handoff_email_enabled": True,
        "handoff_email": "",  # empty => HANDOFF_EMAIL env (default ops-triage@tbo.demo)
    },
}


def get_setting(key: str) -> dict:
    default = copy.deepcopy(DEFAULTS.get(key, {}))
    obj = SystemSetting.objects.filter(key=key).first()
    if obj and isinstance(obj.value, dict):
        merged = default
        for k, v in obj.value.items():
            if isinstance(v, dict) and isinstance(merged.get(k), dict):
                merged[k] = {**merged[k], **v}
            else:
                merged[k] = v
        return merged
    return default


def set_setting(key: str, value: dict) -> dict:
    if key not in DEFAULTS:
        raise KeyError(key)
    SystemSetting.objects.update_or_create(key=key, defaults={"value": value})
    return get_setting(key)


def all_settings() -> dict:
    return {k: get_setting(k) for k in DEFAULTS}
