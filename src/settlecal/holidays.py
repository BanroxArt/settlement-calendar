"""Holidays observed by the Federal Reserve Banks.

Two public documents state the rule set, and they agree on everything that
has come up so far:

- Operating Circular 4, Appendix B, section 4.1 (FedACH): the eleven standard
  holidays, and "If January 1, July 4, November 11, or December 25 falls on a
  Sunday, the next following Monday is a standard Reserve Bank holiday."
- The holiday schedule on FRBservices.org: "For holidays falling on Saturday,
  Federal Reserve Banks and Branches will be open the preceding Friday" and
  "For holidays falling on Sunday, Federal Reserve Banks and Branches will be
  closed the following Monday."

So a Sunday holiday moves to Monday and a Saturday holiday does not move. The
Saturday is still a holiday, which matters in two places: a calendar that
otherwise counts Saturdays as open, and the FedACH processing schedule, which
stops at 11:30 p.m. ET on the Friday before a Saturday holiday instead of
running into Saturday morning (see ``fedach``).

Juneteenth (June 19) is a Reserve Bank holiday from 2022. OC 4 section 4.1
lists it but leaves it out of the Sunday sentence, which was written for the
four older fixed-date holidays. The FRBservices.org footnote applies to every
holiday, so a Sunday Juneteenth (the first is 2033) is observed on Monday
here. ``docs/architecture.md`` records the reading.

Years before 2000 are refused rather than guessed at; so are years after 2199.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from functools import lru_cache

MIN_YEAR = 2000
MAX_YEAR = 2199
JUNETEENTH_FIRST_YEAR = 2022

_MON, _THU, _SAT, _SUN = 0, 3, 5, 6


@dataclass(frozen=True, order=True)
class Holiday:
    """One Reserve Bank holiday.

    ``closed`` is the calendar date the Reserve Banks treat as a holiday:
    ``nominal`` itself, or the Monday after when ``nominal`` is a Sunday.
    For a Saturday holiday ``closed`` is the Saturday, and the Reserve Banks
    are open on the Friday before.
    """

    closed: dt.date
    name: str
    nominal: dt.date

    @property
    def moved(self) -> bool:
        return self.closed != self.nominal

    @property
    def on_saturday(self) -> bool:
        return self.closed.weekday() == _SAT


def nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    """The n-th (1-based) given weekday of a month. Monday is 0."""
    first = dt.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + dt.timedelta(days=offset + 7 * (n - 1))


def last_weekday(year: int, month: int, weekday: int) -> dt.date:
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    last = nxt - dt.timedelta(days=1)
    return last - dt.timedelta(days=(last.weekday() - weekday) % 7)


def _observed(day: dt.date) -> dt.date:
    return day + dt.timedelta(days=1) if day.weekday() == _SUN else day


def check_year(year: int) -> None:
    if not MIN_YEAR <= year <= MAX_YEAR:
        raise ValueError(f"year {year} outside {MIN_YEAR}..{MAX_YEAR}")


@lru_cache(maxsize=512)
def federal_reserve_holidays(year: int) -> tuple[Holiday, ...]:
    """The Reserve Bank holidays of ``year``, sorted by the date closed."""
    check_year(year)
    fixed = [
        (dt.date(year, 1, 1), "New Year's Day"),
        (dt.date(year, 7, 4), "Independence Day"),
        (dt.date(year, 11, 11), "Veterans Day"),
        (dt.date(year, 12, 25), "Christmas Day"),
    ]
    if year >= JUNETEENTH_FIRST_YEAR:
        fixed.append((dt.date(year, 6, 19), "Juneteenth National Independence Day"))
    out = [Holiday(_observed(d), name, d) for d, name in fixed]
    floating = [
        (nth_weekday(year, 1, _MON, 3), "Martin Luther King Jr. Day"),
        (nth_weekday(year, 2, _MON, 3), "Washington's Birthday"),
        (last_weekday(year, 5, _MON), "Memorial Day"),
        (nth_weekday(year, 9, _MON, 1), "Labor Day"),
        (nth_weekday(year, 10, _MON, 2), "Columbus Day"),
        (nth_weekday(year, 11, _THU, 4), "Thanksgiving Day"),
    ]
    out += [Holiday(d, name, d) for d, name in floating]
    return tuple(sorted(out))


@lru_cache(maxsize=512)
def federal_reserve_closures(year: int) -> frozenset[dt.date]:
    """Calendar dates in ``year`` that are Reserve Bank holidays.

    A Sunday New Year's Day moves to Monday, January 2, so it stays in the
    same year. A Saturday New Year's Day stays on the Saturday: the Reserve
    Banks are open on Friday, December 31 of the year before.
    """
    return frozenset(h.closed for h in federal_reserve_holidays(year))


def holiday_name(day: dt.date) -> str | None:
    """The holiday's name if ``day`` is a Reserve Bank holiday, else None."""
    for h in federal_reserve_holidays(day.year):
        if h.closed == day:
            return h.name
    return None
