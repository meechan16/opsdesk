"""Deterministic, multi-dimensional routing engine.

score = region + country + availability + expertise + priority_fit + shift - workload_penalty

Time-of-day routing: each agent may have a shift window in their own time zone. Agents
outside their window are not auto-assigned (unless nobody is on shift and the after-hours
fallback is enabled); agents in the last hour of their shift get a reduced shift score.

Weights are configurable (SystemSetting 'routing_weights'). `score_candidates` is a pure
function so the algorithm can be tested independently of the database and frontend.
"""
from dataclasses import dataclass, field
from datetime import datetime, time, timezone as dt_timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db.models import Count, Q

from accounts.models import Availability, Role, User
from django.conf import settings
from django.utils import timezone as dj_timezone

from directory.config_service import get_setting

from .models import ACTIVE_STATUSES

ELIGIBLE_AVAILABILITY = {Availability.AVAILABLE, Availability.BUSY}


@dataclass
class Candidate:
    id: str
    name: str
    region: str
    countries: list[str]
    expertise: list[str]
    availability: str
    max_workload: int
    current_workload: int
    seniority: int = 1
    timezone: str = "UTC"
    shift_start: time | None = None
    shift_end: time | None = None


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def shift_status(c: Candidate, now: datetime, ending_soon_minutes: int = 60) -> dict | None:
    """Where `now` falls in the agent's shift window. None if the agent has no window.

    Returns {on_shift, minutes_left, local_time, window}. Handles overnight shifts
    (end < start) and treats start == end as a 24-hour shift.
    """
    if c.shift_start is None or c.shift_end is None:
        return None
    try:
        tz = ZoneInfo(c.timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        tz = dt_timezone.utc
    local = now.astimezone(tz)
    cur = local.hour * 60 + local.minute
    start, end = _minutes(c.shift_start), _minutes(c.shift_end)
    length = (end - start) % 1440 or 1440
    into = (cur - start) % 1440
    on = into < length
    left = length - into if on else 0
    return {
        "on_shift": on,
        "minutes_left": left,
        "ending_soon": on and left <= ending_soon_minutes,
        "local_time": local.strftime("%H:%M"),
        "window": f"{c.shift_start.strftime('%H:%M')}–{c.shift_end.strftime('%H:%M')}",
    }


@dataclass
class ScoredCandidate:
    candidate: Candidate
    eligible: bool
    score: float
    breakdown: dict = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)
    exclusion: str | None = None
    shift: dict | None = None

    def as_dict(self):
        c = self.candidate
        return {
            "agent_id": c.id,
            "name": c.name,
            "region": c.region,
            "availability": c.availability,
            "current_workload": c.current_workload,
            "max_workload": c.max_workload,
            "eligible": self.eligible,
            "score": round(self.score, 2),
            "breakdown": {k: round(v, 2) for k, v in self.breakdown.items()},
            "reasons": self.reasons,
            "exclusion": self.exclusion,
            "shift": self.shift,
        }


def score_candidates(
    *,
    candidates: list[Candidate],
    agency_region: str,
    agency_country: str,
    intent: str,
    category: str,
    priority: str,
    weights: dict,
    now: datetime | None = None,
    shifts: dict | None = None,
) -> list[ScoredCandidate]:
    """Score every candidate. `now` (aware datetime) and `shifts` (the routing_shifts
    setting) switch on time-of-day routing; leave them out to ignore shift windows."""
    shifts = shifts or {}
    use_shifts = bool(now) and shifts.get("enabled", False)
    soon = int(shifts.get("ending_soon_minutes", 60))
    results: list[ScoredCandidate] = []
    off_shift: list[ScoredCandidate] = []
    for c in candidates:
        if c.availability not in ELIGIBLE_AVAILABILITY:
            results.append(ScoredCandidate(c, False, 0, exclusion=f"Unavailable ({c.availability.lower()})"))
            continue
        if c.current_workload >= c.max_workload:
            results.append(
                ScoredCandidate(c, False, 0, exclusion=f"At workload limit ({c.current_workload}/{c.max_workload})")
            )
            continue
        b: dict[str, float] = {}
        reasons: list[str] = []
        region_match = c.region == agency_region
        b["region"] = weights["region"] if region_match else 0
        if region_match:
            reasons.append(f"Handles the agency's region ({agency_region})")
        country_match = agency_country in (c.countries or [])
        b["country"] = weights["country"] if country_match else 0
        if country_match:
            reasons.append(f"Supports {agency_country}")
        if c.availability == Availability.AVAILABLE:
            b["availability"] = weights["availability"]
            reasons.append("Currently available")
        else:
            b["availability"] = weights["availability"] * 0.4
            reasons.append("Busy but accepting work")
        exp = set(c.expertise or [])
        if intent in exp:
            b["expertise"] = weights["expertise"]
            reasons.append(f"Has {intent.replace('_', ' ').lower()} expertise")
        elif category in exp:
            b["expertise"] = weights["expertise"] * 0.6
            reasons.append(f"Has {category.lower()} category expertise")
        else:
            b["expertise"] = 0
        if priority in ("HIGH", "CRITICAL"):
            b["priority_fit"] = weights["priority_fit"] * (c.seniority / 3)
            if c.seniority >= 2:
                reasons.append(f"Seniority suited to {priority.lower()}-priority work")
        else:
            b["priority_fit"] = weights["priority_fit"] * (1 - (c.seniority - 1) * 0.25)
        load = c.current_workload / c.max_workload if c.max_workload else 1
        b["workload_penalty"] = -weights["workload_penalty"] * load
        st = shift_status(c, now, soon) if use_shifts else None
        if st is not None:
            w = weights.get("shift", 10)
            if not st["on_shift"]:
                b["shift"] = 0
                sc = ScoredCandidate(c, False, sum(b.values()), b, reasons, shift=st,
                                     exclusion=f"Off shift (local {st['local_time']}, shift {st['window']})")
                results.append(sc)
                off_shift.append(sc)
                continue
            if st["ending_soon"]:
                b["shift"] = w * 0.3
                reasons.append(f"Shift ends in {st['minutes_left']} min (local {st['local_time']})")
            else:
                b["shift"] = w
                reasons.append(f"On shift (local {st['local_time']}, {st['window']})")
        score = sum(b.values())
        results.append(ScoredCandidate(c, True, score, b, reasons, shift=st))

    if off_shift and shifts.get("after_hours_fallback", True) and not any(r.eligible for r in results):
        # Nobody is on shift: rather than leave the ticket unassigned, admit off-shift agents
        # (who already passed the availability and workload filters) as an after-hours pick.
        for r in off_shift:
            r.eligible = True
            r.exclusion = None
            r.reasons.append("After-hours fallback: no eligible agent is on shift")

    eligible = [r for r in results if r.eligible]
    if eligible:
        min_load = min(r.candidate.current_workload for r in eligible)
        for r in eligible:
            if r.candidate.current_workload == min_load and len(eligible) > 1:
                r.reasons.append("Has the lowest active workload among eligible agents")
            else:
                r.reasons.append(f"Active workload {r.candidate.current_workload}/{r.candidate.max_workload}")
    # Deterministic ordering: score desc, workload asc, name asc
    results.sort(key=lambda r: (not r.eligible, -r.score, r.candidate.current_workload, r.candidate.name))
    return results


def routing_now() -> datetime:
    """Current time for shift checks. ROUTING_NOW (ISO 8601, demo/E2E only) pins the clock so
    a scripted demo shows the same shift state whatever time it is run."""
    pinned = getattr(settings, "ROUTING_NOW", "")
    if pinned:
        dt = datetime.fromisoformat(pinned.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=dt_timezone.utc)
    return dj_timezone.now()


def load_candidates(roles=(Role.AGENT,)) -> list[Candidate]:
    qs = (
        User.objects.filter(role__in=roles, is_active=True)
        .annotate(active=Count("assigned_tickets", filter=Q(assigned_tickets__status__in=ACTIVE_STATUSES)))
        .order_by("name")
    )
    return [
        Candidate(
            id=str(u.id),
            name=u.name,
            region=u.region,
            countries=u.countries,
            expertise=u.expertise,
            availability=u.availability,
            max_workload=u.max_workload,
            current_workload=u.active,
            seniority=u.seniority,
            timezone=u.timezone,
            shift_start=u.shift_start,
            shift_end=u.shift_end,
        )
        for u in qs
    ]


def recommend(ticket, exclude_agent_id=None) -> dict:
    weights = get_setting("routing_weights")
    candidates = [c for c in load_candidates() if c.id != (str(exclude_agent_id) if exclude_agent_id else None)]
    # A ticket's current owner counts their own ticket in workload; that is fine for recommendations.
    scored = score_candidates(
        candidates=candidates,
        agency_region=ticket.agency.region,
        agency_country=ticket.agency.country,
        intent=ticket.intent,
        category=ticket.category,
        priority=ticket.priority,
        weights=weights,
        now=routing_now(),
        shifts=get_setting("routing_shifts"),
    )
    best = next((s for s in scored if s.eligible), None)
    return {
        "recommended": best.as_dict() if best else None,
        "candidates": [s.as_dict() for s in scored],
        "weights": weights,
        "shifts": get_setting("routing_shifts"),
        "explanation": (
            f"Recommend {best.candidate.name} (score {best.score:.1f})."
            if best
            else "No eligible agent: all agents are unavailable, off shift or at their workload limit. Ticket stays unassigned."
        ),
    }
