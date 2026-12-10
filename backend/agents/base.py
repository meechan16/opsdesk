"""Shared execution recording for all agents."""
import hashlib
import json
import time
from contextlib import contextmanager

from .models import AIExecution


def make_key(agent: str, payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str)
    return f"{agent}:{hashlib.sha256(raw.encode()).hexdigest()[:40]}"


class ExecutionRecorder:
    def __init__(self, agent_name: str, input_reference: dict, idempotency_key: str = ""):
        self.agent_name = agent_name
        self.input_reference = input_reference
        self.idempotency_key = idempotency_key
        self.start = time.monotonic()

    def save(self, *, output: dict, status: str, provider: str, model: str, confidence=None, error: str = "") -> AIExecution:
        return AIExecution.objects.create(
            agent_name=self.agent_name,
            provider=provider,
            model_name=model,
            input_reference=self.input_reference,
            idempotency_key=self.idempotency_key,
            output=output,
            confidence=confidence,
            status=status,
            error=error[:2000],
            execution_time_ms=int((time.monotonic() - self.start) * 1000),
        )


def cached_execution(idempotency_key: str):
    """Return a previous successful execution for the same input (duplicate prevention)."""
    if not idempotency_key:
        return None
    return (
        AIExecution.objects.filter(idempotency_key=idempotency_key, status__in=["SUCCESS", "FALLBACK"])
        .order_by("-created_at")
        .first()
    )
