"""Command line.

python -m settlecal holidays 2027
python -m settlecal add 2026-12-23 3
python -m settlecal windows 2026-11-25
python -m settlecal quote --at 2026-11-25T13:50-08:00 --amount 25000 --zone America/Los_Angeles
python -m settlecal ach examples/payroll_credit.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from zoneinfo import ZoneInfo

from .calendar import FEDERAL_RESERVE
from .fedach import FEDACH, AchItem, Direction, Kind
from .holidays import federal_reserve_holidays
from .quote import quote
from .settlement import NotAccepted
from .tplus import tplus
from .tz import ET


def _instant(text: str) -> dt.datetime:
    when = dt.datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise SystemExit(f"--at needs a UTC offset or Z: {text}")
    return when


def _date(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def cmd_holidays(args: argparse.Namespace) -> int:
    for h in federal_reserve_holidays(args.year):
        note = ""
        if h.moved:
            note = f"  (falls on Sunday {h.nominal}; closed Monday)"
        elif h.on_saturday:
            note = "  (Saturday; Reserve Banks open the Friday before)"
        print(f"{h.closed}  {h.closed:%a}  {h.name}{note}")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    print(FEDERAL_RESERVE.add(args.date, args.n).isoformat())
    return 0


def cmd_windows(args: argparse.Namespace) -> int:
    zone = ZoneInfo(args.zone)
    wins = FEDACH.windows_on(args.date)
    if not wins:
        print(f"no FedACH windows for processing date {args.date}")
    for w in wins:
        same = w.same_day_settles_at.astimezone(zone).isoformat() if w.same_day_settles_at else "-"
        print(
            f"deadline {w.deadline.astimezone(zone).isoformat()}  "
            f"same-day settles {same}  otherwise {w.next_day}"
        )
    return 0


def cmd_quote(args: argparse.Namespace) -> int:
    zone = ZoneInfo(args.zone)
    rows: list[dict[str, object]] = []
    for o in quote(_instant(args.at), args.amount, effective_date=args.effective):
        if o.settlement is None:
            rows.append({"option": o.name, "refused": o.refused})
        else:
            rows.append({"option": o.name, **o.settlement.as_dict(zone)})
    json.dump(rows, sys.stdout, indent=2)
    print()
    return 0


def cmd_tplus(args: argparse.Namespace) -> int:
    cutoff = dt.time.fromisoformat(args.cutoff) if args.cutoff else None
    r = tplus(_instant(args.at), args.n, cutoff=cutoff)
    print(json.dumps({"trade_date": str(r.trade_date), "settlement_date": str(r.settlement_date)}))
    return 0


def cmd_ach(args: argparse.Namespace) -> int:
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    zone = ZoneInfo(data.get("zone", "America/New_York"))
    item = AchItem(
        amount=str(data["amount"]),
        effective_date=_date(data["effective_date"]) if data.get("effective_date") else None,
        kind=Kind(data.get("kind", "forward")),
        direction=Direction(data.get("direction", "credit")),
        iat=bool(data.get("iat", False)),
    )
    out = []
    for at in data["received_at"]:
        try:
            out.append(FEDACH.settle(item, _instant(at)).as_dict(zone))
        except NotAccepted as exc:
            out.append({"received_at": at, "refused": str(exc)})
    json.dump(out, sys.stdout, indent=2)
    print()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="settlecal", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("holidays", help="Reserve Bank holidays for a year")
    h.add_argument("year", type=int)
    h.set_defaults(fn=cmd_holidays)
    a = sub.add_parser("add", help="n-th Federal Reserve business day after a date")
    a.add_argument("date", type=_date)
    a.add_argument("n", type=int)
    a.set_defaults(fn=cmd_add)
    w = sub.add_parser("windows", help="FedACH windows for a processing date")
    w.add_argument("date", type=_date)
    w.add_argument("--zone", default=str(ET))
    w.set_defaults(fn=cmd_windows)
    q = sub.add_parser("quote", help="settlement on each rail for a payment sent now")
    q.add_argument("--at", required=True)
    q.add_argument("--amount", required=True)
    q.add_argument("--effective", type=_date)
    q.add_argument("--zone", default=str(ET))
    q.set_defaults(fn=cmd_quote)
    t = sub.add_parser("tplus", help="T+N settlement date on the Federal Reserve calendar")
    t.add_argument("--at", required=True)
    t.add_argument("n", type=int)
    t.add_argument("--cutoff", help="wall time in New York, e.g. 16:00")
    t.set_defaults(fn=cmd_tplus)
    c = sub.add_parser("ach", help="settle an ACH case file at several receipt times")
    c.add_argument("file")
    c.set_defaults(fn=cmd_ach)
    args = p.parse_args(argv)
    rc: int = args.fn(args)
    return rc


if __name__ == "__main__":
    sys.exit(main())
