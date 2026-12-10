"""Outbound email with an honest delivery label.

If EMAIL_HOST is configured the message goes out over SMTP (status SENT or FAILED). Otherwise it is
stored and logged with status SIMULATED, so the demo never pretends a real email was delivered."""
import logging

from django.conf import settings
from django.core.mail import send_mail

from .models import EmailNotification

logger = logging.getLogger("opsdesk.email")


def smtp_configured() -> bool:
    return bool(settings.EMAIL_HOST)


def backend_label() -> str:
    return f"smtp:{settings.EMAIL_HOST}" if smtp_configured() else "simulated (no EMAIL_HOST)"


def send(*, kind: str, to: list[str], subject: str, body: str, ticket=None, actor=None) -> EmailNotification:
    to = [e.strip() for e in to if e and e.strip()]
    status, err = EmailNotification.Delivery.SIMULATED, ""
    if smtp_configured():
        try:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, to, fail_silently=False)
            status = EmailNotification.Delivery.SENT
        except Exception as e:  # SMTP errors must never break ticket processing
            status, err = EmailNotification.Delivery.FAILED, str(e)[:300]
            logger.warning("Email %s to %s failed: %s", kind, to, e)
    else:
        logger.info("Simulated email [%s] to %s: %s", kind, ", ".join(to), subject[:120])
    return EmailNotification.objects.create(
        kind=kind, ticket=ticket, to=to, subject=subject[:250], body=body, delivery_status=status,
        backend=backend_label()[:40], error=err, triggered_by=actor,
    )


def as_dict(e: EmailNotification) -> dict:
    return {"id": str(e.id), "kind": e.kind, "to": e.to, "subject": e.subject, "body": e.body,
            "delivery_status": e.delivery_status, "delivery_label": e.get_delivery_status_display(),
            "backend": e.backend, "error": e.error, "created_at": e.created_at.isoformat(),
            "ticket_id": str(e.ticket_id) if e.ticket_id else None}
