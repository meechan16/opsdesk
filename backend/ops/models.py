"""Ops extensions: outbound webhooks, macros / canned replies, and CSAT."""
import secrets
import uuid

from django.conf import settings
from django.db import models


def new_secret() -> str:
    return secrets.token_hex(24)


class WebhookEndpoint(models.Model):
    """An external URL that receives signed JSON events when tickets are created or updated."""

    EVENTS = ["ticket.created", "ticket.updated"]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)
    url = models.URLField(max_length=400)
    events = models.JSONField(default=list)  # subset of EVENTS; empty = all
    secret = models.CharField(max_length=64, default=new_secret)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def wants(self, event: str) -> bool:
        return self.is_active and (not self.events or event in self.events)


class WebhookDelivery(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    endpoint = models.ForeignKey(WebhookEndpoint, on_delete=models.CASCADE, related_name="deliveries")
    event = models.CharField(max_length=40)
    event_id = models.UUIDField(default=uuid.uuid4)  # idempotency key sent to the receiver
    payload = models.JSONField()
    success = models.BooleanField(default=False)
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class Macro(models.Model):
    """Canned reply. Placeholders: {{agency}} {{tboh}} {{ticket}} {{agent}} {{checkin}} {{supplier}} {{title}}."""

    class Visibility(models.TextChoices):
        INTERNAL_NOTE = "INTERNAL_NOTE"
        EXTERNAL_MESSAGE = "EXTERNAL_MESSAGE"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=120)
    body = models.TextField()
    intents = models.JSONField(default=list, blank=True)  # ticket intents this macro is suggested for
    visibility = models.CharField(max_length=20, choices=Visibility.choices, default=Visibility.EXTERNAL_MESSAGE)
    set_status = models.CharField(max_length=10, blank=True)  # optional status to move to after use (e.g. PENDING)
    usage_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["title"]


class CSATResponse(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.OneToOneField("tickets.Ticket", on_delete=models.CASCADE, related_name="csat")
    rating = models.PositiveSmallIntegerField()  # 1..5
    comment = models.TextField(blank=True)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    agent = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="csat_received")
    created_at = models.DateTimeField()

    class Meta:
        ordering = ["-created_at"]
