"""Retention / archival stance for the demo.

- Active and recently closed tickets live in the main queues.
- CLOSED tickets whose resolution is older than `retention.archive_after_days` (default 90) are
  archived daily by Celery beat: `archived_at` is set, they leave live queues, but nothing is
  deleted. They stay searchable (?archived=true), linkable, and exportable (include_archived=true).
- In production the archived partition would move to cheap object storage (Parquet on S3/GCS)
  after N months; see docs/DATA_AND_SCALE.md.
"""
from datetime import timedelta

from django.db.models import Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from audit.services import record
from directory.config_service import get_setting
from tickets.models import Status, Ticket


def candidates(days: int | None = None):
    days = days if days is not None else int(get_setting("retention")["archive_after_days"])
    cutoff = timezone.now() - timedelta(days=days)
    return (Ticket.objects.filter(status=Status.CLOSED, archived_at__isnull=True)
            .annotate(done=Coalesce("resolved_at", "updated_at")).filter(done__lt=cutoff)), days


def archive_closed(days: int | None = None, actor=None) -> dict:
    qs, days = candidates(days)
    ids = list(qs.values_list("id", flat=True))
    now = timezone.now()
    if ids:
        Ticket.objects.filter(id__in=ids).update(archived_at=now)
        record(action="tickets_archived", entity_type="system", entity_id=ids[0], actor=actor, actor_label="" if actor else "retention-job",
               summary=f"Archived {len(ids)} closed ticket(s) older than {days} days", metadata={"count": len(ids), "days": days})
    return {"archived": len(ids), "days": days, "total_archived": Ticket.objects.filter(archived_at__isnull=False).count()}


def stats() -> dict:
    qs, days = candidates()
    return {"archive_after_days": days, "eligible_now": qs.count(),
            "archived": Ticket.objects.filter(archived_at__isnull=False).count(),
            "live": Ticket.objects.filter(archived_at__isnull=True).count(),
            "policy": "CLOSED tickets are archived after the retention window; archived tickets are never deleted, "
                      "stay searchable and exportable, and are excluded from live queues."}
