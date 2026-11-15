"""FedACH: processing windows, the banking day of receipt, settlement.

Sources, all public:

- FedACH Processing Schedule, effective September 12, 2022 (FRBservices.org).
  Six transmission deadlines; the first three also carry same-day settlement
  at 1:00, 5:00 and 6:00 p.m. ET; everything else settles at 8:30 a.m. ET on a
  later banking day. The 8:00 p.m. deadline runs Sunday to Thursday only.
- Operating Circular 4, Appendix B (January 5, 2026):
  1.1 the banking day of receipt runs 3:00 a.m. ET to 2:59 a.m. ET;
  2.1 effective-date windows: credits one or two banking days, debits one,
  later dates returned to the sender; 3.1 and 3.2 settlement dates; 4.1 the
  standard holidays.
- FedACH Holiday Schedule (FRBservices.org): when processing ends before a
  holiday and resumes after it, published for 2026.
- Nacha's public pages for the Same Day ACH per-entry limit: $1 million since
  March 18, 2022, $10 million from September 17, 2027. IAT entries are not
  eligible. The full Nacha Operating Rules are licensed and not cited here.

What is derived rather than published: FRBservices.org publishes holiday
processing as a table, not a rule. ``FedACH.closures`` encodes a rule that
reproduces every row of the 2026 table (see the tests): after the last
banking day A before a gap, processing ends at 3:00 a.m. ET on A + 1, or at
11:30 p.m. ET on A when A + 1 is itself a holiday; it resumes at 5:30 p.m. ET
on the calendar day before the next banking day. Every time in that rule is
a field you can change, and a published table can override it outright.
"""

from __future__ import annotations

import bisect
import datetime as dt
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from functools import cached_property

from .calendar import EVERY_DAY, FEDERAL_RESERVE, BusinessCalendar
from .settlement import NotAccepted, Settlement, to_amount
from .tz import et, require_aware, shifted_et_date, to_et

T = dt.time
_0300 = T(3, 0)
_0830 = T(8, 30)
_1730 = T(17, 30)
_2330 = T(23, 30)
SUN_THU = frozenset({6, 0, 1, 2, 3})


class Kind(Enum):
    FORWARD = "forward"
    RETURN = "return"


class Direction(Enum):
    CREDIT = "credit"
    DEBIT = "debit"


@dataclass(frozen=True)
class WindowSpec:
    """One row of the processing schedule.

    ``deadline`` is a New York wall time. A deadline before ``banking_day_start``
    (the 2:15 a.m. window) falls on the calendar day after the processing date
    it belongs to. ``same_day_settlement`` is None for windows that only carry
    future-dated items. ``weekdays`` limits the calendar weekday of the
    deadline (Monday is 0).
    """

    deadline: dt.time
    distribution: dt.time
    same_day_settlement: dt.time | None = None
    weekdays: frozenset[int] = EVERY_DAY

    @property
    def label(self) -> str:
        return self.deadline.strftime("%H:%M ET")


FEDACH_WINDOWS: tuple[WindowSpec, ...] = (
    WindowSpec(T(10, 30), T(12, 0), T(13, 0)),
    WindowSpec(T(14, 45), T(16, 0), T(17, 0)),
    WindowSpec(T(16, 45), T(17, 30), T(18, 0)),
    WindowSpec(T(20, 0), T(22, 0), None, SUN_THU),
    WindowSpec(T(22, 45), T(23, 30)),
    WindowSpec(T(2, 15), T(6, 0)),
)
"""FedACH Processing Schedule effective September 12, 2022: forward items and
electronic returns share these deadlines."""

FEDACH_SCHEDULE_EFFECTIVE = dt.date(2022, 9, 12)

SAME_DAY_LIMITS: tuple[tuple[dt.date, Decimal], ...] = (
    (dt.date(2022, 3, 18), Decimal(1_000_000)),
    (dt.date(2027, 9, 17), Decimal(10_000_000)),
)
"""Same Day ACH per-entry limit by effective date (Nacha public announcements)."""

PUBLISHED_HOLIDAY_PROCESSING_2026: tuple[tuple[str, dt.datetime, dt.datetime], ...] = (
    # (holiday, processing ends, processing resumes), naive New York wall times,
    # transcribed from the FedACH Holiday Schedule on FRBservices.org.
    ("New Year's Day", dt.datetime(2025, 12, 31, 23, 30), dt.datetime(2026, 1, 1, 17, 30)),
    ("Martin Luther King Jr. Day", dt.datetime(2026, 1, 17, 3), dt.datetime(2026, 1, 19, 17, 30)),
    ("Washington's Birthday", dt.datetime(2026, 2, 14, 3), dt.datetime(2026, 2, 16, 17, 30)),
    ("Memorial Day", dt.datetime(2026, 5, 23, 3), dt.datetime(2026, 5, 25, 17, 30)),
    (
        "Juneteenth National Independence Day",
        dt.datetime(2026, 6, 18, 23, 30),
        dt.datetime(2026, 6, 21, 17, 30),
    ),
    ("Independence Day", dt.datetime(2026, 7, 3, 23, 30), dt.datetime(2026, 7, 5, 17, 30)),
    ("Labor Day", dt.datetime(2026, 9, 5, 3), dt.datetime(2026, 9, 7, 17, 30)),
    ("Columbus Day", dt.datetime(2026, 10, 10, 3), dt.datetime(2026, 10, 12, 17, 30)),
    ("Veterans Day", dt.datetime(2026, 11, 10, 23, 30), dt.datetime(2026, 11, 11, 17, 30)),
    ("Thanksgiving Day", dt.datetime(2026, 11, 25, 23, 30), dt.datetime(2026, 11, 26, 17, 30)),
    ("Christmas Day", dt.datetime(2026, 12, 24, 23, 30), dt.datetime(2026, 12, 27, 17, 30)),
)


@dataclass(frozen=True)
class AchItem:
    """What the schedule needs to know about an entry.

    ``effective_date`` None means "no date given", which OC 4 Appendix B 3.2
    settles same day if eligible, else on the next banking day.
    ``same_day_eligible`` False marks an entry you know is not eligible for a
    reason this package does not model (the separate dollar limits on some
    check-conversion SEC codes, an ODFI that has not enabled Same Day ACH).
    """

    amount: Decimal | int | str
    effective_date: dt.date | None = None
    kind: Kind = Kind.FORWARD
    direction: Direction = Direction.CREDIT
    iat: bool = False
    same_day_eligible: bool = True


@dataclass(frozen=True)
class Window:
    """One window on one processing date."""

    spec: WindowSpec
    processing_date: dt.date
    deadline: dt.datetime
    same_day_settles_at: dt.datetime | None
    next_day: dt.date

    @property
    def label(self) -> str:
        return self.spec.label


@dataclass(frozen=True)
class Closure:
    """A span with no FedACH processing, ending before ``banking_day``."""

    ends: dt.datetime
    resumes: dt.datetime
    banking_day: dt.date


@dataclass(frozen=True)
class FedACH:
    """The FedACH schedule as a set of parameters. Defaults follow the public
    schedule; change any of them to model a different one."""

    calendar: BusinessCalendar = FEDERAL_RESERVE
    windows: tuple[WindowSpec, ...] = FEDACH_WINDOWS
    banking_day_start: dt.time = _0300
    future_settlement: dt.time = _0830
    weekend_end: dt.time = _0300
    holiday_eve_end: dt.time = _2330
    resume: dt.time = _1730
    same_day_limits: tuple[tuple[dt.date, Decimal], ...] = SAME_DAY_LIMITS
    credit_window_days: int = 2
    debit_window_days: int = 1
    deadline_includes_minute: bool = False
    schedule_effective: dt.date = FEDACH_SCHEDULE_EFFECTIVE
    published_closures: Mapping[dt.date, tuple[dt.datetime, dt.datetime]] = field(
        default_factory=dict
    )
    _closure_cache: dict[int, list[Closure]] = field(
        default_factory=dict, init=False, repr=False, compare=False, hash=False
    )
    _ends_cache: dict[int, list[dt.datetime]] = field(
        default_factory=dict, init=False, repr=False, compare=False, hash=False
    )
    _window_cache: dict[dt.date, tuple[Window, ...]] = field(
        default_factory=dict, init=False, repr=False, compare=False, hash=False
    )

    # -- processing sessions --------------------------------------------------

    @cached_property
    def _sorted_windows(self) -> tuple[WindowSpec, ...]:
        start = self.banking_day_start
        return tuple(sorted(self.windows, key=lambda w: (w.deadline < start, w.deadline)))

    def _is_holiday_date(self, day: dt.date) -> bool:
        if day in self.calendar.extra_closed:
            return True
        try:
            return day in self.calendar.holidays(day.year)
        except ValueError:
            return False

    def closures(self, year: int) -> list[Closure]:
        """Processing gaps that end before a banking day in ``year``, sorted."""
        got = self._closure_cache.get(year)
        if got is not None:
            return got
        cal = self.calendar
        out = []
        one = dt.timedelta(days=1)
        b = cal.next_business_day(dt.date(year, 1, 1))
        while b.year == year:
            a = cal.sub(b, 1)
            if (b - a).days > 1:
                published = self.published_closures.get(b)
                if published is not None:
                    ends, resumes = (
                        et(published[0].date(), published[0].time()),
                        et(published[1].date(), published[1].time()),
                    )
                else:
                    if self._is_holiday_date(a + one):
                        ends = et(a, self.holiday_eve_end)
                    else:
                        ends = et(a + one, self.weekend_end)
                    resumes = et(b - one, self.resume)
                out.append(Closure(ends, resumes, b))
            b = cal.add(b, 1)
        self._closure_cache[year] = out
        return out

    def _closure_at(self, when: dt.datetime) -> Closure | None:
        y = to_et(when).year
        for year in (y, y + 1):
            cs = self.closures(year)
            ends = self._ends_cache.get(year)
            if ends is None:
                ends = self._ends_cache[year] = [c.ends for c in cs]
            i = bisect.bisect_right(ends, when) - 1
            if 0 <= i < len(cs) and cs[i].ends <= when < cs[i].resumes:
                return cs[i]
        return None

    def is_processing(self, when: dt.datetime) -> bool:
        """True when FedACH is accepting files at instant ``when``."""
        return self._closure_at(require_aware(when)) is None

    def next_open(self, when: dt.datetime) -> dt.datetime:
        """``when`` if processing is open then, else when it resumes (UTC)."""
        w = require_aware(when)
        c = self._closure_at(w)
        return w if c is None else c.resumes

    # -- windows ---------------------------------------------------------------

    def processing_date(self, when: dt.datetime) -> dt.date:
        """The banking day of receipt as a calendar date (OC 4 App. B 1.1).

        It may be a non-banking day: files taken on the evening a closure ends
        belong to that calendar day and settle on the next banking day.
        """
        h = self.banking_day_start
        return shifted_et_date(when, h.hour) if h.minute == 0 else self._shift(when)

    def _shift(self, when: dt.datetime) -> dt.date:
        local = to_et(when).replace(tzinfo=None)
        start = self.banking_day_start
        return (local - dt.timedelta(hours=start.hour, minutes=start.minute)).date()

    def _deadline(self, spec: WindowSpec, p: dt.date) -> dt.datetime:
        day = p if spec.deadline >= self.banking_day_start else p + dt.timedelta(days=1)
        at = spec.deadline
        if self.deadline_includes_minute:
            at = at.replace(second=59, microsecond=999999)
        return et(day, at)

    def windows_on(self, p: dt.date) -> tuple[Window, ...]:
        """The windows that actually run for processing date ``p``."""
        got = self._window_cache.get(p)
        if got is not None:
            return got
        if p < self.schedule_effective:
            raise ValueError(
                f"{p} is before the modeled schedule ({self.schedule_effective}); "
                "pass the schedule in force then as `windows`"
            )
        out = []
        next_day = self.calendar.add(p, 1)
        open_today = self.calendar.is_business_day(p)
        for spec in self._sorted_windows:
            deadline = self._deadline(spec, p)
            if to_et(deadline).weekday() not in spec.weekdays:
                continue
            if not self.is_processing(deadline):
                continue
            same = None
            if spec.same_day_settlement is not None and open_today:
                same = et(p, spec.same_day_settlement)
            out.append(Window(spec, p, deadline, same, next_day))
        result = tuple(out)
        self._window_cache[p] = result
        return result

    def windows_from(self, when: dt.datetime) -> Iterator[Window]:
        """Windows with a deadline at or after ``when``, in deadline order."""
        w = require_aware(when)
        p = self.processing_date(w) - dt.timedelta(days=1)
        for _ in range(400):
            for win in self.windows_on(p):
                if win.deadline >= w:
                    yield win
            p += dt.timedelta(days=1)

    def windows_before(self, when: dt.datetime) -> Iterator[Window]:
        """Windows with a deadline at or before ``when``, latest first."""
        w = require_aware(when)
        p = self.processing_date(w) + dt.timedelta(days=1)
        for _ in range(400):
            if p < self.schedule_effective:
                return
            for win in reversed(self.windows_on(p)):
                if win.deadline <= w:
                    yield win
            p -= dt.timedelta(days=1)

    # -- settlement ------------------------------------------------------------

    def same_day_limit(self, day: dt.date) -> Decimal | None:
        """The per-entry Same Day ACH limit in force on ``day``, None if unknown."""
        keys = [d for d, _ in self.same_day_limits]
        i = bisect.bisect_right(keys, day) - 1
        return self.same_day_limits[i][1] if i >= 0 else None

    def _same_day_reason(self, item: AchItem, amount: Decimal, r: dt.date) -> str | None:
        """None if the item may settle same day on banking day ``r``, else why not."""
        if item.kind is Kind.RETURN:
            return None
        if item.iat:
            return "IAT entries are not eligible for Same Day ACH"
        if not item.same_day_eligible:
            return "marked not eligible for Same Day ACH"
        if item.effective_date is not None and item.effective_date > r:
            return f"effective date {item.effective_date} is after the day of receipt"
        limit = self.same_day_limit(r)
        if limit is None:
            return f"no Same Day ACH limit configured for {r}"
        if amount > limit:
            return f"amount over the ${limit:,} Same Day ACH per-entry limit"
        return None

    def settle(self, item: AchItem, received_at: dt.datetime) -> Settlement:
        """When FedACH settles ``item`` if the whole file is received at ``received_at``.

        Raises ``NotAccepted`` if the effective date is beyond the window in
        OC 4 Appendix B 2.1, which the Reserve Banks return to the sender.
        """
        amount = to_amount(item.amount)
        received = require_aware(received_at, "received_at")
        notes: list[str] = []
        accepted = self.next_open(received)
        if accepted != received:
            notes.append("FedACH not processing at receipt; taken when processing resumes")
        win = next(self.windows_from(accepted))
        r = win.processing_date
        cal = self.calendar
        if win.same_day_settles_at is not None:
            why_not = self._same_day_reason(item, amount, r)
            if why_not is None:
                at = win.spec.same_day_settlement
                notes.append(f"made the {win.label} same-day deadline; settles {at:%H:%M} ET")
                return Settlement(
                    "fedach",
                    win.label,
                    received,
                    accepted,
                    win.same_day_settles_at,
                    r,
                    win.deadline,
                    True,
                    tuple(notes),
                )
            notes.append(f"not same day: {why_not}")
        elif item.kind is Kind.RETURN or self._same_day_reason(item, amount, r) is None:
            notes.append("after the last same-day deadline; settles the next banking day")
        day = win.next_day
        eff = item.effective_date
        if item.kind is Kind.FORWARD and eff is not None and eff > r:
            wanted = cal.next_business_day(eff)
            span = (
                self.credit_window_days
                if item.direction is Direction.CREDIT
                else self.debit_window_days
            )
            latest = cal.add(r, span)
            if wanted > latest:
                raise NotAccepted(
                    f"effective date {eff} is beyond the {span}-banking-day window for a "
                    f"{item.direction.value} received on {r} (latest {latest}); OC 4 Appendix B "
                    "2.1 returns it to the sender"
                )
            if wanted != eff:
                notes.append(f"effective date {eff} is not a banking day; settles {wanted}")
            day = max(day, wanted)
        return Settlement(
            "fedach",
            win.label,
            received,
            accepted,
            et(day, self.future_settlement),
            day,
            win.deadline,
            False,
            tuple(notes),
        )

    def latest_receipt(self, item: AchItem, settle_by: dt.datetime) -> Settlement | None:
        """The last deadline at which ``item`` still settles by ``settle_by``.

        Returns the settlement for a file received exactly at that deadline,
        or None if no window within about a year qualifies (or the item would
        be returned for an early effective date before one does).
        """
        target = require_aware(settle_by, "settle_by")
        for win in self.windows_before(target):
            try:
                s = self.settle(item, win.deadline)
            except NotAccepted:
                return None
            if s.settles_at <= target:
                return s
        return None


FEDACH = FedACH()


def published_2026_overrides() -> dict[dt.date, tuple[dt.datetime, dt.datetime]]:
    """The 2026 FedACH holiday table keyed by the banking day after each gap."""
    out = {}
    for _, ends, resumes in PUBLISHED_HOLIDAY_PROCESSING_2026:
        out[FEDERAL_RESERVE.add(resumes.date(), 1)] = (ends, resumes)
    return out
