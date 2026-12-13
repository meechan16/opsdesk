"""Seed a realistic, fictional TBO-style operations dataset.

All timestamps are relative to *now* so SLA/urgency scenarios are always live.
Deterministic (fixed RNG seed). Run: python manage.py seed_demo --reset
"""
import random
from datetime import time as dtime, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Role, User
from agents.themes import extract as extract_themes
from audit.models import ActivityLog
from audit.services import record
from conversations.models import Conversation, ConversationRecipient, Message
from directory.models import Agency, Supplier, SupplierContact, SystemSetting
from tickets import sla
from tickets.models import AssignmentHistory, Escalation, IssueTheme, Ticket, TicketNote, TicketRelationship
from tickets.services import sync_auto_links

PASSWORD = "demo1234"

AGENCIES = [
    ("Skyline Travels", "AG-SKY-001", "India", "South Asia", "ops@skylinetravels.demo", "+91 22 5555 0101", "GOLD"),
    ("Horizon Holidays", "AG-HOR-002", "UAE", "Middle East", "ops@horizonholidays.demo", "+971 4 555 0102", "PLATINUM"),
    ("Global Voyages", "AG-GLV-003", "United Kingdom", "Europe", "ops@globalvoyages.demo", "+44 20 5555 0103", "GOLD"),
    ("BlueSky Travel Group", "AG-BLU-004", "Singapore", "Southeast Asia", "ops@blueskytravel.demo", "+65 5555 0104", "STANDARD"),
    ("Atlas Tourism", "AG-ATL-005", "India", "South Asia", "ops@atlastourism.demo", "+91 80 5555 0105", "STANDARD"),
]

SUPPLIERS = [
    ("Hotel Supplier Alpha", "SUP-ALPHA", "HOTEL", "Global", "reservations@alpha-hotels.demo", "DEGRADED",
     [("Meera Nair", "refunds@alpha-hotels.demo", "Refunds desk"), ("Tom Fischer", "t.fischer@alpha-hotels.demo", "Account manager"), ("Alpha Ops Desk", "ops@alpha-hotels.demo", "24x7 operations")]),
    ("Hotel Supplier Beta", "SUP-BETA", "HOTEL", "Middle East", "res@beta-stays.demo", "ACTIVE",
     [("Layla Karim", "l.karim@beta-stays.demo", "Reservations lead"), ("Beta Night Desk", "night@beta-stays.demo", "Night operations")]),
    ("Flight Supplier Gamma", "SUP-GAMMA", "FLIGHT", "Global", "support@gamma-air.demo", "ACTIVE",
     [("Ravi Menon", "r.menon@gamma-air.demo", "Agency support"), ("Gamma Refunds", "refunds@gamma-air.demo", "Refunds")]),
    ("Travel Supplier Delta", "SUP-DELTA", "TRANSFERS", "Europe", "ops@delta-travel.demo", "ACTIVE",
     [("Hannah Cole", "h.cole@delta-travel.demo", "Operations"), ("Delta Billing", "billing@delta-travel.demo", "Billing")]),
    ("Experience Supplier Epsilon", "SUP-EPS", "ACTIVITIES", "Southeast Asia", "hello@epsilon-exp.demo", "ACTIVE",
     [("Jun Wei", "jun.wei@epsilon-exp.demo", "Partner success")]),
]

STAFF = [
    # name, email, role, region, countries, expertise, availability, max, seniority, title
    ("Priya Sharma", "priya.sharma", Role.AGENT, "South Asia", ["India", "Sri Lanka"], ["REFUND_DELAY", "CANCELLATION_REQUEST", "PAYMENT"], "AVAILABLE", 14, 3, "Senior Operations Agent"),
    ("Arjun Mehta", "arjun.mehta", Role.AGENT, "South Asia", ["India"], ["BOOKING_MODIFICATION", "CHECKIN_ISSUE", "BOOKING"], "AVAILABLE", 12, 2, "Operations Agent"),
    ("Kavya Iyer", "kavya.iyer", Role.AGENT, "South Asia", ["India"], ["TECHNICAL_ISSUE", "INVOICE_QUERY", "ACCOUNT"], "BUSY", 10, 1, "Operations Agent"),
    ("Omar Haddad", "omar.haddad", Role.AGENT, "Middle East", ["UAE", "Saudi Arabia", "Qatar"], ["REFUND_DELAY", "OVERBOOKING", "SUPPLIER"], "AVAILABLE", 12, 2, "Operations Agent"),
    ("Sara Al-Mansoori", "sara.almansoori", Role.AGENT, "Middle East", ["UAE"], ["CHECKIN_ISSUE", "BOOKING_CONFIRMATION", "BOOKING"], "AWAY", 12, 2, "Operations Agent"),
    ("James Whitfield", "james.whitfield", Role.AGENT, "Europe", ["United Kingdom", "Ireland"], ["CANCELLATION_REQUEST", "RATE_DISCREPANCY", "PAYMENT"], "AVAILABLE", 14, 3, "Senior Operations Agent"),
    ("Chloe Bennett", "chloe.bennett", Role.AGENT, "Europe", ["United Kingdom"], ["BOOKING_CONFIRMATION", "BOOKING"], "OFFLINE", 10, 1, "Operations Agent"),
    ("Wei Lin Tan", "weilin.tan", Role.AGENT, "Southeast Asia", ["Singapore", "Malaysia"], ["REFUND_DELAY", "PAYMENT_FAILURE", "PAYMENT", "TECHNICAL"], "AVAILABLE", 12, 2, "Operations Agent"),
    ("Vikram Rao", "vikram.rao", Role.ESCALATION_MANAGER, "South Asia", ["India"], [], "AVAILABLE", 20, 3, "Escalation Manager"),
    ("Elena Ward", "elena.ward", Role.ESCALATION_MANAGER, "Europe", ["United Kingdom"], [], "AVAILABLE", 20, 3, "Escalation Manager"),
    ("Rahul Kapoor", "rahul.kapoor", Role.LEAD, "Global", [], [], "AVAILABLE", 0, 3, "Operations Lead"),
]

# Follow-the-sun desk for time-of-day routing: (IANA zone, shift start, shift end), local times.
# South Asia covers the clock with three overlapping shifts; Kavya runs the overnight desk.
SHIFTS = {
    "priya.sharma": ("Asia/Kolkata", "08:00", "20:00"),
    "arjun.mehta": ("Asia/Kolkata", "12:00", "00:00"),
    "kavya.iyer": ("Asia/Kolkata", "20:00", "08:00"),
    "omar.haddad": ("Asia/Dubai", "08:00", "18:00"),
    "sara.almansoori": ("Asia/Dubai", "10:00", "20:00"),
    "james.whitfield": ("Europe/London", "08:00", "18:00"),
    "chloe.bennett": ("Europe/London", "09:00", "17:00"),
    "weilin.tan": ("Asia/Singapore", "09:00", "21:00"),
    "vikram.rao": ("Asia/Kolkata", "09:00", "21:00"),
    "elena.ward": ("Europe/London", "08:00", "18:00"),
    "rahul.kapoor": ("Asia/Kolkata", "", ""),
}

CITIES = {"South Asia": ["Goa", "Jaipur", "Mumbai", "Kochi"], "Middle East": ["Dubai", "Abu Dhabi", "Doha"],
          "Europe": ["London", "Edinburgh", "Paris", "Barcelona"], "Southeast Asia": ["Bali", "Phuket", "Kuala Lumpur", "Singapore"]}
HOTELS = ["Seaview Residency", "Palm Court Hotel", "Grand Meridian", "Lotus Garden Suites", "Harbourline Inn", "Crescent Bay Resort", "Old Town Boutique"]
GUESTS = ["Mr. Anand Kulkarni", "Ms. Fatima Noor", "Mr. David Hughes", "Ms. Li Mei", "Mrs. Sunita Reddy", "Mr. Karim Aziz", "Ms. Olivia Grant", "Mr. Rohan Das"]

TEMPLATES = {
    "REFUND_DELAY": [
        ("Refund not received for cancelled booking at {hotel}", "Booking at {hotel}, {city} was cancelled within the free cancellation window {d} days ago. The refund of USD {amt} has still not been credited to our wallet. Please share the refund status."),
        ("Pending refund – {guest} – {city}", "Our client {guest} cancelled their stay. The supplier confirmed cancellation but the refund of USD {amt} is pending for over {d} days. This is our second follow-up."),
        ("Refund delay on cancelled reservation", "We are still waiting for the refund on this cancelled reservation in {city}. Amount USD {amt}. The agency customer is escalating to us daily."),
    ],
    "CANCELLATION_REQUEST": [
        ("Cancel booking for {guest} before LCD", "Please cancel the reservation for {guest} at {hotel}, {city}. The guest's plans changed. Kindly confirm cancellation charges before the last cancellation date."),
        ("Request to waive cancellation fee – {hotel}", "Guest had a medical emergency and needs to cancel. Please request the supplier to waive the cancellation charge for {hotel}."),
    ],
    "BOOKING_MODIFICATION": [
        ("Change check-in date for {guest}", "Please amend the booking at {hotel}, {city} – move check-in by 2 nights. Same room category. Advise any rate difference."),
        ("Name correction required on voucher", "The guest name on the voucher is misspelled. Please do a name correction to {guest} before check-in."),
    ],
    "BOOKING_CONFIRMATION": [
        ("Booking still on request – {hotel}", "This booking for {city} still shows status pending / on request. The guest travels soon and needs a confirmation number."),
        ("Hotel confirmation number missing", "Voucher issued but the hotel confirmation number is missing for {guest} at {hotel}. Please obtain it from the supplier."),
    ],
    "CHECKIN_ISSUE": [
        ("Guest denied check-in – reservation not found", "{guest} is at the front desk of {hotel}, {city} and the hotel says reservation not found. Guest is waiting. Urgent help needed."),
        ("No record of booking at hotel", "Hotel in {city} has no record of our booking for {guest} arriving tonight. Please contact the supplier immediately."),
    ],
    "OVERBOOKING": [
        ("Hotel overbooked – guest relocation", "{hotel} in {city} informs they are overbooked and want to relocate our guest {guest}. Please confirm relocation to equal or higher category."),
    ],
    "RATE_DISCREPANCY": [
        ("Rate mismatch between search and invoice", "We were charged more than the rate displayed at booking time for {hotel}. Difference of USD {amt}. Please verify the contracted rate."),
    ],
    "PAYMENT_FAILURE": [
        ("Payment failed but amount deducted", "Payment failed at checkout for a {city} booking but USD {amt} was deducted from our wallet. Booking not created."),
    ],
    "INVOICE_QUERY": [
        ("GST invoice required for booking", "Please share the GST invoice for our booking at {hotel}. Our finance team needs it for monthly reconciliation."),
    ],
    "TECHNICAL_ISSUE": [
        ("API timeout on hotel search", "Our XML integration is getting timeouts on hotel search for {city} since this morning. Error rate is around 30%."),
    ],
}

INTENT_CATEGORY = {"REFUND_DELAY": "PAYMENT", "CANCELLATION_REQUEST": "CANCELLATION", "BOOKING_MODIFICATION": "BOOKING", "BOOKING_CONFIRMATION": "BOOKING",
                   "CHECKIN_ISSUE": "BOOKING", "OVERBOOKING": "SUPPLIER", "RATE_DISCREPANCY": "PAYMENT", "PAYMENT_FAILURE": "PAYMENT",
                   "INVOICE_QUERY": "ACCOUNT", "TECHNICAL_ISSUE": "TECHNICAL", "GENERAL_INQUIRY": "ACCOUNT"}
# Several distinct, realistic resolutions per intent so the RAG "suggested answer" has real precedents to cite.
RESOLUTIONS = {
    "REFUND_DELAY": [
        "Supplier confirmed refund processed; credited to agency wallet.",
        "Refund was stuck in the supplier's finance batch; escalated to their account manager and credited within 48 hours.",
        "Supplier issued a credit note instead of cash; agency accepted the credit note against the next booking.",
        "Partial refund released after supplier deducted the first-night penalty per policy; balance credited to wallet.",
    ],
    "CANCELLATION_REQUEST": [
        "Cancellation processed within LCD; no charges applied.",
        "Cancelled after LCD; supplier waived the penalty as a goodwill gesture after we shared the medical certificate.",
        "Supplier cancelled with a one-night penalty as per policy; remaining amount refunded to wallet.",
    ],
    "BOOKING_MODIFICATION": [
        "Amendment confirmed by supplier; revised voucher issued.",
        "Date change not possible on the same rate; cancelled within LCD and rebooked at a new rate with agency approval.",
    ],
    "BOOKING_CONFIRMATION": [
        "Hotel confirmation number obtained and shared with agency.",
        "Booking was on request; supplier confirmed after allotment release and voucher re-issued.",
    ],
    "CHECKIN_ISSUE": [
        "Supplier re-confirmed reservation with property; guest checked in.",
        "Property had the booking under the lead guest's surname only; front desk located it after we shared the HCN.",
    ],
    "OVERBOOKING": ["Guest relocated to higher category at supplier's cost.", "Guest moved to sister property with free transfer; supplier covered the rate difference."],
    "RATE_DISCREPANCY": ["Rate difference refunded after contract verification.", "Rate loaded with wrong markup; corrected in the contract and difference credited."],
    "PAYMENT_FAILURE": ["Duplicate deduction reversed by payments team.", "Gateway timeout left the payment pending; auto-reversed within 24 hours."],
    "INVOICE_QUERY": ["Invoice regenerated and emailed to agency finance.", "GST number corrected on the agency profile and invoice reissued."],
    "TECHNICAL_ISSUE": ["API node restarted; error rate back to normal.", "Supplier XML endpoint was rate limiting; retry/backoff tuned and timeouts cleared."],
}
INTENT_WEIGHTS = [("REFUND_DELAY", 22), ("CANCELLATION_REQUEST", 12), ("BOOKING_MODIFICATION", 12), ("BOOKING_CONFIRMATION", 12),
                  ("CHECKIN_ISSUE", 8), ("OVERBOOKING", 5), ("RATE_DISCREPANCY", 8), ("PAYMENT_FAILURE", 7), ("INVOICE_QUERY", 7), ("TECHNICAL_ISSUE", 7)]
SUPPLIER_FOR_INTENT = {"TECHNICAL_ISSUE": None, "INVOICE_QUERY": None, "PAYMENT_FAILURE": None}


class Command(BaseCommand):
    help = "Seed the OpsDesk demo dataset"

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing data first")
        parser.add_argument("--if-empty", action="store_true", help="Only seed when no tickets exist")

    def handle(self, *args, **opts):
        if opts["if_empty"] and Ticket.objects.exists():
            self.stdout.write("Data already present; skipping seed.")
            return
        with transaction.atomic():
            if opts["reset"] or Ticket.objects.exists():
                self.reset()
            self.seed()
        self.stdout.write(self.style.SUCCESS(f"Seeded {Ticket.objects.count()} tickets, {Conversation.objects.count()} conversations, "
                                             f"{Message.objects.count()} messages, {Escalation.objects.count()} escalations, "
                                             f"{ActivityLog.objects.count()} activity events."))

    def reset(self):
        from ops.models import CSATResponse, EmailNotification, Macro, RefundCase, WebhookEndpoint

        for m in (RefundCase, EmailNotification, ActivityLog, Message, ConversationRecipient, Conversation, Escalation, AssignmentHistory, IssueTheme, TicketNote, TicketRelationship,
                  CSATResponse, Macro, WebhookEndpoint):
            m.objects.all().delete()
        Ticket.objects.all().delete()
        User.objects.all().delete()
        SupplierContact.objects.all().delete()
        Supplier.objects.all().delete()
        Agency.objects.all().delete()
        SystemSetting.objects.all().delete()
        from agents.models import AIExecution

        AIExecution.objects.all().delete()

    # ------------------------------------------------------------------
    def seed(self):
        self.rng = random.Random(42)
        self.now = timezone.now().replace(second=0, microsecond=0)
        self.agencies = {}
        for name, code, country, region, email, phone, tier in AGENCIES:
            self.agencies[name] = Agency.objects.create(name=name, agency_code=code, country=country, region=region, email=email, phone=phone, tier=tier)
        self.suppliers = {}
        for name, code, stype, region, email, status, contacts in SUPPLIERS:
            s = Supplier.objects.create(name=name, supplier_code=code, supplier_type=stype, region=region, contact_email=email, status=status)
            for cn, ce, cr in contacts:
                SupplierContact.objects.create(supplier=s, name=cn, email=ce, role=cr)
            self.suppliers[name] = s
        self.staff = {}
        for name, handle, role, region, countries, expertise, avail, mx, sen, title in STAFF:
            u = User.objects.create_user(f"{handle}@opsdesk.demo", PASSWORD, name=name, role=role, region=region, countries=countries,
                                         expertise=expertise, availability=avail, max_workload=mx, seniority=sen, title=title)
            tz, start, end = SHIFTS.get(handle, ("UTC", "", ""))
            u.timezone = tz
            u.shift_start = dtime.fromisoformat(start) if start else None
            u.shift_end = dtime.fromisoformat(end) if end else None
            u.save(update_fields=["timezone", "shift_start", "shift_end"])
            self.staff[handle] = u
        for a in self.agencies.values():
            User.objects.create_user(a.email, PASSWORD, name=f"{a.name} Ops", role=Role.AGENCY, agency=a, region=a.region, title="Agency operations")
        self.agents_by_region = {}
        for u in self.staff.values():
            if u.role == Role.AGENT:
                self.agents_by_region.setdefault(u.region, []).append(u)
        self.lead = self.staff["rahul.kapoor"]
        self.tboh_counter = 60000
        self.seq = 10001
        self.tickets: list[Ticket] = []
        self.random_tickets()
        self.scenarios()
        for t in Ticket.objects.all():
            sync_auto_links(t)
            for theme, conf in extract_themes(t.title, t.description):
                IssueTheme.objects.get_or_create(ticket=t, theme=theme, defaults={"confidence": conf})
            sla.recalculate(t)
        self.conversations()
        self.escalations()
        self.extras()

    # ------------------------------------------------------------------
    def new_tboh(self):
        self.tboh_counter += self.rng.randint(7, 97)
        return f"TBOH-{self.tboh_counter}"

    def fill(self, text, region):
        r = self.rng
        return text.format(hotel=r.choice(HOTELS), city=r.choice(CITIES[region]), guest=r.choice(GUESTS), amt=r.choice([180, 240, 320, 410, 560, 760, 1150]), d=r.randint(6, 21))

    def pick_agent(self, agency, intent):
        pool = [a for a in self.agents_by_region.get(agency.region, [])]
        if not pool:
            pool = [u for u in self.staff.values() if u.role == Role.AGENT]
        expert = [a for a in pool if intent in a.expertise]
        return self.rng.choice(expert or pool)

    def make_ticket(self, *, agency, intent, created_at, status, priority=None, supplier=None, tboh=None, title=None, description=None,
                    checkin=None, lcd=None, assigned=True, resolve_hours=None, agent=None, first_response_minutes=None) -> Ticket:
        r = self.rng
        if title is None:
            tt, dd = r.choice(TEMPLATES[intent])
            title, description = self.fill(tt, agency.region), self.fill(dd, agency.region)
        if priority is None:
            priority = {"CHECKIN_ISSUE": "HIGH", "OVERBOOKING": "HIGH"}.get(intent) or r.choices(["LOW", "MEDIUM", "HIGH", "CRITICAL"], [20, 50, 25, 5])[0]
        agency_user = User.objects.filter(agency=agency).first()
        creator = agency_user if r.random() < 0.6 else self.pick_agent(agency, intent)
        t = Ticket.objects.create(
            ticket_number=f"OPS-{self.seq}", title=title, description=description, agency=agency, tboh=tboh or self.new_tboh(),
            category=INTENT_CATEGORY[intent], intent=intent, priority=priority, status="NEW", supplier=supplier,
            checkin_date=checkin, lcd=lcd, created_at=created_at, created_by=creator,
            classification_status=r.choice(["AI_CONFIRMED", "AI_CONFIRMED", "MANUAL"]), classification_confidence=round(r.uniform(0.72, 0.96), 2),
        )
        self.seq += 1
        record(action="ticket_created", entity_type="ticket", entity_id=t.id, ticket=t, actor=creator, summary=f"{t.ticket_number} created: {t.title}",
               metadata={"tboh": t.tboh, "priority": priority, "intent": intent}, is_internal=False, timestamp=created_at)
        record(action="ai_classifier", entity_type="ticket", entity_id=t.id, ticket=t, actor_label="ai:classifier",
               summary=f"Classified as {intent} / {priority} (confidence {t.classification_confidence:.0%})",
               metadata={"intent": intent, "confidence": t.classification_confidence, "provider": "local-rules"}, timestamp=created_at + timedelta(seconds=2))
        if assigned and status != "NEW":
            agent = agent or self.pick_agent(agency, intent)
            at = created_at + timedelta(minutes=r.randint(1, 12))
            reasons = [f"Handles the agency's region ({agency.region})", "Currently available"] + ([f"Has {intent.replace('_', ' ').lower()} expertise"] if intent in agent.expertise else [])
            AssignmentHistory.objects.create(ticket=t, new_agent=agent, method="AUTO", routing_score=round(r.uniform(55, 92), 1), routing_reason=reasons, assigned_at=at)
            record(action="ticket_assigned", entity_type="ticket", entity_id=t.id, ticket=t, actor_label="routing-engine",
                   summary=f"Ticket assigned to {agent.name} [auto]", metadata={"new_agent": agent.name, "reasons": reasons}, timestamp=at)
            t.assigned_agent = agent
            resp_target = {"CRITICAL": 15, "HIGH": 30, "MEDIUM": 120, "LOW": 480}[priority]
            fr = first_response_minutes if first_response_minutes is not None else max(2, int(resp_target * (r.uniform(0.15, 0.9) if r.random() < 0.88 else r.uniform(1.1, 1.8))))
            t.first_response_at = created_at + timedelta(minutes=fr)
            t.status = "OPEN"
            record(action="status_changed", entity_type="ticket", entity_id=t.id, ticket=t, actor=agent, summary="Status NEW → OPEN",
                   metadata={"from": "NEW", "to": "OPEN"}, is_internal=False, timestamp=t.first_response_at)
        if status in ("PENDING",) and t.status == "OPEN":
            t.status = "PENDING"
            record(action="status_changed", entity_type="ticket", entity_id=t.id, ticket=t, actor=t.assigned_agent, summary="Status OPEN → PENDING: awaiting supplier",
                   metadata={"from": "OPEN", "to": "PENDING"}, is_internal=False, timestamp=t.first_response_at + timedelta(minutes=20))
        if status in ("RESOLVED", "CLOSED") and t.assigned_agent:
            target = {"CRITICAL": 2, "HIGH": 4, "MEDIUM": 24, "LOW": 72}[priority]
            hours = resolve_hours if resolve_hours is not None else target * (r.uniform(0.25, 0.95) if r.random() < 0.8 else r.uniform(1.1, 2.2))
            t.resolved_at = min(created_at + timedelta(hours=hours), self.now - timedelta(minutes=30))
            opts = RESOLUTIONS.get(intent, ["Resolved."])
            t.resolution_summary = opts[self.seq % len(opts)]  # no RNG draw, so the rest of the seed stays identical
            t.status = "RESOLVED"
            record(action="ticket_resolved", entity_type="ticket", entity_id=t.id, ticket=t, actor=t.assigned_agent,
                   summary=f"Status OPEN → RESOLVED: {t.resolution_summary}", metadata={"from": "OPEN", "to": "RESOLVED"}, is_internal=False, timestamp=t.resolved_at)
            if status == "CLOSED":
                t.status = "CLOSED"
                record(action="ticket_closed", entity_type="ticket", entity_id=t.id, ticket=t, actor=t.assigned_agent, summary="Status RESOLVED → CLOSED",
                       metadata={"from": "RESOLVED", "to": "CLOSED"}, is_internal=False, timestamp=t.resolved_at + timedelta(hours=24))
        t.save()
        self.tickets.append(t)
        return t

    def random_tickets(self):
        r = self.rng
        intents = [i for i, w in INTENT_WEIGHTS for _ in range(w)]
        agencies = list(self.agencies.values())
        sup_list = list(self.suppliers.values())
        shared_tbohs: list[tuple[str, Agency, str]] = []
        for i in range(100):
            age_h = r.uniform(1, 30 * 24)
            created = self.now - timedelta(hours=age_h)
            agency = r.choice(agencies)
            intent = r.choice(intents)
            # REFUND_DELAY with Alpha is concentrated in the last 14 days (Scenario E trend)
            if intent == "REFUND_DELAY":
                supplier = self.suppliers["Hotel Supplier Alpha"] if (age_h < 14 * 24 and r.random() < 0.3) else r.choice([self.suppliers[n] for n in ("Hotel Supplier Beta", "Flight Supplier Gamma", "Travel Supplier Delta")])
            elif intent in SUPPLIER_FOR_INTENT:
                supplier = None
            else:
                supplier = r.choice(sup_list)
            tboh = None
            if shared_tbohs and r.random() < 0.18:
                tb, ag, it = r.choice(shared_tbohs)
                tboh, agency = tb, ag
                if r.random() < 0.6:
                    intent = it
            if age_h > 96:
                status = r.choices(["RESOLVED", "CLOSED", "OPEN", "PENDING"], [58, 34, 2, 6])[0]
            elif age_h > 24:
                status = r.choices(["RESOLVED", "OPEN", "PENDING"], [65, 15, 20])[0]
            else:
                status = r.choices(["OPEN", "NEW", "PENDING", "RESOLVED"], [50, 12, 10, 28])[0]
            future = status not in ("RESOLVED", "CLOSED")
            checkin = None
            if r.random() < 0.85:
                if future:
                    checkin = self.now + timedelta(hours=r.choice([30, 40, 55, 70, 96, 140, 200, 300]))
                else:
                    checkin = created + timedelta(days=r.randint(2, 20))
            lcd = checkin - timedelta(hours=r.choice([24, 48, 72])) if checkin and r.random() < 0.6 else None
            t = self.make_ticket(agency=agency, intent=intent, created_at=created, status=status, supplier=supplier, tboh=tboh,
                                 checkin=checkin, lcd=lcd, assigned=status != "NEW" or r.random() < 0.3)
            if tboh is None and len(shared_tbohs) < 22 and r.random() < 0.3:
                shared_tbohs.append((t.tboh, agency, intent))

    # ------------------------------------------------------------------
    def scenarios(self):
        now = self.now
        sky, hor, glv, blu, atl = (self.agencies[n] for n in ["Skyline Travels", "Horizon Holidays", "Global Voyages", "BlueSky Travel Group", "Atlas Tourism"])
        alpha, beta = self.suppliers["Hotel Supplier Alpha"], self.suppliers["Hotel Supplier Beta"]
        priya, omar, weilin = self.staff["priya.sharma"], self.staff["omar.haddad"], self.staff["weilin.tan"]

        # Scenario A: two historical refund tickets on TBOH-78291 (third is created live in the demo)
        self.make_ticket(agency=sky, intent="REFUND_DELAY", created_at=now - timedelta(days=11), status="RESOLVED", supplier=alpha, tboh="TBOH-78291",
                         title="Partial refund received for cancelled room – TBOH-78291",
                         description="One of two rooms cancelled under free cancellation. Only a partial refund (USD 240 of 480) has been credited. Please chase Hotel Supplier Alpha.",
                         priority="MEDIUM", agent=priya, resolve_hours=30, checkin=now + timedelta(hours=20), lcd=now - timedelta(days=12))
        self.make_ticket(agency=sky, intent="REFUND_DELAY", created_at=now - timedelta(days=3, hours=4), status="PENDING", supplier=alpha, tboh="TBOH-78291",
                         title="Remaining refund of USD 240 still pending – TBOH-78291",
                         description="Following up on the earlier case: the remaining USD 240 refund for the cancelled room at Seaview Residency, Goa has not been credited. Supplier said 5 working days; it has been more than a week.",
                         priority="MEDIUM", agent=priya, checkin=now + timedelta(hours=20), lcd=now - timedelta(days=12))

        # A pre-seeded complete group of three (visible without creating anything)
        for i, (days, st, title) in enumerate([(9, "RESOLVED", "Refund not processed after cancellation – TBOH-55120"),
                                               (5, "OPEN", "Second follow-up: refund for TBOH-55120 still missing"),
                                               (1, "OPEN", "Third reminder – client threatening chargeback, TBOH-55120")]):
            self.make_ticket(agency=glv, intent="REFUND_DELAY", created_at=now - timedelta(days=days, hours=2), status=st, supplier=alpha, tboh="TBOH-55120",
                             title=title, description="Booking at Old Town Boutique, Edinburgh cancelled within free cancellation. Refund of GBP 410 has not been credited. " + ["", "This is our second follow-up.", "Third follow-up; the client is escalating and threatening a chargeback."][i],
                             priority=["MEDIUM", "MEDIUM", "HIGH"][i], agent=self.staff["james.whitfield"], resolve_hours=40,
                             checkin=now + timedelta(days=12))

        # Scenario B: urgent check-in within 12 hours
        self.make_ticket(agency=hor, intent="CHECKIN_ISSUE", created_at=now - timedelta(minutes=50), status="OPEN", supplier=beta, tboh="TBOH-81544",
                         title="Booking not confirmed by hotel – guest arrives tonight",
                         description="Hotel Supplier Beta has not confirmed the reservation at Palm Court Hotel, Dubai. Guest Mr. Karim Aziz (family of 4) checks in tonight. Hotel front desk says no record found. Need confirmation number urgently.",
                         priority="HIGH", agent=omar, first_response_minutes=10, checkin=now + timedelta(hours=10), lcd=now - timedelta(hours=14))

        # Scenario C: ticket with a multi-recipient supplier conversation (created in conversations())
        self.scenario_c = self.make_ticket(agency=blu, intent="REFUND_DELAY", created_at=now - timedelta(days=2, hours=6), status="OPEN", supplier=alpha, tboh="TBOH-80117",
                                           title="Refund for cancelled Bali villa not credited",
                                           description="Booking at Crescent Bay Resort, Bali cancelled 9 days ago. Refund of USD 760 not received. Hotel Supplier Alpha acknowledged but has not processed.",
                                           priority="HIGH", agent=weilin, checkin=now + timedelta(days=4))

        # Scenario E: extra recent Alpha refund delays across agencies
        for ag, days in [(atl, 1), (hor, 2), (blu, 6), (glv, 12)]:
            self.make_ticket(agency=ag, intent="REFUND_DELAY", created_at=now - timedelta(days=days, hours=self.rng.randint(1, 10)), status=("OPEN" if days == 1 else "PENDING") if days < 7 else "RESOLVED",
                             supplier=alpha, checkin=now + timedelta(days=self.rng.randint(3, 15)))
        # Atlas repeat complaints on Alpha
        self.make_ticket(agency=atl, intent="REFUND_DELAY", created_at=now - timedelta(days=3), status="OPEN", supplier=alpha,
                         title="Refund pending again with Alpha – second booking", description="Another refund pending with Hotel Supplier Alpha for a Jaipur booking. USD 320. Repeated issue this month.",
                         priority="MEDIUM")
        # A few unassigned new tickets for the queue
        for ag, intent in [(sky, "BOOKING_CONFIRMATION"), (glv, "RATE_DISCREPANCY"), (blu, "BOOKING_MODIFICATION")]:
            self.make_ticket(agency=ag, intent=intent, created_at=now - timedelta(minutes=self.rng.randint(5, 40)), status="NEW", assigned=False,
                             supplier=self.rng.choice(list(self.suppliers.values())), checkin=now + timedelta(hours=self.rng.choice([18, 60, 120])))

    # ------------------------------------------------------------------
    def conversations(self):
        r = self.rng
        candidates = [t for t in Ticket.objects.filter(supplier__isnull=False, assigned_agent__isnull=False).exclude(pk=self.scenario_c.pk).order_by("created_at")]
        r.shuffle(candidates)
        convs = [(self.scenario_c, 3)] + [(t, r.choice([1, 2, 2, 3])) for t in candidates[:13]]
        agency_tickets = list(Ticket.objects.filter(assigned_agent__isnull=False, status__in=["OPEN", "PENDING"]).order_by("-created_at")[:3])
        for t, n_rec in convs:
            created = t.created_at + timedelta(minutes=r.randint(20, 120))
            agent = t.assigned_agent
            c = Conversation.objects.create(ticket=t, supplier=t.supplier, conversation_type="SUPPLIER", subject=f"[{t.tboh}] {t.title}"[:200],
                                            created_by=agent, created_at=created, status="AWAITING_RESPONSE")
            contacts = list(t.supplier.contacts.all())[:n_rec]
            for ct in contacts:
                ConversationRecipient.objects.create(conversation=c, recipient_type="SUPPLIER_CONTACT", recipient_reference=str(ct.id), name=ct.name, email=ct.email, added_by=agent)
            emails = [ct.email for ct in contacts]
            record(action="conversation_created", entity_type="conversation", entity_id=c.id, ticket=t, actor=agent,
                   summary=f"Supplier conversation created: {c.subject} ({len(emails)} recipient(s))", metadata={"recipients": emails}, timestamp=created)
            m1 = Message.objects.create(conversation=c, sender=agent, sender_label=agent.name, visibility="EXTERNAL_MESSAGE", direction="OUTBOUND",
                                        delivery_status="SIMULATED_DELIVERED", approved_by=agent, recipients_snapshot=emails, ai_drafted=r.random() < 0.5,
                                        content=f"Dear {t.supplier.name} team,\n\nRegarding booking {t.tboh}: {t.title}. Please review and confirm next steps at the earliest.\n\nKind regards,\nTBO Operations",
                                        created_at=created + timedelta(minutes=2))
            Message.objects.create(conversation=c, sender=agent, sender_label=agent.name, visibility="INTERNAL_NOTE", direction="OUTBOUND", delivery_status="INTERNAL",
                                   content="Internal: supplier has been slow on similar cases this month — chase again in 4 hours if no reply.", created_at=created + timedelta(minutes=5))
            last = m1.created_at
            if r.random() < 0.6 and created + timedelta(hours=3) < self.now:
                last = created + timedelta(hours=r.randint(2, 6))
                Message.objects.create(conversation=c, sender=None, sender_label=contacts[0].name if contacts else "Supplier", visibility="EXTERNAL_MESSAGE",
                                       direction="INBOUND", delivery_status="RECEIVED", created_at=last,
                                       content="Thank you for your message. We have escalated this internally and will revert within 24 hours.")
                c.status = "RESPONDED"
            c.last_message_at = last
            c.save()
        for t in agency_tickets:
            created = t.created_at + timedelta(minutes=30)
            c = Conversation.objects.create(ticket=t, conversation_type="AGENCY", subject=f"Update on {t.ticket_number}", created_by=t.assigned_agent, created_at=created, status="AWAITING_RESPONSE", last_message_at=created)
            ConversationRecipient.objects.create(conversation=c, recipient_type="AGENCY_CONTACT", name=t.agency.name, email=t.agency.email, added_by=t.assigned_agent)
            Message.objects.create(conversation=c, sender=t.assigned_agent, sender_label=t.assigned_agent.name, visibility="EXTERNAL_MESSAGE", direction="OUTBOUND",
                                   delivery_status="SIMULATED_DELIVERED", approved_by=t.assigned_agent, recipients_snapshot=[t.agency.email], created_at=created,
                                   content=f"Hello, we are working with the supplier on {t.tboh} and will update you shortly.")
            Message.objects.create(conversation=c, sender=t.assigned_agent, sender_label=t.assigned_agent.name, visibility="INTERNAL_NOTE", direction="OUTBOUND",
                                   delivery_status="INTERNAL", created_at=created + timedelta(minutes=1), content="Internal only: do not promise a date until supplier confirms.")

    def escalations(self):
        r = self.rng
        vikram, elena = self.staff["vikram.rao"], self.staff["elena.ward"]
        reasons = ["UPCOMING_CHECKIN", "SLA_BREACH", "REPEATED_COMPLAINT", "SUPPLIER_FAILURE", "HIGH_BUSINESS_IMPACT", "UPCOMING_LCD"]
        resolved_pool = list(Ticket.objects.filter(status__in=["RESOLVED", "CLOSED"], priority__in=["HIGH", "CRITICAL"], assigned_agent__isnull=False).order_by("created_at")[:6])
        open_pool = list(Ticket.objects.filter(status="OPEN", assigned_agent__role=Role.AGENT).exclude(tboh__in=["TBOH-78291", "TBOH-81544", "TBOH-80117"]).order_by("-created_at"))[:4]
        for t in resolved_pool + open_pool:
            mgr = vikram if t.agency.region in ("South Asia", "Middle East", "Southeast Asia") else elena
            esc_at = t.created_at + timedelta(hours=r.uniform(0.5, 4))
            if esc_at > self.now:
                esc_at = self.now - timedelta(minutes=10)
            prev = t.assigned_agent
            reason = r.choice(reasons)
            is_open = t in open_pool
            e = Escalation.objects.create(ticket=t, reason=reason, details="Raised by agent after supplier non-response." if reason == "SUPPLIER_FAILURE" else "",
                                          escalated_by=prev, previous_owner=prev, assigned_manager=mgr, created_at=esc_at,
                                          status="OPEN" if is_open else "RESOLVED", resolved_at=None if is_open else t.resolved_at,
                                          resolution_notes="" if is_open else "Supplier escalated at account level; resolved.")
            AssignmentHistory.objects.create(ticket=t, previous_agent=prev, new_agent=mgr, assigned_by=prev, method="ESCALATION",
                                             routing_reason=[f"Escalated: {Escalation.Reason(reason).label}"], assigned_at=esc_at)
            record(action="escalation_triggered", entity_type="ticket", entity_id=t.id, ticket=t, actor=prev,
                   summary=f"Escalated to {mgr.name} — {Escalation.Reason(reason).label}", metadata={"escalation_id": str(e.id), "reason": reason, "manager": mgr.name, "previous_owner": prev.name},
                   is_internal=False, timestamp=esc_at)
            if is_open:
                t.status = "ESCALATED"
                t.assigned_agent = mgr
                t.save()
                sla.recalculate(t)
            else:
                record(action="escalation_resolved", entity_type="ticket", entity_id=t.id, ticket=t, actor=mgr, summary="Escalation resolved: supplier escalated at account level.",
                       metadata={"escalation_id": str(e.id)}, is_internal=False, timestamp=t.resolved_at or self.now)

    # ------------------------------------------------------------------
    def extras(self):
        """Data for the brief's remaining asks: regional calendar, a pre-transferred ticket with an
        active supplier conversation, conversation-mined themes, macros, CSAT, archived history."""
        from agents.themes import record_themes
        from ops.archival import archive_closed
        from ops.models import CSATResponse, Macro
        from tickets.services import reassign

        r, now = self.rng, self.now
        # 1) Regional calendar flag (relative dates so the demo always has an upcoming holiday)
        SystemSetting.objects.update_or_create(key="regional_calendar", defaults={"value": {"enabled": True, "holidays": {
            "Middle East": [(now + timedelta(days=1)).date().isoformat()],
            "Europe": [(now + timedelta(days=3)).date().isoformat()],
        }}})

        # 2) A ticket already transferred while its supplier conversation is live
        conv = (Conversation.objects.filter(conversation_type="SUPPLIER", ticket__status__in=["OPEN", "PENDING"], ticket__assigned_agent__role=Role.AGENT)
                .exclude(ticket=self.scenario_c).select_related("ticket", "ticket__assigned_agent").order_by("created_at").first())
        if conv:
            t, prev = conv.ticket, conv.ticket.assigned_agent
            target = (User.objects.filter(role=Role.AGENT, availability__in=["AVAILABLE", "BUSY"]).exclude(pk=prev.pk)
                      .order_by("-region").filter(region=prev.region).first()
                      or User.objects.filter(role=Role.AGENT, availability__in=["AVAILABLE", "BUSY"]).exclude(pk=prev.pk).first())
            if target:
                reassign(t, target, prev, reason=f"Shift handover from {prev.name} to {target.name}")
                Message.objects.create(conversation=conv, sender=target, sender_label=target.name, visibility="INTERNAL_NOTE", direction="OUTBOUND",
                                       delivery_status="INTERNAL", created_at=timezone.now(),
                                       content=f"Took over from {prev.name}. Recipient list unchanged after the transfer; supplier contacts still copied.")
                self.transferred_ticket = t

        # 3) Supplier replies that surface new themes from conversations (not from the ticket text)
        replies = [
            "Checked with the property: our extranet still showed the room as available because the allotment was not updated. This is an inventory sync issue on our side; fix in progress.",
            "The guest has a special request for early check-in and an extra bed. We can confirm only on arrival.",
            "Inventory for these dates was on stop-sell but the channel kept showing it as available. Apologies; we are reconciling.",
        ]
        convs = list(Conversation.objects.filter(conversation_type="SUPPLIER").select_related("ticket").order_by("-created_at")[:6])
        for i, c in enumerate(convs):
            text = replies[i % len(replies)]
            at = min(now - timedelta(minutes=15 + i * 7), (c.last_message_at or c.created_at) + timedelta(hours=1)) if c.last_message_at else now - timedelta(hours=i + 1)
            contact = c.recipients.first()
            Message.objects.create(conversation=c, sender=None, sender_label=contact.name if contact else "Supplier", visibility="EXTERNAL_MESSAGE",
                                   direction="INBOUND", delivery_status="RECEIVED", created_at=max(at, c.created_at + timedelta(minutes=10)), content=text)
            c.status, c.last_message_at = "RESPONDED", max(at, c.created_at + timedelta(minutes=10))
            c.save(update_fields=["status", "last_message_at"])
            if c.ticket:
                record_themes(c.ticket, text, "CONVERSATION")

        # 4) Macros / canned replies (intent-aware)
        lead = self.lead
        for title, body, intents, vis, st in [
            ("Refund: chased with supplier", "Hello {{agency}} team,\n\nWe have chased {{supplier}} for the refund on {{tboh}} ({{ticket}}) and asked for the credit date in writing. We will update you within 24 hours.\n\nRegards,\n{{agent}}, TBO Operations",
             ["REFUND_DELAY"], "EXTERNAL_MESSAGE", "PENDING"),
            ("Refund: credited to wallet", "Hello {{agency}} team,\n\nThe refund for {{tboh}} has been credited to your TBO wallet. Please allow up to 2 hours for it to reflect.\n\nRegards,\n{{agent}}",
             ["REFUND_DELAY"], "EXTERNAL_MESSAGE", "RESOLVED"),
            ("Check-in: reconfirming with hotel", "Hello {{agency}} team,\n\nWe are reconfirming the reservation for {{tboh}} directly with the property ahead of check-in on {{checkin}}. You will have a confirmation number shortly.\n\n{{agent}}",
             ["CHECKIN_ISSUE", "BOOKING_CONFIRMATION"], "EXTERNAL_MESSAGE", ""),
            ("Cancellation: processed within LCD", "Hello {{agency}} team,\n\nThe cancellation for {{tboh}} has been processed within the free-cancellation window. No charges apply.\n\n{{agent}}",
             ["CANCELLATION_REQUEST"], "EXTERNAL_MESSAGE", "RESOLVED"),
            ("Amendment: sent to supplier", "Hello {{agency}} team,\n\nYour amendment request for {{tboh}} has been sent to {{supplier}}. We will share the revised voucher once confirmed.\n\n{{agent}}",
             ["BOOKING_MODIFICATION"], "EXTERNAL_MESSAGE", "PENDING"),
            ("Overbooking: relocation plan", "Internal: confirm relocation at supplier cost, same or higher category, transfer included. Get written confirmation from {{supplier}} before informing {{agency}}.",
             ["OVERBOOKING"], "INTERNAL_NOTE", ""),
            ("Ask for more details", "Hello {{agency}} team,\n\nTo help with {{ticket}}, could you share the guest name, booking dates and any supplier reference you have?\n\nThanks,\n{{agent}}",
             [], "EXTERNAL_MESSAGE", "PENDING"),
        ]:
            Macro.objects.create(title=title, body=body, intents=intents, visibility=vis, set_status=st, created_by=lead, usage_count=r.randint(3, 40))

        # 5) CSAT on resolved tickets
        comments = {5: ["Quick and clear, thank you.", "Great follow-up with the hotel."], 4: ["Resolved, but took a couple of reminders."],
                    3: ["OK in the end, slow first response."], 2: ["Had to chase three times for the refund."], 1: ["Guest was denied check-in; very poor."]}
        for t in Ticket.objects.filter(status__in=["RESOLVED", "CLOSED"], resolved_at__isnull=False).order_by("created_at"):
            if r.random() < 0.6:
                rating = r.choices([5, 4, 3, 2, 1], [45, 30, 12, 8, 5])[0]
                comment = r.choice(comments[rating]) if r.random() < 0.5 else ""
                CSATResponse.objects.create(ticket=t, rating=rating, comment=comment, submitted_by=User.objects.filter(agency=t.agency).first(),
                                            agent=t.assigned_agent, created_at=min(t.resolved_at + timedelta(hours=r.randint(1, 20)), now))

        # 6) Product / bug link on technical tickets (feedback loop into the backlog)
        for i, t in enumerate(Ticket.objects.filter(intent="TECHNICAL_ISSUE").order_by("-created_at")[:2]):
            t.product_link = f"https://tracker.example.com/TBO/API-{142 + i}"
            t.save(update_fields=["product_link"])

        # 7) Older, closed history that the retention job archives (still exportable / searchable)
        agencies = list(self.agencies.values())
        for i in range(8):
            ag = agencies[i % len(agencies)]
            intent = ["REFUND_DELAY", "INVOICE_QUERY", "BOOKING_MODIFICATION", "CANCELLATION_REQUEST"][i % 4]
            created = now - timedelta(days=100 + i * 8)
            t = self.make_ticket(agency=ag, intent=intent, created_at=created, status="CLOSED", checkin=created + timedelta(days=6))
            for theme, conf in extract_themes(t.title, t.description):
                IssueTheme.objects.get_or_create(ticket=t, theme=theme, defaults={"confidence": conf})
            sla.recalculate(t)
        archive_closed()
        for t in Ticket.objects.filter(status__in=["NEW", "OPEN", "PENDING", "ESCALATED"]):
            sla.recalculate(t)
        self.mentor_features()

    def mentor_features(self):
        """AI -> human email handoff, an in-flight cancellation & refund case, Hinglish RAG example."""
        from ops import refunds
        from tickets.services import create_ticket

        now = self.now
        sky, blu = self.agencies["Skyline Travels"], self.agencies["BlueSky Travel Group"]
        alpha = self.suppliers["Hotel Supplier Alpha"]
        priya = self.staff["priya.sharma"]
        # 8) A vague ticket the classifier cannot place: it is flagged AND emailed to the human triage address.
        create_ticket(data=dict(title="Please check booking TBOH-61877 urgently",
                                description="Hi team, the guest says something is not right with this booking. Can someone look and revert?",
                                agency=blu, tboh="TBOH-61877", category="ACCOUNT", intent="GENERAL_INQUIRY", priority="MEDIUM",
                                checkin_date=now + timedelta(days=4)),
                      actor=User.objects.filter(agency=blu).first(), classify_fields=["category", "intent", "priority"])
        # 9) Cancellation & refund case part-way through (policy checked, supplier asked with approval).
        t = create_ticket(data=dict(title="Cancel 2 rooms at Seaview Residency – TBOH-61902",
                                    description="Client trip is cancelled. Please cancel both rooms (USD 620 total) and confirm the refund. LCD is tomorrow evening.",
                                    agency=sky, tboh="TBOH-61902", category="CANCELLATION", intent="CANCELLATION_REQUEST", priority="HIGH",
                                    supplier=alpha, checkin_date=now + timedelta(days=3), lcd=now + timedelta(hours=30)),
                          actor=priya)
        case = refunds.start(t, priya, {"booking_amount": "620", "currency": "USD"})
        refunds.act(case, priya, "check_policy", {})
        refunds.act(case, priya, "request_cancellation", {"approved": True})
