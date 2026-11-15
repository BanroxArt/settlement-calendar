"""FedACH windows and settlement against the published schedule and OC 4."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from settlecal import (
    ET,
    FEDACH,
    FEDERAL_RESERVE,
    PUBLISHED_HOLIDAY_PROCESSING_2026,
    AchItem,
    Direction,
    FedACH,
    Kind,
    NotAccepted,
    et,
    published_2026_overrides,
    to_et,
    wall_status,
)

D, T = dt.date, dt.time
UTC = dt.UTC
PT = ZoneInfo("America/Los_Angeles")


def at_et(y: int, mo: int, d: int, h: int, mi: int = 0, s: int = 0) -> dt.datetime:
    return et(D(y, mo, d), T(h, mi, s))


def credit(amount: str = "2500.00", eff: dt.date | None = None, **kw: object) -> AchItem:
    return AchItem(amount, eff, **kw)  # type: ignore[arg-type]


# -- the processing schedule ---------------------------------------------------


def labels(p: dt.date) -> list[str]:
    return [w.label for w in FEDACH.windows_on(p)]


def test_regular_weekday_has_all_six_windows() -> None:
    wins = FEDACH.windows_on(D(2026, 11, 17))  # Tuesday
    assert [w.label for w in wins] == [
        "10:30 ET",
        "14:45 ET",
        "16:45 ET",
        "20:00 ET",
        "22:45 ET",
        "02:15 ET",
    ]
    assert [to_et(w.same_day_settles_at).time() for w in wins[:3] if w.same_day_settles_at] == [
        T(13, 0),
        T(17, 0),
        T(18, 0),
    ]
    assert all(w.same_day_settles_at is None for w in wins[3:])
    assert {w.next_day for w in wins} == {D(2026, 11, 18)}
    # The 2:15 a.m. deadline is on the next calendar day.
    assert to_et(wins[-1].deadline) == dt.datetime(2026, 11, 18, 2, 15, tzinfo=ET)


def test_no_8pm_window_on_friday() -> None:
    assert "20:00 ET" not in labels(D(2026, 11, 20))
    assert "22:45 ET" in labels(D(2026, 11, 20))
    assert "02:15 ET" in labels(D(2026, 11, 20))  # Saturday 2:15 a.m., before 3:00 end


def test_weekend_saturday_none_sunday_evening_only() -> None:
    assert labels(D(2026, 11, 21)) == []
    assert labels(D(2026, 11, 22)) == ["20:00 ET", "22:45 ET", "02:15 ET"]
    for w in FEDACH.windows_on(D(2026, 11, 22)):
        assert w.next_day == D(2026, 11, 23)
        assert w.same_day_settles_at is None


def test_monday_holiday_evening_settles_tuesday() -> None:
    # Columbus Day, Monday October 12, 2026: nothing Sunday night, evening
    # windows from 5:30 p.m. on the holiday for Tuesday.
    assert labels(D(2026, 10, 11)) == []
    wins = FEDACH.windows_on(D(2026, 10, 12))
    assert [w.label for w in wins] == ["20:00 ET", "22:45 ET", "02:15 ET"]
    assert {w.next_day for w in wins} == {D(2026, 10, 13)}


def test_saturday_holiday_stops_friday_night() -> None:
    # Independence Day 2026 is Saturday: no 2:15 a.m. window on the holiday.
    assert labels(D(2026, 7, 3)) == ["10:30 ET", "14:45 ET", "16:45 ET", "22:45 ET"]


@pytest.mark.parametrize(("holiday", "ends", "resumes"), PUBLISHED_HOLIDAY_PROCESSING_2026)
def test_derived_rule_reproduces_published_2026_holiday_table(
    holiday: str, ends: dt.datetime, resumes: dt.datetime
) -> None:
    banking_day = FEDERAL_RESERVE.add(resumes.date(), 1)
    (c,) = [c for c in FEDACH.closures(banking_day.year) if c.banking_day == banking_day]
    assert to_et(c.ends).replace(tzinfo=None) == ends, holiday
    assert to_et(c.resumes).replace(tzinfo=None) == resumes, holiday
    assert not FEDACH.is_processing(et(ends.date(), ends.time()))
    assert FEDACH.is_processing(et(ends.date(), ends.time()) - dt.timedelta(seconds=1))
    assert FEDACH.is_processing(et(resumes.date(), resumes.time()))


def test_published_overrides_take_precedence() -> None:
    odd = FedACH(
        published_closures={
            D(2026, 11, 27): (dt.datetime(2026, 11, 25, 20), dt.datetime(2026, 11, 26, 18))
        }
    )
    (c,) = [c for c in odd.closures(2026) if c.banking_day == D(2026, 11, 27)]
    assert to_et(c.ends).time() == T(20, 0) and to_et(c.resumes).time() == T(18, 0)
    same = FedACH(published_closures=published_2026_overrides())
    assert same.closures(2026) == FEDACH.closures(2026)


def test_default_deadlines_never_in_dst_gap_or_fold() -> None:
    p = D(2026, 1, 1)
    while p < D(2036, 1, 1):
        for w in FEDACH.windows_on(p):
            local = to_et(w.deadline)
            assert wall_status(local.date(), local.time()) == "normal"
        p += dt.timedelta(days=1)


def test_schedule_before_effective_date_refused() -> None:
    with pytest.raises(ValueError, match="before the modeled schedule"):
        FEDACH.windows_on(D(2022, 9, 9))


# -- settlement (OC 4 Appendix B section 3) ----------------------------------


def test_same_day_windows() -> None:
    s = FEDACH.settle(credit(), at_et(2026, 11, 17, 10, 30))
    assert s.same_day and to_et(s.settles_at) == dt.datetime(2026, 11, 17, 13, 0, tzinfo=ET)
    s = FEDACH.settle(credit(), at_et(2026, 11, 17, 10, 30, 1))
    assert s.window == "14:45 ET" and to_et(s.settles_at).time() == T(17, 0)
    s = FEDACH.settle(credit(), at_et(2026, 11, 17, 16, 45))
    assert s.same_day and to_et(s.settles_at).time() == T(18, 0)


def test_after_last_same_day_cutoff_settles_next_banking_day() -> None:
    s = FEDACH.settle(credit(), at_et(2026, 11, 17, 16, 45, 1))
    assert not s.same_day
    assert s.settlement_date == D(2026, 11, 18)
    assert to_et(s.settles_at).time() == T(8, 30)


def test_deadline_minute_inclusive_option() -> None:
    late = at_et(2026, 11, 17, 16, 45, 30)
    assert not FEDACH.settle(credit(), late).same_day
    assert FedACH(deadline_includes_minute=True).settle(credit(), late).same_day


def test_no_effective_date_eligible_settles_same_day() -> None:
    assert FEDACH.settle(credit(eff=None), at_et(2026, 11, 17, 9)).same_day


def test_stale_effective_date_same_day_if_eligible() -> None:
    s = FEDACH.settle(credit(eff=D(2026, 11, 10)), at_et(2026, 11, 17, 9))
    assert s.same_day and s.settlement_date == D(2026, 11, 17)


def test_same_day_limit_by_date() -> None:
    big = credit("1000000.01")
    s = FEDACH.settle(big, at_et(2026, 11, 17, 9))
    assert not s.same_day and "limit" in s.notes[0]
    assert FEDACH.settle(credit("1000000.00"), at_et(2026, 11, 17, 9)).same_day
    # $10 million from September 17, 2027.
    five_m = credit("5000000")
    assert not FEDACH.settle(five_m, at_et(2027, 9, 16, 9)).same_day
    assert FEDACH.settle(five_m, at_et(2027, 9, 17, 9)).same_day
    assert not FEDACH.settle(credit("10000000.01"), at_et(2027, 9, 17, 9)).same_day
    assert FEDACH.same_day_limit(D(2022, 3, 17)) is None


def test_iat_never_same_day() -> None:
    s = FEDACH.settle(credit(iat=True), at_et(2026, 11, 17, 9))
    assert not s.same_day and "IAT" in s.notes[0]


def test_returns_same_day_regardless_of_amount() -> None:
    r = AchItem("50000000", kind=Kind.RETURN)
    assert FEDACH.settle(r, at_et(2026, 11, 17, 14, 0)).same_day


def test_future_dated_credit_two_day_window() -> None:
    recv = at_et(2026, 11, 17, 9)
    s = FEDACH.settle(credit(eff=D(2026, 11, 18)), recv)
    assert s.settlement_date == D(2026, 11, 18) and not s.same_day
    s = FEDACH.settle(credit(eff=D(2026, 11, 19)), recv)
    assert s.settlement_date == D(2026, 11, 19)
    with pytest.raises(NotAccepted, match="2-banking-day window"):
        FEDACH.settle(credit(eff=D(2026, 11, 20)), recv)


def test_future_dated_debit_one_day_window() -> None:
    recv = at_et(2026, 11, 17, 9)
    debit = AchItem("80.00", D(2026, 11, 18), direction=Direction.DEBIT)
    assert FEDACH.settle(debit, recv).settlement_date == D(2026, 11, 18)
    with pytest.raises(NotAccepted, match="1-banking-day window"):
        FEDACH.settle(AchItem("80.00", D(2026, 11, 19), direction=Direction.DEBIT), recv)


def test_effective_date_on_holiday_rolls_forward() -> None:
    # Credit dated Thanksgiving, received Tuesday: settles Friday, inside the
    # two-banking-day window counted from Tuesday.
    s = FEDACH.settle(credit(eff=D(2026, 11, 26)), at_et(2026, 11, 24, 9))
    assert s.settlement_date == D(2026, 11, 27)
    assert any("not a banking day" in n for n in s.notes)


def test_received_while_closed_waits_for_resume() -> None:
    # Saturday noon: processing resumes Sunday 5:30 p.m.; the 8:00 p.m. Sunday
    # window settles Monday 8:30 a.m.
    s = FEDACH.settle(credit(), at_et(2026, 11, 21, 12))
    assert to_et(s.accepted_at) == dt.datetime(2026, 11, 22, 17, 30, tzinfo=ET)
    assert s.window == "20:00 ET"
    assert to_et(s.settles_at) == dt.datetime(2026, 11, 23, 8, 30, tzinfo=ET)


def test_thanksgiving_week_from_pacific_time() -> None:
    # 1:50 p.m. PT Wednesday is 4:50 p.m. ET: five minutes after the last
    # same-day cutoff. Next banking day is Friday.
    s = FEDACH.settle(credit(), dt.datetime(2026, 11, 25, 13, 50, tzinfo=PT))
    assert s.settlement_date == D(2026, 11, 27)
    assert s.local(PT) == dt.datetime(2026, 11, 27, 5, 30, tzinfo=PT)


def test_2am_window_belongs_to_previous_banking_day() -> None:
    s = FEDACH.settle(credit(eff=D(2026, 11, 18)), at_et(2026, 11, 18, 2, 0))
    assert s.window == "02:15 ET" and s.settlement_date == D(2026, 11, 18)


def test_dst_changes_the_deadline_in_other_zones() -> None:
    london = ZoneInfo("Europe/London")
    tokyo = ZoneInfo("Asia/Tokyo")
    # Normal winter: 10:30 ET = 15:30 London.
    w = FEDACH.windows_on(D(2026, 2, 10))[0]
    assert w.deadline.astimezone(london).time() == T(15, 30)
    # US already on EDT (March 8), UK not until March 29: 14:30 London.
    w = FEDACH.windows_on(D(2026, 3, 10))[0]
    assert w.deadline.astimezone(london).time() == T(14, 30)
    assert w.deadline.astimezone(tokyo).time() == T(23, 30)
    # Back in step after March 29: 15:30 London again.
    w = FEDACH.windows_on(D(2026, 4, 7))[0]
    assert w.deadline.astimezone(london).time() == T(15, 30)
    # UK back on GMT October 25, US still EDT until November 1: 14:30 London.
    w = FEDACH.windows_on(D(2026, 10, 27))[0]
    assert w.deadline.astimezone(london).time() == T(14, 30)


def test_naive_receipt_refused() -> None:
    with pytest.raises(ValueError):
        FEDACH.settle(credit(), dt.datetime(2026, 11, 17, 9))


def test_float_amount_refused() -> None:
    with pytest.raises(TypeError):
        FEDACH.settle(AchItem(100.0), at_et(2026, 11, 17, 9))  # type: ignore[arg-type]


def test_latest_receipt() -> None:
    target = at_et(2026, 11, 27, 8, 30)
    s = FEDACH.latest_receipt(credit(), target)
    assert s is not None
    # The last chance for Friday-after-Thanksgiving settlement is the Thursday
    # night 2:15 a.m. window on Friday.
    assert to_et(s.received_at) == dt.datetime(2026, 11, 27, 2, 15, tzinfo=ET)
    same_day = FEDACH.latest_receipt(credit(), at_et(2026, 11, 17, 17, 0))
    assert same_day is not None and same_day.window == "14:45 ET"


# -- properties ----------------------------------------------------------------

instants = st.datetimes(
    dt.datetime(2026, 1, 1), dt.datetime(2028, 12, 31), timezones=st.just(UTC)
).map(lambda d: d.replace(microsecond=0))
amounts = st.sampled_from(["1.00", "999999.99", "1000000.00", "1000000.01", "9999999.99"])
offsets = st.one_of(st.none(), st.integers(-3, 4))
zone_names = st.sampled_from(["America/Los_Angeles", "Asia/Tokyo", "Europe/London", "UTC"])


def item_for(amount: str, offset: int | None, recv: dt.datetime, debit: bool, ret: bool) -> AchItem:
    eff = None if offset is None else to_et(recv).date() + dt.timedelta(days=offset)
    return AchItem(
        amount,
        eff,
        kind=Kind.RETURN if ret else Kind.FORWARD,
        direction=Direction.DEBIT if debit else Direction.CREDIT,
    )


@settings(max_examples=300)
@given(instants, amounts, offsets, st.booleans(), st.booleans())
def test_settlement_is_a_banking_day_and_after_receipt(
    recv: dt.datetime, amount: str, offset: int | None, debit: bool, ret: bool
) -> None:
    item = item_for(amount, offset, recv, debit, ret)
    try:
        s = FEDACH.settle(item, recv)
    except NotAccepted:
        return
    assert FEDERAL_RESERVE.is_business_day(s.settlement_date)
    assert s.settles_at >= s.accepted_at >= s.received_at
    assert s.deadline is not None and s.deadline >= s.accepted_at
    assert to_et(s.settles_at).date() == s.settlement_date
    assert to_et(s.settles_at).time() in {T(8, 30), T(13, 0), T(17, 0), T(18, 0)}
    if s.same_day:
        assert Decimal(amount) <= Decimal(10_000_000) or ret


@settings(max_examples=300)
@given(instants, st.integers(0, 6 * 24 * 3600), amounts, offsets, st.booleans())
def test_later_receipt_never_settles_earlier(
    t1: dt.datetime, gap: int, amount: str, offset: int | None, debit: bool
) -> None:
    t2 = t1 + dt.timedelta(seconds=gap)
    item = item_for(amount, offset, t1, debit, False)
    try:
        s1, s2 = FEDACH.settle(item, t1), FEDACH.settle(item, t2)
    except NotAccepted:
        return
    assert s1.settles_at <= s2.settles_at


@settings(max_examples=200)
@given(instants, amounts, zone_names)
def test_caller_timezone_does_not_matter(recv: dt.datetime, amount: str, zone: str) -> None:
    item = AchItem(amount)
    a = FEDACH.settle(item, recv)
    b = FEDACH.settle(item, recv.astimezone(ZoneInfo(zone)))
    assert a == b


@settings(max_examples=150)
@given(instants, amounts, st.booleans())
def test_latest_receipt_is_tight(target: dt.datetime, amount: str, ret: bool) -> None:
    item = AchItem(amount, kind=Kind.RETURN if ret else Kind.FORWARD)
    s = FEDACH.latest_receipt(item, target)
    assume(s is not None)
    assert s is not None
    assert s.settles_at <= target
    assert s.deadline == s.received_at
    later = FEDACH.settle(item, s.received_at + dt.timedelta(microseconds=1))
    assert later.settles_at > target


@pytest.mark.parametrize("year", range(2023, 2041))
def test_closure_invariants_by_year(year: int) -> None:
    for c in FEDACH.closures(year):
        ends, resumes = to_et(c.ends), to_et(c.resumes)
        assert ends < resumes
        assert resumes.date() == c.banking_day - dt.timedelta(days=1)
        assert resumes.time() == T(17, 30)
        assert ends.time() in (T(3, 0), T(23, 30))
        last_open = FEDERAL_RESERVE.sub(c.banking_day, 1)
        assert ends.date() in (last_open, last_open + dt.timedelta(days=1))


@pytest.mark.parametrize("year", range(2023, 2041))
def test_every_banking_day_has_three_same_day_windows(year: int) -> None:
    for day in FEDERAL_RESERVE.business_days(D(year, 1, 1), D(year, 12, 31)):
        same = [w for w in FEDACH.windows_on(day) if w.same_day_settles_at is not None]
        assert len(same) == 3, day
