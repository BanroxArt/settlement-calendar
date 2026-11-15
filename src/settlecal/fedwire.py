"""Fedwire Funds Service and the National Settlement Service.

Source: "Fedwire Funds Service and National Settlement Service Operating
Hours", FRBservices.org, and Operating Circular 6 (effective January 5, 2026)
section 10.

- Funds-transfer business days are the calendar days that are not Saturdays,
  Sundays or Reserve Bank holidays.
- The funds-transfer business day begins at 9:00 p.m. ET on the preceding
  calendar day, "including if that preceding calendar day is a holiday", and
  ends at 7:00 p.m. ET. So Monday's business day opens Sunday evening, and the
  Tuesday after a Monday holiday opens Monday evening.
- Cutoffs: 5:00 p.m. ET for special-account messages and tax payments,
  6:45 p.m. ET for customer (third-party) transfers, 7:00 p.m. ET for bank
  transfers and most other messages, 7:15 p.m. ET for some non-value
  messages. Cutoffs "are inclusive of the minute listed": a 7:00 p.m. cutoff
  takes messages until one second before 7:01 p.m. ET.
- The Reserve Banks may extend a cutoff or the business day (OC 6 10.5).
  Pass known extensions as ``extensions``.
- NSS: settlement days are the same days. The file processing window opens
  at 9:00 p.m. ET on the preceding calendar day and both the submission and
  processing windows close at 6:30 p.m. ET. The submission window opens at
  7:15 p.m. ET the day before, or 5:30 p.m. ET if that day is a holiday
  observed by the Reserve Banks, which for this service includes every
  Saturday and Sunday.

Fedwire settles gross, one payment order at a time. Under Regulation J the
Reserve Bank pays the receiving bank at the earlier of crediting its account
or sending it the payment order (12 CFR 210.31(a)), and subpart B
incorporates UCC Article 4A (210.25). Processing is effectively immediate, so
``settles_at`` is taken as the instant the order is accepted.

On October 9, 2025 the Board announced that both services will also run on
Sundays and weekday holidays, with the same daily hours, "in 2028 or 2029".
No date is set, so ``FedwireFunds(operating_days=SUN_FRI)`` models the
announced design without asserting when it starts.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

from .calendar import FEDERAL_RESERVE, SUN_FRI, BusinessCalendar, no_dates
from .settlement import Settlement
from .tz import et, require_aware, to_et

T = dt.time
_1730 = T(17, 30)
_1830 = T(18, 30)
_1900 = T(19, 0)
_1915 = T(19, 15)
_2100 = T(21, 0)


class Message(Enum):
    """Fedwire Funds message categories by cutoff."""

    TAX_PAYMENT = "tax_payment"
    SPECIAL_ACCOUNT = "special_account"
    CUSTOMER = "customer"
    BANK = "bank"
    NON_VALUE = "non_value"


FEDWIRE_CUTOFFS: Mapping[Message, dt.time] = {
    Message.TAX_PAYMENT: T(17, 0),
    Message.SPECIAL_ACCOUNT: T(17, 0),
    Message.CUSTOMER: T(18, 45),
    Message.BANK: T(19, 0),
    Message.NON_VALUE: T(19, 15),
}


def _inclusive(t: dt.time) -> dt.time:
    return t.replace(second=59, microsecond=999999)


def expanded_days_calendar() -> BusinessCalendar:
    """Sunday to Friday including weekday holidays (the announced 22x6 design)."""
    return BusinessCalendar(weekmask=SUN_FRI, holidays=no_dates, name="fedwire_22x6")


@dataclass(frozen=True)
class FedwireFunds:
    calendar: BusinessCalendar = FEDERAL_RESERVE
    opens: dt.time = _2100
    closes: dt.time = _1900
    cutoffs: Mapping[Message, dt.time] = field(default_factory=lambda: dict(FEDWIRE_CUTOFFS))
    extensions: Mapping[dt.date, Mapping[Message, dt.time]] = field(default_factory=dict)
    """Business day -> the cutoffs the Reserve Banks announced as extended
    that day. Categories not listed keep their normal cutoff."""

    @classmethod
    def expanded(cls) -> FedwireFunds:
        return cls(calendar=expanded_days_calendar())

    def opening(self, day: dt.date) -> dt.datetime:
        """When business day ``day`` opens (UTC)."""
        return et(day - dt.timedelta(days=1), self.opens)

    def cutoff(self, day: dt.date, message: Message = Message.CUSTOMER) -> dt.datetime:
        """The last instant a ``message`` is taken for business day ``day`` (UTC)."""
        base = self.extensions.get(day, {}).get(message, self.cutoffs[message])
        return et(day, _inclusive(base))

    def closing(self, day: dt.date) -> dt.datetime:
        """The end of business day ``day``: the bank-transfer cutoff (UTC)."""
        return self.cutoff(day, Message.BANK)

    def business_day(self, when: dt.datetime, message: Message = Message.BANK) -> dt.date | None:
        """The business day taking ``message`` at ``when``, or None.

        With the default ``Message.BANK`` this is the business day open at
        ``when``. The 7:15 p.m. non-value messages are taken after the 7:00 p.m.
        close, so pass the category to ask about those.
        """
        w = require_aware(when)
        local = to_et(w).date()
        for day in (local, local + dt.timedelta(days=1)):
            if self.calendar.is_business_day(day) and (
                self.opening(day) <= w <= self.cutoff(day, message)
            ):
                return day
        return None

    def settle(self, received_at: dt.datetime, message: Message = Message.CUSTOMER) -> Settlement:
        """When a payment order sent at ``received_at`` is accepted and settles.

        Inside the business day and before the cutoff, at once. Otherwise at
        the next opening, which assumes the sender queues it (OC 6 10.4; the
        queuing hours depend on the FedLine solution) or resends it then.
        """
        w = require_aware(received_at, "received_at")
        local = to_et(w).date()
        day = self.calendar.next_business_day(local)
        while w > self.cutoff(day, message):
            day = self.calendar.add(day, 1)
        accepted = max(w, self.opening(day))
        notes: list[str] = []
        if self.calendar.is_business_day(local) and w > self.cutoff(local, message):
            notes.append(f"after the {message.value} cutoff for {local}")
        if accepted > w:
            notes.append(
                f"waits for the {day} business day to open at "
                f"{self.opens:%H:%M} ET on {day - dt.timedelta(days=1)}; "
                "queue it or send it then (OC 6 10.4)"
            )
        else:
            notes.append(f"inside the {day} business day, before the {message.value} cutoff")
        notes.append("paid when credited or sent to the receiving bank (12 CFR 210.31(a))")
        return Settlement(
            "fedwire",
            f"{message.value} cutoff {self.cutoffs[message]:%H:%M} ET",
            w,
            accepted,
            accepted,
            day,
            self.cutoff(day, message),
            day == local,
            tuple(notes),
        )

    def latest_send(self, settle_on: dt.date, message: Message = Message.CUSTOMER) -> dt.datetime:
        """The last instant to send ``message`` for business day ``settle_on``."""
        if not self.calendar.is_business_day(settle_on):
            raise ValueError(f"{settle_on} is not a funds-transfer business day")
        return self.cutoff(settle_on, message)


@dataclass(frozen=True)
class NationalSettlementService:
    calendar: BusinessCalendar = FEDERAL_RESERVE
    submission_opens: dt.time = _1915
    submission_opens_after_holiday: dt.time = _1730
    processing_opens: dt.time = _2100
    closes: dt.time = _1830

    def submission_window(self, day: dt.date) -> tuple[dt.datetime, dt.datetime]:
        """(opens, closes) for files settling on ``day`` (UTC)."""
        prev = day - dt.timedelta(days=1)
        at = (
            self.submission_opens
            if self.calendar.is_business_day(prev)
            else self.submission_opens_after_holiday
        )
        return et(prev, at), et(day, self.closes)

    def processing_window(self, day: dt.date) -> tuple[dt.datetime, dt.datetime]:
        return et(day - dt.timedelta(days=1), self.processing_opens), et(day, self.closes)

    def settlement_day(self, submitted_at: dt.datetime) -> dt.date:
        """The first settlement day whose submission window has not closed."""
        w = require_aware(submitted_at)
        day = self.calendar.next_business_day(to_et(w).date())
        while w > self.submission_window(day)[1]:
            day = self.calendar.add(day, 1)
        return day


FEDWIRE = FedwireFunds()
NSS = NationalSettlementService()
