"""Intent Classification Agent.

Input: title, description, optional agency history. Output: category, intent, priority,
confidence, reasoning. Uses the configured LLM when available, otherwise a transparent
keyword model. Low-confidence results are flagged for manual review by the orchestrator.
"""
import re

from tickets.models import Category, Intent, Priority

from .base import ExecutionRecorder, cached_execution, make_key
from .llm import LLMError, LLMUnavailable, get_client

INTENT_CATEGORY = {
    "REFUND_DELAY": "PAYMENT",
    "CANCELLATION_REQUEST": "CANCELLATION",
    "BOOKING_MODIFICATION": "BOOKING",
    "BOOKING_CONFIRMATION": "BOOKING",
    "CHECKIN_ISSUE": "BOOKING",
    "OVERBOOKING": "SUPPLIER",
    "RATE_DISCREPANCY": "PAYMENT",
    "PAYMENT_FAILURE": "PAYMENT",
    "INVOICE_QUERY": "ACCOUNT",
    "TECHNICAL_ISSUE": "TECHNICAL",
    "GENERAL_INQUIRY": "ACCOUNT",
}

KEYWORDS: dict[str, list[tuple[str, float]]] = {
    "REFUND_DELAY": [(r"refund", 2.0), (r"not (yet )?(been )?(received|credited|processed)", 1.5), (r"pending refund", 2.0), (r"money back", 1.5), (r"still waiting", 0.8), (r"credit note", 1.0), (r"reimburse", 1.2), (r"remaining refund|refund (of|amount)", 1.0)],
    "CANCELLATION_REQUEST": [(r"please cancel|request to cancel|need to cancel|want(s)? to cancel|cancel (the|this|my|our) (booking|reservation|room|stay)", 2.5), (r"cancellation (fee|charge|penalt)", 1.5), (r"before (the )?(lcd|last cancellation)|\blcd\b", 1.2), (r"waive", 1.0), (r"confirm cancellation", 1.2)],
    "BOOKING_MODIFICATION": [(r"amend", 2.0), (r"modif", 2.0), (r"change (the )?(check-?in |check-?out )?(date|dates|name|room|guest)", 2.0), (r"move check-?in", 1.5), (r"extend (the )?stay", 1.5), (r"add (an )?(extra )?(guest|night|room)", 1.5), (r"name correction", 2.0)],
    "BOOKING_CONFIRMATION": [(r"confirmation", 1.5), (r"not confirmed", 2.0), (r"on request", 1.5), (r"voucher", 1.2), (r"status (is )?pending", 1.0), (r"confirmation number", 1.0)],
    "CHECKIN_ISSUE": [(r"check-?in", 1.2), (r"reservation not found", 2.5), (r"no record", 2.0), (r"denied", 1.5), (r"at the (hotel|front desk|reception)", 2.0), (r"stranded", 2.0), (r"guest (is )?waiting", 1.5)],
    "OVERBOOKING": [(r"overbook", 3.0), (r"no rooms? available", 2.0), (r"relocat", 1.5), (r"walked", 1.2), (r"sold out", 1.2)],
    "RATE_DISCREPANCY": [(r"rate (mismatch|discrepancy|difference)", 2.5), (r"charged (more|extra|higher)", 2.0), (r"price (difference|mismatch)", 2.0), (r"different (rate|price)", 1.5), (r"markup", 1.0)],
    "PAYMENT_FAILURE": [(r"payment (failed|failure|declined)", 2.5), (r"deducted", 1.5), (r"double charg", 2.0), (r"wallet", 1.2), (r"gateway", 1.0), (r"transaction", 0.8)],
    "INVOICE_QUERY": [(r"invoice", 2.5), (r"gst|vat|tax", 1.2), (r"statement", 1.0), (r"billing", 1.2), (r"receipt", 1.0)],
    "TECHNICAL_ISSUE": [(r"\bapi\b", 2.0), (r"error|exception", 1.2), (r"timeout|timed out", 1.5), (r"login|portal", 1.0), (r"not loading|down|outage", 1.5), (r"xml|integration", 1.5)],
    "GENERAL_INQUIRY": [(r"how (do|can)", 1.0), (r"information|query|question", 0.8), (r"policy", 0.8)],
}

URGENT_PATTERNS = [
    (r"urgent|asap|immediately", 1),
    (r"tonight|today|in (a few|\d+) hours|this evening", 2),
    (r"stranded|at the (hotel|front desk|reception)|guest (is )?waiting|denied", 3),
    (r"tomorrow", 1),
    (r"vip|corporate group|group booking", 1),
    (r"escalat|third (time|follow)|repeated|again", 1),
]


def rule_classify(title: str, description: str, history: dict | None = None) -> dict:
    text = f"{title}\n{description}".lower()
    scores: dict[str, float] = {}
    hits: dict[str, list[str]] = {}
    for intent, pats in KEYWORDS.items():
        s = 0.0
        for pat, w in pats:
            m = re.search(pat, text)
            if m:
                s += w
                hits.setdefault(intent, []).append(f'"{m.group(0).strip()}"')
        if s:
            scores[intent] = s
    if not scores:
        intent, top, margin = "GENERAL_INQUIRY", 0.0, 0.0
    else:
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        intent, top = ranked[0]
        margin = top - (ranked[1][1] if len(ranked) > 1 else 0)
    confidence = 0.35 if top == 0 else min(0.97, 0.42 + 0.08 * top + 0.07 * margin)

    urgency = sum(w for pat, w in URGENT_PATTERNS if re.search(pat, text))
    if history and history.get("open_same_intent", 0) >= 2:
        urgency += 1
    priority = "CRITICAL" if urgency >= 4 else "HIGH" if urgency >= 2 else "MEDIUM" if urgency >= 1 or intent in ("REFUND_DELAY", "CHECKIN_ISSUE", "OVERBOOKING") else "LOW"
    if intent in ("CHECKIN_ISSUE", "OVERBOOKING") and priority in ("LOW", "MEDIUM"):
        priority = "HIGH"

    signals = hits.get(intent, [])
    reasoning = (
        f"Matched {intent.replace('_', ' ').lower()} signals ({', '.join(signals[:4])})." if signals
        else "No strong intent signals found; defaulting to general inquiry."
    )
    if urgency:
        reasoning += f" Urgency cues raised priority to {priority}."
    return {
        "category": INTENT_CATEGORY[intent],
        "intent": intent,
        "priority": priority,
        "confidence": round(confidence, 2),
        "reasoning": reasoning,
        "alternatives": [k for k, _ in sorted(scores.items(), key=lambda kv: -kv[1])[1:3]],
    }


SYSTEM_PROMPT = f"""You classify B2B travel-operations support tickets for a travel distribution company.
Allowed categories: {', '.join(Category.values)}.
Allowed intents: {', '.join(Intent.values)}.
Allowed priorities: {', '.join(Priority.values)}.
Return keys: category, intent, priority, confidence (0-1), reasoning (one sentence, cite the text)."""


def classify(title: str, description: str, history: dict | None = None, ticket_id=None, use_cache: bool = True) -> dict:
    key = make_key("classifier", {"t": title, "d": description})
    if use_cache and (prev := cached_execution(key)):
        return {**prev.output, "execution_id": str(prev.id), "provider": prev.provider, "cached": True}
    rec = ExecutionRecorder("classifier", {"ticket_id": str(ticket_id) if ticket_id else None, "title": title[:120]}, key)
    client = get_client()
    try:
        # Only ticket text is sent; no agency identity or contact details.
        res = client.complete_json(
            system=SYSTEM_PROMPT,
            user=f"Title: {title}\nDescription: {description[:3000]}",
            required_keys=["category", "intent", "priority", "confidence", "reasoning"],
        )
        out = res.data
        if out["intent"] not in Intent.values or out["category"] not in Category.values or out["priority"] not in Priority.values:
            raise LLMError("LLM returned values outside the allowed enums")
        out["confidence"] = float(out["confidence"])
        ex = rec.save(output=out, status="SUCCESS", provider=res.provider, model=res.model, confidence=out["confidence"])
        return {**out, "execution_id": str(ex.id), "provider": res.provider}
    except (LLMUnavailable, LLMError) as e:
        out = rule_classify(title, description, history)
        status = "FALLBACK"
        ex = rec.save(output=out, status=status, provider="local-rules", model="keyword-v1", confidence=out["confidence"],
                      error="" if isinstance(e, LLMUnavailable) else str(e))
        return {**out, "execution_id": str(ex.id), "provider": "local-rules"}
