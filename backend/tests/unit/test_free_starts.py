"""Pure availability maths: no database."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from salon.services.availability import (
    Interval,
    day_bounds,
    free_starts,
    local_datetime,
    working_intervals,
)

pytestmark = pytest.mark.unit

UTC_TZ = ZoneInfo("UTC")
LONDON = ZoneInfo("Europe/London")
KL = ZoneInfo("Asia/Kuala_Lumpur")
DAY = date(2027, 1, 11)


def t(hh: int, mm: int = 0, day: date = DAY) -> datetime:
    return datetime.combine(day, time(hh, mm), tzinfo=UTC)


def hhmm(starts: list[datetime], tz: ZoneInfo = UTC_TZ) -> list[str]:
    return [f"{s.astimezone(tz):%H:%M}" for s in starts]


def starts(**kw: object) -> list[datetime]:
    defaults: dict[str, object] = {
        "working": [Interval(t(9), t(12))],
        "busy": [],
        "duration": 60,
        "buffer": 0,
        "step": 30,
        "earliest": t(0),
        "tz": UTC_TZ,
    }
    defaults.update(kw)
    return free_starts(**defaults)  # type: ignore[arg-type]


def test_empty_day_offers_every_step_that_fits() -> None:
    assert hhmm(starts()) == ["09:00", "09:30", "10:00", "10:30", "11:00"]


def test_service_must_finish_by_closing_but_buffer_may_overrun() -> None:
    assert hhmm(starts(buffer=30))[-1] == "11:00"


def test_buffer_cannot_run_into_the_next_booking() -> None:
    busy = [Interval(t(11), t(12))]
    # 09:30 + 60 + 30 buffer = 11:00 -> fine; 10:00 would need until 11:30 -> clash.
    assert hhmm(starts(busy=busy, buffer=30)) == ["09:00", "09:30"]


def test_jumps_past_a_booking_and_realigns_to_the_grid() -> None:
    busy = [Interval(t(9, 40), t(10, 10))]
    assert hhmm(starts(busy=busy, step=15, working=[Interval(t(9), t(11, 30))])) == [
        "10:15",
        "10:30",
    ]


def test_earliest_is_rounded_up_to_the_step() -> None:
    assert hhmm(starts(earliest=t(9, 41), step=15)) == [
        "09:45",
        "10:00",
        "10:15",
        "10:30",
        "10:45",
        "11:00",
    ]


def test_odd_opening_minute_aligns_to_local_clock() -> None:
    assert hhmm(starts(working=[Interval(t(9, 10), t(11))], step=30)) == ["09:30", "10:00"]


def test_split_shift_never_straddles_the_break() -> None:
    working = [Interval(t(9), t(10, 30)), Interval(t(11), t(12))]
    assert hhmm(starts(working=working)) == ["09:00", "09:30", "11:00"]


def test_nothing_fits_when_service_longer_than_block() -> None:
    assert starts(duration=240) == []


def test_working_intervals_merge_touching_blocks_and_skip_empty() -> None:
    blocks = [(time(9), time(12)), (time(12), time(14)), (time(15), time(15))]
    assert working_intervals(DAY, UTC_TZ, blocks) == [Interval(t(9), t(14))]


def test_working_intervals_use_salon_time_zone() -> None:
    (interval,) = working_intervals(DAY, KL, [(time(10), time(19))])
    assert interval.start == t(2)
    assert interval.end == t(11)


def test_spring_forward_day_has_one_hour_less_and_slots_stay_on_local_grid() -> None:
    spring = date(2027, 3, 28)  # UK clocks go 01:00 -> 02:00 GMT/BST
    bounds = day_bounds(spring, LONDON)
    assert bounds.end - bounds.start == timedelta(hours=23)
    (interval,) = working_intervals(spring, LONDON, [(time(9), time(11))])
    result = free_starts(
        working=[interval],
        busy=[],
        duration=60,
        buffer=0,
        step=30,
        earliest=bounds.start,
        tz=LONDON,
    )
    assert hhmm(result, LONDON) == ["09:00", "09:30", "10:00"]
    assert result[0] == datetime(2027, 3, 28, 8, 0, tzinfo=UTC)


def test_wall_time_inside_the_gap_resolves_forwards() -> None:
    missing = local_datetime(date(2027, 3, 28), time(1, 30), LONDON)
    assert missing.astimezone(LONDON).strftime("%H:%M") == "02:30"


def test_fall_back_day_has_25_hours() -> None:
    autumn = date(2027, 10, 31)
    bounds = day_bounds(autumn, LONDON)
    assert bounds.end - bounds.start == timedelta(hours=25)


def test_interval_overlap_is_half_open() -> None:
    a = Interval(t(9), t(10))
    assert not a.overlaps(Interval(t(10), t(11)))
    assert a.overlaps(Interval(t(9, 59), t(11)))
    assert a.contains(Interval(t(9), t(10)))
    assert not a.contains(Interval(t(9), t(10, 1)))
