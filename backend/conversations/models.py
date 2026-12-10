import secrets
import uuid

from django.conf import settings
from django.db import models


def new_portal_token() -> str:
    return secrets.token_urlsafe(24)


class Conversation(models.Model):
    class Type(models.TextChoices):
        INTERNAL = "INTERNAL"
        SUPPLIER = "SUPPLIER"
        AGENCY = "AGENCY"

    class State(models.TextChoices):
        OPEN = "OPEN"
        AWAITING_RESPONSE = "AWAITING_RESPONSE"
        RESPONDED = "RESPONDED"
        CLOSED = "CLOSED"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(
        "tickets.Ticket", null=True, blank=True, on_delete=models.SET_NULL, related_name="conversations"
    )
    supplier = models.ForeignKey(
        "directory.Supplier", null=True, blank=True, on_delete=models.SET_NULL, related_name="conversations"
    )
    conversation_type = models.CharField(max_length=10, choices=Type.choices)
    subject = models.CharField(max_length=200)
    status = models.CharField(max_length=20, choices=State.choices, default=State.OPEN)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField()
    last_message_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["ticket"])]


class ConversationRecipient(models.Model):
    """Recipients belong to the conversation, never to the ticket's assignment."""

    class RecipientType(models.TextChoices):
        SUPPLIER_CONTACT = "SUPPLIER_CONTACT"
        AGENCY_CONTACT = "AGENCY_CONTACT"
        INTERNAL_USER = "INTERNAL_USER"
        EXTERNAL_EMAIL = "EXTERNAL_EMAIL"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="recipients")
    recipient_type = models.CharField(max_length=20, choices=RecipientType.choices)
    recipient_reference = models.CharField(max_length=64, blank=True)
    name = models.CharField(max_length=120, blank=True)
    email = models.EmailField()
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    # Secret per-recipient link for the supplier/agency portal. Removing the recipient revokes it.
    portal_token = models.CharField(max_length=64, default=new_portal_token, unique=True, editable=False)

    class Meta:
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["conversation", "email"], name="uniq_conv_recipient")]


class Message(models.Model):
    class Visibility(models.TextChoices):
        INTERNAL_NOTE = "INTERNAL_NOTE"
        EXTERNAL_MESSAGE = "EXTERNAL_MESSAGE"

    class Delivery(models.TextChoices):
        INTERNAL = "INTERNAL", "Internal only"
        SIMULATED_DELIVERED = "SIMULATED_DELIVERED", "Simulated delivery (mock gateway)"
        DELIVERED = "DELIVERED", "Delivered"
        FAILED = "FAILED", "Failed"
        RECEIVED = "RECEIVED", "Inbound reply"

    class Direction(models.TextChoices):
        OUTBOUND = "OUTBOUND"
        INBOUND = "INBOUND"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    sender_label = models.CharField(max_length=120, blank=True)
    content = models.TextField()
    visibility = models.CharField(max_length=20, choices=Visibility.choices)
    direction = models.CharField(max_length=10, choices=Direction.choices, default=Direction.OUTBOUND)
    delivery_status = models.CharField(max_length=20, choices=Delivery.choices)
    ai_drafted = models.BooleanField(default=False)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    recipients_snapshot = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        ordering = ["created_at"]
