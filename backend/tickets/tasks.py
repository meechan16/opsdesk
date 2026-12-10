from celery import shared_task
from django.core.cache import cache

from . import sla
from .models import ACTIVE_STATUSES, Ticket


@shared_task(name="tickets.tasks.recalculate_all_sla")
def recalculate_all_sla() -> int:
    """Idempotent: recomputes SLA state from ticket facts; safe to retry."""
    if not cache.add("task:recalc-sla", 1, timeout=240):
        return 0
    try:
        n = 0
        for t in Ticket.objects.filter(status__in=ACTIVE_STATUSES).iterator():
            sla.recalculate(t)
            n += 1
        return n
    finally:
        cache.delete("task:recalc-sla")


@shared_task(name="tickets.tasks.process_ticket", bind=True, max_retries=3, default_retry_delay=5)
def process_ticket(self, ticket_id: str):
    from agents.orchestrator import process_new_ticket

    try:
        t = Ticket.objects.get(pk=ticket_id)
    except Ticket.DoesNotExist:
        return None
    return bool(process_new_ticket(t))
