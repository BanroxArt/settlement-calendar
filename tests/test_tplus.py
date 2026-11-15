from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from settlecal import FEDERAL_RESERVE, et, from_dates, tminus, tplus

D, T = dt.date, dt.time
UTC = dt.UTC


def test_t_plus_one_over_thanksgiving() -> None:
    r = tplus(et(D(2026, 11, 25), T(11, 0)), 1)
    assert (r.trade_date, r.settlement_date, r.rolled) == (D(2026, 11, 25), D(2026, 11, 27), False)


def test_after_cutoff_counts_from_next_business_day() -> None:
    r = tplus(et(D(2026, 11, 25), T(16, 30)), 1, cutoff=T(16, 0))
    assert r.trade_date == D(2026, 11, 27) and r.settlement_date == D(2026, 11, 30) and r.rolled


def test_weekend_trade_rolls() -> None:
    r = tplus(et(D(2026, 11, 21), T(10, 0)), 2)
    assert r.trade_date == D(2026, 11, 23) and r.settlement_date == D(2026, 11, 25)


def test_cutoff_is_new_york_wall_time_from_any_zone() -> None:
    pt = ZoneInfo("America/Los_Angeles")
    # 1:30 p.m. PT is 4:30 p.m. ET: after a 4:00 p.m. ET cutoff.
    r = tplus(dt.datetime(2026, 11, 17, 13, 30, tzinfo=pt), 1, cutoff=T(16, 0))
    assert r.trade_date == D(2026, 11, 18)
    # 12:30 p.m. PT is 3:30 p.m. ET: before it.
    r = tplus(dt.datetime(2026, 11, 17, 12, 30, tzinfo=pt), 1, cutoff=T(16, 0))
    assert r.trade_date == D(2026, 11, 17)


def test_composed_calendar() -> None:
    venue = from_dates([D(2026, 4, 3)])  # made-up closure on Good Friday
    r = tplus(et(D(2026, 4, 2), T(10, 0)), 1, calendar=venue & FEDERAL_RESERVE)
    assert r.settlement_date == D(2026, 4, 6)
    assert tplus(et(D(2026, 4, 2), T(10, 0)), 1).settlement_date == D(2026, 4, 3)


def test_negative_refused() -> None:
    with pytest.raises(ValueError):
        tplus(et(D(2026, 4, 2), T(10, 0)), -1)
    with pytest.raises(ValueError):
        tminus(D(2026, 4, 2), -1)


@settings(max_examples=300)
@given(st.dates(D(2001, 1, 1), D(2190, 1, 1)), st.integers(0, 5))
def test_tminus_is_latest_trade_date(s: dt.date, n: int) -> None:
    t = tminus(s, n)
    assert FEDERAL_RESERVE.is_business_day(t)
    assert FEDERAL_RESERVE.add(t, n) <= s
    assert FEDERAL_RESERVE.add(FEDERAL_RESERVE.add(t, 1), n) > s


@settings(max_examples=200)
@given(
    st.datetimes(dt.datetime(2026, 1, 1), dt.datetime(2030, 1, 1), timezones=st.just(UTC)),
    st.integers(0, 3),
)
def test_settlement_after_trade(t: dt.datetime, n: int) -> None:
    r = tplus(t, n, cutoff=T(16, 0))
    assert FEDERAL_RESERVE.is_business_day(r.settlement_date)
    assert FEDERAL_RESERVE.count(r.trade_date, r.settlement_date) == n
