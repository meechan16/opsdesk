import uuid

from django.conf import settings
from django.db import models


class Status(models.TextChoices):
    NEW = "NEW"
    OPEN = "OPEN"
    PENDING = "PENDING"
    ESCALATED = "ESCALATED"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


ACTIVE_STATUSES = [Status.NEW, Status.OPEN, Status.PENDING, Status.ESCALATED]


class Priority(models.TextChoices):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


PRIORITY_RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


class Category(models.TextChoices):
    BOOKING = "BOOKING"
    PAYMENT = "PAYMENT"
    CANCELLATION = "CANCELLATION"
    SUPPLIER = "SUPPLIER"
    TECHNICAL = "TECHNICAL"
    ACCOUNT = "ACCOUNT"


class Intent(models.TextChoices):
    REFUND_DELAY = "REFUND_DELAY", "Refund delay"
    CANCELLATION_REQUEST = "CANCELLATION_REQUEST", "Cancellation request"
    BOOKING_MODIFICATION = "BOOKING_MODIFICATION", "Booking modification"
    BOOKING_CONFIRMATION = "BOOKING_CONFIRMATION", "Booking confirmation pending"
    CHECKIN_ISSUE = "CHECKIN_ISSUE", "Check-in / reservation not found"
    OVERBOOKING = "OVERBOOKING", "Supplier overbooking"
    RATE_DISCREPANCY = "RATE_DISCREPANCY", "Rate discrepancy"
    PAYMENT_FAILURE = "PAYMENT_FAILURE", "Payment failure"
    INVOICE_QUERY = "INVOICE_QUERY", "Invoice query"
    TECHNICAL_ISSUE = "TECHNICAL_ISSUE", "Technical / API issue"
    GENERAL_INQUIRY = "GENERAL_INQUIRY", "General inquiry"


class ClassificationStatus(models.TextChoices):
    MANUAL = "MANUAL"
    AI_CONFIRMED = "AI_CONFIRMED"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class Ticket(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket_number = models.CharField(max_length=20, unique=True)
    title = models.CharField(max_length=200)
    description = models.TextField()
    agency = models.ForeignKey("directory.Agency", on_delete=models.PROTECT, related_name="tickets")
    tboh = models.CharField("TBOH", max_length=30, db_index=True)
    category = models.CharField(max_length=20, choices=Category.choices, db_index=True)
    intent = models.CharField(max_length=30, choices=Intent.choices, db_index=True)
    priority = models.CharField(max_length=10, choices=Priority.choices, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW, db_index=True)
    classification_status = models.CharField(
        max_length=14, choices=ClassificationStatus.choices, default=ClassificationStatus.MANUAL
    )
    classification_confidence = models.FloatField(null=True, blank=True)
    assigned_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_tickets"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_tickets"
    )
    supplier = models.ForeignKey(
        "directory.Supplier", null=True, blank=True, on_delete=models.SET_NULL, related_name="tickets"
    )
    checkin_date = models.DateTimeField(null=True, blank=True)
    lcd = models.DateTimeField("Last cancellation date", null=True, blank=True)
    first_response_at = models.DateTimeField(null=True, blank=True)
    ai_summary = models.TextField(blank=True)
    context_summary = models.TextField(blank=True)
    created_at = models.DateTimeField(db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_summary = models.TextField(blank=True)
    # Feedback loop: optional link to a product backlog item / bug raised from this case.
    product_link = models.URLField(max_length=300, blank=True)
    # Archival: closed tickets older than the retention window leave live queues but stay queryable/exportable.
    archived_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["agency", "status"]),
            models.Index(fields=["assigned_agent", "status"]),
        ]

    def __str__(self):
        return f"{self.ticket_number} {self.title}"

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES


class TicketRelationship(models.Model):
    class Type(models.TextChoices):
        SAME_TBOH = "SAME_TBOH", "Same TBOH"
        SAME_AGENCY = "SAME_AGENCY", "Same agency"
        SIMILAR_INTENT = "SIMILAR_INTENT", "Same agency & intent"
        SAME_SUPPLIER_ISSUE = "SAME_SUPPLIER_ISSUE", "Same supplier & intent"
        MANUAL = "MANUAL", "Manually linked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="outgoing_links")
    target_ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="incoming_links")
    relationship_type = models.CharField(max_length=24, choices=Type.choices)
    confidence = models.FloatField(default=1.0)
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source_ticket", "target_ticket", "relationship_type"], name="uniq_ticket_link"
            ),
            models.CheckConstraint(
                condition=~models.Q(source_ticket=models.F("target_ticket")), name="no_self_link"
            ),
        ]


class TicketNote(models.Model):
    """Ticket-level comments. INTERNAL_NOTE is never exposed to agency users."""

    class Visibility(models.TextChoices):
        INTERNAL_NOTE = "INTERNAL_NOTE"
        EXTERNAL_MESSAGE = "EXTERNAL_MESSAGE"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    content = models.TextField()
    visibility = models.CharField(max_length=20, choices=Visibility.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class AssignmentHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="assignments")
    previous_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    new_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    method = models.CharField(max_length=20, default="AUTO")  # AUTO | MANUAL | ESCALATION
    routing_score = models.FloatField(null=True, blank=True)
    routing_reason = models.JSONField(default=list, blank=True)
    assigned_at = models.DateTimeField()

    class Meta:
        ordering = ["-assigned_at"]


class SLAStatus(models.TextChoices):
    ON_TRACK = "ON_TRACK"
    AT_RISK = "AT_RISK"
    BREACHED = "BREACHED"
    PAUSED = "PAUSED"
    RESOLVED = "RESOLVED"


class SLARecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.OneToOneField(Ticket, on_delete=models.CASCADE, related_name="sla")
    response_deadline = models.DateTimeField()
    resolution_deadline = models.DateTimeField()
    sla_status = models.CharField(max_length=10, choices=SLAStatus.choices, db_index=True)
    travel_urgency = models.CharField(max_length=10, default="NORMAL", db_index=True)
    risk_score = models.PositiveSmallIntegerField(default=0)
    reasons = models.JSONField(default=list, blank=True)
    response_met = models.BooleanField(null=True)
    resolution_met = models.BooleanField(null=True)
    escalation_recommended = models.BooleanField(default=False)
    last_calculated_at = models.DateTimeField()


class Escalation(models.Model):
    class Reason(models.TextChoices):
        UPCOMING_CHECKIN = "UPCOMING_CHECKIN", "Upcoming check-in"
        UPCOMING_LCD = "UPCOMING_LCD", "Upcoming LCD"
        SLA_BREACH = "SLA_BREACH", "SLA breach"
        REPEATED_COMPLAINT = "REPEATED_COMPLAINT", "Repeated unresolved complaint"
        SUPPLIER_FAILURE = "SUPPLIER_FAILURE", "Supplier failure"
        HIGH_BUSINESS_IMPACT = "HIGH_BUSINESS_IMPACT", "High business impact"

    class State(models.TextChoices):
        OPEN = "OPEN"
        IN_REVIEW = "IN_REVIEW"
        RESOLVED = "RESOLVED"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="escalations")
    reason = models.CharField(max_length=24, choices=Reason.choices)
    details = models.TextField(blank=True)
    escalated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="escalations_raised"
    )
    previous_owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    assigned_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="escalations_managed"
    )
    status = models.CharField(max_length=10, choices=State.choices, default=State.OPEN, db_index=True)
    resolution_notes = models.TextField(blank=True)
    created_at = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class IssueTheme(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="themes")
    theme = models.CharField(max_length=60, db_index=True)
    confidence = models.FloatField(default=1.0)
    # Where the theme was first mined from: the ticket itself, a supplier/agency conversation, or a ticket note.
    source = models.CharField(max_length=14, default="TICKET", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["ticket", "theme"], name="uniq_ticket_theme")]
