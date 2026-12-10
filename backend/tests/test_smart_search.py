"""Natural-language, multilingual ticket search (tickets/semantic.py)."""
from accounts.models import Role
from tickets.models import TicketNote
from tickets.semantic import detect_languages, parse_query

from .conftest import client_for


def _seed(make_ticket, world):
    refund = make_ticket(title="Refund not received for cancelled booking", tboh="TBOH-11111",
                         description="Booking at Palm Court, Goa was cancelled 16 days ago. The refund of USD 760 is still pending.")
    pay = make_ticket(title="Payment failed but amount deducted", tboh="TBOH-22222", intent="PAYMENT_FAILURE",
                      description="Payment failed at checkout but USD 410 was deducted from our wallet.")
    checkin = make_ticket(title="Guest denied check-in - reservation not found", tboh="TBOH-33333", intent="CHECKIN_ISSUE",
                          category="BOOKING", description="Guest is at the front desk in Dubai and the hotel has no record.")
    invoice = make_ticket(title="GST invoice required", tboh="TBOH-44444", intent="INVOICE_QUERY", category="ACCOUNT",
                          description="Please share the GST invoice for our finance team.", agency=world["hor"])
    return refund, pay, checkin, invoice


def _search(user, q, **extra):
    r = client_for(user).get("/api/v1/tickets", {"search": q, "mode": "smart", **extra})
    assert r.status_code == 200, r.content
    return r.json()


def test_hinglish_and_hindi_queries_find_english_tickets(world, make_ticket):
    refund, pay, checkin, _ = _seed(make_ticket, world)
    for q in ["refund nahi mila", "पैसे वापस नहीं मिले", "reembolso pendiente", "remboursement pas reçu"]:
        data = _search(world["priya"], q)
        assert data["results"][0]["id"] == str(refund.id), q
        assert data["results"][0]["match_reasons"]
        assert "Refund" in [c["label"] for c in data["search"]["concepts"]]
    assert _search(world["priya"], "paise kat gaye booking nahi hui")["results"][0]["id"] == str(pay.id)
    assert _search(world["priya"], "guest hotel pe phansa hai reservation nahi mil raha")["results"][0]["id"] == str(checkin.id)


def test_query_understanding_metadata():
    pq = parse_query("refund nahi mila jaldi")
    meta = pq.as_dict()
    assert meta["engine"] == "local-multilingual"
    assert meta["intents"][0]["value"] == "REFUND_DELAY"
    assert {"refund", "not_received", "urgent"} <= set(pq.concepts)
    assert detect_languages("refund nahi mila") == ["Hinglish"]
    assert "Hindi" in detect_languages("पैसे वापस नहीं मिले")
    assert "Arabic" in detect_languages("استرداد المبلغ")


def test_typos_and_names_still_match(world, make_ticket):
    refund, *_ = _seed(make_ticket, world)
    data = _search(world["priya"], "refnd goa")
    assert data["results"][0]["id"] == str(refund.id)
    assert _search(world["priya"], refund.ticket_number)["results"][0]["id"] == str(refund.id)
    assert _search(world["priya"], "TBOH-11111")["results"][0]["id"] == str(refund.id)


def test_smart_search_respects_filters_and_agency_scope(world, make_ticket):
    refund, pay, checkin, invoice = _seed(make_ticket, world)
    # agency users only ever see their own agency's tickets
    ids = [r["id"] for r in _search(world["sky_user"], "GST bill chahiye")["results"]]
    assert str(invoice.id) not in ids
    assert _search(world["hor_user"], "GST bill chahiye")["results"][0]["id"] == str(invoice.id)
    # other filters still apply
    ids = [r["id"] for r in _search(world["priya"], "refund nahi mila", intent="PAYMENT_FAILURE")["results"]]
    assert str(refund.id) not in ids


def test_internal_notes_searchable_by_staff_only(world, make_ticket):
    refund, *_ = _seed(make_ticket, world)
    TicketNote.objects.create(ticket=refund, author=world["priya"], content="Supplier Meera promised zebracode transfer",
                              visibility=TicketNote.Visibility.INTERNAL_NOTE)
    assert _search(world["priya"], "zebracode")["results"][0]["id"] == str(refund.id)
    assert world["sky_user"].role == Role.AGENCY
    data = _search(world["sky_user"], "zebracode")
    assert all(r.get("relevance") is None for r in data["results"])  # no semantic hit, keyword fallback only
    assert data["results"] == []


def test_exact_mode_unchanged(world, make_ticket):
    _seed(make_ticket, world)
    r = client_for(world["priya"]).get("/api/v1/tickets", {"search": "refund nahi mila"})
    assert r.json()["count"] == 0  # plain keyword search does not understand Hinglish
