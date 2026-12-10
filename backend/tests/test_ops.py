"""Tests for the gap-closing features: export, change feed, archival, unassign, region view,
conversation-mined themes, regional calendar, webhooks, macros, CSAT and the supplier portal."""
import csv
import io
import json
from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone

from conversations import services as conv_services
from ops.models import CSATResponse, Macro, WebhookDelivery, WebhookEndpoint
from tickets import services as ts
from tickets import sla
from tickets.models import IssueTheme, Ticket

from .conftest import client_for


def _body(resp) -> str:
    return b"".join(resp.streaming_content).decode()


# ---------------------------------------------------------------- export / changes
def test_export_is_uncapped_and_scoped(world, make_ticket):
    for i in range(230):  # above the 200-row page cap of the list API
        Ticket.objects.create(ticket_number=f"OPS-{20000 + i}", title=f"Bulk {i}", description="x", agency=world["sky"], tboh="TBOH-1111",
                              category="ACCOUNT", intent="GENERAL_INQUIRY", priority="LOW", created_at=timezone.now())
    make_ticket(agency=world["hor"], tboh="TBOH-2222")
    r = client_for(world["lead"]).get("/api/v1/tickets/export?as=csv")
    assert r.status_code == 200 and r["X-Total-Rows"] == "231"
    rows = list(csv.reader(io.StringIO(_body(r))))
    assert rows[0][0] == "ticket_number" and len(rows) == 232
    # agency users only ever export their own agency
    r = client_for(world["hor_user"]).get("/api/v1/tickets/export?as=jsonl")
    lines = [json.loads(x) for x in _body(r).splitlines()]
    assert len(lines) == 1 and lines[0]["agency"] == "Horizon Holidays"


def test_export_respects_filters(world, make_ticket):
    make_ticket(priority="HIGH")
    make_ticket(priority="LOW", tboh="TBOH-99999")
    r = client_for(world["priya"]).get("/api/v1/tickets/export?as=csv&priority=HIGH")
    assert r["X-Total-Rows"] == "1"


def test_change_feed_is_resumable(world, make_ticket):
    a, b = make_ticket(), make_ticket(tboh="TBOH-12345")
    c = client_for(world["lead"])
    r = c.get("/api/v1/tickets/changes?limit=1").json()
    assert len(r["results"]) == 1 and r["has_more"]
    r2 = c.get(f"/api/v1/tickets/changes?limit=10&cursor={r['next_cursor']}").json()
    ids = {x["id"] for x in r["results"] + r2["results"]}
    assert {str(a.id), str(b.id)} <= ids
    ts.update_ticket(a, {"priority": "HIGH"}, world["priya"])
    r3 = c.get(f"/api/v1/tickets/changes?cursor={r2['next_cursor']}").json()
    assert [x["id"] for x in r3["results"]] == [str(a.id)]
    assert client_for(world["sky_user"]).get("/api/v1/tickets/changes").status_code == 403


# ---------------------------------------------------------------- archival
def test_archival_hides_old_closed_tickets_but_keeps_them(world, make_ticket):
    t = make_ticket()
    Ticket.objects.filter(pk=t.pk).update(status="CLOSED", resolved_at=timezone.now() - timedelta(days=120))
    fresh = make_ticket(tboh="TBOH-55555")
    lead = client_for(world["lead"])
    assert lead.get("/api/v1/tickets/archival").json()["eligible_now"] == 1
    assert client_for(world["manager"]).post("/api/v1/tickets/archival").status_code == 403
    res = lead.post("/api/v1/tickets/archival").json()
    assert res["archived"] == 1
    live = {x["id"] for x in lead.get("/api/v1/tickets?page_size=200").json()["results"]}
    assert str(t.id) not in live and str(fresh.id) in live
    archived = lead.get("/api/v1/tickets?archived=true").json()["results"]
    assert [x["id"] for x in archived] == [str(t.id)]
    assert lead.get(f"/api/v1/tickets/{t.ticket_number}").status_code == 200  # still reachable
    assert lead.get("/api/v1/tickets/export?include_archived=true")["X-Total-Rows"] == "2"


# ---------------------------------------------------------------- routing views
def test_unassign_returns_ticket_to_triage(world, make_ticket):
    t = make_ticket()
    ts.assign(t, world["priya"], world["lead"])
    c = client_for(world["priya"])
    r = c.post(f"/api/v1/tickets/{t.id}/unassign", {"reason": "Wrong region"}, format="json")
    assert r.status_code == 200 and r.json()["assigned_agent"] is None
    assert str(t.id) in {x["id"] for x in c.get("/api/v1/tickets?assigned=unassigned").json()["results"]}
    assert c.post(f"/api/v1/tickets/{t.id}/unassign").status_code == 400
    tl = c.get(f"/api/v1/tickets/{t.id}/timeline").json()
    assert any(i["action"] == "ticket_unassigned" and "Wrong region" in i["summary"] for i in tl)
    assert client_for(world["sky_user"]).post(f"/api/v1/tickets/{t.id}/unassign").status_code == 403


def test_region_filter(world, make_ticket):
    make_ticket()
    make_ticket(agency=world["hor"], tboh="TBOH-3333")
    rows = client_for(world["lead"]).get("/api/v1/tickets?region=Middle East").json()["results"]
    assert {r["agency_region"] for r in rows} == {"Middle East"}


# ---------------------------------------------------------------- insight loop
def test_themes_mined_from_conversations_with_samples(world, make_ticket):
    t = make_ticket(title="Booking query", description="Please check the booking status.", intent="GENERAL_INQUIRY")
    conv = conv_services.create_conversation(actor=world["priya"], conversation_type="SUPPLIER", subject="Check", ticket=t,
                                             recipients=[{"email": "tom@alpha.demo", "name": "Tom"}])
    conv_services.log_inbound(conv, world["priya"], content="Room showed available due to an inventory sync delay on our extranet.", sender_label="Tom")
    th = IssueTheme.objects.get(ticket=t, theme="Inventory / availability sync")
    assert th.source == "CONVERSATION"
    data = client_for(world["lead"]).get("/api/v1/insights/themes").json()
    row = next(r for r in data if r["theme"] == "Inventory / availability sync")
    assert row["samples"][0]["ticket_number"] == t.ticket_number and row["sources"]["CONVERSATION"] == 1


def test_product_link_editable_by_staff_only(world, make_ticket):
    t = make_ticket()
    url = "https://tracker.example.com/TBO/API-1"
    r = client_for(world["priya"]).patch(f"/api/v1/tickets/{t.id}", {"product_link": url}, format="json")
    assert r.status_code == 200 and r.json()["product_link"] == url
    assert client_for(world["priya"]).patch(f"/api/v1/tickets/{t.id}", {"product_link": "not a url"}, format="json").status_code == 400
    assert client_for(world["sky_user"]).patch(f"/api/v1/tickets/{t.id}", {"product_link": url}, format="json").status_code == 403


def test_regional_holiday_raises_urgency(db):
    now = timezone.now()
    common = dict(priority="LOW", created_at=now, status="OPEN", intent="GENERAL_INQUIRY", checkin_date=now + timedelta(days=2),
                  lcd=None, first_response_at=now, resolved_at=None, now=now, region="Middle East")
    base = sla.evaluate(**common, calendar={"enabled": True, "holidays": {}})
    hol = sla.evaluate(**common, calendar={"enabled": True, "holidays": {"Middle East": [(now + timedelta(days=1)).date().isoformat()]}})
    off = sla.evaluate(**common, calendar={"enabled": False, "holidays": {"Middle East": [(now + timedelta(days=1)).date().isoformat()]}})
    assert base.travel_urgency == "MEDIUM" and off.travel_urgency == "MEDIUM"
    assert hol.travel_urgency == "HIGH" and any("Regional holiday" in r for r in hol.reasons)


# ---------------------------------------------------------------- webhooks
@pytest.fixture
def allow_private(settings):
    settings.WEBHOOKS_ALLOW_PRIVATE = True


def test_webhook_crud_is_lead_only_and_blocks_private_targets(world, settings):
    settings.WEBHOOKS_ALLOW_PRIVATE = False
    assert client_for(world["priya"]).get("/api/v1/webhooks").status_code == 403
    r = client_for(world["lead"]).post("/api/v1/webhooks", {"name": "x", "url": "http://127.0.0.1:9/hook"}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_url"
    r = client_for(world["lead"]).post("/api/v1/webhooks", {"name": "x", "url": "ftp://example.com"}, format="json")
    assert r.status_code == 400


def test_webhooks_fire_signed_events_on_create_and_update(world, make_ticket, allow_private, django_capture_on_commit_callbacks):
    lead = client_for(world["lead"])
    ep = lead.post("/api/v1/webhooks", {"name": "BI", "url": "http://127.0.0.1:9/hook"}, format="json").json()
    ok = mock.Mock(status_code=200)
    with mock.patch("requests.post", return_value=ok) as post, django_capture_on_commit_callbacks(execute=True):
        t = make_ticket()
        ts.update_ticket(t, {"priority": "HIGH"}, world["priya"])
    events = [c.kwargs["headers"]["X-OpsDesk-Event"] for c in post.call_args_list]
    assert "ticket.created" in events and "ticket.updated" in events
    call = post.call_args_list[0]
    from ops.webhooks import sign

    endpoint = WebhookEndpoint.objects.get(pk=ep["id"])
    h = call.kwargs["headers"]
    assert h["X-OpsDesk-Signature"] == "sha256=" + sign(endpoint.secret, call.kwargs["data"], h["X-OpsDesk-Timestamp"])
    assert json.loads(call.kwargs["data"])["ticket"]["ticket_number"] == t.ticket_number
    assert WebhookDelivery.objects.filter(success=True).count() == len(post.call_args_list)


def test_webhook_failure_is_logged_and_retryable(world, make_ticket, allow_private, django_capture_on_commit_callbacks):
    lead = client_for(world["lead"])
    lead.post("/api/v1/webhooks", {"name": "BI", "url": "http://127.0.0.1:9/hook", "events": ["ticket.created"]}, format="json")
    with mock.patch("requests.post", return_value=mock.Mock(status_code=500)), django_capture_on_commit_callbacks(execute=True):
        make_ticket()
    d = WebhookDelivery.objects.get()
    assert not d.success and d.error == "HTTP 500" and d.event == "ticket.created"
    with mock.patch("requests.post", return_value=mock.Mock(status_code=204)):
        r = lead.post(f"/api/v1/webhooks/deliveries/{d.id}/retry").json()
    assert r["success"] and r["attempts"] == 2


# ---------------------------------------------------------------- macros
def test_macros_are_intent_aware_and_rendered(world, make_ticket):
    t = make_ticket()
    Macro.objects.create(title="Generic", body="Hi {{agency}}", intents=[])
    Macro.objects.create(title="Refund chase", body="We chased {{supplier}} on {{tboh}} for {{agency}}.", intents=["REFUND_DELAY"])
    Macro.objects.create(title="Overbooking", body="x", intents=["OVERBOOKING"])
    c = client_for(world["priya"])
    rows = c.get(f"/api/v1/macros?ticket={t.id}").json()
    assert [r["title"] for r in rows] == ["Refund chase", "Generic", "Overbooking"]
    assert rows[0]["suggested"] and rows[0]["rendered"] == "We chased Hotel Supplier Alpha on TBOH-78291 for Skyline Travels."
    used = c.post(f"/api/v1/macros/{rows[0]['id']}/use", {"ticket": str(t.id)}, format="json").json()
    assert "Hotel Supplier Alpha" in used["rendered"]
    assert Macro.objects.get(title="Refund chase").usage_count == 1
    assert c.post("/api/v1/macros", {"title": "t", "body": "b"}, format="json").status_code == 403
    assert client_for(world["lead"]).post("/api/v1/macros", {"title": "t", "body": "b", "intents": ["NOPE"]}, format="json").status_code == 400
    assert client_for(world["sky_user"]).get("/api/v1/macros").status_code == 403


# ---------------------------------------------------------------- CSAT
def test_csat_only_by_requesting_agency_after_resolve(world, make_ticket):
    t = make_ticket()
    sky = client_for(world["sky_user"])
    assert sky.post(f"/api/v1/tickets/{t.id}/csat", {"rating": 5}, format="json").status_code == 400  # not resolved yet
    ts.resolve_ticket(t, world["priya"], "Refund credited")
    assert client_for(world["priya"]).post(f"/api/v1/tickets/{t.id}/csat", {"rating": 5}, format="json").status_code == 403
    assert client_for(world["hor_user"]).post(f"/api/v1/tickets/{t.id}/csat", {"rating": 5}, format="json").status_code == 404
    assert sky.post(f"/api/v1/tickets/{t.id}/csat", {"rating": 9}, format="json").status_code == 400
    r = sky.post(f"/api/v1/tickets/{t.id}/csat", {"rating": 4, "comment": "Good"}, format="json")
    assert r.status_code == 201 and r.json()["csat"]["rating"] == 4
    assert sky.post(f"/api/v1/tickets/{t.id}/csat", {"rating": 5}, format="json").status_code == 409
    s = client_for(world["lead"]).get("/api/v1/insights/csat").json()
    assert s["responses"] == 1 and s["average"] == 4.0
    assert CSATResponse.objects.get().agent == t.assigned_agent


# ---------------------------------------------------------------- supplier portal
def test_supplier_portal_thread(world, make_ticket):
    t = make_ticket()
    conv = conv_services.create_conversation(actor=world["priya"], conversation_type="SUPPLIER", subject="Refund TBOH-78291", ticket=t,
                                             recipients=[{"email": "refunds@alpha.demo", "name": "Meera", "recipient_type": "SUPPLIER_CONTACT"}],
                                             initial_message={"content": "Please process the refund.", "visibility": "EXTERNAL_MESSAGE", "approved": True})
    conv_services.send_message(conv, world["priya"], content="Internal: chase in 4h", visibility="INTERNAL_NOTE")
    rec = conv.recipients.get()
    from rest_framework.test import APIClient

    anon = APIClient()
    data = anon.get(f"/api/v1/portal/{rec.portal_token}").json()
    assert data["conversation"]["tboh"] == "TBOH-78291"
    assert [m["content"] for m in data["messages"]] == ["Please process the refund."]  # never internal notes
    r = anon.post(f"/api/v1/portal/{rec.portal_token}", {"content": "Refund processed today."}, format="json")
    assert r.status_code == 201 and r.json()["messages"][-1]["from"] == "Meera"
    conv.refresh_from_db()
    assert conv.status == "RESPONDED"
    # staff see the token; agency users never do; a removed recipient's link is revoked
    staff_view = client_for(world["priya"]).get(f"/api/v1/conversations/{conv.id}").json()
    assert staff_view["recipients"][0]["portal_token"] == rec.portal_token
    assert anon.get("/api/v1/portal/not-a-token").status_code == 404
    conv_services.remove_recipient(conv, rec.id, world["priya"])
    assert anon.get(f"/api/v1/portal/{rec.portal_token}").status_code == 404


def test_portal_token_hidden_from_agency(world, make_ticket):
    t = make_ticket()
    conv = conv_services.create_conversation(actor=world["priya"], conversation_type="AGENCY", subject="Update", ticket=t,
                                             recipients=[{"email": "ops@sky.demo", "name": "Skyline"}])
    data = client_for(world["sky_user"]).get(f"/api/v1/conversations/{conv.id}").json()
    assert "portal_token" not in data["recipients"][0]


def test_webhook_echo_receiver_accepts_posts(db):
    from rest_framework.test import APIClient

    assert APIClient().post("/api/v1/webhooks/echo", {"event": "ping"}, format="json").status_code == 204
