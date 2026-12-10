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


class EmailNotification(models.Model):
    """Every outbound email OpsDesk generates (AI handoff alerts, workflow notices).

    Delivery is SIMULATED unless EMAIL_HOST is configured, and the record says so explicitly."""

    class Delivery(models.TextChoices):
        SIMULATED = "SIMULATED", "Simulated delivery (no SMTP configured)"
        SENT = "SENT", "Sent via SMTP"
        FAILED = "FAILED", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=30, db_index=True)  # e.g. ai_handoff
    ticket = models.ForeignKey("tickets.Ticket", null=True, blank=True, on_delete=models.CASCADE, related_name="emails")
    to = models.JSONField(default=list)
    subject = models.CharField(max_length=250)
    body = models.TextField()
    delivery_status = models.CharField(max_length=10, choices=Delivery.choices)
    backend = models.CharField(max_length=40)
    error = models.CharField(max_length=300, blank=True)
    triggered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]


class RefundCase(models.Model):
    """Guided cancellation & refund workflow attached to a ticket.

    OpsDesk never modifies the booking itself: the supplier cancels in its own system and OpsDesk
    only tracks the request, the policy outcome, the refund and the agency notification."""

    class Stage(models.TextChoices):
        POLICY_CHECK = "POLICY_CHECK", "Check LCD & cancellation policy"
        SUPPLIER_REQUEST = "SUPPLIER_REQUEST", "Request supplier cancellation"
        AWAITING_SUPPLIER = "AWAITING_SUPPLIER", "Awaiting supplier confirmation"
        REFUND_TRACKING = "REFUND_TRACKING", "Track refund"
        NOTIFY_AGENCY = "NOTIFY_AGENCY", "Notify agency"
        COMPLETED = "COMPLETED", "Completed"

    class Policy(models.TextChoices):
        FREE = "FREE", "Free cancellation (before LCD)"
        PENALTY = "PENALTY", "Inside penalty window (after LCD)"
        NON_REFUNDABLE = "NON_REFUNDABLE", "Non-refundable rate"
        UNKNOWN = "UNKNOWN", "No LCD on file"

    class Refund(models.TextChoices):
        NOT_STARTED = "NOT_STARTED"
        REQUESTED = "REQUESTED"
        PROCESSING = "PROCESSING"
        PARTIAL = "PARTIAL"
        REFUNDED = "REFUNDED"
        REJECTED = "REJECTED"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.OneToOneField("tickets.Ticket", on_delete=models.CASCADE, related_name="refund_case")
    stage = models.CharField(max_length=20, choices=Stage.choices, default=Stage.POLICY_CHECK, db_index=True)
    currency = models.CharField(max_length=3, default="USD")
    booking_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    policy_outcome = models.CharField(max_length=16, choices=Policy.choices, blank=True)
    policy_notes = models.TextField(blank=True)
    penalty_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    policy_checked_at = models.DateTimeField(null=True, blank=True)
    supplier_conversation = models.ForeignKey("conversations.Conversation", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cancellation_requested_at = models.DateTimeField(null=True, blank=True)
    supplier_reference = models.CharField(max_length=80, blank=True)
    supplier_confirmed_at = models.DateTimeField(null=True, blank=True)
    refund_status = models.CharField(max_length=12, choices=Refund.choices, default=Refund.NOT_STARTED)
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    refund_expected_by = models.DateField(null=True, blank=True)
    refunded_at = models.DateTimeField(null=True, blank=True)
    agency_conversation = models.ForeignKey("conversations.Conversation", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    agency_notified_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
