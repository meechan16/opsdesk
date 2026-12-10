"""AI -> human email handoff, guided cancellation & refund workflow, RAG suggested answers."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core import mail
from django.utils import timezone

from audit.models import ActivityLog
from conversations.models import Conversation, Message
from ops.models import EmailNotification, RefundCase
from tickets.models import Ticket

from .conftest import client_for

pytestmark = pytest.mark.django_db


def _vague(world, **kw):
    return client_for(world["priya"]).post("/api/v1/tickets", {"title": "Hello", "description": "Please call me back",
                                                               "agency": str(world["sky"].id), "tboh": "TBOH-44444", "auto_classify": True, **kw}, format="json")


# ---------------------------------------------------------------- 1. AI -> human handoff
def test_low_confidence_emails_a_human_and_is_audited(world):
    r = _vague(world)
    t = Ticket.objects.get(pk=r.json()["id"])
    assert t.classification_status == "NEEDS_REVIEW"
    e = EmailNotification.objects.get(ticket=t, kind="ai_handoff")
    assert e.to == ["ops-triage@tbo.demo"]
    assert e.delivery_status == "SIMULATED"  # no EMAIL_HOST configured => honest label, nothing sent
    assert t.ticket_number in e.subject and "below the 60% threshold" in e.body and "Please call me back" in e.body
    log = ActivityLog.objects.get(ticket=t, action="ai_handoff")
    assert "[simulated delivery]" in log.summary and log.metadata["email_id"] == str(e.id)
    # visible on the staff timeline, hidden from the agency
    tl = client_for(world["priya"]).get(f"/api/v1/tickets/{t.id}/timeline").json()
    assert any(i["action"] == "ai_handoff" for i in tl)
    tl_agency = client_for(world["sky_user"]).get(f"/api/v1/tickets/{t.id}/timeline").json()
    assert not any(i["action"] == "ai_handoff" for i in tl_agency)


def test_confident_classification_does_not_hand_off(world):
    client_for(world["priya"]).post("/api/v1/tickets", {"title": "Refund still pending", "description": "Refund for cancelled booking not received",
                                                        "agency": str(world["sky"].id), "tboh": "TBOH-11111", "auto_classify": True}, format="json")
    assert not EmailNotification.objects.exists()


def test_handoff_is_once_per_ticket_and_respects_settings(world):
    from agents import orchestrator
    from directory.config_service import set_setting

    t = Ticket.objects.get(pk=_vague(world).json()["id"])
    orchestrator.classify_ticket(t, force=True)  # still low confidence; no duplicate email
    assert EmailNotification.objects.filter(ticket=t).count() == 1
    set_setting("automation", {"handoff_email_enabled": True, "handoff_email": "night-desk@tbo.demo"})
    t2 = Ticket.objects.get(pk=_vague(world, tboh="TBOH-44445").json()["id"])
    assert EmailNotification.objects.get(ticket=t2).to == ["night-desk@tbo.demo"]
    set_setting("automation", {"handoff_email_enabled": False})
    t3 = Ticket.objects.get(pk=_vague(world, tboh="TBOH-44446").json()["id"])
    assert not EmailNotification.objects.filter(ticket=t3).exists()
    assert t3.classification_status == "NEEDS_REVIEW"  # still flagged in the app


def test_handoff_uses_smtp_when_configured(world, settings):
    settings.EMAIL_HOST = "smtp.example.test"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    t = Ticket.objects.get(pk=_vague(world).json()["id"])
    e = EmailNotification.objects.get(ticket=t)
    assert e.delivery_status == "SENT" and len(mail.outbox) == 1 and mail.outbox[0].to == ["ops-triage@tbo.demo"]


def test_manual_handoff_endpoint(world, make_ticket):
    t = make_ticket()
    c = client_for(world["priya"])
    r = c.post(f"/api/v1/tickets/{t.id}/handoff", {"reason": "Agency is threatening to churn"}, format="json")
    assert r.status_code == 201 and r.json()["delivery_status"] == "SIMULATED"
    d = c.get(f"/api/v1/tickets/{t.id}/handoff").json()
    assert d["smtp_configured"] is False and len(d["emails"]) == 1 and "churn" in d["emails"][0]["body"]
    assert client_for(world["sky_user"]).post(f"/api/v1/tickets/{t.id}/handoff").status_code == 403


# ---------------------------------------------------------------- 2. cancellation & refund workflow
def _refund_ticket(make_ticket, lcd_hours=30):
    return make_ticket(title="Cancel booking", description="Please cancel the booking and refund", intent="CANCELLATION_REQUEST",
                       category="CANCELLATION", lcd=timezone.now() + timedelta(hours=lcd_hours))


def test_refund_workflow_end_to_end_with_approvals(world, make_ticket):
    t = _refund_ticket(make_ticket)
    snapshot = {f: getattr(t, f) for f in ("tboh", "checkin_date", "lcd", "supplier_id", "agency_id")}
    c = client_for(world["priya"])
    url = f"/api/v1/tickets/{t.id}/refund-case"
    d = c.get(url).json()
    assert d["case"] is None and d["can_start"] and d["policy_suggestion"]["outcome"] == "FREE" and d["booking_modified"] is False

    d = c.post(url, {"booking_amount": "480", "currency": "usd"}, format="json").json()
    assert d["case"]["stage"] == "POLICY_CHECK" and d["case"]["currency"] == "USD"
    d = c.post(url, {"action": "check_policy"}, format="json").json()
    assert d["case"]["policy_outcome"] == "FREE" and d["case"]["expected_refund"] == "480.00" and d["case"]["stage"] == "SUPPLIER_REQUEST"

    # supplier email is never sent without explicit approval
    r = c.post(url, {"action": "request_cancellation"}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "approval_required"
    assert not Conversation.objects.filter(ticket=t).exists()
    d = c.post(url, {"action": "request_cancellation", "approved": True}, format="json").json()
    assert d["case"]["stage"] == "AWAITING_SUPPLIER" and d["case"]["refund_status"] == "REQUESTED"
    conv = Conversation.objects.get(pk=d["case"]["supplier_conversation_id"])
    msg = conv.messages.get()
    assert conv.conversation_type == "SUPPLIER" and msg.approved_by == world["priya"] and msg.delivery_status == "SIMULATED_DELIVERED"
    assert t.tboh in msg.content

    d = c.post(url, {"action": "confirm_cancellation", "supplier_reference": "CXL-99812"}, format="json").json()
    assert d["case"]["stage"] == "REFUND_TRACKING" and d["case"]["refund_status"] == "PROCESSING" and d["case"]["refund_expected_by"]
    r = c.post(url, {"action": "update_refund", "refund_status": "REFUNDED", "refund_amount": "999"}, format="json")
    assert r.status_code == 400  # cannot exceed booking amount
    d = c.post(url, {"action": "update_refund", "refund_status": "REFUNDED"}, format="json").json()
    assert d["case"]["refund_amount"] == "480.00" and d["case"]["stage"] == "NOTIFY_AGENCY"
    assert "480.00" in d["drafts"]["agency_notice"]["body"] and "CXL-99812" in d["drafts"]["agency_notice"]["body"]

    assert c.post(url, {"action": "notify_agency"}, format="json").status_code == 400
    d = c.post(url, {"action": "notify_agency", "approved": True}, format="json").json()
    assert d["case"]["stage"] == "COMPLETED" and all(s["state"] == "done" for s in d["steps"])
    assert "480.00" in d["suggested_resolution"]
    agency_conv = Conversation.objects.get(pk=d["case"]["agency_conversation_id"])
    assert agency_conv.messages.get().visibility == Message.Visibility.EXTERNAL_MESSAGE

    # The booking itself was never touched
    t.refresh_from_db()
    assert {f: getattr(t, f) for f in snapshot} == snapshot
    actions = set(ActivityLog.objects.filter(ticket=t, action__startswith="refund_").values_list("action", flat=True))
    assert actions == {"refund_started", "refund_policy_checked", "refund_cancellation_requested", "refund_supplier_confirmed",
                       "refund_status_updated", "refund_agency_notified"}
    # agency sees refund progress on its timeline, but not the internal policy check
    agency_tl = {i["action"] for i in client_for(world["sky_user"]).get(f"/api/v1/tickets/{t.id}/timeline").json()}
    assert "refund_status_updated" in agency_tl and "refund_policy_checked" not in agency_tl


def test_refund_policy_penalty_after_lcd_and_partial_refund(world, make_ticket):
    t = _refund_ticket(make_ticket, lcd_hours=-5)
    c = client_for(world["priya"])
    url = f"/api/v1/tickets/{t.id}/refund-case"
    assert c.get(url).json()["policy_suggestion"]["outcome"] == "PENALTY"
    c.post(url, {"booking_amount": "500"}, format="json")
    d = c.post(url, {"action": "check_policy", "penalty_amount": "120"}, format="json").json()
    assert d["case"]["policy_outcome"] == "PENALTY" and d["case"]["expected_refund"] == "380.00"
    assert "waiver" in d["drafts"]["supplier_request"]["body"]
    # steps cannot be skipped
    r = c.post(url, {"action": "update_refund", "refund_status": "REFUNDED"}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_stage"
    c.post(url, {"action": "request_cancellation", "approved": True}, format="json")
    c.post(url, {"action": "confirm_cancellation", "supplier_reference": "X1"}, format="json")
    assert c.post(url, {"action": "update_refund", "refund_status": "PARTIAL"}, format="json").status_code == 400  # amount required
    d = c.post(url, {"action": "update_refund", "refund_status": "PARTIAL", "refund_amount": "380"}, format="json").json()
    assert d["case"]["refund_status"] == "PARTIAL" and "partial refund" in d["drafts"]["agency_notice"]["body"]
    assert RefundCase.objects.get(ticket=t).refund_amount == Decimal("380.00")


def test_refund_workflow_rules(world, make_ticket):
    t = _refund_ticket(make_ticket)
    url = f"/api/v1/tickets/{t.id}/refund-case"
    assert client_for(world["sky_user"]).post(url, {}, format="json").status_code == 403  # staff only
    c = client_for(world["priya"])
    assert c.post(url, {"action": "check_policy"}, format="json").status_code == 400  # no case yet
    c.post(url, {}, format="json")
    assert c.post(url, {}, format="json").json()["error"]["code"] == "duplicate_case"
    nosup = make_ticket(supplier=None, intent="CANCELLATION_REQUEST", category="CANCELLATION", tboh="TBOH-55555")
    u2 = f"/api/v1/tickets/{nosup.id}/refund-case"
    c.post(u2, {}, format="json")
    c.post(u2, {"action": "check_policy"}, format="json")
    assert c.post(u2, {"action": "request_cancellation", "approved": True}, format="json").json()["error"]["code"] == "no_supplier"


# ---------------------------------------------------------------- 3. RAG suggested answers
def _history(world, make_ticket):
    from tickets.services import resolve_ticket

    rows = [
        ("Refund not credited for cancelled room", "Cancelled within free cancellation but refund not received yet.", "REFUND_DELAY",
         "Refund was stuck in the supplier's finance batch; escalated to their account manager and credited within 48 hours."),
        ("Refund pending for two weeks", "Supplier promised refund, still nothing in wallet.", "REFUND_DELAY",
         "Supplier issued a credit note instead of cash; agency accepted the credit note."),
        ("Invoice GST number wrong", "Please correct the GST number on the invoice.", "INVOICE_QUERY",
         "GST number corrected on the agency profile and invoice reissued."),
    ]
    out = []
    for i, (title, desc, intent, res) in enumerate(rows):
        t = make_ticket(title=title, description=desc, intent=intent, tboh=f"TBOH-7000{i}")
        resolve_ticket(t, world["priya"], res)
        out.append(Ticket.objects.get(pk=t.pk))
    return out


def test_rag_retrieves_similar_resolved_tickets_with_citations(world, make_ticket):
    hist = _history(world, make_ticket)
    t = make_ticket(title="Refund still not received", description="Our refund for the cancelled booking has not been credited.", tboh="TBOH-80000")
    r = client_for(world["priya"]).post(f"/api/v1/tickets/{t.id}/suggested-answer")
    assert r.status_code == 200
    d = r.json()
    nums = [s["ticket_number"] for s in d["sources"]]
    assert set(nums[:2]) == {hist[0].ticket_number, hist[1].ticket_number}
    assert hist[2].ticket_number not in nums[:2]  # invoice case ranks below the refund precedents
    assert d["provider"] == "local-extractive" and d["grounded"]
    assert d["cited"] and set(d["cited"]) <= set(nums)  # every citation points at a retrieved source
    assert "[OPS-" in d["answer"] and "[OPS-" not in d["answer_plain"]
    assert any("credited within 48 hours" in g or "credit note" in g for g in d["guidance"])
    assert ActivityLog.objects.filter(ticket=t, action="ai_rag_answer").exists()
    assert t.ticket_number not in nums  # never cites itself


def test_rag_is_multilingual_via_concepts(world, make_ticket):
    hist = _history(world, make_ticket)
    t = make_ticket(title="Refund abhi tak nahi mila", description="Booking cancel kiya tha, paise wapas nahi aaye", tboh="TBOH-80001")
    d = client_for(world["priya"]).post(f"/api/v1/tickets/{t.id}/suggested-answer").json()
    assert d["sources"] and d["sources"][0]["ticket_number"] in {hist[0].ticket_number, hist[1].ticket_number}


def test_rag_uses_llm_when_configured_and_rejects_ungrounded_citations(world, make_ticket, settings, monkeypatch):
    from agents import llm, rag

    hist = _history(world, make_ticket)
    t = make_ticket(title="Refund still not received", description="Refund not credited.", tboh="TBOH-80002")
    settings.LLM_API_KEY = "test-key"
    good = hist[0].ticket_number

    def fake(self, **kw):
        assert "SOURCES" in kw["user"] and good in kw["user"]
        return llm.LLMResult({"answer": f"Similar refunds were credited within 48 hours [{good}].", "guidance": [f"Escalate to account manager [{good}]"]},
                             "openai-compatible", "test-model", 5)

    monkeypatch.setattr(llm.LLMClient, "complete_json", fake)
    d = rag.suggest_answer(t)
    assert d["provider"] == "openai-compatible" and d["cited"] == [good]

    def hallucinate(self, **kw):
        return llm.LLMResult({"answer": "Refunds take 2 days [OPS-99999].", "guidance": []}, "openai-compatible", "test-model", 5)

    monkeypatch.setattr(llm.LLMClient, "complete_json", hallucinate)
    d = rag.suggest_answer(t)
    assert d["provider"] == "local-extractive" and "OPS-99999" not in d["answer"]


def test_rag_without_history(world, make_ticket):
    t = make_ticket()
    d = client_for(world["priya"]).post(f"/api/v1/tickets/{t.id}/suggested-answer").json()
    assert d["sources"] == [] and d["grounded"] is False
    assert client_for(world["sky_user"]).post(f"/api/v1/tickets/{t.id}/suggested-answer").status_code == 403
