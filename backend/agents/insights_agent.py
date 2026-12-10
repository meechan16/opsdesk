"""Operations Insights Agent. All metrics are computed from the database; the LLM may only
narrate pre-computed findings and is never a source of numbers."""
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from analytics import metrics
from tickets.models import ACTIVE_STATUSES, Intent, Ticket

from .base import ExecutionRecorder


def _label(intent: str) -> str:
    try:
        return Intent(intent).label
    except ValueError:
        return intent.replace("_", " ").title()


def _refs(qs, n=6):
    return [{"id": str(t.id), "ticket_number": t.ticket_number, "title": t.title} for t in qs.order_by("-created_at")[:n]]


def generate_findings(f: dict, record_execution: bool = True) -> list[dict]:
    rec = ExecutionRecorder("insights_agent", {"filters": {k: str(v) for k, v in f.items()}})
    qs = metrics.base_qs(f)
    findings: list[dict] = []
    period = f["date_to"] - f["date_from"]
    prev_f = {**f, "date_from": f["date_from"] - period, "date_to": f["date_from"]}
    prev_qs = metrics.base_qs(prev_f)

    # 1. Supplier concentration of refund-delay tickets (Scenario E)
    refund = qs.filter(intent="REFUND_DELAY")
    total_refund = refund.count()
    if total_refund >= 3:
        top = refund.filter(supplier__isnull=False).values("supplier_id", "supplier__name").annotate(c=Count("id"), o=Count("id", filter=Q(status__in=ACTIVE_STATUSES))).order_by("-c").first()
        if top and top["c"] >= 2:
            share = round(100 * top["c"] / total_refund)
            prev_c = prev_qs.filter(intent="REFUND_DELAY", supplier_id=top["supplier_id"]).count()
            findings.append({
                "id": "supplier-refund-concentration",
                "type": "SUPPLIER",
                "severity": "high" if share >= 30 else "medium",
                "title": f"{top['supplier__name']} accounts for {share}% of refund-delay tickets",
                "evidence": f"{top['c']} of {total_refund} refund-delay tickets in the selected period involve {top['supplier__name']} ({top['o']} still open)." + (f" Previous period: {prev_c}." if prev_qs.exists() else ""),
                "impact": f"{top['o']} open refund cases waiting on one supplier.",
                "action": f"Investigate {top['supplier__name']}'s refund processing workflow and open a supplier-level escalation.",
                "tickets": _refs(refund.filter(supplier_id=top["supplier_id"])),
                "metric": {"share_pct": share, "count": top["c"], "total": total_refund, "previous": prev_c},
            })

    # 2. Intent with biggest increase vs previous period
    cur = dict(qs.values_list("intent").annotate(c=Count("id")).values_list("intent", "c"))
    prev = dict(prev_qs.values_list("intent").annotate(c=Count("id")).values_list("intent", "c"))
    growth = []
    for intent, c in cur.items():
        p = prev.get(intent, 0)
        if c >= 3 and p >= 2 and c > p:
            pct = round(100 * (c - p) / p) if p else None
            growth.append((c - p, intent, c, p, pct))
    if growth:
        _, intent, c, p, pct = max(growth)
        findings.append({
            "id": "intent-growth",
            "type": "TREND",
            "severity": "medium",
            "title": f"{_label(intent)} tickets increased " + (f"by {pct}%" if pct is not None else f"from 0 to {c}"),
            "evidence": f"{c} tickets in the selected period vs {p} in the previous period of equal length.",
            "impact": f"+{c - p} tickets of this type.",
            "action": f"Review recent {_label(intent).lower()} cases for a shared root cause.",
            "tickets": _refs(qs.filter(intent=intent)),
            "metric": {"current": c, "previous": p, "change_pct": pct},
        })

    # 3. Agencies with repeat unresolved complaints
    rep = qs.filter(status__in=ACTIVE_STATUSES).values("agency_id", "agency__name", "intent").annotate(c=Count("id")).filter(c__gte=2).order_by("-c")
    for r in rep[:2]:
        sup = qs.filter(agency_id=r["agency_id"], intent=r["intent"], status__in=ACTIVE_STATUSES, supplier__isnull=False).values("supplier__name").annotate(c=Count("id")).order_by("-c").first()
        findings.append({
            "id": f"repeat-{r['agency_id']}-{r['intent']}",
            "type": "AGENCY",
            "severity": "medium",
            "title": f"{r['agency__name']} has {r['c']} unresolved {_label(r['intent']).lower()} issues",
            "evidence": f"{r['c']} open tickets with the same intent" + (f"; {sup['c']} associated with {sup['supplier__name']}." if sup else "."),
            "impact": "Repeat complaints raise relationship risk for this agency.",
            "action": "Assign a single owner and consolidate communication with the agency.",
            "tickets": _refs(qs.filter(agency_id=r["agency_id"], intent=r["intent"], status__in=ACTIVE_STATUSES)),
            "metric": {"count": r["c"]},
        })

    # 4. Check-in urgency (live, not date filtered)
    now = timezone.now()
    urgent = metrics.base_qs(f, apply_dates=False).filter(status__in=ACTIVE_STATUSES, checkin_date__gte=now, checkin_date__lte=now + timedelta(hours=24))
    n = urgent.count()
    if n:
        findings.append({
            "id": "checkin-24h",
            "type": "SLA",
            "severity": "high",
            "title": f"{n} open ticket{'s are' if n != 1 else ' is'} at risk: traveller check-in within 24 hours",
            "evidence": f"{n} unresolved tickets have check-in dates in the next 24 hours.",
            "impact": "Travellers may arrive without a resolved booking.",
            "action": "Prioritise these tickets and consider escalation where no supplier confirmation exists.",
            "tickets": _refs(urgent),
            "metric": {"count": n},
        })

    # 5. Supplier with most unresolved issues
    top_open = qs.filter(status__in=ACTIVE_STATUSES, supplier__isnull=False).values("supplier__name").annotate(c=Count("id")).order_by("-c").first()
    if top_open and top_open["c"] >= 3 and not any(x["type"] == "SUPPLIER" and top_open["supplier__name"] in x["title"] for x in findings):
        findings.append({
            "id": "supplier-unresolved",
            "type": "SUPPLIER",
            "severity": "medium",
            "title": f"{top_open['supplier__name']} has the most unresolved issues ({top_open['c']})",
            "evidence": f"{top_open['c']} open tickets reference this supplier.",
            "impact": "Supplier backlog is concentrated.",
            "action": "Schedule a supplier review call.",
            "tickets": _refs(qs.filter(status__in=ACTIVE_STATUSES, supplier__name=top_open["supplier__name"])),
            "metric": {"count": top_open["c"]},
        })

    # 6. Region with weakest SLA
    regions = [r for r in metrics.region_sla(qs) if r["sla_compliance"] is not None and r["count"] >= 5]
    if len(regions) >= 2 and regions[0]["sla_compliance"] < 90:
        r = regions[0]
        findings.append({
            "id": "region-sla",
            "type": "REGION",
            "severity": "low" if r["sla_compliance"] >= 75 else "medium",
            "title": f"{r['region']} has the lowest SLA compliance ({r['sla_compliance']}%)",
            "evidence": f"Across {r['count']} tickets; best region: {regions[-1]['region']} at {regions[-1]['sla_compliance']}%.",
            "impact": f"{r['breached_open']} open tickets in breach in this region.",
            "action": f"Review staffing coverage for {r['region']}.",
            "tickets": _refs(qs.filter(agency__region=r["region"], sla__sla_status="BREACHED")),
            "metric": r,
        })

    if record_execution:
        rec.save(output={"findings": [{"id": x["id"], "title": x["title"]} for x in findings]}, status="SUCCESS",
                 provider="deterministic", model="metrics-v1", confidence=1.0)
    return findings
