import uuid

from django.conf import settings
from django.db import models


class ActivityLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="activities"
    )
    actor_label = models.CharField(max_length=120, blank=True, help_text="'system' / 'ai:<agent>' when no human actor")
    entity_type = models.CharField(max_length=40)
    entity_id = models.UUIDField(db_index=True)
    ticket = models.ForeignKey(
        "tickets.Ticket", null=True, blank=True, on_delete=models.CASCADE, related_name="activities"
    )
    action = models.CharField(max_length=60, db_index=True)
    summary = models.CharField(max_length=300, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    is_internal = models.BooleanField(default=True, help_text="Hidden from agency users when true")
    timestamp = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-timestamp"]
        indexes = [models.Index(fields=["entity_type", "entity_id"])]
