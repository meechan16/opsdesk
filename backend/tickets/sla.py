"""Travel-aware SLA engine.

Pure calculation (`evaluate`) is separated from persistence (`recalculate`) so the
logic can be unit-tested without a database.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.utils import timezone

from directory.config_service import get_setting

from .models import SLARecord, SLAStatus, Status

CANCELLATION_SENSITIVE_INTENTS = {"CANCELLATION_REQUEST", "REFUND_DELAY", "BOOKING_MODIFICATION", "OVERBOOKING"}
URGENCY_ORDER = ["NORMAL", "MEDIUM", "HIGH", "CRITICAL"]


@dataclass
class SLAEvaluation:
    response_deadline: datetime
    resolution_deadline: datetime
    sla_status: str
    travel_urgency: str
    risk_score: int
    reasons: list[str] = field(default_factory=list)
    response_met: bool | None = None
    resolution_met: bool | None = None
    escalation_recommended: bool = False
    metrics: dict = field(default_factory=dict)


def _hours(delta: timedelta) -> float:
    return delta.total_seconds() / 3600


def _fmt_hours(h: float) -> str:
    if abs(h) < 1:
        return f"{int(round(h * 60))} min"
    return f"{h:.1f} h"


def evaluate(
    *,
    priority: str,
    created_at: datetime,
    status: str,
    intent: str,
    checkin_date: datetime | None,
    lcd: datetime | None,
    first_response_at: datetime | None,
    resolved_at: datetime | None,
    now: datetime | None = None,
    policy: dict | None = None,
    thresholds: dict | None = None,
    region: str | None = None,
    calendar: dict | None = None,
) -> SLAEvaluation:
    now = now or timezone.now()
    policy = policy or get_setting("sla_policy")
    t = thresholds or get_setting("urgency_thresholds")
    targets = policy.get(priority, policy["MEDIUM"])
    response_deadline = created_at + timedelta(minutes=targets["response"])
    resolution_deadline = created_at + timedelta(minutes=targets["resolution"])
    reasons: list[str] = []

    total = (resolution_deadline - created_at).total_seconds()
    remaining = (resolution_deadline - now).total_seconds()
    remaining_fraction = max(0.0, remaining / total) if total else 0.0

    hours_to_checkin = _hours(checkin_date - now) if checkin_date else None
    hours_to_lcd = _hours(lcd - now) if lcd else None
    is_resolved = status in (Status.RESOLVED, Status.CLOSED)

    # ---- Travel urgency ----
    urgency = "NORMAL"

    def bump(level: str, reason: str):
        nonlocal urgency
        if URGENCY_ORDER.index(level) > URGENCY_ORDER.index(urgency):
            urgency = level
        reasons.append(reason)

    if not is_resolved:
        if hours_to_checkin is not None:
            if hours_to_checkin < 0:
                bump("CRITICAL", f"Traveller check-in passed {_fmt_hours(-hours_to_checkin)} ago with the case still open")
            elif hours_to_checkin <= t["critical_checkin_hours"]:
                bump("CRITICAL", f"Check-in in {_fmt_hours(hours_to_checkin)} (≤ {t['critical_checkin_hours']} h critical window)")
            elif hours_to_checkin <= t["high_checkin_hours"]:
                bump("HIGH", f"Check-in in {_fmt_hours(hours_to_checkin)} (≤ {t['high_checkin_hours']} h)")
            elif hours_to_checkin <= t["medium_checkin_hours"]:
                bump("MEDIUM", f"Check-in in {_fmt_hours(hours_to_checkin)} (≤ {t['medium_checkin_hours']} h)")
        if hours_to_lcd is not None:
            if hours_to_lcd < 0 and intent in CANCELLATION_SENSITIVE_INTENTS:
                bump("CRITICAL", "Last cancellation date has passed on an unresolved cancellation-sensitive case")
            elif 0 <= hours_to_lcd <= t["high_lcd_hours"]:
                bump("HIGH", f"Last cancellation date in {_fmt_hours(hours_to_lcd)} (≤ {t['high_lcd_hours']} h)")
        # Optional regional calendar flag: a public holiday in the agency's region before check-in.
        if region and hours_to_checkin is not None and hours_to_checkin >= 0:
            cal = calendar if calendar is not None else get_setting("regional_calendar")
            if cal.get("enabled"):
                today, arrive = timezone.localdate(now), timezone.localtime(checkin_date).date()
                for d in sorted(cal.get("holidays", {}).get(region, [])):
                    try:
                        day = datetime.fromisoformat(str(d)).date()
                    except ValueError:
                        continue
                    if today <= day <= arrive:
                        bump("HIGH" if hours_to_checkin <= t["medium_checkin_hours"] else "MEDIUM",
                             f"Regional holiday in {region} on {day:%d %b} before check-in: supplier and ops desks run thin")
                        break
        if status != Status.PENDING:
            if remaining_fraction < t["high_sla_remaining_fraction"] and remaining > 0:
                bump("HIGH", f"Only {remaining_fraction:.0%} of the resolution SLA remains")
            elif remaining_fraction < t["medium_sla_remaining_fraction"] and remaining > 0:
                bump("MEDIUM", f"{remaining_fraction:.0%} of the resolution SLA remains")

    # ---- SLA state ----
    response_met = None
    if first_response_at:
        response_met = first_response_at <= response_deadline
    elif now > response_deadline:
        response_met = False

    resolution_met = None
    if is_resolved:
        end = resolved_at or now
        resolution_met = end <= resolution_deadline
        sla_status = SLAStatus.RESOLVED
    elif status == Status.PENDING:
        sla_status = SLAStatus.PAUSED
        reasons.append("Clock paused while awaiting external input (PENDING)")
    elif now > resolution_deadline:
        sla_status = SLAStatus.BREACHED
        reasons.insert(0, f"Resolution deadline passed {_fmt_hours(_hours(now - resolution_deadline))} ago")
        resolution_met = False
    elif response_met is False:
        sla_status = SLAStatus.BREACHED
        reasons.insert(0, "First response target missed")
    elif urgency in ("HIGH", "CRITICAL"):
        sla_status = SLAStatus.AT_RISK
    else:
        sla_status = SLAStatus.ON_TRACK

    # ---- Risk score (0-100) ----
    # Travel urgency dominates: a guest arriving soon outranks an old breach with no travel pressure.
    risk = {"NORMAL": 5, "MEDIUM": 35, "HIGH": 78, "CRITICAL": 92}[urgency]
    if not is_resolved:
        risk += int((1 - remaining_fraction) * 6)
    if sla_status == SLAStatus.BREACHED:
        risk = max(risk, 72) + (6 if urgency in ("HIGH", "CRITICAL") else 0)
    if is_resolved:
        risk = 0
    risk = max(0, min(100, risk))

    escalation_recommended = (not is_resolved) and status != Status.ESCALATED and (
        sla_status == SLAStatus.BREACHED or urgency == "CRITICAL" or (sla_status == SLAStatus.AT_RISK and priority in ("HIGH", "CRITICAL"))
    )
    if not reasons and not is_resolved:
        reasons.append("No immediate travel-related urgency; within SLA targets")

    return SLAEvaluation(
        response_deadline=response_deadline,
        resolution_deadline=resolution_deadline,
        sla_status=sla_status,
        travel_urgency=urgency,
        risk_score=risk,
        reasons=reasons,
        response_met=response_met,
        resolution_met=resolution_met,
        escalation_recommended=escalation_recommended,
        metrics={
            "hours_to_checkin": round(hours_to_checkin, 2) if hours_to_checkin is not None else None,
            "hours_to_lcd": round(hours_to_lcd, 2) if hours_to_lcd is not None else None,
            "resolution_remaining_minutes": int(remaining / 60),
            "response_remaining_minutes": int((response_deadline - now).total_seconds() / 60),
            "resolution_remaining_fraction": round(remaining_fraction, 3),
        },
    )


def evaluate_ticket(ticket, now=None) -> SLAEvaluation:
    return evaluate(
        priority=ticket.priority,
        created_at=ticket.created_at,
        status=ticket.status,
        intent=ticket.intent,
        checkin_date=ticket.checkin_date,
        lcd=ticket.lcd,
        first_response_at=ticket.first_response_at,
        resolved_at=ticket.resolved_at,
        now=now,
        region=ticket.agency.region if ticket.agency_id else None,
    )


def recalculate(ticket, now=None) -> SLARecord:
    ev = evaluate_ticket(ticket, now=now)
    rec, _ = SLARecord.objects.update_or_create(
        ticket=ticket,
        defaults=dict(
            response_deadline=ev.response_deadline,
            resolution_deadline=ev.resolution_deadline,
            sla_status=ev.sla_status,
            travel_urgency=ev.travel_urgency,
            risk_score=ev.risk_score,
            reasons=ev.reasons,
            response_met=ev.response_met,
            resolution_met=ev.resolution_met,
            escalation_recommended=ev.escalation_recommended,
            last_calculated_at=now or timezone.now(),
        ),
    )
    return rec
