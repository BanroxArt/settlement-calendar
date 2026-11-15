"""Business-day arithmetic over a weekly mask plus per-year exceptions.

A calendar is a weekly mask (which weekdays are open) and two per-year
sources of exceptions: closures among mask days (holidays) and openings on
non-mask days (a Saturday a bank chooses to treat as a business day). One-off
dates can be added on top with ``extra_closed`` and ``extra_open``. The
default, ``FEDERAL_RESERVE``, is Monday to Friday closed on Reserve Bank
holidays, which is the banking-day calendar of Operating Circular 4,
Appendix B, section 4.1, and the funds-transfer business-day calendar of the
Fedwire Funds Service.

All counts exclude the start date: ``add(d, 1)`` is the first business day
strictly after ``d`` whether or not ``d`` is itself a business day. That is
how "the banking day following receipt" (OC 4, Appendix B, 3.2) and T+N
settlement both count.

``add`` and ``sub`` do not walk day by day. They jump whole weeks using the
mask, count the exceptions that fell inside the jump from a sorted per-year
list, and extend the jump until the count comes out right. The cost is
O(n / 7 + exceptions crossed), and the per-year lists are cached.
"""

from __future__ import annotations

import bisect
import datetime as dt
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from enum import Enum

from .holidays import federal_reserve_closures

MON_FRI = frozenset({0, 1, 2, 3, 4})
MON_SAT = frozenset({0, 1, 2, 3, 4, 5})
SUN_FRI = frozenset({6, 0, 1, 2, 3, 4})
EVERY_DAY = frozenset(range(7))

DateSource = Callable[[int], Iterable[dt.date]]
_MAX_SPAN = 366 * 200


def no_dates(_year: int) -> Iterable[dt.date]:
    return ()


class Roll(Enum):
    """Date-roll conventions for a date that is not a business day."""

    FOLLOWING = "following"
    PRECEDING = "preceding"
    MODIFIED_FOLLOWING = "modified_following"
    MODIFIED_PRECEDING = "modified_preceding"


@dataclass(frozen=True)
class BusinessCalendar:
    """A business-day calendar.

    ``weekmask`` holds the weekdays (Monday is 0) that are open unless an
    exception says otherwise. ``holidays`` maps a year to closed dates and
    ``openings`` maps a year to open dates; either may return dates outside
    the year, which are ignored. ``extra_closed`` and ``extra_open`` add
    one-off exceptions (a storm closure, a special opening). A date cannot be
    in both extras. When a source closes a date and ``openings`` or
    ``extra_open`` opens it, open wins.
    """

    weekmask: frozenset[int] = MON_FRI
    holidays: DateSource = federal_reserve_closures
    openings: DateSource = no_dates
    extra_closed: frozenset[dt.date] = frozenset()
    extra_open: frozenset[dt.date] = frozenset()
    name: str = "custom"
    _cache: dict[int, tuple[list[int], list[int]]] = field(
        default_factory=dict, init=False, repr=False, compare=False, hash=False
    )

    def __post_init__(self) -> None:
        if not self.weekmask or not self.weekmask <= EVERY_DAY:
            raise ValueError("weekmask must be a non-empty subset of 0..6")
        if self.extra_closed & self.extra_open:
            raise ValueError("a date cannot be both closed and open")

    # -- exceptions to the mask, as sorted ordinals per year -----------------

    def _year(self, year: int) -> tuple[list[int], list[int]]:
        """(sorted signed ordinals, their absolute values) for ``year``.

        A positive entry is a mask day that is closed; a negative entry is a
        non-mask day that is open, stored negated so one list sorted by
        absolute value serves both directions.
        """
        got = self._cache.get(year)
        if got is not None:
            return got
        opened = {d for d in self.openings(year) if d.year == year}
        opened |= {d for d in self.extra_open if d.year == year}
        closed = {d for d in self.holidays(year) if d.year == year}
        closed |= {d for d in self.extra_closed if d.year == year}
        closed -= opened
        signed = [d.toordinal() for d in closed if d.weekday() in self.weekmask]
        signed += [-d.toordinal() for d in opened if d.weekday() not in self.weekmask]
        signed.sort(key=abs)
        out = (signed, [abs(o) for o in signed])
        self._cache[year] = out
        return out

    def is_business_day(self, day: dt.date) -> bool:
        _, keys = self._year(day.year)
        o = day.toordinal()
        i = bisect.bisect_left(keys, o)
        hit = i < len(keys) and keys[i] == o
        if day.weekday() in self.weekmask:
            return not hit
        return hit

    # -- counting -------------------------------------------------------------

    def _mask_days_between(self, a: int, b: int) -> int:
        """Mask days in the ordinal range (a, b]."""
        if b <= a:
            return 0
        weeks, rem = divmod(b - a, 7)
        n = weeks * len(self.weekmask)
        wd = dt.date.fromordinal(a).weekday()
        for i in range(1, rem + 1):
            if (wd + i) % 7 in self.weekmask:
                n += 1
        return n

    def _adjust_between(self, a: int, b: int) -> int:
        """Net change from closures (-1 each) and openings (+1 each) in (a, b]."""
        if b <= a:
            return 0
        delta = 0
        y0 = dt.date.fromordinal(a + 1).year
        y1 = dt.date.fromordinal(b).year
        for year in range(y0, y1 + 1):
            signed, keys = self._year(year)
            lo = bisect.bisect_right(keys, a)
            hi = bisect.bisect_right(keys, b)
            for o in signed[lo:hi]:
                delta += -1 if o > 0 else 1
        return delta

    def _count_ord(self, a: int, b: int) -> int:
        return self._mask_days_between(a, b) + self._adjust_between(a, b)

    def count(self, start: dt.date, end: dt.date) -> int:
        """Business days in (start, end]. Zero if end <= start."""
        return self._count_ord(start.toordinal(), end.toordinal())

    def _mask_forward(self, a: int, k: int) -> int:
        """Ordinal of the k-th mask day strictly after ordinal a (k >= 1)."""
        per_week = len(self.weekmask)
        weeks = (k - 1) // per_week
        a += 7 * weeks
        k -= weeks * per_week
        wd = dt.date.fromordinal(a).weekday()
        i = 0
        while k:
            i += 1
            if (wd + i) % 7 in self.weekmask:
                k -= 1
        return a + i

    def _mask_backward(self, a: int, k: int) -> int:
        """Ordinal of the k-th mask day strictly before ordinal a (k >= 1)."""
        per_week = len(self.weekmask)
        weeks = (k - 1) // per_week
        a -= 7 * weeks
        k -= weeks * per_week
        wd = dt.date.fromordinal(a).weekday()
        i = 0
        while k:
            i += 1
            if (wd - i) % 7 in self.weekmask:
                k -= 1
        return a - i

    def add(self, start: dt.date, n: int) -> dt.date:
        """The n-th business day strictly after ``start`` (before, if n < 0).

        ``add(d, 0) == d`` whether or not ``d`` is a business day.
        """
        if n < 0:
            return self.sub(start, -n)
        if n == 0:
            return start
        a = start.toordinal()
        # Invariant: have == count(a, b), the business days in (a, b].
        b = self._mask_forward(a, n)
        have = self._count_ord(a, b)
        while have < n:
            nb = self._mask_forward(b, n - have)
            have += self._count_ord(b, nb)
            b = nb
            if b - a > _MAX_SPAN:
                raise ValueError("no business day within 200 years")
        # Openings can overshoot. The answer is the one business day whose
        # count is exactly n; step back to it.
        while have != n or not self._open_ord(b):
            if self._open_ord(b):
                have -= 1
            b -= 1
        return dt.date.fromordinal(b)

    def sub(self, start: dt.date, n: int) -> dt.date:
        """The n-th business day strictly before ``start`` (after, if n < 0)."""
        if n < 0:
            return self.add(start, -n)
        if n == 0:
            return start
        a = start.toordinal()
        # Invariant: have == business days in [b, a) == count(b - 1, a - 1).
        b = self._mask_backward(a, n)
        have = self._count_ord(b - 1, a - 1)
        while have < n:
            nb = self._mask_backward(b, n - have)
            have += self._count_ord(nb - 1, b - 1)
            b = nb
            if a - b > _MAX_SPAN:
                raise ValueError("no business day within 200 years")
        while have != n or not self._open_ord(b):
            if self._open_ord(b):
                have -= 1
            b += 1
        return dt.date.fromordinal(b)

    def _open_ord(self, o: int) -> bool:
        return self.is_business_day(dt.date.fromordinal(o))

    def next_business_day(self, day: dt.date) -> dt.date:
        """``day`` if it is a business day, else the first one after it."""
        return day if self.is_business_day(day) else self.add(day, 1)

    def previous_business_day(self, day: dt.date) -> dt.date:
        """``day`` if it is a business day, else the last one before it."""
        return day if self.is_business_day(day) else self.sub(day, 1)

    def roll(self, day: dt.date, convention: Roll = Roll.FOLLOWING) -> dt.date:
        """Move a non-business day to a business day by ``convention``.

        The modified conventions stay inside the calendar month: modified
        following goes back instead of forward when forward would leave the
        month, and modified preceding the other way round.
        """
        if self.is_business_day(day):
            return day
        if convention is Roll.FOLLOWING:
            return self.add(day, 1)
        if convention is Roll.PRECEDING:
            return self.sub(day, 1)
        fwd, back = self.add(day, 1), self.sub(day, 1)
        if convention is Roll.MODIFIED_FOLLOWING:
            return fwd if fwd.month == day.month else back
        return back if back.month == day.month else fwd

    def business_days(self, start: dt.date, end: dt.date) -> Iterator[dt.date]:
        """Business days in [start, end], in order."""
        d = self.next_business_day(start)
        while d <= end:
            yield d
            d = self.add(d, 1)

    def closures_in(self, year: int) -> list[dt.date]:
        """Mask days in ``year`` that are closed."""
        signed, _ = self._year(year)
        return [dt.date.fromordinal(o) for o in signed if o > 0]

    def with_closures(self, *dates: dt.date) -> BusinessCalendar:
        """A copy with extra one-off closures (an unscheduled Reserve Bank closure)."""
        return BusinessCalendar(
            self.weekmask,
            self.holidays,
            self.openings,
            self.extra_closed | frozenset(dates),
            self.extra_open - frozenset(dates),
            self.name,
        )

    # -- composition -----------------------------------------------------------

    def __and__(self, other: BusinessCalendar) -> BusinessCalendar:
        """Open only when both calendars are open (both banks, or bank and exchange)."""
        return _combine(self, other, both=True)

    def __or__(self, other: BusinessCalendar) -> BusinessCalendar:
        """Open when either calendar is open."""
        return _combine(self, other, both=False)


def _days_of(year: int) -> Iterator[dt.date]:
    d = dt.date(year, 1, 1)
    one = dt.timedelta(days=1)
    while d.year == year:
        yield d
        d += one


def _combine(a: BusinessCalendar, b: BusinessCalendar, both: bool) -> BusinessCalendar:
    mask = a.weekmask & b.weekmask if both else a.weekmask | b.weekmask

    def is_open(d: dt.date) -> bool:
        x, y = a.is_business_day(d), b.is_business_day(d)
        return (x and y) if both else (x or y)

    def closed(year: int) -> Iterable[dt.date]:
        return [d for d in _days_of(year) if d.weekday() in mask and not is_open(d)]

    def opened(year: int) -> Iterable[dt.date]:
        return [d for d in _days_of(year) if d.weekday() not in mask and is_open(d)]

    op = "&" if both else "|"
    return BusinessCalendar(mask, closed, opened, name=f"({a.name} {op} {b.name})")


FEDERAL_RESERVE = BusinessCalendar(name="federal_reserve")
"""Monday to Friday, closed on Reserve Bank holidays (OC 4, Appendix B, 4.1)."""


def weekdays_only() -> BusinessCalendar:
    """Monday to Friday with no holidays. Useful in tests and examples."""
    return BusinessCalendar(holidays=no_dates, name="weekdays")


def from_dates(
    closed: Iterable[dt.date],
    weekmask: frozenset[int] = MON_FRI,
    opened: Iterable[dt.date] = (),
    name: str = "fixed",
) -> BusinessCalendar:
    """A calendar from fixed lists of closed and open dates instead of a rule.

    Use it for a calendar you cannot derive, such as an exchange's published
    trading holidays, and combine it with ``FEDERAL_RESERVE`` using ``&``.
    """
    by_year: dict[int, set[dt.date]] = {}
    for d in closed:
        by_year.setdefault(d.year, set()).add(d)
    frozen = {y: frozenset(s) for y, s in by_year.items()}

    def source(year: int) -> Iterable[dt.date]:
        return frozen.get(year, frozenset())

    return BusinessCalendar(
        weekmask=weekmask, holidays=source, extra_open=frozenset(opened), name=name
    )
