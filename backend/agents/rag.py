"""Retrieval-augmented answers from past resolved tickets.

Retrieval: a pure-Python TF-IDF index (no paid key, no heavy ML deps, fits Vercel's function size)
over resolved/closed tickets. Each document mixes lexical tokens with the multilingual concept lexicon
from Smart search (so a Hindi or Hinglish ticket still finds English precedents), plus intent and
supplier features. Ranking is cosine similarity.

Generation: with LLM_API_KEY the model writes a reply grounded ONLY in the retrieved resolutions and
must cite them as [OPS-12345]; citations are validated against the sources. Without a key (or if the
LLM output fails validation) an extractive composer builds the answer from the sources' own text."""
import math
import re
import statistics
from collections import Counter, defaultdict

from django.db.models import Count, Max, Q

from tickets.models import Intent, Status, Ticket, TicketNote
from tickets.semantic import extract_concepts, tokenize

from .base import ExecutionRecorder
from .llm import LLMError, LLMUnavailable, get_client

MIN_SCORE = 0.06
CITE = re.compile(r"\[(OPS-\d+)\]")
_INDEX: dict = {}

NEXT_STEP = {
    "REFUND_DELAY": "We have asked the supplier to confirm the refund status and credit date and will update you as soon as we hear back.",
    "CANCELLATION_REQUEST": "We are requesting the cancellation from the supplier and will share the cancellation reference and any charges.",
    "BOOKING_MODIFICATION": "We have asked the supplier to confirm the amendment and any rate difference.",
    "BOOKING_CONFIRMATION": "We are chasing the hotel confirmation number with the supplier.",
    "CHECKIN_ISSUE": "We are urgently re-confirming the reservation with the property through the supplier.",
    "OVERBOOKING": "We are arranging an equivalent or better relocation with the supplier at no extra cost.",
    "RATE_DISCREPANCY": "We are verifying the contracted rate against the amount charged.",
    "PAYMENT_FAILURE": "Our payments team is checking the transaction.",
    "INVOICE_QUERY": "Our finance team is reviewing the invoice.",
    "TECHNICAL_ISSUE": "Our technical team is investigating.",
}


def _features(text: str, intent: str, supplier_id) -> Counter:
    concepts, _ = extract_concepts(text)
    f = Counter(tokenize(text))
    for c, n in concepts.items():
        f[f"§c:{c}"] += 2 * n  # concepts carry meaning across languages, weight them up
    if intent:
        f[f"§i:{intent}"] += 3
    if supplier_id:
        f[f"§s:{supplier_id}"] += 1
    return f


def _corpus_qs():
    return (Ticket.objects.filter(status__in=[Status.RESOLVED, Status.CLOSED]).exclude(resolution_summary="")
            .select_related("agency", "supplier"))


def _build_index():
    qs = _corpus_qs()
    sig = qs.aggregate(n=Count("id"), m=Max("updated_at"))
    key = (sig["n"], sig["m"].isoformat() if sig["m"] else "")
    if _INDEX.get("key") == key:
        return _INDEX
    tickets = list(qs)
    notes = defaultdict(list)
    for tid, content in TicketNote.objects.filter(ticket__in=tickets).values_list("ticket_id", "content"):
        notes[tid].append(content)
    raw = []
    for t in tickets:
        text = "\n".join([t.title, t.title, t.description, t.resolution_summary, t.resolution_summary, *notes.get(t.pk, [])])
        raw.append((t, _features(text, t.intent, t.supplier_id)))
    df = Counter()
    for _, f in raw:
        df.update(f.keys())
    n = max(1, len(raw))
    idf = {term: math.log((1 + n) / (1 + d)) + 1 for term, d in df.items()}
    docs = []
    for t, f in raw:
        vec = {term: (1 + math.log(c)) * idf[term] for term, c in f.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        docs.append((t, vec, norm))
    _INDEX.clear()
    _INDEX.update(key=key, docs=docs, idf=idf, n=n)
    return _INDEX


def retrieve(ticket: Ticket, k: int = 4, query: str | None = None) -> list[dict]:
    idx = _build_index()
    text = query or f"{ticket.title}\n{ticket.title}\n{ticket.description}"
    f = _features(text, "" if query else ticket.intent, None if query else ticket.supplier_id)
    default_idf = math.log(1 + idx["n"]) + 1
    q = {term: (1 + math.log(c)) * idx["idf"].get(term, default_idf) for term, c in f.items()}
    qn = math.sqrt(sum(v * v for v in q.values())) or 1.0
    scored = []
    for t, vec, norm in idx["docs"]:
        if t.pk == ticket.pk:
            continue
        dot = sum(w * vec[term] for term, w in q.items() if term in vec)
        if dot:
            scored.append((dot / (qn * norm), t, vec))
    scored.sort(key=lambda x: -x[0])
    out = []
    for score, t, vec in scored[:k]:
        if score < MIN_SCORE:
            break
        shared = [term for term in q if term in vec and not term.startswith("§")]
        why = []
        if t.intent == ticket.intent:
            why.append(f"Same intent ({Intent(t.intent).label})")
        if ticket.supplier_id and t.supplier_id == ticket.supplier_id:
            why.append(f"Same supplier ({t.supplier.name})")
        if t.tboh == ticket.tboh:
            why.append(f"Same booking {t.tboh}")
        concepts = [term[3:].replace("_", " ") for term in q if term.startswith("§c:") and term in vec]
        if concepts:
            why.append("Shared concepts: " + ", ".join(concepts[:3]))
        elif shared:
            why.append("Shared words: " + ", ".join(sorted(shared, key=lambda s: -vec[s])[:3]))
        hours = round((t.resolved_at - t.created_at).total_seconds() / 3600, 1) if t.resolved_at else None
        out.append({"ticket_id": str(t.id), "ticket_number": t.ticket_number, "title": t.title, "intent": t.intent,
                    "status": t.status, "agency": t.agency.name, "supplier": t.supplier.name if t.supplier_id else None,
                    "resolution": t.resolution_summary, "resolved_at": t.resolved_at.isoformat() if t.resolved_at else None,
                    "hours_to_resolve": hours, "score": round(score, 3), "why": why})
    return out


def _strip_citations(text: str) -> str:
    return re.sub(r"\s*\[OPS-\d+(?:,\s*OPS-\d+)*\]", "", text)


def _extractive(ticket: Ticket, sources: list[dict]) -> dict:
    groups: dict[str, list[dict]] = {}
    for s in sources:
        key = s["resolution"].strip().rstrip(".")
        groups.setdefault(key, []).append(s)
    ranked = sorted(groups.items(), key=lambda kv: (-len(kv[1]), -max(x["score"] for x in kv[1])))
    guidance = []
    for res, srcs in ranked[:3]:
        cites = ", ".join(x["ticket_number"] for x in srcs)
        guidance.append(f"{res}. [{cites}]")
    hours = [s["hours_to_resolve"] for s in sources if s["hours_to_resolve"] is not None]
    stats = f"{len(sources)} similar resolved case(s)" + (f", median time to resolve {statistics.median(hours):.0f} h" if hours else "")
    top_res, top_srcs = ranked[0]
    top_cites = ", ".join(x["ticket_number"] for x in top_srcs)
    first = top_res[0].lower() + top_res[1:] if top_res else top_res
    answer = (
        f"Dear {ticket.agency.name} team,\n\nThank you for contacting us about booking {ticket.tboh}. "
        f"In similar cases the outcome was: {first} [{top_cites}]. "
        f"{NEXT_STEP.get(ticket.intent, 'We are looking into this and will update you shortly.')}\n\nKind regards,\nTBO Operations"
    )
    return {"answer": answer, "guidance": guidance, "stats": stats}


SYSTEM = """You help a B2B travel operations agent answer a ticket using ONLY the resolved past cases provided.
Rules: never invent facts, amounts, dates or policies that are not in the sources or the ticket; cite every claim taken
from a source with its id in square brackets, e.g. [OPS-10012]; if the sources do not cover the question, say so.
Return JSON keys: answer (a short reply to the agency, with citations), guidance (list of 1-3 short internal bullet
points on what resolved similar cases, each with citations)."""


def suggest_answer(ticket: Ticket, k: int = 4) -> dict:
    rec = ExecutionRecorder("rag_agent", {"ticket_id": str(ticket.id)})
    sources = retrieve(ticket, k=k)
    if not sources:
        out = {"answer": "", "answer_plain": "", "guidance": [], "stats": "No similar resolved cases found.", "sources": [],
               "provider": "local-retrieval", "grounded": False, "confidence": 0.0}
        rec.save(output=out, status="SKIPPED", provider="local-retrieval", model="tfidf-v1", confidence=0.0)
        return out
    allowed = {s["ticket_number"] for s in sources}
    provider, model, status, err = "local-extractive", "tfidf-v1 + extractive", "FALLBACK", ""
    gen = None
    try:
        ctx = "\n".join(f"[{s['ticket_number']}] {s['title']} | intent {s['intent']} | resolution: {s['resolution']}" for s in sources)
        res = get_client().complete_json(
            system=SYSTEM,
            user=f"TICKET {ticket.ticket_number} ({ticket.intent}) for booking {ticket.tboh}:\n{ticket.title}\n{ticket.description[:2000]}\n\nSOURCES:\n{ctx}",
            required_keys=["answer", "guidance"], temperature=0.2,
        )
        ans, guide = str(res.data["answer"]), [str(g) for g in (res.data["guidance"] or [])][:3]
        cited = set(CITE.findall(ans + " ".join(guide)))
        if not cited or not cited <= allowed:
            raise LLMError(f"Citations {sorted(cited)} not grounded in sources {sorted(allowed)}")
        gen = {"answer": ans, "guidance": guide, "stats": f"{len(sources)} similar resolved case(s)"}
        provider, model, status = res.provider, res.model, "SUCCESS"
    except LLMUnavailable:
        pass
    except LLMError as e:
        err = str(e)
    if gen is None:
        gen = _extractive(ticket, sources)
    cited = [n for n in dict.fromkeys(CITE.findall(gen["answer"] + " ".join(gen["guidance"])))]
    conf = round(min(0.95, sources[0]["score"] * 1.6), 2)
    out = {**gen, "answer_plain": _strip_citations(gen["answer"]), "sources": sources, "cited": cited,
           "provider": provider, "model": model, "grounded": True, "confidence": conf}
    ex = rec.save(output={k: out[k] for k in ("answer", "guidance", "cited", "confidence")} | {"sources": [s["ticket_number"] for s in sources]},
                  status=status, provider=provider, model=model, confidence=conf, error=err)
    out["execution_id"] = str(ex.id)
    return out
