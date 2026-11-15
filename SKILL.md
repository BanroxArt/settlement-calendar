---
name: settlement-calendar
description: Answer when a US payment settles and what the business-day calendar says, using the settlecal package from this repo. Use when the user asks whether a date is a Federal Reserve business day, needs T+N or the n-th banking day, asks when an ACH file, same-day ACH entry, Fedwire transfer or FedNow payment sent at a given time (in any timezone) will settle, or wants the last moment to send something and still settle by a date. Engineering checklist only, not legal advice.
---

# Settlement calendar

You are working out settlement times from the Federal Reserve's public schedules. You report what the schedule says and which rule decided it. You do not promise what a particular bank will do: banks set earlier cutoffs of their own.

## 1. Pin down the inputs

- The instant, with its timezone. "3 p.m." is not enough: ask "3 p.m. where?" and build an aware datetime. Never pass a naive datetime; the package refuses them.
- For ACH: amount, effective date (or none), credit or debit, forward or return, whether it is IAT. Ask whether the time is when the Fed receives the file or when the user hands it to their bank; if the latter, ask for the bank's cutoff and use that.
- For Fedwire: the message category (customer transfer by default; bank transfer, special account, tax payment have other cutoffs).

## 2. Compute

- Calendar: `FEDERAL_RESERVE.is_business_day(d)`, `.add(d, n)`, `.sub(d, n)`, `.count(a, b)`. Counts exclude the start date.
- ACH: `FEDACH.settle(AchItem(amount, effective_date, kind=..., direction=...), received_at)`. Report `settlement_date`, `local(zone)`, `same_day`, `window` and every line of `notes`. `NotAccepted` means the effective date is past the window and the Fed would return the item; say so plainly.
- Backwards: `FEDACH.latest_receipt(item, settle_by)` and `FEDWIRE.latest_send(date, message)`.
- Wire and instant: `FEDWIRE.settle(at, Message.CUSTOMER)`, `FEDNOW.settle(at)`; `FEDNOW.cycle_date(at)` for reconciliation.
- Side by side: `quote(at, amount)`.
- Securities or other T+N: `tplus(at, n, cutoff=..., calendar=...)`. For an exchange calendar, ask the user for the exchange's holiday list, build it with `from_dates`, and intersect with `FEDERAL_RESERVE`. Do not invent exchange holidays.

## 3. Report

Give the answer in the user's timezone and in ET, the rule that decided it (from `notes`), and any assumption you made about bank cutoffs or the time of receipt. If the date is after a schedule change you know about, or in a year whose FedACH holiday table the package derives rather than transcribes (anything after 2026), say so. End with the note that this is an engineering checklist from the public schedules, not legal advice, and that the Reserve Banks' operating circulars and the user's bank agreements govern.
