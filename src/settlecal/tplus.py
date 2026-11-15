"""T+N settlement dates with a trade cutoff in any timezone.

``tplus`` answers "a trade (or instruction) executed at this instant settles
on which date?" for a T+N convention on a given calendar: take the trade's
date on the calendar's clock, roll it to the next business day if it is not
one or if the trade came in after the cutoff, then count N business days.

The calendar matters more than the arithmetic. A US securities trade settles
on days when both the exchange and the banks are open; the Reserve Banks are
open on Good Friday and closed on Columbus Day and Veterans Day, and US
exchanges have historically done the reverse on some of those days. Build
that calendar with ``from_dates(exchange_holidays) & FEDERAL_RESERVE`` from
the exchange's own published list; nothing here asserts an exchange calendar.
For reference, the SEC's amendment to Rule 15c6-1 (Release 34-96930) set
T+1 as the standard settlement cycle for most broker-dealer transactions,
with a compliance date of May 28, 2024.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from .calendar import FEDERAL_RESERVE, BusinessCalendar
from .tz import ET, require_aware


@dataclass(frozen=True)
class TradeDate:
    trade_date: dt.date
    settlement_date: dt.date
    rolled: bool
    """True if the trade date moved: a non-business day or after the cutoff."""


def trade_date(
    executed_at: dt.datetime,
    *,
    calendar: BusinessCalendar = FEDERAL_RESERVE,
    cutoff: dt.time | None = None,
    zone: dt.tzinfo = ET,
) -> tuple[dt.date, bool]:
    """The business day a trade counts from, and whether it was rolled."""
    local = require_aware(executed_at, "executed_at").astimezone(zone)
    day = local.date()
    late = cutoff is not None and local.time().replace(tzinfo=None) > cutoff
    rolled_to = calendar.add(day, 1) if late else calendar.next_business_day(day)
    return rolled_to, rolled_to != day


def tplus(
    executed_at: dt.datetime,
    n: int,
    *,
    calendar: BusinessCalendar = FEDERAL_RESERVE,
    cutoff: dt.time | None = None,
    zone: dt.tzinfo = ET,
) -> TradeDate:
    """Settlement date for T+``n``.

    ``cutoff`` is a wall time on ``zone``'s clock (default New York); a trade
    after it counts from the next business day. A cutoff in a DST gap or fold
    compares by wall clock, which is what a schedule written as "4:00 p.m. ET"
    means.
    """
    if n < 0:
        raise ValueError("n must be >= 0")
    t, rolled = trade_date(executed_at, calendar=calendar, cutoff=cutoff, zone=zone)
    return TradeDate(t, calendar.add(t, n), rolled)


def tminus(
    settlement_date: dt.date, n: int, *, calendar: BusinessCalendar = FEDERAL_RESERVE
) -> dt.date:
    """The latest trade date that settles on or before ``settlement_date`` at T+``n``."""
    if n < 0:
        raise ValueError("n must be >= 0")
    return calendar.sub(calendar.add(settlement_date, 1), n + 1)
