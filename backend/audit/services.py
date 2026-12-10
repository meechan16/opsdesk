"""Centralized audit logging. Every state change in OpsDesk goes through `record`."""
from django.utils import timezone

from .models import ActivityLog


def record(
    *,
    action: str,
    entity_type: str,
    entity_id,
    actor=None,
    actor_label: str = "",
    ticket=None,
    summary: str = "",
    metadata: dict | None = None,
    is_internal: bool = True,
    timestamp=None,
) -> ActivityLog:
    if actor is not None and not actor_label:
        actor_label = actor.name
    log = ActivityLog.objects.create(
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor=actor,
        actor_label=actor_label or "system",
        ticket=ticket,
        summary=summary[:300],
        metadata=metadata or {},
        is_internal=is_internal,
        timestamp=timestamp or timezone.now(),
    )
    from ops.webhooks import on_activity

    on_activity(log)
    return log
