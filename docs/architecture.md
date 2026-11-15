# Architecture

`settlecal` has four layers. Each one depends only on the layers above it in this list.

1. **`holidays`**: the Reserve Bank holiday rules, as pure functions of the year.
2. **`calendar`**: `BusinessCalendar`, business-day arithmetic over a weekly mask and per-year exception lists. `FEDERAL_RESERVE` is the default instance.
3. **`tz`**: New York wall times to UTC instants and back, with explicit DST gap and fold handling.
4. **Rails**: `fedach`, `fedwire` (Fedwire Funds and NSS), `fednow`, plus `tplus` and `quote` on top.

Every rail returns the same `Settlement` record: UTC instants for receipt, acceptance and settlement, the rail's own settlement date, the deadline made, and plain-language notes that say which rule decided the answer.

## Business-day arithmetic

A calendar is a weekmask plus two sources of exceptions per year: closures among mask days and openings on non-mask days. `_year(y)` turns them into one sorted list of signed ordinals (positive for a closed mask day, negative for an open non-mask day), cached per year, sorted by absolute value so a single `bisect` finds the exceptions in any range.

`count(a, b)` is the number of mask days in `(a, b]`, computed in O(1) from whole weeks plus a remainder, plus the net exceptions in the range from `bisect`. `add(d, n)` jumps to the n-th mask day after `d`, counts what it actually crossed, and jumps again by the shortfall until the count reaches `n`. Openings can overshoot; the last step walks back to the one business day whose count is exactly `n`, which is unique because the count rises by one at each business day and is flat elsewhere. `sub` is the mirror image. The cost is O(n / 7 + exceptions crossed); 2,500 business days takes about 11 µs against about 1 ms for a day-by-day walk.

Hypothesis checks `add`, `sub` and `count` against a day-by-day walk on random calendars with random weekmasks, up to 60 random closures and 20 random openings, and checks the round-trip identities on the Fed calendar over 2003 to 2190:

- `count(d, add(d, n)) == n`
- `sub(add(d, n), n) == previous_business_day(d)`
- `add(sub(d, n), n) == next_business_day(d)`
- `add(add(d, m), n) == add(d, m + n)` unless `m == 0` and `d` is closed
- `add` and `sub` are monotone in the start date and strictly monotone in `n`

`a & b` and `a | b` build a calendar whose exception lists are computed from the two inputs a year at a time. `&` is the one you want for securities settlement: the exchange and the banks both open. It raises if the two weekmasks share no weekday.

## Time

Inputs must be timezone-aware; naive datetimes are refused. Internally every instant is UTC, because Python compares two datetimes that share a tzinfo by wall clock and ignores `fold` (PEP 495): 1:30 a.m. EDT and 1:30 a.m. EST on November 1, 2026 are equal as `America/New_York` datetimes and an hour apart as instants. `tests/test_tz.py` pins that behaviour so a refactor that drops the UTC normalisation fails.

`wall_to_utc(day, time, zone)` returns the first instant at which the zone's clock reads `time` or later:

- normal hour: the one instant;
- fold (the repeated hour in November): the earlier instant;
- gap (the skipped hour in March): the transition instant itself, found by integer-second bisection between the two `fold` interpretations, since tzdata transitions fall on whole seconds.

For a deadline that is the conservative reading. None of the default Fed deadlines lands in a gap or fold in any year from 2026 to 2035 (a test walks every processing date), so the rule matters only for schedules you configure. A Hypothesis property checks the "first instant at or after" definition directly in nine zones, including Lord Howe (30-minute DST shift) and Chatham (UTC+12:45).

The FedACH banking day of receipt, 3:00 a.m. ET to 2:59 a.m. ET, is computed by wall-clock arithmetic on the New York local time, not by subtracting three hours of elapsed time, so it stays correct on the 23- and 25-hour days.

## FedACH

### Windows

`FEDACH_WINDOWS` is the September 12, 2022 schedule as data: six deadlines with target distribution times, three with same-day settlement times, and a weekday filter for the 8:00 p.m. deadline (Sunday through Thursday only). A deadline before the 3:00 a.m. start of the banking day (the 2:15 a.m. window) falls on the calendar day after the processing date it belongs to.

`windows_on(p)` lists the windows that actually run for processing date `p`: each candidate deadline must pass the weekday filter and fall inside a processing session. Same-day settlement exists only when `p` is a banking day. Results are cached per date.

### Processing sessions and holidays

FRBservices.org publishes holiday processing as a table of "processing ends" and "processing resumes" times per holiday, not as a rule. The rule in `FedACH.closures` reproduces all eleven rows of the 2026 table to the minute:

- For each banking day B whose previous banking day A is more than one calendar day earlier, there is a gap.
- The gap starts at 3:00 a.m. ET on A + 1 (the normal end of Friday night processing, after the 2:15 a.m. window), or at 11:30 p.m. ET on A when A + 1 is itself a holiday. The second case covers a Friday before a Saturday holiday and the day before any weekday holiday.
- The gap ends at 5:30 p.m. ET on B - 1, the evening before the next banking day.

Two consequences fall out without special cases: there is no Sunday-evening session before a Monday holiday (processing resumes at 5:30 p.m. on the holiday), and there is no 2:15 a.m. window on a Saturday holiday. The normal weekend (3:00 a.m. Saturday to 5:30 p.m. Sunday) is the same rule with no holiday in it, and it matches the Martin Luther King Jr. Day row, whose "processing ends" time is an ordinary Saturday 3:00 a.m.

Every time in the rule is a field (`weekend_end`, `holiday_eve_end`, `resume`), and `published_closures` overrides the rule per banking day with a published pair, so when the Fed publishes a table that differs, you load the table. `published_2026_overrides()` builds that mapping from the transcribed 2026 table, and a test checks that loading it changes nothing.

### Settlement

`settle(item, received_at)` follows Operating Circular 4, Appendix B:

1. If FedACH is not processing at `received_at`, the file is taken when processing resumes. (A modeling choice: the circular does not say what happens to a transmission during a gap. A note is added.)
2. The file goes into the first window whose deadline is at or after acceptance. Its processing date is the banking day of receipt `r` (1.1).
3. Same day (3.1, 3.2): if the window carries same-day settlement and the item is eligible, it settles that afternoon. Eligible means a return, or a forward item whose effective date is absent or on or before `r`, that is not IAT, not marked ineligible, and not over the per-entry limit in force on `r`.
4. Otherwise it settles at 8:30 a.m. ET on the later of the next banking day after `r` and its effective date rolled forward to a banking day (3.1, 3.2, and footnote 7 of the processing schedule).
5. A forward item whose effective date, rolled forward, is more than two banking days after `r` (credits) or one (debits) raises `NotAccepted`: "Items received with an effective date later than the effective date window will be returned to the sender" (2.1).

Hypothesis checks over 2026 to 2028, random amounts around both limits, random effective-date offsets, credits, debits and returns:

- every settlement is on a banking day at 8:30 a.m., 1:00, 5:00 or 6:00 p.m. ET;
- `received_at <= accepted_at <= deadline` and `accepted_at <= settles_at`;
- a later receipt never settles earlier;
- the caller's timezone never changes the answer;
- `latest_receipt` is tight: its answer settles by the target and one microsecond later does not.

## Fedwire Funds and NSS

A funds-transfer business day D opens at 9:00 p.m. ET on D - 1, whatever D - 1 is, and each message category has its own cutoff on D, inclusive of the minute. `settle` finds the first business day whose cutoff has not passed and settles at the later of receipt and that day's opening. Settling before the opening assumes the sender queues the message (OC 6 10.4); the hours during which queuing is possible depend on the FedLine solution and are noted rather than modeled. `extensions` takes announced cutoff extensions per day and category.

`FedwireFunds.expanded()` swaps in a Sunday-to-Friday calendar with no holidays, the design the Board announced on October 9, 2025 for "2028 or 2029". The same 9:00 p.m. prior-day opening then means Sunday's business day opens Saturday evening, which is an inference from "daily operating hours will remain the same", not a published schedule.

NSS uses the same calendar. Its submission window opens at 7:15 p.m. ET the day before, or 5:30 p.m. if that day is "a holiday observed by the Federal Reserve Banks", which the NSS schedule defines to include every Saturday and Sunday. So a Monday settlement day opens for submissions at 5:30 p.m. Sunday.

## FedNow

FedNow settles every payment in real time. The only calendar question is the cycle date, which rolls at about 7:01 p.m. ET daily, follows Fedwire extensions, and on weekends and holidays rolls at the same time. The default rollover is 7:01:00 p.m. ET, from the readiness guide's worked example; the operating procedures say the rollover "may not roll at the same time every day", so reconcile against the cycle date the service sends in pacs.002 and camt.054.

## T+N

`tplus` takes the trade's date on the calendar's clock (New York by default), rolls it to the next business day if it is closed or the trade is after `cutoff`, then adds N business days. `tminus(s, n)` is the latest trade date that settles on or before `s`, defined as `sub(add(s, 1), n + 1)`, and Hypothesis checks that it is the latest.

## Readings and choices

- **Juneteenth on a Sunday.** OC 4 Appendix B 4.1 lists Juneteenth as a standard holiday, but its Sunday sentence names only January 1, July 4, November 11 and December 25; it predates Juneteenth. The FRBservices.org holiday page states the Sunday rule for all holidays without exception. The package follows the holiday page and observes a Sunday Juneteenth on Monday; pass a calendar with `extra_open` if the Reserve Banks announce otherwise. The first case is 2033.
- **Holiday processing rule.** Derived from the 2026 table, not published as a rule. Verified for 2026 only; later years follow the rule until the Fed publishes their tables, at which point load them as `published_closures`.
- **FedACH deadline second.** The schedule says files "must be completely received ... by the deadline". The default treats 10:30 a.m. as 10:30:00.000000 inclusive. `deadline_includes_minute=True` gives the Fedwire-style reading (through 10:30:59.999999).
- **Evening sessions after a closure.** A file taken at 8:00 p.m. on a Monday holiday has processing date Monday, a non-banking day. The next banking day after Monday is Tuesday, which matches footnote 7 of the schedule. Effective-date windows are counted from that processing date too.
- **Same-day limits before March 18, 2022.** Not modeled; the processing schedule modeled starts September 12, 2022 anyway, and earlier processing dates raise.
- **FedNow limits.** The network maximum and participants' own limits change and are not asserted. Pass `max_amount`.
- **Fedwire acceptance.** Taken as instantaneous; Regulation J defines payment as the earlier of credit or sending, and the service processes in real time.
