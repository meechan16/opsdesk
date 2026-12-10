"""Metric computations. Every number shown in OpsDesk dashboards comes from here and is
computed from database records at request time (with short-lived versioned caching)."""
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from tickets.models import ACTIVE_STATUSES, IssueTheme, Ticket


def parse_filters(params) -> dict:
    f = {}
    for k in ("region", "agency", "supplier", "intent", "priority"):
        v = params.get(k)
        if v:
            f[k] = v
    now = timezone.now()
    try:
        days = int(params.get("days", 30))
    except ValueError:
        days = 30
    date_from = params.get("date_from")
    date_to = params.get("date_to")
    f["date_to"] = timezone.make_aware(datetime.combine(datetime.fromisoformat(date_to).date(), time.max)) if date_to else now
    f["date_from"] = timezone.make_aware(datetime.combine(datetime.fromisoformat(date_from).date(), time.min)) if date_from else f["date_to"] - timedelta(days=days)
    return f


def base_qs(f: dict, apply_dates: bool = True):
    qs = Ticket.objects.all()
    if f.get("region"):
        qs = qs.filter(agency__region=f["region"])
    if f.get("agency"):
        qs = qs.filter(agency_id=f["agency"])
    if f.get("supplier"):
        qs = qs.filter(supplier_id=f["supplier"])
    if f.get("intent"):
        qs = qs.filter(intent=f["intent"])
    if f.get("priority"):
        qs = qs.filter(priority=f["priority"])
    if apply_dates:
        qs = qs.filter(created_at__gte=f["date_from"], created_at__lte=f["date_to"])
    return qs


def _hours(td) -> float | None:
    return round(td.total_seconds() / 3600, 1) if td else None


def avg_resolution_hours(qs) -> float | None:
    agg = qs.filter(resolved_at__isnull=False).annotate(
        dur=ExpressionWrapper(F("resolved_at") - F("created_at"), output_field=DurationField())
    ).aggregate(a=Avg("dur"))
    return _hours(agg["a"])


def sla_compliance(qs) -> float | None:
    resolved = qs.filter(sla__resolution_met__isnull=False)
    total = resolved.count()
    if not total:
        return None
    met = resolved.filter(sla__resolution_met=True).count()
    return round(100 * met / total, 1)


def distribution(qs, field: str, label_field: str | None = None) -> list[dict]:
    rows = qs.values(field, *( [label_field] if label_field else [])).annotate(count=Count("id"), open=Count("id", filter=Q(status__in=ACTIVE_STATUSES))).order_by("-count")
    out = []
    for r in rows:
        if r[field] is None:
            continue
        out.append({"key": str(r[field]), "label": r[label_field] if label_field else r[field], "count": r["count"], "open": r["open"]})
    return out


def daily_series(f: dict, qs) -> list[dict]:
    start = f["date_from"].date()
    end = f["date_to"].date()
    created = dict(qs.annotate(d=TruncDate("created_at")).values("d").annotate(c=Count("id")).values_list("d", "c"))
    resolved_qs = base_qs(f, apply_dates=False).filter(resolved_at__gte=f["date_from"], resolved_at__lte=f["date_to"])
    resolved = dict(resolved_qs.annotate(d=TruncDate("resolved_at")).values("d").annotate(c=Count("id")).values_list("d", "c"))
    met = defaultdict(lambda: [0, 0])
    for d, ok in resolved_qs.filter(sla__resolution_met__isnull=False).annotate(d=TruncDate("resolved_at")).values_list("d", "sla__resolution_met"):
        met[d][1] += 1
        met[d][0] += int(bool(ok))
    dur = defaultdict(list)
    for d, c, r in resolved_qs.annotate(d=TruncDate("resolved_at")).values_list("d", "created_at", "resolved_at"):
        dur[d].append((r - c).total_seconds() / 3600)
    # open backlog at end of each day
    all_rel = list(base_qs(f, apply_dates=False).filter(created_at__lte=f["date_to"]).values_list("created_at", "resolved_at"))
    series = []
    d = start
    while d <= end:
        eod = timezone.make_aware(datetime.combine(d, time.max))
        backlog = sum(1 for c, r in all_rel if c <= eod and (r is None or r > eod))
        m = met.get(d)
        series.append({
            "date": d.isoformat(),
            "created": created.get(d, 0),
            "resolved": resolved.get(d, 0),
            "open": backlog,
            "sla_compliance": round(100 * m[0] / m[1], 1) if m and m[1] else None,
            "avg_resolution_hours": round(sum(dur[d]) / len(dur[d]), 1) if dur.get(d) else None,
        })
        d += timedelta(days=1)
    return series


def themes(qs, limit=10, samples=3) -> list[dict]:
    """Top themes with open count, this-week count, where they were mined from, and sample tickets."""
    week_ago = timezone.now() - timedelta(days=7)
    base = IssueTheme.objects.filter(ticket__in=qs)
    rows = list(base.values("theme").annotate(
        count=Count("id"), open=Count("id", filter=Q(ticket__status__in=ACTIVE_STATUSES)),
        this_week=Count("id", filter=Q(ticket__created_at__gte=week_ago)),
    ).order_by("-count")[:limit])
    for r in rows:
        items = base.filter(theme=r["theme"])
        r["sources"] = {x["source"]: x["c"] for x in items.values("source").annotate(c=Count("id"))}
        r["samples"] = [
            {"id": str(i.ticket_id), "ticket_number": i.ticket.ticket_number, "title": i.ticket.title, "status": i.ticket.status,
             "agency": i.ticket.agency.name, "source": i.source}
            for i in items.select_related("ticket", "ticket__agency").order_by("-ticket__created_at")[:samples]
        ]
    return rows


def supplier_breakdown(qs) -> list[dict]:
    rows = qs.filter(supplier__isnull=False).values("supplier_id", "supplier__name").annotate(
        count=Count("id"),
        open=Count("id", filter=Q(status__in=ACTIVE_STATUSES)),
        refund=Count("id", filter=Q(intent="REFUND_DELAY")),
    ).order_by("-count")
    return [{"id": str(r["supplier_id"]), "name": r["supplier__name"], "count": r["count"], "open": r["open"], "refund_delay": r["refund"]} for r in rows]


def agency_breakdown(qs) -> list[dict]:
    rows = qs.values("agency_id", "agency__name", "agency__region").annotate(
        count=Count("id"), open=Count("id", filter=Q(status__in=ACTIVE_STATUSES))
    ).order_by("-count")
    repeat = Counter()
    for a, i in qs.filter(status__in=ACTIVE_STATUSES).values_list("agency_id", "intent"):
        repeat[(a, i)] += 1
    out = []
    for r in rows:
        reps = {i: c for (a, i), c in repeat.items() if a == r["agency_id"] and c >= 2}
        out.append({"id": str(r["agency_id"]), "name": r["agency__name"], "region": r["agency__region"], "count": r["count"], "open": r["open"], "repeat_complaints": reps})
    return out


def region_sla(qs) -> list[dict]:
    out = []
    for region in qs.order_by().values_list("agency__region", flat=True).distinct():
        rq = qs.filter(agency__region=region)
        out.append({"region": region, "count": rq.count(), "sla_compliance": sla_compliance(rq), "breached_open": rq.filter(status__in=ACTIVE_STATUSES, sla__sla_status="BREACHED").count()})
    return sorted(out, key=lambda r: (r["sla_compliance"] is None, r["sla_compliance"] or 0))
