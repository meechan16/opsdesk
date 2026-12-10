"""End-to-end API workflow (spec §18). Runs fully offline (no external AI)."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def login(email):
    c = APIClient()
    r = c.post("/api/v1/auth/login", {"email": email, "password": "pw"}, format="json")
    assert r.status_code == 200, r.content
    c.credentials(HTTP_AUTHORIZATION=f"Token {r.json()['token']}")
    return c


def test_full_operations_workflow(world, make_ticket):
    # history: two earlier tickets on the same TBOH
    make_ticket(actor=world["sky_user"], title="Partial refund received")
    make_ticket(actor=world["sky_user"], title="Remaining refund pending")

    # 1. login as agent
    agent = login("priya@x.demo")
    assert agent.get("/api/v1/auth/me").json()["role"] == "AGENT"
    # 2-3. create ticket with classification
    checkin = (timezone.now() + timedelta(hours=10)).isoformat()
    r = agent.post("/api/v1/tickets", {"title": "Refund still not received – third follow-up",
                                       "description": "Remaining refund has not been credited. Guest checks in tonight.",
                                       "agency": str(world["sky"].id), "tboh": "TBOH-78291", "supplier": str(world["alpha"].id),
                                       "checkin_date": checkin, "auto_classify": True}, format="json")
    assert r.status_code == 201, r.content
    t = r.json()
    tid = t["id"]
    assert t["intent"] == "REFUND_DELAY"
    # 4. related tickets
    rel = agent.get(f"/api/v1/tickets/{tid}/related").json()
    assert len([x for x in rel if x["relationship_type"] == "SAME_TBOH"]) == 2
    # 5. assignment (auto on create) with explanation
    assert t["assigned_agent"]["name"] == "Priya Sharma"
    intel = agent.get(f"/api/v1/tickets/{tid}/intelligence").json()
    assert intel["last_assignment"]["routing_reason"]
    # 6. SLA with travel urgency
    sla = agent.get(f"/api/v1/sla/ticket/{tid}").json()
    assert sla["sla_status"] == "AT_RISK" and sla["travel_urgency"] == "HIGH"
    assert sla["escalation"]["recommended"] and sla["escalation"]["reason"] == "UPCOMING_CHECKIN"
    # 7. supplier conversation with explicit recipients
    draft = agent.post("/api/v1/ai/draft-supplier-message", {"ticket_id": tid}, format="json").json()
    assert draft["requires_approval"] and "TBOH-78291" in draft["body"]
    conv = agent.post("/api/v1/conversations", {"conversation_type": "SUPPLIER", "subject": draft["subject"], "ticket_id": tid,
                                                "recipients": [{"email": c.email, "name": c.name, "recipient_type": "SUPPLIER_CONTACT"} for c in world["contacts"]],
                                                "message": draft["body"], "approved": True, "ai_drafted": True}, format="json").json()
    before = sorted(r["email"] for r in conv["recipients"])
    # 8. transfer ticket
    r = agent.post(f"/api/v1/tickets/{tid}/reassign", {"agent_id": str(world["arjun"].id), "reason": "Shift handover"}, format="json")
    assert r.json()["assigned_agent"]["name"] == "Arjun Mehta"
    # 9. recipients unchanged
    after = sorted(r["email"] for r in agent.get(f"/api/v1/conversations/{conv['id']}").json()["recipients"])
    assert before == after
    # 10. escalate
    r = agent.post("/api/v1/escalations", {"ticket_id": tid, "reason": "UPCOMING_CHECKIN", "details": "Check-in tonight"}, format="json")
    assert r.status_code == 201
    detail = agent.get(f"/api/v1/tickets/{tid}").json()
    assert detail["status"] == "ESCALATED" and detail["assigned_agent"]["name"] == "Vikram Rao"
    # 11. timeline
    actions = [i["action"] for i in agent.get(f"/api/v1/tickets/{tid}/timeline").json()]
    for a in ["ticket_created", "ai_classifier", "ticket_assigned", "conversation_created", "ticket_reassigned", "escalation_triggered"]:
        assert a in actions, a
    # 12-13. lead dashboard and insights
    lead = login("lead@x.demo")
    ov = lead.get("/api/v1/dashboard/overview").json()
    assert ov["kpis"]["escalated"] == 1 and ov["kpis"]["open"] == 3
    ins = lead.get("/api/v1/insights/overview").json()
    f = next(x for x in ins["findings"] if x["id"] == "supplier-refund-concentration")
    assert "Hotel Supplier Alpha" in f["title"] and f["metric"]["share_pct"] == 100
