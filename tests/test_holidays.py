"""Holiday rules against the Reserve Banks' published schedule.

FRBSERVICES_2026_2030 is transcribed from the "Holiday Schedule" table on
FRBservices.org (retrieved 2026-11-15). A trailing "*" marks a Saturday
holiday (Reserve Banks open the Friday before), "**" a Sunday holiday
(closed the Monday after), exactly as the page marks them.
"""

from __future__ import annotations

import datetime as dt

import pytest
from hypothesis import given
from hypothesis import strategies as st

from settlecal import FEDERAL_RESERVE, federal_reserve_closures, federal_reserve_holidays
from settlecal.holidays import MAX_YEAR, MIN_YEAR, holiday_name

FRBSERVICES_2026_2030 = {
    2026: "Jan 1, Jan 19, Feb 16, May 25, Jun 19, Jul 4*, Sep 7, Oct 12, Nov 11, Nov 26, Dec 25",
    2027: "Jan 1, Jan 18, Feb 15, May 31, Jun 19*, Jul 4**, Sep 6, Oct 11, Nov 11, Nov 25, Dec 25*",
    2028: "Jan 1*, Jan 17, Feb 21, May 29, Jun 19, Jul 4, Sep 4, Oct 9, Nov 11*, Nov 23, Dec 25",
    2029: "Jan 1, Jan 15, Feb 19, May 28, Jun 19, Jul 4, Sep 3, Oct 8, Nov 11**, Nov 22, Dec 25",
    2030: "Jan 1, Jan 21, Feb 18, May 27, Jun 19, Jul 4, Sep 2, Oct 14, Nov 11, Nov 28, Dec 25",
}


def published(year: int) -> list[tuple[dt.date, str]]:
    out = []
    for item in FRBSERVICES_2026_2030[year].split(", "):
        mark = item[len(item.rstrip("*")) :]
        nominal = dt.datetime.strptime(f"{item.rstrip('*')} {year}", "%b %d %Y").date()
        out.append((nominal, mark))
    return out


@pytest.mark.parametrize("year", sorted(FRBSERVICES_2026_2030))
def test_matches_published_schedule(year: int) -> None:
    rows = published(year)
    got = federal_reserve_holidays(year)
    assert [h.nominal for h in got] == [d for d, _ in rows]
    for h, (nominal, mark) in zip(got, rows, strict=True):
        if mark == "*":
            assert nominal.weekday() == 5 and h.closed == nominal and h.on_saturday
        elif mark == "**":
            assert nominal.weekday() == 6 and h.closed == nominal + dt.timedelta(days=1)
            assert h.moved
        else:
            assert nominal.weekday() < 5 and h.closed == nominal and not h.moved


@pytest.mark.parametrize("year", sorted(FRBSERVICES_2026_2030))
def test_business_days_per_year(year: int) -> None:
    rows = published(year)
    weekday_closures = sum(1 for d, m in rows if m != "*")
    weekdays = sum(
        1
        for i in range(366)
        if (d := dt.date(year, 1, 1) + dt.timedelta(days=i)).year == year and d.weekday() < 5
    )
    open_days = list(FEDERAL_RESERVE.business_days(dt.date(year, 1, 1), dt.date(year, 12, 31)))
    assert len(open_days) == weekdays - weekday_closures


def test_saturday_holiday_keeps_friday_open() -> None:
    # July 4, 2026 is a Saturday: the Reserve Banks are open on Friday July 3.
    assert FEDERAL_RESERVE.is_business_day(dt.date(2026, 7, 3))
    assert dt.date(2026, 7, 4) in federal_reserve_closures(2026)
    # January 1, 2028 is a Saturday: Friday December 31, 2027 is open, and the
    # holiday does not move into 2027.
    assert FEDERAL_RESERVE.is_business_day(dt.date(2027, 12, 31))
    assert dt.date(2027, 12, 31) not in federal_reserve_closures(2027)


def test_sunday_holiday_closes_monday() -> None:
    assert not FEDERAL_RESERVE.is_business_day(dt.date(2027, 7, 5))
    assert not FEDERAL_RESERVE.is_business_day(dt.date(2029, 11, 12))
    assert holiday_name(dt.date(2029, 11, 12)) == "Veterans Day"


def test_oc4_section_4_1_floating_rules() -> None:
    for year in range(MIN_YEAR, 2100):
        hs = {h.name: h.closed for h in federal_reserve_holidays(year)}
        mlk = hs["Martin Luther King Jr. Day"]
        assert mlk.month == 1 and mlk.weekday() == 0 and 15 <= mlk.day <= 21
        pres = hs["Washington's Birthday"]
        assert pres.month == 2 and pres.weekday() == 0 and 15 <= pres.day <= 21
        mem = hs["Memorial Day"]
        assert mem.month == 5 and mem.weekday() == 0 and mem.day >= 25
        lab = hs["Labor Day"]
        assert lab.month == 9 and lab.weekday() == 0 and lab.day <= 7
        col = hs["Columbus Day"]
        assert col.month == 10 and col.weekday() == 0 and 8 <= col.day <= 14
        tg = hs["Thanksgiving Day"]
        assert tg.month == 11 and tg.weekday() == 3 and 22 <= tg.day <= 28


def test_juneteenth() -> None:
    assert "Juneteenth National Independence Day" not in {
        h.name for h in federal_reserve_holidays(2021)
    }
    # June 19, 2022 was a Sunday; the Reserve Banks closed Monday June 20.
    assert dt.date(2022, 6, 20) in federal_reserve_closures(2022)
    # The first Sunday Juneteenth after the law: 2033. Observed Monday (see
    # docs/architecture.md on OC 4 section 4.1).
    assert dt.date(2033, 6, 19).weekday() == 6
    assert dt.date(2033, 6, 20) in federal_reserve_closures(2033)


def test_new_years_on_sunday_moves_within_year() -> None:
    # January 1, 2034 is a Sunday.
    assert dt.date(2034, 1, 2) in federal_reserve_closures(2034)


@pytest.mark.parametrize("year", [MIN_YEAR - 1, MAX_YEAR + 1])
def test_year_bounds(year: int) -> None:
    with pytest.raises(ValueError):
        federal_reserve_holidays(year)


@given(st.integers(MIN_YEAR, MAX_YEAR))
def test_invariants_every_year(year: int) -> None:
    hs = federal_reserve_holidays(year)
    assert len(hs) == (11 if year >= 2022 else 10)
    assert [h.closed for h in hs] == sorted(h.closed for h in hs)
    for h in hs:
        assert h.closed.weekday() != 6
        assert h.closed.year == year
        assert (h.closed - h.nominal).days in (0, 1)
        assert holiday_name(h.closed) == h.name
