"""Routing Recommendation Agent: explains the deterministic engine's choice.
The final assignment is always performed by tickets.routing / tickets.services."""
from tickets import routing

from .base import ExecutionRecorder


def recommend(ticket) -> dict:
    rec = ExecutionRecorder("routing_agent", {"ticket_id": str(ticket.id)})
    result = routing.recommend(ticket)
    best = result["recommended"]
    if best:
        lines = [f"Recommend {best['name']} (score {best['score']})."] + [f"• {r}" for r in best["reasons"]]
        runner = next((c for c in result["candidates"][1:] if c["eligible"]), None)
        if runner:
            lines.append(f"Runner-up: {runner['name']} (score {runner['score']}).")
        excluded = [c for c in result["candidates"] if not c["eligible"]]
        if excluded:
            lines.append(f"{len(excluded)} agent(s) excluded: " + "; ".join(f"{c['name']} — {c['exclusion']}" for c in excluded[:4]))
        result["narrative"] = "\n".join(lines)
    else:
        result["narrative"] = result["explanation"]
    rec.save(output={"recommended": best["name"] if best else None, "score": best["score"] if best else None},
             status="SUCCESS", provider="deterministic", model="weighted-routing-v1", confidence=1.0)
    return result
