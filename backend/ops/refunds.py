"""Guided cancellation & refund workflow.

Steps: 1) check LCD / cancellation policy, 2) request the supplier cancellation (human-approved
email), 3) record the supplier's confirmation, 4) track refund status and amount, 5) notify the
agency (human-approved). OpsDesk NEVER modifies the booking: the supplier cancels in its own system,
OpsDesk only coordinates and records. Every step is audited."""
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date

from audit.services import record
from config.exceptions import BusinessRuleError
from conversations.models import Conversation, Message
from conversations.services import create_conversation

from .models import RefundCase

GUARDRAIL = "OpsDesk never modifies or cancels the booking itself. The supplier cancels in its own system; OpsDesk coordinates, records and notifies."
STEPS = [
    ("POLICY_CHECK", "Check LCD & policy"),
    ("SUPPLIER_REQUEST", "Request supplier cancellation"),
    ("AWAITING_SUPPLIER", "Supplier confirms"),
    ("REFUND_TRACKING", "Track refund"),
    ("NOTIFY_AGENCY", "Notify agency"),
]
ORDER = [s for s, _ in STEPS] + ["COMPLETED"]


def _money(v, field: str):
    if v in (None, ""):
        return None
    try:
        d = Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise BusinessRuleError(f"{field} must be a number.", code="invalid_amount")
    if d < 0:
        raise BusinessRuleError(f"{field} cannot be negative.", code="invalid_amount")
    return d


def _fmt(d, cur="USD") -> str:
    return f"{cur} {d:,.2f}" if d is not None else "n/a"


def _log(case, actor, action, summary, metadata=None, internal=True):
    record(action=action, entity_type="refund_case", entity_id=case.id, ticket=case.ticket, actor=actor,
           summary=summary, metadata={"stage": case.stage, **(metadata or {})}, is_internal=internal)


def evaluate_policy(ticket, non_refundable: bool = False) -> dict:
    """Deterministic policy check from the booking's LCD and check-in dates."""
    now = timezone.now()
    notes, hours_to_lcd = [], None
    if non_refundable:
        outcome = RefundCase.Policy.NON_REFUNDABLE
        notes.append("Rate is marked non-refundable: only a supplier goodwill waiver can produce a refund.")
    elif not ticket.lcd:
        outcome = RefundCase.Policy.UNKNOWN
        notes.append("No last cancellation date (LCD) on the ticket. Confirm the policy with the supplier before promising a refund.")
    else:
        hours_to_lcd = (ticket.lcd - now).total_seconds() / 3600
        if hours_to_lcd > 0:
            outcome = RefundCase.Policy.FREE
            notes.append(f"LCD is in {hours_to_lcd:.0f} h ({timezone.localtime(ticket.lcd):%d %b %Y %H:%M}): cancellation should be free of charge.")
            if hours_to_lcd <= 12:
                notes.append("LCD is less than 12 h away: send the supplier request now to avoid a penalty.")
        else:
            outcome = RefundCase.Policy.PENALTY
            notes.append(f"LCD passed {-hours_to_lcd:.0f} h ago: the supplier's cancellation penalty is likely to apply. Ask for a waiver if the cause is on the supplier side.")
    if ticket.checkin_date:
        h = (ticket.checkin_date - now).total_seconds() / 3600
        if h < 0:
            notes.append("Check-in date has passed: treat as a no-show / post-stay refund claim.")
        elif h <= 24:
            notes.append(f"Check-in is in {h:.0f} h: the guest may already be travelling.")
    return {"outcome": outcome, "label": RefundCase.Policy(outcome).label, "notes": notes,
            "hours_to_lcd": round(hours_to_lcd, 1) if hours_to_lcd is not None else None}


def expected_refund(case: RefundCase):
    if case.booking_amount is None:
        return None
    if case.policy_outcome == RefundCase.Policy.NON_REFUNDABLE and case.penalty_amount is None:
        return Decimal("0.00")
    return max(Decimal("0.00"), case.booking_amount - (case.penalty_amount or Decimal("0.00")))


def drafts(case: RefundCase) -> dict:
    t = case.ticket
    sup = t.supplier.name if t.supplier_id else "Supplier team"
    lcd = f"{timezone.localtime(t.lcd):%d %b %Y %H:%M}" if t.lcd else "not on file"
    checkin = f"{timezone.localtime(t.checkin_date):%d %b %Y}" if t.checkin_date else "n/a"
    policy = {"FREE": "As the request is made before the LCD, we expect no cancellation charge.",
              "PENALTY": "We understand the LCD has passed. Please confirm the applicable charge, and kindly consider a waiver.",
              "NON_REFUNDABLE": "We understand the rate is non-refundable. Please advise whether a goodwill waiver is possible.",
              "UNKNOWN": "Please confirm the applicable cancellation policy and any charges."}.get(case.policy_outcome or "UNKNOWN")
    supplier = (
        f"Dear {sup} team,\n\nPlease cancel booking {t.tboh} (our case {t.ticket_number}) on behalf of {t.agency.name}.\n"
        f"Check-in: {checkin}. Last cancellation date: {lcd}.\n\n{policy}\n\n"
        f"Please reply with your cancellation reference, the refund amount and the expected credit date.\n\nKind regards,\nTBO Operations"
    )
    exp = expected_refund(case)
    amount = case.refund_amount if case.refund_amount is not None else exp
    status_line = {
        "REFUNDED": f"the supplier has processed the refund of {_fmt(amount, case.currency)}",
        "PARTIAL": f"the supplier has processed a partial refund of {_fmt(case.refund_amount, case.currency)}"
                   + (f" (of {_fmt(exp, case.currency)} expected); we are chasing the balance" if exp is not None else ""),
        "REJECTED": "the supplier has declined the refund under its cancellation policy",
        "PROCESSING": f"the supplier has confirmed the cancellation and the refund of {_fmt(amount, case.currency)} is being processed"
                      + (f", expected by {case.refund_expected_by:%d %b %Y}" if case.refund_expected_by else ""),
    }.get(case.refund_status, "we have requested the cancellation from the supplier and will update you shortly")
    agency = (
        f"Dear {t.agency.name} team,\n\nUpdate on booking {t.tboh} (case {t.ticket_number}): {status_line}."
        + (f"\nSupplier cancellation reference: {case.supplier_reference}." if case.supplier_reference else "")
        + "\n\nPlease reach out if you need anything else.\n\nKind regards,\nTBO Operations"
    )
    return {"supplier_request": {"subject": f"[{t.tboh}] Cancellation request - {t.ticket_number}", "body": supplier},
            "agency_notice": {"subject": f"[{t.tboh}] Cancellation & refund update - {t.ticket_number}", "body": agency}}


def serialize(case: RefundCase | None, ticket) -> dict:
    policy = evaluate_policy(ticket, non_refundable=bool(case and case.policy_outcome == "NON_REFUNDABLE"))
    out = {"case": None, "policy_suggestion": policy, "guardrail": GUARDRAIL, "booking_modified": False,
           "steps": [{"code": c, "label": l} for c, l in STEPS], "can_start": case is None and ticket.is_active,
           "supplier": ticket.supplier.name if ticket.supplier_id else None}
    if case is None:
        return out
    cur = ORDER.index(case.stage)
    out["steps"] = [{"code": c, "label": l, "state": "done" if i < cur else "current" if i == cur else "todo"} for i, (c, l) in enumerate(STEPS)]
    m = lambda v: str(v) if v is not None else None
    out["case"] = {
        "id": str(case.id), "stage": case.stage, "stage_label": case.get_stage_display(), "currency": case.currency,
        "booking_amount": m(case.booking_amount), "policy_outcome": case.policy_outcome, "policy_label": case.get_policy_outcome_display() if case.policy_outcome else "",
        "policy_notes": case.policy_notes, "penalty_amount": m(case.penalty_amount), "expected_refund": m(expected_refund(case)),
        "policy_checked_at": case.policy_checked_at, "cancellation_requested_at": case.cancellation_requested_at,
        "supplier_conversation_id": str(case.supplier_conversation_id) if case.supplier_conversation_id else None,
        "supplier_reference": case.supplier_reference, "supplier_confirmed_at": case.supplier_confirmed_at,
        "refund_status": case.refund_status, "refund_amount": m(case.refund_amount), "refund_expected_by": case.refund_expected_by,
        "refunded_at": case.refunded_at, "agency_conversation_id": str(case.agency_conversation_id) if case.agency_conversation_id else None,
        "agency_notified_at": case.agency_notified_at, "completed_at": case.completed_at, "created_at": case.created_at,
        "started_by": case.started_by.name if case.started_by else None,
    }
    out["drafts"] = drafts(case)
    out["suggested_resolution"] = suggested_resolution(case)
    return out


def _require(case, *stages):
    if case.stage not in stages:
        raise BusinessRuleError(f"This step is not available at stage '{case.get_stage_display()}'.", code="invalid_stage")


@transaction.atomic
def start(ticket, actor, data: dict) -> RefundCase:
    if hasattr(ticket, "refund_case"):
        raise BusinessRuleError("A cancellation & refund case already exists for this ticket.", code="duplicate_case")
    if not ticket.is_active:
        raise BusinessRuleError("Reopen the ticket before starting a refund workflow.", code="ticket_inactive")
    case = RefundCase.objects.create(ticket=ticket, started_by=actor, currency=(data.get("currency") or "USD").upper()[:3],
                                     booking_amount=_money(data.get("booking_amount"), "Booking amount"))
    _log(case, actor, "refund_started", f"Cancellation & refund workflow started for {ticket.tboh}",
         {"booking_amount": str(case.booking_amount) if case.booking_amount is not None else None, "currency": case.currency})
    return case


@transaction.atomic
def act(case: RefundCase, actor, action: str, data: dict) -> RefundCase:
    case = RefundCase.objects.select_for_update(of=("self",)).select_related("ticket", "ticket__agency", "ticket__supplier").get(pk=case.pk)
    t = case.ticket
    now = timezone.now()
    if action == "check_policy":
        _require(case, "POLICY_CHECK", "SUPPLIER_REQUEST")
        ev = evaluate_policy(t, non_refundable=bool(data.get("non_refundable")))
        outcome = data.get("policy_outcome") or ev["outcome"]
        if outcome not in RefundCase.Policy.values:
            raise BusinessRuleError("Unknown policy outcome.", code="invalid_policy")
        if "booking_amount" in data:
            case.booking_amount = _money(data.get("booking_amount"), "Booking amount")
        case.currency = (data.get("currency") or case.currency).upper()[:3]
        case.penalty_amount = _money(data.get("penalty_amount"), "Penalty amount") if outcome != "FREE" else None
        if case.penalty_amount is not None and case.booking_amount is not None and case.penalty_amount > case.booking_amount:
            raise BusinessRuleError("Penalty cannot exceed the booking amount.", code="invalid_amount")
        case.policy_outcome = outcome
        case.policy_notes = "\n".join(ev["notes"]) + (f"\nAgent note: {data['note']}" if data.get("note") else "")
        case.policy_checked_at = now
        case.stage = "SUPPLIER_REQUEST"
        case.save()
        _log(case, actor, "refund_policy_checked",
             f"Policy check: {case.get_policy_outcome_display()}; expected refund {_fmt(expected_refund(case), case.currency)}",
             {"policy": outcome, "penalty": str(case.penalty_amount) if case.penalty_amount is not None else None,
              "expected_refund": str(expected_refund(case)) if expected_refund(case) is not None else None})
    elif action == "request_cancellation":
        _require(case, "SUPPLIER_REQUEST")
        if not data.get("approved"):
            raise BusinessRuleError("The supplier email needs explicit human approval before it is sent.", code="approval_required")
        if not t.supplier_id:
            raise BusinessRuleError("This ticket has no supplier. Add one before requesting a cancellation.", code="no_supplier")
        content = (data.get("content") or "").strip() or drafts(case)["supplier_request"]["body"]
        contacts = [{"email": c.email, "name": c.name, "recipient_type": "SUPPLIER_CONTACT", "recipient_reference": str(c.id)}
                    for c in t.supplier.contacts.all()[:1]] or [{"email": t.supplier.contact_email, "name": t.supplier.name, "recipient_type": "EXTERNAL_EMAIL"}]
        conv = create_conversation(actor=actor, conversation_type=Conversation.Type.SUPPLIER, ticket=t, supplier=t.supplier,
                                   subject=drafts(case)["supplier_request"]["subject"], recipients=contacts,
                                   initial_message={"content": content, "visibility": Message.Visibility.EXTERNAL_MESSAGE,
                                                    "approved": True, "ai_drafted": bool(data.get("ai_drafted", True))})
        case.supplier_conversation = conv
        case.cancellation_requested_at = now
        case.refund_status = RefundCase.Refund.REQUESTED
        case.stage = "AWAITING_SUPPLIER"
        case.save()
        _log(case, actor, "refund_cancellation_requested",
             f"Cancellation requested from {t.supplier.name} (approved by {actor.name}); booking left untouched in OpsDesk",
             {"conversation_id": str(conv.id), "recipients": [c["email"] for c in contacts]})
    elif action == "confirm_cancellation":
        _require(case, "AWAITING_SUPPLIER")
        ref = (data.get("supplier_reference") or "").strip()
        if not ref:
            raise BusinessRuleError("Enter the supplier's cancellation reference.", code="reference_required")
        case.supplier_reference = ref[:80]
        if data.get("penalty_amount") not in (None, ""):
            case.penalty_amount = _money(data.get("penalty_amount"), "Penalty amount")
        case.supplier_confirmed_at = now
        case.refund_status = RefundCase.Refund.PROCESSING
        exp = parse_date(str(data.get("refund_expected_by") or "")) if data.get("refund_expected_by") else None
        case.refund_expected_by = exp or (timezone.localdate() + timedelta(days=7))
        case.stage = "REFUND_TRACKING"
        case.save()
        _log(case, actor, "refund_supplier_confirmed",
             f"Supplier confirmed cancellation (ref {case.supplier_reference}); refund of {_fmt(expected_refund(case), case.currency)} expected by {case.refund_expected_by:%d %b %Y}",
             {"supplier_reference": case.supplier_reference}, internal=False)
    elif action == "update_refund":
        _require(case, "REFUND_TRACKING", "NOTIFY_AGENCY")
        st = data.get("refund_status")
        if st not in ("PROCESSING", "PARTIAL", "REFUNDED", "REJECTED"):
            raise BusinessRuleError("Refund status must be PROCESSING, PARTIAL, REFUNDED or REJECTED.", code="invalid_status")
        amt = _money(data.get("refund_amount"), "Refund amount")
        if st in ("PARTIAL", "REFUNDED") and amt is None:
            amt = expected_refund(case) if st == "REFUNDED" else None
            if amt is None:
                raise BusinessRuleError("Enter the refunded amount.", code="amount_required")
        if amt is not None and case.booking_amount is not None and amt > case.booking_amount:
            raise BusinessRuleError("Refund cannot exceed the booking amount.", code="invalid_amount")
        case.refund_status = st
        case.refund_amount = amt if st != "REJECTED" else None
        if data.get("refund_expected_by"):
            case.refund_expected_by = parse_date(str(data["refund_expected_by"])) or case.refund_expected_by
        case.refunded_at = now if st in ("PARTIAL", "REFUNDED") else None
        case.stage = "NOTIFY_AGENCY" if st in ("PARTIAL", "REFUNDED", "REJECTED") else "REFUND_TRACKING"
        case.save()
        _log(case, actor, "refund_status_updated",
             f"Refund {st.lower()}" + (f": {_fmt(case.refund_amount, case.currency)}" if case.refund_amount is not None else ""),
             {"refund_status": st, "refund_amount": str(case.refund_amount) if case.refund_amount is not None else None}, internal=False)
    elif action == "notify_agency":
        _require(case, "NOTIFY_AGENCY")
        if not data.get("approved"):
            raise BusinessRuleError("The agency message needs explicit human approval before it is sent.", code="approval_required")
        content = (data.get("content") or "").strip() or drafts(case)["agency_notice"]["body"]
        conv = create_conversation(actor=actor, conversation_type=Conversation.Type.AGENCY, ticket=t,
                                   subject=drafts(case)["agency_notice"]["subject"],
                                   recipients=[{"email": t.agency.email, "name": t.agency.name, "recipient_type": "AGENCY_CONTACT"}],
                                   initial_message={"content": content, "visibility": Message.Visibility.EXTERNAL_MESSAGE, "approved": True,
                                                    "ai_drafted": bool(data.get("ai_drafted", True))})
        case.agency_conversation = conv
        case.agency_notified_at = now
        case.completed_at = now
        case.stage = "COMPLETED"
        case.save()
        _log(case, actor, "refund_agency_notified", f"Agency {t.agency.name} notified of the refund outcome (approved by {actor.name})",
             {"conversation_id": str(conv.id)}, internal=False)
    else:
        raise BusinessRuleError("Unknown workflow action.", code="invalid_action")
    return case


def suggested_resolution(case: RefundCase) -> str:
    return {
        "REFUNDED": f"Supplier cancelled (ref {case.supplier_reference}); refund of {_fmt(case.refund_amount, case.currency)} processed and agency notified.",
        "PARTIAL": f"Supplier cancelled (ref {case.supplier_reference}); partial refund of {_fmt(case.refund_amount, case.currency)} processed, penalty {_fmt(case.penalty_amount, case.currency)}; agency notified.",
        "REJECTED": f"Supplier declined refund under the cancellation policy (ref {case.supplier_reference or 'n/a'}); agency notified.",
    }.get(case.refund_status, "")
