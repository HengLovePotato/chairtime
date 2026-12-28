from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from salon.models import AppointmentStatus, Service, TimeOff
from salon.services.availability import check_slot, find_slots
from salon.services.errors import SlotUnavailable
from tests.conftest import MONDAY, NOW, at

pytestmark = pytest.mark.django_db


def hhmm(slots: list[Any]) -> list[str]:
    return [f"{s.start:%H:%M}" for s in slots]


def test_slots_follow_hours_break_and_staff_duration(
    skills: None, cut: Service, ana: Any, ben: Any
) -> None:
    ana_slots = find_slots(cut, MONDAY, now=NOW, staff=ana)
    assert hhmm(ana_slots)[:2] == ["09:00", "09:15"]
    assert "12:15" in hhmm(ana_slots)
    assert "12:30" not in hhmm(ana_slots)
    assert hhmm(ana_slots)[-1] == "17:15"
    ben_slots = find_slots(cut, MONDAY, now=NOW, staff=ben)
    assert hhmm(ben_slots)[-1] == "15:30"  # Ben's cut takes 30 minutes
    assert ben_slots[0].end - ben_slots[0].start == timedelta(minutes=30)


def test_anyone_lists_least_booked_stylist_first(
    skills: None, cut: Service, ana: Any, ben: Any, book: Any
) -> None:
    book(ben, at(MONDAY, 14))
    slots = {f"{s.start:%H:%M}": s.staff_ids for s in find_slots(cut, MONDAY, now=NOW)}
    assert slots["10:00"] == [ana.pk, ben.pk]
    assert slots["09:00"] == [ana.pk]  # Ben starts at 10


def test_bookings_and_buffers_remove_slots(skills: None, cut: Service, ana: Any, book: Any) -> None:
    book(ana, at(MONDAY, 10))  # 10:00-10:45, buffer to 11:00
    starts = hhmm(find_slots(cut, MONDAY, now=NOW, staff=ana))
    assert "09:00" in starts
    assert "09:15" not in starts  # would need the chair until 10:15
    assert "10:45" not in starts
    assert "11:00" in starts


def test_cancelled_and_no_show_free_the_chair(
    skills: None, cut: Service, ana: Any, book: Any
) -> None:
    appt = book(ana, at(MONDAY, 10))
    appt.status = AppointmentStatus.CANCELLED
    appt.save()
    assert "10:00" in hhmm(find_slots(cut, MONDAY, now=NOW, staff=ana))


def test_time_off_blocks_slots(skills: None, cut: Service, ana: Any) -> None:
    TimeOff.objects.create(
        staff=ana, starts_at=at(MONDAY, 14), ends_at=at(MONDAY, 18), reason="Dentist"
    )
    assert hhmm(find_slots(cut, MONDAY, now=NOW, staff=ana))[-1] == "12:15"


def test_desk_can_book_from_now_online_needs_notice(skills: None, cut: Service, ana: Any) -> None:
    now = at(MONDAY, 9, 7)
    assert hhmm(find_slots(cut, MONDAY, now=now, staff=ana))[0] == "09:00"
    assert hhmm(find_slots(cut, MONDAY, now=now, staff=ana, online=True))[0] == "11:15"


def test_online_horizon_past_days_and_offline_services(
    skills: None, cut: Service, colour: Service, ana: Any
) -> None:
    assert find_slots(cut, MONDAY + timedelta(days=31), now=NOW, online=True) == []
    assert find_slots(cut, MONDAY + timedelta(days=31), now=NOW) != []
    assert find_slots(cut, MONDAY - timedelta(days=1), now=NOW) == []
    assert find_slots(colour, MONDAY, now=NOW, online=True) == []
    assert find_slots(colour, MONDAY, now=NOW) != []


def test_inactive_staff_or_service_offers_nothing(
    skills: None, cut: Service, ana: Any, ben: Any
) -> None:
    ana.takes_bookings = False
    ana.save()
    assert {i for s in find_slots(cut, MONDAY, now=NOW) for i in s.staff_ids} == {ben.pk}
    cut.is_active = False
    cut.save()
    assert find_slots(cut, MONDAY, now=NOW) == []


def test_salon_time_zone_shifts_the_day(salon: Any, skills: None, cut: Service, ana: Any) -> None:
    salon.timezone = "Asia/Kuala_Lumpur"
    salon.save()
    slots = find_slots(cut, MONDAY, now=NOW - timedelta(days=1), staff=ana, salon=salon)
    assert slots[0].start == at(MONDAY, 1)  # 09:00 in KL is 01:00 UTC


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"start": at(MONDAY, 8)}, "outside_hours"),
        ({"start": at(MONDAY, 12, 30)}, "outside_hours"),
        ({"start": at(MONDAY, 7), "now": at(MONDAY, 7, 30)}, "in_past"),
        ({"start": at(MONDAY, 9), "online": True}, "too_soon"),
        ({"start": at(MONDAY + timedelta(days=40), 10), "online": True}, "too_far"),
    ],
)
def test_check_slot_explains_refusals(
    salon: Any, skills: None, cut: Service, ana: Any, kwargs: dict[str, Any], code: str
) -> None:
    args = {"staff": ana, "service": cut, "now": NOW, "online": False, "salon": salon, **kwargs}
    with pytest.raises(SlotUnavailable) as raised:
        check_slot(**args)
    assert raised.value.code == code


def test_check_slot_refuses_unskilled_or_overlapping(
    salon: Any, skills: None, cut: Service, colour: Service, ana: Any, ben: Any, book: Any
) -> None:
    with pytest.raises(SlotUnavailable, match="doesn't do"):
        check_slot(
            staff=ben, service=colour, start=at(MONDAY, 10), now=NOW, online=False, salon=salon
        )
    book(ana, at(MONDAY, 10))
    with pytest.raises(SlotUnavailable) as raised:
        check_slot(
            staff=ana, service=cut, start=at(MONDAY, 10, 30), now=NOW, online=False, salon=salon
        )
    assert raised.value.code == "overlap"
    TimeOff.objects.create(staff=ana, starts_at=at(MONDAY, 15), ends_at=at(MONDAY, 16))
    with pytest.raises(SlotUnavailable) as raised:
        check_slot(staff=ana, service=cut, start=at(MONDAY, 15), now=NOW, online=False, salon=salon)
    assert raised.value.code == "time_off"
