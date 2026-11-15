"""FedNow: 24x7x365 settlement with a cycle date that rolls in the evening.

Sources: "FedNow Service Operating Hours" (FRBservices.org), FedNow Service
Operating Procedures section 6, the FedNow readiness guide on reporting and
reconcilement, and Operating Circular 8 section 11.1.

- The service settles each payment in real time, every day, including
  weekends and Reserve Bank holidays. Settlement is final when the service
  records the debit or credit or sends the advice of credit, whichever is
  first (Operating Procedures, Settlement).
- The FedNow funds-transfer business day (the "cycle date") rolls over at
  "approximately 7:01 p.m. ET" each calendar day, aligned with the Fedwire
  Funds close (7:00:59 p.m. ET). From the rollover to midnight the cycle date
  is the next calendar date. The readiness guide's example: a payment that
  settles at 7:01:00 p.m. ET on June 1 has cycle date June 2.
- If Fedwire extends, the FedNow cycle day extends with it. Pass the
  extended closing time per date as ``extensions``.

"Approximately" is the Fed's word. The default rollover here is 7:01:00 p.m.
ET, the readiness guide's example; the operating procedures warn that the
rollover may not happen at the same time every day, so reconcile against the
cycle date in the pacs.002 and camt.054 messages, and treat this as the
expected value.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from .settlement import NotAccepted, Settlement, to_amount
from .tz import et, require_aware, to_et

T = dt.time
_1901 = T(19, 1)


@dataclass(frozen=True)
class FedNow:
    rollover: dt.time = _1901
    extensions: Mapping[dt.date, dt.time] = field(default_factory=dict)
    """Calendar day -> rollover time when Fedwire extends its close that day."""
    max_amount: Decimal | int | str | None = None
    """Optional per-payment ceiling (Decimal-compatible). The network maximum
    and each participant's own limit change over time; set what applies to
    you. None means no ceiling is checked."""

    def rollover_on(self, day: dt.date) -> dt.datetime:
        """The rollover instant on calendar day ``day`` (UTC)."""
        return et(day, self.extensions.get(day, self.rollover))

    def cycle_date(self, when: dt.datetime) -> dt.date:
        """The FedNow cycle date of an instant."""
        w = require_aware(when)
        local = to_et(w).date()
        return local + dt.timedelta(days=1) if w >= self.rollover_on(local) else local

    def settle(
        self, received_at: dt.datetime, amount: Decimal | int | str | None = None
    ) -> Settlement:
        """Settles at ``received_at``, on its cycle date."""
        w = require_aware(received_at, "received_at")
        notes = ["24x7x365 real-time gross settlement, final on recording or advice"]
        if amount is not None and self.max_amount is not None:
            cap = to_amount(self.max_amount)
            if to_amount(amount) > cap:
                raise NotAccepted(f"amount over the configured FedNow ceiling of ${cap:,}")
        cycle = self.cycle_date(w)
        if cycle != to_et(w).date():
            notes.append("after the evening rollover: cycle date is the next calendar date")
        return Settlement("fednow", "real time", w, w, w, cycle, None, True, tuple(notes))


FEDNOW = FedNow()
