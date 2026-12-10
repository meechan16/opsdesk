"""Backend tests covering the 15 required areas."""
from datetime import timedelta

import pytest
from django.utils import timezone

from audit.models import ActivityLog
from config.exceptions import BusinessRuleError
from conversations import services as conv_services
from conversations.models import Conversation
from tickets import routing, services, sla
from tickets.models import AssignmentHistory, Escalation, Ticket, TicketRelationship

from .conftest import client_for

pytestmark = pytest.mark.django_db


# 1. Ticket creation -----------------------------------------------------------
def test_ticket_creation_via_api_runs_pipeline(world):
    c = client_for(world["priya"])
    r = c.post("/api/v1/tickets", {"title": "Refund still pending", "description": "Refund for cancelled booking not received",
                                   "agency": str(world["sky"].id), "tboh": "TBOH-11111", "auto_classify": True}, format="json")
    assert r.status_code == 201, r.content
    d = r.json()
    assert d["ticket_number"].startswith("OPS-")
    assert d["intent"] == "REFUND_DELAY"
    assert d["sla"]["sla_status"] in ("ON_TRACK", "AT_RISK")
    assert d["assigned_agent"]["name"] == "Priya Sharma"  # region + expertise + seniority


def test_ticket_creation_validates_tboh(world):
    r = client_for(world["priya"]).post("/api/v1/tickets", {"title": "x", "description": "y", "agency": str(world["sky"].id), "tboh": "123"}, format="json")
    assert r.status_code == 400
    assert "error" in r.json()


# 2. Status transitions --------------------------------------------------------
def test_status_transitions_enforced(world, make_ticket):
    t = make_ticket()
    services.transition(t, "PENDING", world["priya"])
    services.transition(t, "RESOLVED", world["priya"])
    services.transition(t, "CLOSED", world["priya"])
    with pytest.raises(BusinessRuleError):
        services.transition(Ticket.objects.get(pk=t.pk), "OPEN", world["priya"])
    r = client_for(world["priya"]).patch(f"/api/v1/tickets/{t.id}", {"status": "PENDING"}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_transition"


# 3. Linking by TBOH -----------------------------------------------------------
def test_tickets_linked_by_tboh_without_merging(world, make_ticket):
    a = make_ticket()
    b = make_ticket(title="Second follow-up")
    c = make_ticket(title="Third follow-up")
    assert TicketRelationship.objects.filter(relationship_type="SAME_TBOH").count() == 3
    related = services.related_tickets(c)
    nums = {r["ticket_number"] for r in related if r["relationship_type"] == "SAME_TBOH"}
    assert nums == {a.ticket_number, b.ticket_number}
    assert Ticket.objects.count() == 3  # never merged


def test_manual_link(world, make_ticket):
    a = make_ticket()
    b = make_ticket(tboh="TBOH-22222")
    r = client_for(world["priya"]).post(f"/api/v1/tickets/{a.id}/link", {"target": b.ticket_number, "note": "same guest"}, format="json")
    assert r.status_code == 201
    assert any(x["relationship_type"] == "MANUAL" for x in r.json())


# 4. Agency isolation ----------------------------------------------------------
def test_agency_cannot_see_other_agency_tickets(world, make_ticket):
    t = make_ticket()
    hc = client_for(world["hor_user"])
    assert hc.get(f"/api/v1/tickets/{t.id}").status_code == 404
    assert hc.get("/api/v1/tickets").json()["count"] == 0
    assert hc.get(f"/api/v1/agencies/{world['sky'].id}").status_code == 404
    sc = client_for(world["sky_user"])
    assert sc.get(f"/api/v1/tickets/{t.id}").status_code == 200


def test_agency_user_ticket_is_forced_to_own_agency(world):
    r = client_for(world["sky_user"]).post("/api/v1/tickets", {"title": "Need invoice", "description": "Please share GST invoice",
                                                              "agency": str(world["hor"].id), "tboh": "TBOH-33333", "auto_classify": True}, format="json")
    assert r.status_code == 201
    assert r.json()["agency"] == str(world["sky"].id)


# 5. Role-based access ---------------------------------------------------------
def test_rbac_backend_enforced(world, make_ticket):
    t = make_ticket()
    agency = client_for(world["sky_user"])
    assert agency.post(f"/api/v1/tickets/{t.id}/assign", {}, format="json").status_code == 403
    assert agency.get("/api/v1/dashboard/overview").status_code == 403
    assert agency.get("/api/v1/audit-logs").status_code == 403
    assert agency.post("/api/v1/escalations", {"ticket_id": str(t.id), "reason": "SLA_BREACH"}, format="json").status_code == 403
    agent = client_for(world["priya"])
    assert agent.get("/api/v1/insights/suppliers").status_code == 403  # limited insights
    assert agent.patch(f"/api/v1/team/{world['arjun'].id}", {"max_workload": 3}, format="json").status_code == 403
    assert client_for(world["lead"]).patch(f"/api/v1/team/{world['arjun'].id}", {"max_workload": 3}, format="json").status_code == 200
    esc = services.escalate(t, reason="SLA_BREACH", details="", actor=world["priya"])
    assert agent.post(f"/api/v1/escalations/{esc.id}/resolve", {"resolution_notes": "x"}, format="json").status_code == 403


# 6. Routing algorithm ---------------------------------------------------------
def test_routing_scores_multiple_dimensions(world):
    weights = {"region": 30, "country": 10, "availability": 20, "expertise": 25, "priority_fit": 15, "workload_penalty": 30}
    cands = [
        routing.Candidate("1", "Regional expert", "South Asia", ["India"], ["REFUND_DELAY"], "AVAILABLE", 10, 2, 2),
        routing.Candidate("2", "Wrong region", "Europe", ["UK"], ["REFUND_DELAY"], "AVAILABLE", 10, 0, 2),
        routing.Candidate("3", "No expertise", "South Asia", ["India"], [], "AVAILABLE", 10, 0, 2),
        routing.Candidate("4", "Offline", "South Asia", ["India"], ["REFUND_DELAY"], "OFFLINE", 10, 0, 3),
    ]
    res = routing.score_candidates(candidates=cands, agency_region="South Asia", agency_country="India", intent="REFUND_DELAY",
                                   category="PAYMENT", priority="HIGH", weights=weights)
    assert res[0].candidate.name == "Regional expert"
    assert any("region" in r for r in res[0].reasons) and any("expertise" in r for r in res[0].reasons)
    off = next(r for r in res if r.candidate.name == "Offline")
    assert not off.eligible and "Unavailable" in off.exclusion


def test_unavailable_agents_never_auto_assigned(world, make_ticket):
    t = make_ticket()
    assert t.assigned_agent != world["away"]
    with pytest.raises(BusinessRuleError):
        services.reassign(t, world["away"], world["lead"])


# 7. Workload constraints ------------------------------------------------------
def test_workload_limit_leaves_ticket_unassigned(world, make_ticket):
    from accounts.models import User

    User.objects.filter(role="AGENT").update(max_workload=1)
    make_ticket(tboh="TBOH-1"); make_ticket(tboh="TBOH-2"); make_ticket(tboh="TBOH-3")
    t4 = make_ticket(tboh="TBOH-4")
    assert t4.assigned_agent is None
    assert ActivityLog.objects.filter(ticket=t4, action="routing_no_candidate").exists()


# 8. SLA calculations ----------------------------------------------------------
def test_sla_travel_urgency_and_states():
    now = timezone.now()
    policy = {"CRITICAL": {"response": 15, "resolution": 120}, "HIGH": {"response": 30, "resolution": 240},
              "MEDIUM": {"response": 120, "resolution": 1440}, "LOW": {"response": 480, "resolution": 4320}}
    th = {"critical_checkin_hours": 6, "high_checkin_hours": 24, "high_lcd_hours": 12, "high_sla_remaining_fraction": 0.2,
          "medium_checkin_hours": 72, "medium_sla_remaining_fraction": 0.5}
    base = dict(priority="HIGH", created_at=now - timedelta(minutes=10), status="OPEN", intent="CHECKIN_ISSUE",
                lcd=None, first_response_at=now, resolved_at=None, now=now, policy=policy, thresholds=th)
    ev = sla.evaluate(**base, checkin_date=now + timedelta(hours=10))
    assert ev.travel_urgency == "HIGH" and ev.sla_status == "AT_RISK" and ev.escalation_recommended
    assert sla.evaluate(**base, checkin_date=now + timedelta(hours=4)).travel_urgency == "CRITICAL"
    assert sla.evaluate(**base, checkin_date=now + timedelta(days=10)).sla_status == "ON_TRACK"
    assert sla.evaluate(**{**base, "created_at": now - timedelta(hours=5)}, checkin_date=None).sla_status == "BREACHED"
    assert sla.evaluate(**{**base, "status": "PENDING"}, checkin_date=None).sla_status == "PAUSED"
    lcd_passed = sla.evaluate(**{**base, "intent": "CANCELLATION_REQUEST", "lcd": now - timedelta(hours=1)}, checkin_date=None)
    assert lcd_passed.travel_urgency == "CRITICAL"
    assert ev.resolution_deadline == base["created_at"] + timedelta(minutes=240)


# 9. Escalation transitions ----------------------------------------------------
def test_escalation_updates_owner_status_and_timeline(world, make_ticket):
    t = make_ticket()
    prev = t.assigned_agent
    with pytest.raises(BusinessRuleError):
        services.escalate(t, reason="", details="", actor=world["priya"])
    esc = services.escalate(t, reason="UPCOMING_CHECKIN", details="Guest arrives tomorrow", actor=world["priya"])
    t.refresh_from_db()
    assert t.status == "ESCALATED" and t.assigned_agent == world["manager"] and esc.previous_owner == prev
    assert AssignmentHistory.objects.filter(ticket=t, method="ESCALATION").exists()
    assert ActivityLog.objects.filter(ticket=t, action="escalation_triggered").exists()
    with pytest.raises(BusinessRuleError):
        services.escalate(t, reason="SLA_BREACH", details="", actor=world["priya"])
    services.resolve_escalation(esc, world["manager"], notes="Supplier confirmed", resolve_ticket_too=True)
    t.refresh_from_db()
    assert t.status == "RESOLVED" and Escalation.objects.get(pk=esc.pk).status == "RESOLVED"


# 10. Conversation creation ----------------------------------------------------
def test_conversation_creation_with_recipients(world, make_ticket):
    t = make_ticket()
    r = client_for(world["priya"]).post("/api/v1/conversations", {
        "conversation_type": "SUPPLIER", "subject": "Refund status", "ticket_id": str(t.id),
        "recipients": [{"email": c.email, "name": c.name, "recipient_type": "SUPPLIER_CONTACT"} for c in world["contacts"]],
        "message": "Please confirm refund status", "approved": True,
    }, format="json")
    assert r.status_code == 201, r.content
    conv = Conversation.objects.get(pk=r.json()["id"])
    assert conv.recipients.count() == 2
    assert conv.messages.get().delivery_status == "SIMULATED_DELIVERED"


def test_external_message_requires_approval(world, make_ticket):
    t = make_ticket()
    conv = conv_services.create_conversation(actor=world["priya"], conversation_type="SUPPLIER", subject="s", ticket=t,
                                             recipients=[{"email": "x@alpha.demo"}])
    with pytest.raises(BusinessRuleError):
        conv_services.send_message(conv, world["priya"], content="hi", visibility="EXTERNAL_MESSAGE", approved=False)


# 11. Recipient persistence after reassignment --------------------------------
def test_recipients_survive_ticket_transfer(world, make_ticket):
    t = make_ticket()
    conv = conv_services.create_conversation(actor=world["priya"], conversation_type="SUPPLIER", subject="s", ticket=t,
                                             recipients=[{"email": c.email, "name": c.name} for c in world["contacts"]])
    before = sorted(conv.recipients.values_list("email", flat=True))
    services.reassign(t, world["arjun"], world["lead"], reason="Shift change")
    services.reassign(Ticket.objects.get(pk=t.pk), world["omar"], world["lead"])
    after = sorted(Conversation.objects.get(pk=conv.pk).recipients.values_list("email", flat=True))
    assert before == after and len(after) == 2
    assert ActivityLog.objects.filter(ticket=t, action="ticket_reassigned").count() == 2


# 12. Internal note privacy ----------------------------------------------------
def test_internal_notes_hidden_from_agency(world, make_ticket):
    t = make_ticket(actor=world["sky_user"])
    services.add_note(t, world["priya"], "Supplier is unreliable – internal", "INTERNAL_NOTE")
    services.add_note(t, world["priya"], "We are chasing the supplier", "EXTERNAL_MESSAGE")
    conv = conv_services.create_conversation(actor=world["priya"], conversation_type="AGENCY", subject="Update", ticket=t,
                                             recipients=[{"email": "a@sky.demo"}])
    conv_services.send_message(conv, world["priya"], content="secret internal", visibility="INTERNAL_NOTE")
    conv_services.send_message(conv, world["priya"], content="public update", visibility="EXTERNAL_MESSAGE", approved=True)
    ac = client_for(world["sky_user"])
    timeline = ac.get(f"/api/v1/tickets/{t.id}/timeline").json()
    texts = " ".join(i["summary"] for i in timeline)
    assert "We are chasing" in texts and "unreliable" not in texts and all(not i["is_internal"] for i in timeline)
    msgs = ac.get(f"/api/v1/conversations/{conv.id}/messages").json()
    assert [m["content"] for m in msgs] == ["public update"]
    staff = client_for(world["priya"]).get(f"/api/v1/tickets/{t.id}/timeline").json()
    assert "unreliable" in " ".join(i["summary"] for i in staff)


# 13. Insights calculations ----------------------------------------------------
def test_insights_computed_from_records(world, make_ticket):
    from analytics import metrics
    from agents.insights_agent import generate_findings

    for i in range(4):
        make_ticket(tboh=f"TBOH-9{i}000")
    make_ticket(tboh="TBOH-80000", supplier=None)
    f = metrics.parse_filters({"days": 30})
    findings = generate_findings(f)
    sup = next(x for x in findings if x["id"] == "supplier-refund-concentration")
    assert sup["metric"] == {"share_pct": 80, "count": 4, "total": 5, "previous": 0}
    assert "80%" in sup["title"]
    dist = {d["key"]: d["count"] for d in metrics.distribution(metrics.base_qs(f), "intent")}
    assert dist["REFUND_DELAY"] == 5
    r = client_for(world["lead"]).get("/api/v1/insights/overview?supplier=" + str(world["alpha"].id))
    assert r.json()["totals"]["tickets"] == 4


# 14. Audit event generation ---------------------------------------------------
def test_audit_events_generated(world, make_ticket):
    t = make_ticket()
    services.update_ticket(t, {"priority": "HIGH"}, world["priya"])
    services.reassign(Ticket.objects.get(pk=t.pk), world["arjun"], world["lead"])
    actions = set(ActivityLog.objects.filter(ticket=t).values_list("action", flat=True))
    assert {"ticket_created", "ticket_assigned", "priority_changed", "ticket_reassigned", "ai_classifier", "ai_context"} <= actions
    r = client_for(world["lead"]).get(f"/api/v1/audit-logs?ticket={t.ticket_number}")
    assert r.json()["count"] >= 5


# 15. AI fallback behaviour ----------------------------------------------------
def test_ai_falls_back_when_provider_fails(world, settings, monkeypatch):
    import requests

    from agents import classifier
    from agents.models import AIExecution

    settings.LLM_API_KEY = "test-key"
    settings.LLM_MAX_RETRIES = 0

    def boom(*a, **k):
        raise requests.ConnectionError("provider down")

    monkeypatch.setattr(requests, "post", boom)
    out = classifier.classify("Guest denied check-in", "Hotel says reservation not found, guest waiting at front desk", use_cache=False)
    assert out["intent"] == "CHECKIN_ISSUE" and out["provider"] == "local-rules"
    ex = AIExecution.objects.get(pk=out["execution_id"])
    assert ex.status == "FALLBACK" and "provider down" in ex.error


def test_low_confidence_flags_manual_review(world):
    r = client_for(world["priya"]).post("/api/v1/tickets", {"title": "Hello", "description": "Please call me back",
                                                            "agency": str(world["sky"].id), "tboh": "TBOH-44444", "auto_classify": True}, format="json")
    assert r.json()["classification_status"] == "NEEDS_REVIEW"
