import uuid

from django.db import models


class AIExecution(models.Model):
    class State(models.TextChoices):
        SUCCESS = "SUCCESS"
        FALLBACK = "FALLBACK"
        FAILED = "FAILED"
        SKIPPED = "SKIPPED"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    agent_name = models.CharField(max_length=40, db_index=True)
    provider = models.CharField(max_length=40)
    model_name = models.CharField(max_length=80)
    input_reference = models.JSONField(default=dict)
    idempotency_key = models.CharField(max_length=128, db_index=True, blank=True)
    output = models.JSONField(default=dict)
    confidence = models.FloatField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=State.choices)
    error = models.TextField(blank=True)
    execution_time_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
