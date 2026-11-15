from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from settlecal import ET, et, require_aware, to_et, wall_status, wall_to_utc
from settlecal.tz import shifted_et_date

UTC = dt.UTC
D, T = dt.date, dt.time


def test_naive_refused() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        require_aware(dt.datetime(2026, 11, 16, 10, 0))


def test_offsets_follow_us_dst() -> None:
    assert et(D(2026, 1, 15), T(10, 30)) == dt.datetime(2026, 1, 15, 15, 30, tzinfo=UTC)
    assert et(D(2026, 7, 15), T(10, 30)) == dt.datetime(2026, 7, 15, 14, 30, tzinfo=UTC)


def test_spring_forward_gap_resolves_to_transition() -> None:
    # March 8, 2026: 2:00 a.m. EST jumps to 3:00 a.m. EDT at 07:00 UTC.
    assert wall_status(D(2026, 3, 8), T(2, 15)) == "gap"
    assert et(D(2026, 3, 8), T(2, 15)) == dt.datetime(2026, 3, 8, 7, 0, tzinfo=UTC)
    assert to_et(et(D(2026, 3, 8), T(2, 15))).time() == T(3, 0)


def test_fall_back_fold_resolves_to_earlier() -> None:
    # November 1, 2026: 1:30 a.m. happens at 05:30 UTC (EDT) and 06:30 UTC (EST).
    assert wall_status(D(2026, 11, 1), T(1, 30)) == "fold"
    assert et(D(2026, 11, 1), T(1, 30)) == dt.datetime(2026, 11, 1, 5, 30, tzinfo=UTC)


def test_same_tzinfo_comparison_ignores_fold_but_utc_does_not() -> None:
    # The PEP 495 trap the package avoids by comparing in UTC.
    first = dt.datetime(2026, 11, 1, 1, 30, tzinfo=ET, fold=0)
    second = dt.datetime(2026, 11, 1, 1, 30, tzinfo=ET, fold=1)
    assert first == second  # same wall clock, same tzinfo: equal
    assert first.astimezone(UTC) != second.astimezone(UTC)
    assert second.astimezone(UTC) - first.astimezone(UTC) == dt.timedelta(hours=1)


def test_other_zone_gap() -> None:
    london = ZoneInfo("Europe/London")
    assert wall_status(D(2026, 3, 29), T(1, 30), london) == "gap"
    assert wall_to_utc(D(2026, 3, 29), T(1, 30), london) == dt.datetime(
        2026, 3, 29, 1, 0, tzinfo=UTC
    )


def test_banking_day_shift_is_wall_clock() -> None:
    # 2:59 a.m. ET belongs to the previous day's banking day, even on the night
    # the clocks go back.
    t = dt.datetime(2026, 11, 3, 2, 59, tzinfo=ET)
    assert shifted_et_date(t, 3) == D(2026, 11, 2)
    t = dt.datetime(2026, 11, 3, 3, 0, tzinfo=ET)
    assert shifted_et_date(t, 3) == D(2026, 11, 3)


zones = st.sampled_from(
    [
        "America/New_York",
        "America/Los_Angeles",
        "America/Phoenix",
        "Europe/London",
        "Asia/Tokyo",
        "Asia/Kolkata",
        "Australia/Lord_Howe",
        "Pacific/Chatham",
        "UTC",
    ]
)
walls = st.times().map(lambda t: t.replace(microsecond=0))


@given(st.dates(D(2001, 1, 1), D(2100, 12, 31)), walls, zones)
def test_wall_to_utc_is_first_instant_at_or_after(day: dt.date, at: dt.time, zone: str) -> None:
    z = ZoneInfo(zone)
    naive = dt.datetime.combine(day, at)
    got = wall_to_utc(day, at, z)
    assert got.astimezone(z).replace(tzinfo=None) >= naive
    before = (got - dt.timedelta(seconds=1)).astimezone(z).replace(tzinfo=None)
    assert before < naive
    if wall_status(day, at, z) != "gap":
        assert got.astimezone(z).replace(tzinfo=None) == naive
