"""Uncapped export and an incremental change feed.

* `GET /api/v1/tickets/export?as=csv|jsonl&<any ticket list filter>` streams every matching row.
  It reads with a server-side iterator in chunks, so memory stays flat whether the result is
  300 rows or 500 000. There is no row cap; access is scoped by role (agencies get their own tickets).
* `GET /api/v1/tickets/changes?cursor=<opaque>&limit=<=1000` returns tickets changed since the
  cursor, ordered by (updated_at, id). Poll it every few seconds for near-realtime sync into a
  warehouse or BI tool; the returned `next_cursor` makes it resumable and loss-free.
"""
import base64
import csv
import io
import json
from datetime import datetime

from django.db.models import Q

COLUMNS = [
    ("ticket_number", "ticket_number"), ("title", "title"), ("status", "status"), ("priority", "priority"),
    ("intent", "intent"), ("category", "category"), ("agency", "agency__name"), ("agency_region", "agency__region"),
    ("agency_country", "agency__country"), ("tboh", "tboh"), ("supplier", "supplier__name"),
    ("assigned_agent", "assigned_agent__name"), ("checkin_date", "checkin_date"), ("lcd", "lcd"),
    ("sla_status", "sla__sla_status"), ("travel_urgency", "sla__travel_urgency"), ("risk_score", "sla__risk_score"),
    ("created_at", "created_at"), ("first_response_at", "first_response_at"), ("resolved_at", "resolved_at"),
    ("updated_at", "updated_at"), ("archived_at", "archived_at"), ("csat_rating", "csat__rating"),
    ("product_link", "product_link"), ("id", "id"),
]
CHUNK = 2000


def _fmt(v):
    if isinstance(v, datetime):
        return v.isoformat()
    return "" if v is None else str(v)


def rows(qs):
    return qs.values_list(*[c[1] for c in COLUMNS]).iterator(chunk_size=CHUNK)


def stream_csv(qs):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([c[0] for c in COLUMNS])
    yield buf.getvalue()
    buf.seek(0), buf.truncate(0)
    for i, r in enumerate(rows(qs), 1):
        w.writerow([_fmt(v) for v in r])
        if i % 500 == 0:
            yield buf.getvalue()
            buf.seek(0), buf.truncate(0)
    yield buf.getvalue()


def stream_jsonl(qs):
    keys = [c[0] for c in COLUMNS]
    for r in rows(qs):
        yield json.dumps({k: _fmt(v) if isinstance(v, datetime) else (str(v) if k == "id" else v) for k, v in zip(keys, r)}) + "\n"


def encode_cursor(ts: datetime, pk) -> str:
    return base64.urlsafe_b64encode(f"{ts.isoformat()}|{pk}".encode()).decode()


def decode_cursor(cursor: str):
    try:
        ts, pk = base64.urlsafe_b64decode(cursor.encode()).decode().split("|", 1)
        return datetime.fromisoformat(ts), pk
    except Exception:
        return None


def changes(qs, cursor: str | None, since: str | None, limit: int):
    qs = qs.order_by("updated_at", "id")
    if cursor and (c := decode_cursor(cursor)):
        ts, pk = c
        qs = qs.filter(Q(updated_at__gt=ts) | Q(updated_at=ts, id__gt=pk))
    elif since:
        try:
            qs = qs.filter(updated_at__gt=datetime.fromisoformat(since.replace("Z", "+00:00")))
        except ValueError:
            pass
    batch = list(qs[: limit + 1])
    has_more = len(batch) > limit
    batch = batch[:limit]
    nxt = encode_cursor(batch[-1].updated_at, batch[-1].id) if batch else cursor
    return batch, nxt, has_more
