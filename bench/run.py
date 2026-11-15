"""Micro-benchmarks. Run: PYTHONPATH=src python bench/run.py

Standard library timeit, best of five repeats. Numbers are per operation on
one CPU core; compare runs on the same machine, not across machines.
"""

from __future__ import annotations

import datetime as dt
import platform
import sys
import timeit
from collections.abc import Callable

from settlecal import (
    FEDACH,
    FEDERAL_RESERVE,
    FEDNOW,
    FEDWIRE,
    AchItem,
    BusinessCalendar,
    FedACH,
    et,
    quote,
    tplus,
)

D, T = dt.date, dt.time


def bench(name: str, fn: Callable[[], object], number: int, repeat: int = 5) -> None:
    best = min(timeit.repeat(fn, number=number, repeat=repeat)) / number
    print(f"| {name} | {best * 1e6:,.2f} | {1 / best:,.0f} |")


def naive_add(cal: BusinessCalendar, d: dt.date, n: int) -> dt.date:
    one = dt.timedelta(days=1)
    while n:
        d += one
        if cal.is_business_day(d):
            n -= 1
    return d


def main() -> None:
    print(f"Python {platform.python_version()} on {platform.machine()} ({sys.platform})")
    print()
    print("| case | µs/op | ops/s |")
    print("|---|---:|---:|")
    cal = FEDERAL_RESERVE
    start = D(2026, 11, 25)
    for y in range(2026, 2070):
        cal.closures_in(y)  # warm the per-year cache, as a long-running service would
    bench("is_business_day", lambda: cal.is_business_day(start), 200_000)
    for n in (1, 10, 250, 2_500):
        bench(f"add {n} business days (jump)", lambda n=n: cal.add(start, n), 20_000)
    for n in (250, 2_500):
        bench(f"add {n} business days (day-by-day walk)", lambda n=n: naive_add(cal, start, n), 50)
    bench("sub 250 business days", lambda: cal.sub(start, 250), 20_000)
    bench("count over 10 years", lambda: cal.count(D(2026, 1, 1), D(2036, 1, 1)), 20_000)

    item = AchItem("2500.00")
    recv = et(D(2026, 11, 25), T(16, 50))
    FEDACH.settle(item, recv)
    bench("FedACH settle, warm caches", lambda: FEDACH.settle(item, recv), 5_000)
    bench("FedACH settle, cold (new schedule object)", lambda: FedACH().settle(item, recv), 200)
    bench("FedACH windows for one processing date, cached", lambda: FEDACH.windows_on(start), 5_000)
    target = et(D(2026, 11, 27), T(8, 30))
    bench("FedACH latest_receipt", lambda: FEDACH.latest_receipt(item, target), 2_000)
    bench("Fedwire settle", lambda: FEDWIRE.settle(recv), 20_000)
    bench("FedNow cycle date", lambda: FEDNOW.cycle_date(recv), 50_000)
    bench("tplus T+1 with cutoff", lambda: tplus(recv, 1, cutoff=T(16, 0)), 20_000)
    bench("quote across four rail options", lambda: quote(recv, "25000"), 2_000)
    bench("wall_to_utc (normal hour)", lambda: et(D(2026, 7, 2), T(10, 30)), 50_000)
    bench("wall_to_utc (DST gap)", lambda: et(D(2026, 3, 8), T(2, 15)), 20_000)


if __name__ == "__main__":
    main()
