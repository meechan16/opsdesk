"""Deterministic, multi-dimensional routing engine.

score = region + country + availability + expertise + priority_fit - workload_penalty

Weights are configurable (SystemSetting 'routing_weights'). `score_candidates` is a pure
function so the algorithm can be tested independently of the database and frontend.
"""
from dataclasses import dataclass, field

from django.db.models import Count, Q

from accounts.models import Availability, Role, User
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


@dataclass
class ScoredCandidate:
    candidate: Candidate
    eligible: bool
    score: float
    breakdown: dict = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)
    exclusion: str | None = None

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
) -> list[ScoredCandidate]:
    results: list[ScoredCandidate] = []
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
        score = sum(b.values())
        results.append(ScoredCandidate(c, True, score, b, reasons))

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
    )
    best = next((s for s in scored if s.eligible), None)
    return {
        "recommended": best.as_dict() if best else None,
        "candidates": [s.as_dict() for s in scored],
        "weights": weights,
        "explanation": (
            f"Recommend {best.candidate.name} (score {best.score:.1f})."
            if best
            else "No eligible agent: all agents are unavailable or at their workload limit. Ticket stays unassigned."
        ),
    }
