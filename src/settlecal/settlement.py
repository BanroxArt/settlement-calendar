"""The answer type shared by every rail."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from .tz import ET, UTC


class NotAccepted(ValueError):
    """The rail would not take the item as given (for example, an effective
    date beyond the FedACH effective-date window, which OC 4 returns to the
    sender)."""


@dataclass(frozen=True)
class Settlement:
    """When and on what date a payment settles.

    ``received_at``, ``accepted_at`` and ``settles_at`` are UTC instants.
    ``accepted_at`` differs from ``received_at`` when the rail was closed and
    the item waits for it to open. ``settlement_date`` is the rail's own date
    for the settlement: the FedACH settlement day, the Fedwire funds-transfer
    business day, the FedNow cycle date. ``deadline`` is the cutoff the item
    made, when the rail has one. ``notes`` say why, in plain words, citing the
    schedule.
    """

    rail: str
    window: str
    received_at: dt.datetime
    accepted_at: dt.datetime
    settles_at: dt.datetime
    settlement_date: dt.date
    deadline: dt.datetime | None = None
    same_day: bool = False
    notes: tuple[str, ...] = field(default=())

    def local(self, zone: dt.tzinfo) -> dt.datetime:
        """``settles_at`` on a clock in ``zone``."""
        return self.settles_at.astimezone(zone)

    @property
    def settles_at_et(self) -> dt.datetime:
        return self.settles_at.astimezone(ET)

    @property
    def wait(self) -> dt.timedelta:
        """Elapsed time from receipt to settlement."""
        return self.settles_at - self.received_at

    def as_dict(self, zone: dt.tzinfo | None = None) -> dict[str, object]:
        z = zone or ET
        return {
            "rail": self.rail,
            "window": self.window,
            "received_at": self.received_at.astimezone(z).isoformat(),
            "accepted_at": self.accepted_at.astimezone(z).isoformat(),
            "deadline": self.deadline.astimezone(z).isoformat() if self.deadline else None,
            "settles_at": self.settles_at.astimezone(z).isoformat(),
            "settles_at_utc": self.settles_at.astimezone(UTC).isoformat(),
            "settlement_date": self.settlement_date.isoformat(),
            "same_day": self.same_day,
            "notes": list(self.notes),
        }


def to_amount(value: Decimal | int | str) -> Decimal:
    """A non-negative amount in dollars. Floats are refused."""
    if isinstance(value, float):
        raise TypeError("pass amounts as Decimal, int or str, not float")
    try:
        out = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"not an amount: {value!r}") from exc
    if not out.is_finite() or out < 0:
        raise ValueError(f"amount must be finite and >= 0: {value!r}")
    return out
