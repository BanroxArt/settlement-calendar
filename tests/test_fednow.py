from __future__ import annotations

import datetime as dt

import pytest
from hypothesis import given
from hypothesis import strategies as st

from settlecal import FEDNOW, FedNow, NotAccepted, et, to_et

D, T = dt.date, dt.time
UTC = dt.UTC


def test_readiness_guide_example() -> None:
    # "a payment that is received on June 1 at 7:00:55 p.m. and settles on
    # June 1 at 7:01:00 p.m. ET, would have a cycle date of June 2."
    assert FEDNOW.cycle_date(et(D(2026, 6, 1), T(19, 1, 0))) == D(2026, 6, 2)
    assert FEDNOW.cycle_date(et(D(2026, 6, 1), T(19, 0, 55))) == D(2026, 6, 1)


def test_weekends_and_holidays_settle() -> None:
    t = et(D(2026, 11, 26), T(3, 0))  # Thanksgiving, 3 a.m.
    s = FEDNOW.settle(t, "125.00")
    assert s.settles_at == t and s.settlement_date == D(2026, 11, 26)
    sat_night = et(D(2026, 11, 28), T(22, 0))
    assert FEDNOW.settle(sat_night).settlement_date == D(2026, 11, 29)


def test_extension_moves_rollover() -> None:
    nye = FedNow(extensions={D(2026, 12, 31): T(19, 31)})
    t = et(D(2026, 12, 31), T(19, 15))
    assert FEDNOW.cycle_date(t) == D(2027, 1, 1)
    assert nye.cycle_date(t) == D(2026, 12, 31)


def test_ceiling() -> None:
    capped = FedNow(max_amount="500000")
    t = et(D(2026, 11, 17), T(12, 0))
    assert capped.settle(t, "500000").same_day
    with pytest.raises(NotAccepted):
        capped.settle(t, "500000.01")


@given(st.datetimes(dt.datetime(2026, 1, 1), dt.datetime(2030, 12, 31), timezones=st.just(UTC)))
def test_cycle_date_is_calendar_date_or_next(t: dt.datetime) -> None:
    c = FEDNOW.cycle_date(t)
    local = to_et(t)
    assert c in (local.date(), local.date() + dt.timedelta(days=1))
    assert (c != local.date()) == (local.time() >= T(19, 1))
