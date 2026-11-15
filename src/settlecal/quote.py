"""Side-by-side: if I send this now, when does each rail settle it?"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from .fedach import FEDACH, AchItem, Direction, FedACH
from .fednow import FEDNOW, FedNow
from .fedwire import FEDWIRE, FedwireFunds, Message
from .settlement import NotAccepted, Settlement


@dataclass(frozen=True)
class Option:
    name: str
    settlement: Settlement | None
    refused: str | None = None


def quote(
    received_at: dt.datetime,
    amount: Decimal | int | str,
    *,
    effective_date: dt.date | None = None,
    direction: Direction = Direction.CREDIT,
    ach: FedACH = FEDACH,
    wire: FedwireFunds = FEDWIRE,
    instant: FedNow = FEDNOW,
) -> list[Option]:
    """Settlement on each rail for a payment handed to the operator at ``received_at``.

    The ACH rows assume the whole file reaches FedACH at that instant; real
    originators add their ODFI's own earlier cutoff, which you can model by
    passing an earlier ``received_at`` or a ``FedACH`` with earlier deadlines.
    Sorted by settlement instant (ties keep FedNow first); refusals last.
    """
    out: list[Option] = []

    def attempt(name: str, fn: Callable[[], Settlement]) -> None:
        try:
            out.append(Option(name, fn()))
        except NotAccepted as exc:
            out.append(Option(name, None, str(exc)))

    attempt(
        "FedACH, same day if eligible",
        lambda: ach.settle(AchItem(amount, effective_date, direction=direction), received_at),
    )
    attempt(
        "FedACH, not same day",
        lambda: ach.settle(
            AchItem(amount, effective_date, direction=direction, same_day_eligible=False),
            received_at,
        ),
    )
    attempt("FedNow", lambda: instant.settle(received_at, amount))
    attempt("Fedwire Funds, customer transfer", lambda: wire.settle(received_at, Message.CUSTOMER))
    far = dt.datetime.max.replace(tzinfo=dt.UTC)
    out.sort(key=lambda o: (o.settlement is None, o.settlement.settles_at if o.settlement else far))
    return out
