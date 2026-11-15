# settlement-calendar

`settlecal` answers the questions a payments system asks a dozen times a day and usually answers with a hard-coded list of dates and a comment saying "ET":

- Is this a Federal Reserve business day? What is the 3rd banking day after it?
- If this ACH file reaches the Fed at 1:50 p.m. in San Francisco the day before Thanksgiving, when does it settle? Same day or not, and why?
- What is the last moment I can send a wire, or an ACH file, and still settle by Friday 8:30 a.m. ET?
- What FedNow cycle date does a payment at 7:30 p.m. ET on a Saturday get?
- A trade executed after a 4:00 p.m. ET cutoff from a laptop in Tokyo settles T+1 on which date?

It models the Federal Reserve holiday calendar, the FedACH processing windows (including same-day ACH and the holiday processing gaps), Fedwire Funds and National Settlement Service hours and cutoffs, and FedNow's evening cycle-date rollover, all from the public Federal Reserve schedules. Every cutoff is a New York wall time turned into a UTC instant with `zoneinfo`, so callers in any timezone get the same answer, including on the weeks when the US and Europe are an hour out of step.

Standard library only (plus `tzdata` on Windows, which has no system zone database). Python 3.11+.

Built and maintained by Art Akopian, CEO of [Banrox](https://banrox.com). Banrox builds consumer credit and fraud-prevention software and publishes the general-purpose pieces.

> **Engineering checklist, not legal advice and not an operating agreement.** The Reserve Banks' schedules, operating circulars and Nacha's rules govern; this package encodes their public text as of the dates cited and will be wrong the day a schedule changes until someone updates it. Every time and limit is a parameter so you can follow a change without waiting for a release. Your ODFI's or correspondent's own cutoffs come before the Fed's and are not modeled.

## Why

Things that a list of holidays and `if hour < 16` get wrong:

- **July 4, 2026 is a Saturday.** The Reserve Banks do not take Friday off; they are open on July 3. FedACH still stops at 11:30 p.m. ET Friday instead of running its 2:15 a.m. window into Saturday, because Saturday is a holiday. A Sunday holiday is the other way round: Monday is closed.
- **The 2:15 a.m. ET FedACH window belongs to the previous day.** OC 4 defines the ACH banking day of receipt as 3:00 a.m. ET to 2:59 a.m. ET. A file received at 2:00 a.m. Tuesday settles at 8:30 a.m. Tuesday, as the last file of Monday's banking day.
- **There is no 8:00 p.m. FedACH window on Friday**, and no Sunday-night session before a Monday holiday. Processing resumes at 5:30 p.m. on the holiday itself.
- **Fedwire opens the evening before**, including when the evening before is a holiday. Tuesday after Columbus Day opens at 9:00 p.m. ET on Columbus Day.
- **Cutoffs are inclusive of the minute.** A 6:45 p.m. customer-transfer cutoff takes messages until 6:45:59 p.m.
- **The FedNow cycle date is not the calendar date** between about 7:01 p.m. ET and midnight, every day including weekends.
- **London's view of a 10:30 a.m. ET deadline moves** from 3:30 p.m. to 2:30 p.m. for two or three weeks in March and about a week around the start of November, because the US and UK change clocks on different Sundays.
- **Comparing two New York datetimes in Python ignores `fold`.** 1:30 a.m. EDT and 1:30 a.m. EST on the night the clocks go back compare equal. `settlecal` compares in UTC.

Each of those is a test.

## Install

```sh
pip install git+https://github.com/BanroxArt/settlement-calendar
```

## Business days

```python
import datetime as dt
from settlecal import FEDERAL_RESERVE as fed, Roll, from_dates

fed.is_business_day(dt.date(2026, 11, 26))  # False, Thanksgiving
fed.add(dt.date(2026, 11, 25), 1)  # 2026-11-27
fed.sub(dt.date(2026, 11, 30), 2)  # 2026-11-25
fed.count(dt.date(2025, 12, 31), dt.date(2026, 12, 31))  # 251
fed.roll(dt.date(2026, 10, 31), Roll.MODIFIED_FOLLOWING)  # 2026-10-30

venue = from_dates([dt.date(2026, 4, 3)])  # a calendar you supply
both = venue & fed  # open only when both are
```

Counts exclude the start date. `add` jumps whole weeks and corrects for the holidays inside the jump from a sorted per-year list, so adding 2,500 business days costs about 11 µs instead of a millisecond of walking. Calendars compose with `&` and `|`; custom weekmasks (`MON_SAT`), one-off closures and special openings are supported, and a Saturday holiday is still a holiday on a calendar that counts Saturdays.

## When does it settle?

```python
from zoneinfo import ZoneInfo
from settlecal import FEDACH, FEDWIRE, FEDNOW, AchItem, quote

pt = ZoneInfo("America/Los_Angeles")
sent = dt.datetime(2026, 11, 25, 13, 50, tzinfo=pt)  # 4:50 p.m. ET

s = FEDACH.settle(AchItem("18250.00"), sent)
s.settlement_date  # 2026-11-27: after the 4:45 p.m. ET same-day cutoff, Thursday is a holiday
s.local(pt)  # 2026-11-27 05:30-08:00 (8:30 a.m. ET)
s.window, s.notes  # '20:00 ET', ('after the last same-day deadline; ...',)

FEDWIRE.settle(sent).settles_at  # at once: inside the business day, before 6:45 p.m. ET
FEDNOW.settle(sent).settlement_date  # 2026-11-25 (cycle date)

for option in quote(sent, "18250.00"):
    print(option.name, option.settlement.local(pt) if option.settlement else option.refused)
```

`AchItem` carries what the schedule depends on: amount (Decimal, int or str; floats are refused), effective date, forward or return, credit or debit, IAT. `settle` applies:

- the six FedACH transmission deadlines and their settlement times;
- same-day eligibility: effective date on or before the banking day of receipt (or none), not IAT, and under the per-entry limit in force that day ($1 million from March 18, 2022; $10 million from September 17, 2027);
- the effective-date window (credits one or two banking days ahead, debits one), raising `NotAccepted` past it, as the Reserve Banks return such items;
- effective dates on non-banking days, which roll forward;
- files received while FedACH is not processing, which wait for it to resume.

`FEDACH.latest_receipt(item, settle_by)` runs the question backwards. Both directions are Hypothesis-tested against each other: the answer settles in time, and one microsecond later does not.

## Rails modeled

| rail | what | source |
|---|---|---|
| FedACH | six deadlines (10:30, 2:45, 4:45 p.m. same-day; 8:00 p.m. Sun-Thu, 10:45 p.m., 2:15 a.m.), settlement 1:00/5:00/6:00 p.m. same day or 8:30 a.m. later; banking day of receipt 3:00 a.m. to 2:59 a.m.; effective-date windows; holiday processing gaps | FedACH Processing Schedule (eff. Sept 12, 2022); OC 4 Appendix B (Jan 5, 2026); FedACH Holiday Schedule |
| Same Day ACH limit | $1M per entry from Mar 18, 2022; $10M from Sept 17, 2027; IAT ineligible | Nacha public pages |
| Fedwire Funds | business day 9:00 p.m. ET prior calendar day to 7:00 p.m. ET; cutoffs 5:00 (special accounts, tax), 6:45 (customer), 7:00 (bank), 7:15 p.m. (some non-value); inclusive of the minute | Fedwire Funds Service and NSS Operating Hours; OC 6 (Jan 5, 2026) |
| NSS | submission opens 7:15 p.m. prior day (5:30 p.m. after a holiday or weekend day); processing opens 9:00 p.m.; both close 6:30 p.m. ET | same page |
| FedNow | 24x7x365; cycle date rolls about 7:01 p.m. ET daily, extends with Fedwire | FedNow Service Operating Hours; Operating Procedures section 6; readiness guide |

`FedwireFunds.expanded()` models the Board's October 9, 2025 announcement of Sunday and weekday-holiday operation "in 2028 or 2029" without asserting a start date.

## What is checked against what

- The Reserve Bank holiday table on FRBservices.org for 2026 to 2030, every date and every Saturday/Sunday marker.
- The OC 4 section 4.1 rules for every year 2000 to 2099.
- The 2026 FedACH holiday processing table, all eleven rows: the derived rule reproduces every "processing ends" and "processing resumes" time to the minute.
- The FedNow readiness guide's rollover example (7:00:55 p.m. received, 7:01:00 p.m. settled, next cycle date).
- The Fedwire operating-hours page's examples: Sunday 9:00 p.m. opening for Monday, inclusive-minute cutoffs.
- Hypothesis properties: `add`/`sub` against a day-by-day walk on random calendars (random weekmasks, closures and openings); round trips (`sub(add(d, n), n)` is the last business day on or before `d`); composition (`add(add(d, m), n) == add(d, m + n)`); later receipt never settles earlier on any rail; the caller's timezone never changes an answer; every settlement lands on a banking day at a scheduled time; `latest_receipt` is tight; DST gap and fold resolution is the first instant at or after the wall time in nine zones including Lord Howe's half-hour shift.
- No default deadline falls in a DST gap or fold in any year from 2026 to 2035.

## Not covered

- Your bank's cutoffs. ODFIs and correspondents set earlier ones; pass an earlier `received_at` or a `FedACH(windows=...)` with your own deadlines.
- Paper returns and FedLine Web returns, which have their own rows in the schedule.
- Nacha rules beyond the public pages cited: return-reason timeframes, warehousing by ODFIs, SEC-code-specific dollar limits. The Nacha Operating Rules are licensed; mark items `same_day_eligible=False` when a rule you know about applies.
- Unscheduled closures. Add them with `FEDERAL_RESERVE.with_closures(...)`.
- Fedwire Securities, check clearing, and RTP (a private network with its own published hours).
- Exchange calendars. Supply one with `from_dates` and intersect.

[docs/architecture.md](docs/architecture.md) has the design and every reading of ambiguous text; [docs/benchmarks.md](docs/benchmarks.md) has timings.

## Sources

Retrieved November 15, 2026:

- Federal Reserve Financial Services, [Holiday Schedules](https://www.frbservices.org/about/holiday-schedules) (Reserve Bank holidays 2026 to 2030; FedACH holiday processing 2026).
- [FedACH Processing Schedule](https://www.frbservices.org/resources/resource-centers/same-day-ach/fedach-processing-schedule.html), effective September 12, 2022.
- [Operating Circular 4](https://www.frbservices.org/resources/rules-regulations/operating-circulars.html), Automated Clearing House Items, effective January 5, 2026, Appendix B.
- [Fedwire Funds Service and National Settlement Service Operating Hours](https://www.frbservices.org/resources/financial-services/wires/fedwire-funds-service-national-settlement-service-operating-hours/), and Operating Circular 6, effective January 5, 2026, section 10.
- [Fedwire Funds Service and NSS Resource Center](https://www.frbservices.org/resources/financial-services/wires/fedwire-funds-service-national-settlement-service-resource-center/) (October 9, 2025 expansion announcement).
- [FedNow Service Operating Hours](https://www.frbservices.org/resources/financial-services/fednow-service-resources/fednow-service-operating-hours/), FedNow Service Operating Procedures (section 6, cycle-day rollover), and the FedNow readiness guide on reporting and reconcilement.
- Nacha, [Same Day ACH](https://www.nacha.org/content/same-day-ach) and [Increasing the Same Day ACH Dollar Limit to $10 Million](https://www.nacha.org/rules/increasing-same-day-ach-dollar-limit-10-million-0).
- 12 CFR part 210 (Regulation J), subpart B, on the [eCFR](https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-210).

## Development

```sh
python -m pip install -e '.[dev]'
make check   # ruff, content lint, strict mypy, pytest with Hypothesis
make bench   # see docs/benchmarks.md
```

## License

MIT. See [LICENSE](LICENSE).
