"""Time-of-day routing: shift windows in each agent's own time zone."""
from datetime import datetime, time, timezone

import pytest

from accounts.models import User
from tests.conftest import client_for
from tickets import routing

W = {"region": 30, "country": 10, "availability": 20, "expertise": 25, "priority_fit": 15, "workload_penalty": 30, "shift": 10}
ON = {"enabled": True, "ending_soon_minutes": 60, "after_hours_fallback": True}


def cand(name, tz, start, end, **kw):
    base = dict(id=name, name=name, region="South Asia", countries=["India"], expertise=["REFUND_DELAY"],
                availability="AVAILABLE", max_workload=10, current_workload=0, seniority=2)
    base.update(kw)
    return routing.Candidate(**base, timezone=tz, shift_start=time.fromisoformat(start) if start else None,
                             shift_end=time.fromisoformat(end) if end else None)


def score(cands, now, shifts=ON):
    return routing.score_candidates(candidates=cands, agency_region="South Asia", agency_country="India",
                                    intent="REFUND_DELAY", category="PAYMENT", priority="MEDIUM", weights=W,
                                    now=now, shifts=shifts)


def utc(h, m=0):
    return datetime(2026, 12, 14, h, m, tzinfo=timezone.utc)


def test_shift_status_handles_time_zones_and_overnight_windows():
    day = cand("Day", "Asia/Kolkata", "08:00", "20:00")
    night = cand("Night", "Asia/Kolkata", "20:00", "08:00")
    # 06:30 UTC = 12:00 IST
    assert routing.shift_status(day, utc(6, 30))["on_shift"] is True
    assert routing.shift_status(night, utc(6, 30))["on_shift"] is False
    # 20:30 UTC = 02:00 IST next day: inside the overnight window
    st = routing.shift_status(night, utc(20, 30))
    assert st["on_shift"] and st["local_time"] == "02:00" and st["minutes_left"] == 360
    assert routing.shift_status(cand("Any", "UTC", "", ""), utc(3)) is None
    # start == end means a 24-hour shift
    assert routing.shift_status(cand("24h", "UTC", "09:00", "09:00"), utc(3))["on_shift"] is True


def test_off_shift_agents_are_excluded_and_explained():
    res = score([cand("Day", "Asia/Kolkata", "08:00", "20:00"), cand("Night", "Asia/Kolkata", "20:00", "08:00")], utc(6, 30))
    best, other = res[0], res[1]
    assert best.candidate.name == "Day" and best.eligible and best.breakdown["shift"] == 10
    assert any(r.startswith("On shift (local 12:00") for r in best.reasons)
    assert not other.eligible and other.exclusion.startswith("Off shift (local 12:00, shift 20:00–08:00)")


def test_shift_ending_soon_gets_reduced_weight():
    # 14:00 UTC = 19:30 IST: Day ends in 30 min, Late runs until midnight
    res = score([cand("Day", "Asia/Kolkata", "08:00", "20:00"), cand("Late", "Asia/Kolkata", "12:00", "00:00")], utc(14))
    day = next(r for r in res if r.candidate.name == "Day")
    assert day.eligible and day.breakdown["shift"] == pytest.approx(3.0)
    assert "Shift ends in 30 min (local 19:30)" in day.reasons
    assert res[0].candidate.name == "Late"


def test_after_hours_fallback_when_nobody_is_on_shift():
    cands = [cand("Day", "Asia/Kolkata", "08:00", "20:00")]
    res = score(cands, utc(22))  # 03:30 IST
    assert res[0].eligible and "After-hours fallback" in res[0].reasons[-2]
    res = score(cands, utc(22), {**ON, "after_hours_fallback": False})
    assert not res[0].eligible


def test_shifts_ignored_when_disabled_or_no_clock():
    cands = [cand("Night", "Asia/Kolkata", "20:00", "08:00")]
    assert score(cands, utc(6, 30), {**ON, "enabled": False})[0].eligible
    assert "shift" not in score(cands, None)[0].breakdown


def test_live_routing_uses_shift_windows(world, make_ticket, settings):
    settings.ROUTING_NOW = "2026-12-14T20:30:00Z"  # 02:00 IST
    User.objects.filter(pk=world["priya"].pk).update(timezone="Asia/Kolkata", shift_start=time(8), shift_end=time(20))
    User.objects.filter(pk=world["arjun"].pk).update(timezone="Asia/Kolkata", shift_start=time(20), shift_end=time(8))
    t = make_ticket()
    assert t.assigned_agent == world["arjun"]
    rec = routing.recommend(t)
    priya = next(c for c in rec["candidates"] if c["name"] == "Priya Sharma")
    assert priya["eligible"] is False and priya["shift"]["on_shift"] is False


def test_lead_can_set_shift_and_team_shows_live_state(world, settings):
    settings.ROUTING_NOW = "2026-12-14T06:30:00Z"
    lead = client_for(world["lead"])
    r = lead.patch(f"/api/v1/team/{world['priya'].id}", {"timezone": "Asia/Kolkata", "shift_start": "08:00", "shift_end": "20:00"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["shift_now"]["on_shift"] is True and r.json()["shift_now"]["local_time"] == "12:00"
    bad = lead.patch(f"/api/v1/team/{world['priya'].id}", {"timezone": "Mars/Base"}, format="json")
    assert bad.status_code == 400
    # agents may only change their own availability, not shifts
    assert client_for(world["priya"]).patch(f"/api/v1/team/{world['priya'].id}", {"shift_start": "00:00"}, format="json").status_code == 403
