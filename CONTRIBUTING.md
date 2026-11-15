# Contributing

Bug reports and patches are welcome. For something larger (another rail, paper returns, a new schedule version) open an issue first so we can agree on the shape before you write it.

## Setup

```sh
python -m venv .venv && . .venv/bin/activate
python -m pip install -e '.[dev]'
make check
```

`make check` runs ruff (lint and format), the content lint in `scripts/check.py`, mypy in strict mode over `src/`, and pytest including the Hypothesis property tests. CI runs the same steps on Python 3.11 to 3.13.

## When a schedule changes

The Reserve Banks change operating hours, deadlines and holiday tables with notice. When one changes:

- Cite the page or circular and its effective date in the code, the test and the commit message.
- Keep the old schedule reachable. Schedules are data (`FEDACH_WINDOWS`, `FEDWIRE_CUTOFFS`, `SAME_DAY_LIMITS`); add the new one with its effective date rather than editing the old one in place.
- When FRBservices.org publishes a new FedACH holiday table, transcribe it into a test like the 2026 one. If the derived rule disagrees with a published row, the published row wins: load it through `published_closures` and document the difference in `docs/architecture.md`.
- Expected values in tests come from the published text, not from running the code.

## Calendar arithmetic

- `add`, `sub` and `count` must keep matching the day-by-day walk on random calendars. Do not loosen the property tests to make a faster version pass; if a property fails, add the input Hypothesis prints as a plain regression test.
- Compare instants in UTC. Never compare two `America/New_York` datetimes directly (see `docs/architecture.md` on PEP 495).
- Run `make bench` before and after a change to a hot path and put both numbers in the pull request.

## Things we will not merge

- Real payment data, real names, account or routing numbers, even redacted. Use made-up data.
- Text copied from the Nacha Operating Rules, which are licensed. Cite Nacha's public pages.
- Wording that presents the package as legal advice or as a statement of any bank's obligations.
- Runtime dependencies in the core package (`tzdata` on Windows is the exception, because the standard library needs it there).

## Commit messages

Short imperative subject in lower case (`fedach: stop the friday session at 11:30 p.m. before a saturday holiday`), a blank line, then why. Sign-off is not required.

## Conduct

Everyone taking part in issues, pull requests and reviews is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md) (Contributor Covenant 2.1). Reports go to opensource@banrox.com and are read by the maintainers only.
