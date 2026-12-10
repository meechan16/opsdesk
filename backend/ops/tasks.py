from celery import shared_task
from django.conf import settings


@shared_task(name="ops.tasks.deliver_webhook", bind=True, max_retries=3)
def deliver_webhook(self, delivery_id: str):
    from . import webhooks
    from .models import WebhookDelivery

    d = WebhookDelivery.objects.select_related("endpoint").filter(pk=delivery_id).first()
    if not d or d.success:
        return True  # idempotent: never re-send a delivered event
    ok = webhooks.deliver(d)
    if not ok and not settings.CELERY_TASK_ALWAYS_EAGER and self.request.retries < self.max_retries:
        raise self.retry(countdown=15 * (2 ** self.request.retries))
    return ok


@shared_task(name="ops.tasks.archive_closed_tickets")
def archive_closed_tickets() -> int:
    from .archival import archive_closed

    return archive_closed()["archived"]
