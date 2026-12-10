from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role, User
from directory.models import Agency, Supplier, SupplierContact


@pytest.fixture(autouse=True)
def _clear_cache(settings):
    settings.LLM_API_KEY = ""  # tests never depend on an external AI provider
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def world(db):
    sky = Agency.objects.create(name="Skyline Travels", agency_code="AG-1", country="India", region="South Asia", email="a@sky.demo")
    hor = Agency.objects.create(name="Horizon Holidays", agency_code="AG-2", country="UAE", region="Middle East", email="a@hor.demo")
    alpha = Supplier.objects.create(name="Hotel Supplier Alpha", supplier_code="SUP-A", region="Global", contact_email="r@alpha.demo")
    c1 = SupplierContact.objects.create(supplier=alpha, name="Meera", email="refunds@alpha.demo")
    c2 = SupplierContact.objects.create(supplier=alpha, name="Tom", email="tom@alpha.demo")
    mk = lambda email, **kw: User.objects.create_user(email, "pw", **kw)
    w = dict(
        sky=sky, hor=hor, alpha=alpha, contacts=[c1, c2],
        priya=mk("priya@x.demo", name="Priya Sharma", role=Role.AGENT, region="South Asia", countries=["India"], expertise=["REFUND_DELAY"], max_workload=5, seniority=3),
        arjun=mk("arjun@x.demo", name="Arjun Mehta", role=Role.AGENT, region="South Asia", countries=["India"], expertise=["BOOKING"], max_workload=5, seniority=2),
        omar=mk("omar@x.demo", name="Omar Haddad", role=Role.AGENT, region="Middle East", countries=["UAE"], expertise=["REFUND_DELAY"], max_workload=5),
        away=mk("away@x.demo", name="Sara Away", role=Role.AGENT, region="South Asia", countries=["India"], expertise=["REFUND_DELAY"], availability="AWAY", max_workload=5, seniority=3),
        manager=mk("vikram@x.demo", name="Vikram Rao", role=Role.ESCALATION_MANAGER, region="South Asia"),
        lead=mk("lead@x.demo", name="Rahul Kapoor", role=Role.LEAD, region="Global"),
        sky_user=mk("ops@sky.demo", name="Skyline Ops", role=Role.AGENCY, agency=sky),
        hor_user=mk("ops@hor.demo", name="Horizon Ops", role=Role.AGENCY, agency=hor),
    )
    return w


def client_for(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def make_ticket(world):
    from tickets.services import create_ticket

    def _make(actor=None, **kw):
        data = dict(title="Refund not received", description="The refund for the cancelled booking has not been received.",
                    agency=world["sky"], tboh="TBOH-78291", category="PAYMENT", intent="REFUND_DELAY", priority="MEDIUM",
                    supplier=world["alpha"], checkin_date=timezone.now() + timedelta(days=5))
        data.update(kw)
        return create_ticket(data=data, actor=actor or world["priya"])

    return _make
