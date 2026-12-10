"""Context Retrieval Agent.

Deterministic database retrieval first; the LLM (if configured) may only rephrase the
retrieved facts. The fallback summary is assembled purely from query results, so every
claim is backed by a record.
"""
from datetime import timedelta

from django.db.models import Q

from tickets.models import ACTIVE_STATUSES, Ticket

from .base import ExecutionRecorder
from .llm import LLMError, LLMUnavailable, get_client


def _ref(t: Ticket) -> dict:
    return {"id": str(t.id), "ticket_number": t.ticket_number, "title": t.title, "status": t.status,
            "intent": t.intent, "tboh": t.tboh, "created_at": t.created_at.isoformat(),
            "supplier": t.supplier.name if t.supplier_id else None, "resolution_summary": t.resolution_summary}


def retrieve(ticket: Ticket, window_days: int = 14) -> dict:
    base = Ticket.objects.select_related("supplier").exclude(pk=ticket.pk)
    since = ticket.created_at - timedelta(days=window_days)
    same_tboh = list(base.filter(tboh=ticket.tboh).order_by("-created_at")[:10])
    agency_recent = list(base.filter(agency=ticket.agency, created_at__gte=since, created_at__lte=ticket.created_at + timedelta(days=1)).order_by("-created_at")[:20])
    agency_same_intent = [t for t in agency_recent if t.intent == ticket.intent]
    supplier_issues = []
    if ticket.supplier_id:
        supplier_issues = list(base.filter(supplier=ticket.supplier, created_at__gte=ticket.created_at - timedelta(days=30)).order_by("-created_at")[:20])
    unresolved_related = [t for t in {*same_tboh, *agency_same_intent} if t.status in ACTIVE_STATUSES]
    previous_resolutions = [
        _ref(t) for t in base.filter(Q(tboh=ticket.tboh) | Q(agency=ticket.agency, intent=ticket.intent), status__in=["RESOLVED", "CLOSED"]).exclude(resolution_summary="").order_by("-resolved_at")[:3]
    ]
    supplier_same_agency = [t for t in agency_same_intent if ticket.supplier_id and t.supplier_id == ticket.supplier_id]
    return {
        "window_days": window_days,
        "agency": ticket.agency.name,
        "tboh": ticket.tboh,
        "intent": ticket.intent,
        "supplier": ticket.supplier.name if ticket.supplier_id else None,
        "same_tboh": [_ref(t) for t in same_tboh],
        "agency_recent_count": len(agency_recent),
        "agency_same_intent": [_ref(t) for t in agency_same_intent],
        "agency_same_intent_same_supplier": len(supplier_same_agency),
        "supplier_recent_issue_count": len(supplier_issues),
        "supplier_same_intent_count": len([t for t in supplier_issues if t.intent == ticket.intent]),
        "unresolved_related": [_ref(t) for t in sorted(unresolved_related, key=lambda t: t.created_at)],
        "previous_resolutions": previous_resolutions,
    }


def fact_summary(ctx: dict) -> str:
    intent = ctx["intent"].replace("_", " ").lower()
    parts = []
    n_intent = len(ctx["agency_same_intent"])
    if n_intent:
        s = f"{ctx['agency']} has submitted {n_intent} other {intent} ticket{'s' if n_intent != 1 else ''} in the past {ctx['window_days']} days"
        if ctx["supplier"] and ctx["agency_same_intent_same_supplier"]:
            s += f"; {ctx['agency_same_intent_same_supplier']} concern {ctx['supplier']}"
        parts.append(s + ".")
    elif ctx["agency_recent_count"]:
        parts.append(f"{ctx['agency']} raised {ctx['agency_recent_count']} other ticket(s) in the past {ctx['window_days']} days, none with the same intent.")
    else:
        parts.append(f"No other recent tickets from {ctx['agency']} in the past {ctx['window_days']} days.")
    if ctx["same_tboh"]:
        nums = ", ".join(t["ticket_number"] for t in ctx["same_tboh"][:4])
        parts.append(f"{len(ctx['same_tboh'])} earlier ticket(s) reference {ctx['tboh']} ({nums}).")
    if ctx["unresolved_related"]:
        u = ctx["unresolved_related"]
        parts.append(f"{len(u)} related case(s) remain unresolved, e.g. {u[0]['ticket_number']} under {u[0]['tboh']}.")
    if ctx["supplier"] and ctx["supplier_same_intent_count"] >= 2:
        parts.append(f"{ctx['supplier']} appears in {ctx['supplier_same_intent_count']} {intent} tickets across agencies in the last 30 days.")
    if ctx["previous_resolutions"]:
        r = ctx["previous_resolutions"][0]
        parts.append(f"Previous resolution ({r['ticket_number']}): {r['resolution_summary'][:140]}")
    return " ".join(parts)


def build_context(ticket: Ticket) -> dict:
    rec = ExecutionRecorder("context_agent", {"ticket_id": str(ticket.id)})
    ctx = retrieve(ticket)
    summary = fact_summary(ctx)
    client = get_client()
    provider, model, status, err = "local-rules", "fact-template-v1", "FALLBACK", ""
    try:
        res = client.complete_json(
            system="Rewrite the FACTS into a concise 2-3 sentence briefing for a support agent. Do not add any fact, number, or name not present in FACTS. Return key: summary.",
            user=f"FACTS: {summary}",
            required_keys=["summary"],
        )
        summary = res.data["summary"]
        provider, model, status = res.provider, res.model, "SUCCESS"
    except LLMUnavailable:
        pass
    except LLMError as e:
        err = str(e)
    out = {"summary": summary, "facts": ctx}
    ex = rec.save(output={"summary": summary, "counts": {"same_tboh": len(ctx["same_tboh"]), "agency_same_intent": len(ctx["agency_same_intent"]), "unresolved": len(ctx["unresolved_related"])}},
                  status=status, provider=provider, model=model, confidence=1.0, error=err)
    out["execution_id"] = str(ex.id)
    return out
