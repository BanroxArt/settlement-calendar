from __future__ import annotations

import datetime as dt

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from settlecal import (
    FEDERAL_RESERVE,
    MON_SAT,
    BusinessCalendar,
    Roll,
    from_dates,
    weekdays_only,
)

D = dt.date


def naive_add(cal: BusinessCalendar, d: dt.date, n: int) -> dt.date:
    step = dt.timedelta(days=1 if n > 0 else -1)
    k = abs(n)
    while k:
        d += step
        if cal.is_business_day(d):
            k -= 1
    return d


def naive_count(cal: BusinessCalendar, a: dt.date, b: dt.date) -> int:
    return sum(1 for i in range(1, (b - a).days + 1) if cal.is_business_day(a + dt.timedelta(i)))


# -- worked examples on the Fed calendar ------------------------------------


def test_add_over_thanksgiving() -> None:
    assert FEDERAL_RESERVE.add(D(2026, 11, 25), 1) == D(2026, 11, 27)
    assert FEDERAL_RESERVE.add(D(2026, 11, 25), 2) == D(2026, 11, 30)


def test_add_over_christmas_and_new_year() -> None:
    # Dec 25, 2026 Fri; Jan 1, 2027 Fri.
    assert FEDERAL_RESERVE.add(D(2026, 12, 23), 3) == D(2026, 12, 29)
    assert FEDERAL_RESERVE.add(D(2026, 12, 31), 1) == D(2027, 1, 4)


def test_start_is_excluded() -> None:
    sat = D(2026, 11, 14)
    assert FEDERAL_RESERVE.add(sat, 1) == D(2026, 11, 16)
    assert FEDERAL_RESERVE.add(sat, 0) == sat
    assert FEDERAL_RESERVE.sub(D(2026, 11, 16), 1) == D(2026, 11, 13)


def test_negative_add_is_sub() -> None:
    assert FEDERAL_RESERVE.add(D(2026, 11, 27), -1) == D(2026, 11, 25)
    assert FEDERAL_RESERVE.sub(D(2026, 11, 25), -1) == D(2026, 11, 27)


def test_count() -> None:
    # 2026 has 261 weekdays and 10 weekday holidays (July 4 is a Saturday).
    assert FEDERAL_RESERVE.count(D(2025, 12, 31), D(2026, 12, 31)) == 251
    assert FEDERAL_RESERVE.count(D(2026, 1, 5), D(2026, 1, 5)) == 0
    assert FEDERAL_RESERVE.count(D(2026, 1, 6), D(2026, 1, 5)) == 0


def test_roll_conventions() -> None:
    cal = FEDERAL_RESERVE
    sat = D(2026, 10, 31)  # Saturday, last day of October
    assert cal.roll(sat, Roll.FOLLOWING) == D(2026, 11, 2)
    assert cal.roll(sat, Roll.MODIFIED_FOLLOWING) == D(2026, 10, 30)
    assert cal.roll(sat, Roll.PRECEDING) == D(2026, 10, 30)
    sun = D(2026, 11, 1)  # Sunday, first of November
    assert cal.roll(sun, Roll.MODIFIED_PRECEDING) == D(2026, 11, 2)
    assert cal.roll(D(2026, 11, 2), Roll.PRECEDING) == D(2026, 11, 2)


def test_saturday_banking_calendar_respects_saturday_holiday() -> None:
    cal = BusinessCalendar(weekmask=MON_SAT)
    assert not cal.is_business_day(D(2026, 7, 4))  # Saturday holiday
    assert cal.is_business_day(D(2026, 7, 11))


def test_extra_open_and_closed() -> None:
    storm = D(2026, 3, 3)
    cal = FEDERAL_RESERVE.with_closures(storm)
    assert not cal.is_business_day(storm)
    assert cal.add(D(2026, 3, 2), 1) == D(2026, 3, 4)
    special = BusinessCalendar(extra_open=frozenset({D(2026, 11, 28)}))
    assert special.add(D(2026, 11, 27), 1) == D(2026, 11, 28)
    with pytest.raises(ValueError):
        BusinessCalendar(extra_open=frozenset({storm}), extra_closed=frozenset({storm}))


def test_bad_weekmask() -> None:
    with pytest.raises(ValueError):
        BusinessCalendar(weekmask=frozenset())
    with pytest.raises(ValueError):
        BusinessCalendar(weekmask=frozenset({7}))


def test_intersection_with_exchange_style_calendar() -> None:
    # A made-up venue closed on Good Friday 2026 (April 3) but open on
    # Columbus Day. Settlement needs both open.
    venue = from_dates([D(2026, 4, 3)], name="venue")
    both = venue & FEDERAL_RESERVE
    assert not both.is_business_day(D(2026, 4, 3))
    assert not both.is_business_day(D(2026, 10, 12))
    assert both.add(D(2026, 4, 2), 1) == D(2026, 4, 6)
    either = venue | FEDERAL_RESERVE
    assert either.is_business_day(D(2026, 4, 3))
    assert either.is_business_day(D(2026, 10, 12))


def test_closures_in() -> None:
    assert len(FEDERAL_RESERVE.closures_in(2026)) == 10
    assert weekdays_only().closures_in(2026) == []


def test_business_days_iter() -> None:
    days = list(FEDERAL_RESERVE.business_days(D(2026, 11, 21), D(2026, 11, 30)))
    assert days == [D(2026, 11, d) for d in (23, 24, 25, 27, 30)]


# -- properties over random calendars -----------------------------------------

dates = st.dates(D(2003, 1, 1), D(2190, 12, 31))
masks = st.frozensets(st.integers(0, 6), min_size=1, max_size=7)
small_dates = st.dates(D(2010, 1, 1), D(2012, 12, 31))


@st.composite
def calendars(draw: st.DrawFn) -> BusinessCalendar:
    mask = draw(masks)
    closed = draw(st.frozensets(small_dates, max_size=60))
    opened = draw(st.frozensets(small_dates, max_size=20)) - closed
    return from_dates(closed, weekmask=mask, opened=opened)


@settings(max_examples=300)
@given(calendars(), small_dates, st.integers(0, 120))
def test_add_sub_match_naive_on_random_calendars(cal: BusinessCalendar, d: dt.date, n: int) -> None:
    expect_fwd = naive_add(cal, d, n) if n else d
    expect_back = naive_add(cal, d, -n) if n else d
    assert cal.add(d, n) == expect_fwd
    assert cal.sub(d, n) == expect_back


@settings(max_examples=300)
@given(calendars(), small_dates, small_dates)
def test_count_matches_naive(cal: BusinessCalendar, a: dt.date, b: dt.date) -> None:
    assert cal.count(a, b) == (naive_count(cal, a, b) if b > a else 0)


@settings(max_examples=200)
@given(dates, st.integers(1, 400))
def test_round_trip_fed(d: dt.date, n: int) -> None:
    cal = FEDERAL_RESERVE
    fwd = cal.add(d, n)
    assert cal.is_business_day(fwd)
    assert cal.count(d, fwd) == n
    assert cal.sub(fwd, n) == cal.previous_business_day(d)
    back = cal.sub(d, n)
    assert cal.add(back, n) == cal.next_business_day(d)


@settings(max_examples=200)
@given(dates, st.integers(0, 300), st.integers(0, 300))
def test_add_composes_and_is_monotone(d: dt.date, m: int, n: int) -> None:
    cal = FEDERAL_RESERVE
    assert cal.add(cal.add(d, m), n) == cal.add(d, m + n) or (m == 0 and not cal.is_business_day(d))
    if m < n:
        assert cal.add(d, m) < cal.add(d, n)


@settings(max_examples=200)
@given(dates, dates, st.integers(1, 50))
def test_add_monotone_in_start(a: dt.date, b: dt.date, n: int) -> None:
    lo, hi = min(a, b), max(a, b)
    assert FEDERAL_RESERVE.add(lo, n) <= FEDERAL_RESERVE.add(hi, n)
    assert FEDERAL_RESERVE.sub(lo, n) <= FEDERAL_RESERVE.sub(hi, n)


@settings(max_examples=100)
@given(calendars(), calendars(), small_dates)
def test_composition_truth_table(a: BusinessCalendar, b: BusinessCalendar, d: dt.date) -> None:
    either = a | b
    assert either.is_business_day(d) == (a.is_business_day(d) or b.is_business_day(d))
    if not (a.weekmask & b.weekmask):
        with pytest.raises(ValueError):
            a & b
        return
    both = a & b
    assert both.is_business_day(d) == (a.is_business_day(d) and b.is_business_day(d))
