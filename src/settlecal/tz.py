"""Eastern Time wall clocks and the instants they name.

Every Federal Reserve operating schedule is written in Eastern Time ("10:30
a.m. ET"), which is UTC-5 in winter and UTC-4 in summer. A cutoff is a wall
clock reading in New York, so the instant it names moves by an hour against
UTC, London or Tokyo twice a year, and against Phoenix not at all. Three
rules keep that straight:

1. Inputs must be aware datetimes. A naive datetime has no instant, so it is
   refused instead of guessed at.
2. Comparisons happen in UTC. Python compares two datetimes that share a
   tzinfo object by wall clock and ignores ``fold`` (PEP 495), so 1:30 a.m.
   EDT and 1:30 a.m. EST on the night clocks go back compare equal in
   America/New_York even though they are an hour apart. In UTC they do not.
3. A wall time that does not exist (the hour skipped in March) or exists
   twice (the hour repeated in November) resolves to the earliest instant at
   which a New York clock reads that time or later. For a deadline that is
   the conservative reading: it never gives a sender more time than the
   schedule could have meant. None of the default Fed schedules put a cutoff
   in those hours; the rule exists for schedules you configure yourself.
"""

from __future__ import annotations

import datetime as dt
import math
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = dt.UTC


def require_aware(when: dt.datetime, what: str = "datetime") -> dt.datetime:
    """``when`` converted to UTC. Raises on a naive datetime."""
    if when.tzinfo is None or when.utcoffset() is None:
        raise ValueError(f"{what} must be timezone-aware; got naive {when.isoformat()}")
    return when.astimezone(UTC)


def to_et(when: dt.datetime) -> dt.datetime:
    """``when`` as a New York wall clock."""
    return require_aware(when).astimezone(ET)


def wall_status(day: dt.date, at: dt.time, zone: dt.tzinfo = ET) -> str:
    """'normal', 'gap' (skipped by DST) or 'fold' (occurs twice) for a wall time."""
    naive = dt.datetime.combine(day, at.replace(tzinfo=None))
    first = naive.replace(tzinfo=zone, fold=0)
    second = naive.replace(tzinfo=zone, fold=1)
    if first.utcoffset() == second.utcoffset():
        return "normal"
    # In a gap fold=0 takes the offset from before the transition and lands
    # after it; round-tripping through UTC then reads a different wall time.
    back = first.astimezone(UTC).astimezone(zone).replace(tzinfo=None)
    return "gap" if back != naive else "fold"


def wall_to_utc(day: dt.date, at: dt.time, zone: dt.tzinfo = ET) -> dt.datetime:
    """The instant (in UTC) a clock in ``zone`` reads ``at`` on ``day``.

    In a fold the earlier of the two instants. In a gap the transition
    instant itself, which is the first moment the clock reads ``at`` or later.
    """
    naive = dt.datetime.combine(day, at.replace(tzinfo=None))
    status = wall_status(day, at, zone)
    if status != "gap":
        return naive.replace(tzinfo=zone, fold=0).astimezone(UTC)
    a = naive.replace(tzinfo=zone, fold=1).timestamp()
    b = naive.replace(tzinfo=zone, fold=0).timestamp()
    lo, hi = math.floor(min(a, b)), math.ceil(max(a, b))
    # Smallest whole second in [lo, hi] whose local wall clock reads >= naive.
    # tzdata transitions fall on whole seconds, so this is the transition.
    while lo < hi:
        mid = (lo + hi) // 2
        if dt.datetime.fromtimestamp(mid, zone).replace(tzinfo=None) >= naive:
            hi = mid
        else:
            lo = mid + 1
    return dt.datetime.fromtimestamp(hi, UTC)


def et(day: dt.date, at: dt.time) -> dt.datetime:
    """Shorthand for ``wall_to_utc(day, at, ET)``."""
    return wall_to_utc(day, at, ET)


def et_date(when: dt.datetime) -> dt.date:
    """The New York calendar date of an instant."""
    return to_et(when).date()


def shifted_et_date(when: dt.datetime, hours: int) -> dt.date:
    """The New York date of the wall clock ``hours`` earlier.

    Wall-clock arithmetic, not elapsed time: the FedACH banking day runs from
    3:00 a.m. ET to 2:59 a.m. ET by the clock on the wall, including on the two
    nights a year when that span is 23 or 25 hours long.
    """
    local = to_et(when).replace(tzinfo=None)
    return (local - dt.timedelta(hours=hours)).date()
