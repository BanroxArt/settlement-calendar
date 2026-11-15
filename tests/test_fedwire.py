"""Fedwire Funds and NSS against the published operating-hours page."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from settlecal import ET, FEDERAL_RESERVE, FEDWIRE, NSS, FedwireFunds, Message, et, to_et

D, T = dt.date, dt.time
UTC = dt.UTC


def at_et(y: int, mo: int, d: int, h: int, mi: int = 0, s: int = 0) -> dt.datetime:
    return et(D(y, mo, d), T(h, mi, s))


def test_monday_opens_sunday_9pm() -> None:
    assert to_et(FEDWIRE.opening(D(2026, 11, 16))) == dt.datetime(2026, 11, 15, 21, tzinfo=ET)
    assert FEDWIRE.business_day(at_et(2026, 11, 15, 21, 0)) == D(2026, 11, 16)
    assert FEDWIRE.business_day(at_et(2026, 11, 15, 20, 59, 59)) is None


def test_tuesday_after_monday_holiday_opens_on_the_holiday() -> None:
    # Columbus Day, October 12, 2026.
    assert FEDWIRE.business_day(at_et(2026, 10, 12, 12)) is None
    assert FEDWIRE.business_day(at_et(2026, 10, 12, 21, 5)) == D(2026, 10, 13)


def test_cutoffs_inclusive_of_the_minute() -> None:
    assert FEDWIRE.settle(at_et(2026, 11, 17, 18, 45, 59), Message.CUSTOMER).settlement_date == D(
        2026, 11, 17
    )
    late = FEDWIRE.settle(at_et(2026, 11, 17, 18, 46, 0), Message.CUSTOMER)
    assert late.settlement_date == D(2026, 11, 18)
    assert to_et(late.settles_at) == dt.datetime(2026, 11, 17, 21, 0, tzinfo=ET)
    # Bank transfers until one second before 7:01 p.m.
    assert FEDWIRE.settle(at_et(2026, 11, 17, 19, 0, 59), Message.BANK).settlement_date == D(
        2026, 11, 17
    )
    assert FEDWIRE.settle(at_et(2026, 11, 17, 19, 1, 0), Message.BANK).settlement_date == D(
        2026, 11, 18
    )


def test_special_accounts_and_tax_5pm() -> None:
    for m in (Message.SPECIAL_ACCOUNT, Message.TAX_PAYMENT):
        assert FEDWIRE.settle(at_et(2026, 11, 17, 17, 0, 59), m).settlement_date == D(2026, 11, 17)
        assert FEDWIRE.settle(at_et(2026, 11, 17, 17, 1), m).settlement_date == D(2026, 11, 18)


def test_friday_after_cutoff_goes_to_monday() -> None:
    s = FEDWIRE.settle(at_et(2026, 11, 20, 18, 50), Message.CUSTOMER)
    assert s.settlement_date == D(2026, 11, 23)
    assert to_et(s.accepted_at) == dt.datetime(2026, 11, 22, 21, tzinfo=ET)
    assert not s.same_day


def test_inside_window_is_immediate_and_final() -> None:
    t = at_et(2026, 11, 17, 11, 2, 3)
    s = FEDWIRE.settle(t)
    assert s.settles_at == t and s.accepted_at == t
    assert any("210.31" in n for n in s.notes)


def test_extension() -> None:
    ext = FedwireFunds(extensions={D(2026, 12, 31): {Message.CUSTOMER: T(19, 30)}})
    t = at_et(2026, 12, 31, 19, 15)
    assert ext.settle(t).settlement_date == D(2026, 12, 31)
    assert FEDWIRE.settle(t).settlement_date == D(2027, 1, 4)


def test_expanded_operating_days_design() -> None:
    wire = FedwireFunds.expanded()
    # Sunday and a weekday holiday become funds-transfer business days;
    # Saturday stays closed. Sunday's day opens Saturday 9:00 p.m.
    assert wire.business_day(at_et(2026, 11, 22, 10)) == D(2026, 11, 22)
    assert wire.business_day(at_et(2026, 11, 26, 10)) == D(2026, 11, 26)
    assert wire.business_day(at_et(2026, 11, 21, 10)) is None
    assert wire.business_day(at_et(2026, 11, 21, 21, 30)) == D(2026, 11, 22)


def test_latest_send() -> None:
    assert to_et(FEDWIRE.latest_send(D(2026, 11, 17))).time() == T(18, 45, 59, 999999)
    with pytest.raises(ValueError):
        FEDWIRE.latest_send(D(2026, 11, 26))


def test_from_tokyo() -> None:
    tokyo = ZoneInfo("Asia/Tokyo")
    # 10:30 a.m. Tuesday in Tokyo is 8:30 p.m. Monday ET (winter): before the
    # Tuesday day opens. Queued for 9:00 p.m. ET.
    s = FEDWIRE.settle(dt.datetime(2026, 11, 17, 10, 30, tzinfo=tokyo))
    assert s.settlement_date == D(2026, 11, 17)
    assert s.settles_at.astimezone(tokyo) == dt.datetime(2026, 11, 17, 11, 0, tzinfo=tokyo)


def test_nss_windows() -> None:
    opens, closes = NSS.submission_window(D(2026, 11, 17))
    assert to_et(opens) == dt.datetime(2026, 11, 16, 19, 15, tzinfo=ET)
    assert to_et(closes) == dt.datetime(2026, 11, 17, 18, 30, tzinfo=ET)
    # Monday: Sunday is a holiday observed by the Reserve Banks for NSS.
    opens, _ = NSS.submission_window(D(2026, 11, 16))
    assert to_et(opens) == dt.datetime(2026, 11, 15, 17, 30, tzinfo=ET)
    # Friday after Thanksgiving.
    opens, _ = NSS.submission_window(D(2026, 11, 27))
    assert to_et(opens) == dt.datetime(2026, 11, 26, 17, 30, tzinfo=ET)
    p_open, _ = NSS.processing_window(D(2026, 11, 17))
    assert to_et(p_open).time() == T(21, 0)
    assert NSS.settlement_day(at_et(2026, 11, 17, 18, 31)) == D(2026, 11, 18)
    assert NSS.settlement_day(at_et(2026, 11, 17, 18, 30)) == D(2026, 11, 17)


instants = st.datetimes(dt.datetime(2026, 1, 1), dt.datetime(2029, 12, 31), timezones=st.just(UTC))
messages = st.sampled_from(list(Message))


@settings(max_examples=300)
@given(instants, st.integers(0, 10 * 24 * 3600), messages)
def test_wire_properties(t1: dt.datetime, gap: int, m: Message) -> None:
    t2 = t1 + dt.timedelta(seconds=gap)
    s1, s2 = FEDWIRE.settle(t1, m), FEDWIRE.settle(t2, m)
    assert s1.settles_at <= s2.settles_at
    assert s1.settlement_date <= s2.settlement_date
    assert FEDERAL_RESERVE.is_business_day(s1.settlement_date)
    assert (
        FEDWIRE.opening(s1.settlement_date)
        <= s1.settles_at
        <= FEDWIRE.cutoff(s1.settlement_date, m)
    )
    assert FEDWIRE.business_day(s1.settles_at, m) == s1.settlement_date
