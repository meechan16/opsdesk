"""Outbound webhooks for ticket create/update.

Every state change in OpsDesk already goes through `audit.services.record`, so that is the
single hook point: ticket_created -> `ticket.created`, any other ticket activity -> `ticket.updated`.
Deliveries happen after the DB transaction commits (Celery task; inline when Redis is absent),
are signed with HMAC-SHA256, carry an idempotency key, and are logged in WebhookDelivery.
"""
import hashlib
import hmac
import ipaddress
import json
import logging
import socket
import time
from urllib.parse import urlparse

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from config.exceptions import BusinessRuleError

log = logging.getLogger(__name__)
CACHE_KEY = "webhooks:active-count"


def active_count() -> int:
    n = cache.get(CACHE_KEY)
    if n is None:
        from .models import WebhookEndpoint

        n = WebhookEndpoint.objects.filter(is_active=True).count()
        cache.set(CACHE_KEY, n, 300)
    return n


def invalidate():
    cache.delete(CACHE_KEY)


def validate_url(url: str) -> str:
    """Reject non-http(s) URLs and, unless allowed, loopback/private targets (SSRF guard)."""
    url = (url or "").strip()
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise BusinessRuleError("Webhook URL must be an http(s) URL.", code="invalid_url")
    if not settings.WEBHOOKS_ALLOW_PRIVATE:
        try:
            infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
        except socket.gaierror:
            raise BusinessRuleError("Webhook host could not be resolved.", code="invalid_url")
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                raise BusinessRuleError("Webhook URL points to a private or loopback address.", code="invalid_url")
    return url


def ticket_payload(ticket) -> dict:
    sla = getattr(ticket, "sla", None)
    return {
        "id": str(ticket.id), "ticket_number": ticket.ticket_number, "title": ticket.title, "status": ticket.status,
        "priority": ticket.priority, "intent": ticket.intent, "category": ticket.category, "tboh": ticket.tboh,
        "agency": {"id": str(ticket.agency_id), "name": ticket.agency.name, "region": ticket.agency.region},
        "supplier": ticket.supplier.name if ticket.supplier_id else None,
        "assigned_agent": ticket.assigned_agent.name if ticket.assigned_agent_id else None,
        "checkin_date": ticket.checkin_date.isoformat() if ticket.checkin_date else None,
        "lcd": ticket.lcd.isoformat() if ticket.lcd else None,
        "sla_status": sla.sla_status if sla else None, "travel_urgency": sla.travel_urgency if sla else None,
        "created_at": ticket.created_at.isoformat(), "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
    }


def on_activity(activity) -> None:
    """Called by audit.record for every activity. Cheap no-op when no endpoint is active."""
    if activity.ticket_id is None or not active_count():
        return
    event = "ticket.created" if activity.action == "ticket_created" else "ticket.updated"
    activity_id = activity.id
    transaction.on_commit(lambda: enqueue(event, activity_id))


def enqueue(event: str, activity_id) -> list:
    from audit.models import ActivityLog
    from tickets.models import Ticket

    from .models import WebhookDelivery, WebhookEndpoint
    from .tasks import deliver_webhook

    act = ActivityLog.objects.filter(pk=activity_id).first()
    if not act or not act.ticket_id:
        return []
    ticket = Ticket.objects.select_related("agency", "supplier", "assigned_agent", "sla").filter(pk=act.ticket_id).first()
    if not ticket:
        return []
    ids = []
    for ep in WebhookEndpoint.objects.filter(is_active=True):
        if not ep.wants(event):
            continue
        d = WebhookDelivery.objects.create(endpoint=ep, event=event, payload={
            "event": event, "occurred_at": act.timestamp.isoformat(), "action": act.action, "summary": act.summary,
            "actor": act.actor_label, "internal": act.is_internal, "ticket": ticket_payload(ticket),
        })
        d.payload["id"] = str(d.event_id)
        d.save(update_fields=["payload"])
        ids.append(d.id)
        try:
            deliver_webhook.delay(str(d.id))
        except Exception as exc:  # broker down: keep the delivery row so it can be retried
            log.warning("webhook enqueue failed: %s", exc)
    return ids


def sign(secret: str, body: bytes, ts: str) -> str:
    return hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()


def deliver(delivery) -> bool:
    import requests

    ep = delivery.endpoint
    body = json.dumps(delivery.payload, separators=(",", ":"), default=str).encode()
    ts = str(int(time.time()))
    headers = {
        "Content-Type": "application/json", "User-Agent": "OpsDesk-Webhooks/1.0",
        "X-OpsDesk-Event": delivery.event, "X-OpsDesk-Delivery": str(delivery.event_id),
        "X-OpsDesk-Timestamp": ts, "X-OpsDesk-Signature": "sha256=" + sign(ep.secret, body, ts),
    }
    delivery.attempts += 1
    start = time.monotonic()
    try:
        validate_url(ep.url)
        r = requests.post(ep.url, data=body, headers=headers, timeout=settings.WEBHOOK_TIMEOUT_SECONDS, allow_redirects=False)
        delivery.status_code = r.status_code
        delivery.success = 200 <= r.status_code < 300
        delivery.error = "" if delivery.success else f"HTTP {r.status_code}"
    except BusinessRuleError as exc:
        delivery.success, delivery.error = False, exc.message[:300]
    except Exception as exc:  # network errors, timeouts
        delivery.success, delivery.error = False, f"{type(exc).__name__}: {exc}"[:300]
    delivery.duration_ms = int((time.monotonic() - start) * 1000)
    if delivery.success:
        delivery.delivered_at = timezone.now()
    delivery.save()
    return delivery.success
