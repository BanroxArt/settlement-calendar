# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [semantic versioning](https://semver.org/) once it reaches 1.0.

## [Unreleased]

## [0.1.0] - 2026-11-15

### Added

- Reserve Bank holidays (`federal_reserve_holidays`, `Holiday`) with Sunday-to-Monday observance and unmoved Saturday holidays, Juneteenth from 2022.
- `BusinessCalendar`: weekmask plus per-year closures and openings, one-off extras, `add`/`sub`/`count` by week jumps, roll conventions, `&` and `|` composition, `from_dates`.
- `tz`: aware-only inputs, UTC comparisons, explicit DST gap and fold resolution.
- FedACH: the September 12, 2022 processing schedule, banking day of receipt, holiday processing gaps derived by rule and checked against the published 2026 table, same-day eligibility with the dated per-entry limits, effective-date windows, `settle`, `latest_receipt`, `windows_on`.
- Fedwire Funds: business day from 9:00 p.m. ET the prior calendar day, per-category cutoffs inclusive of the minute, extensions, the announced Sunday-to-Friday design as an option. National Settlement Service windows.
- FedNow cycle date with rollover extensions and an optional ceiling.
- `tplus`, `tminus`, `quote`, and the `settlecal` command line (`holidays`, `add`, `windows`, `quote`, `tplus`, `ach`).
- Tests against the FRBservices.org holiday table 2026 to 2030 and the 2026 FedACH holiday table, and Hypothesis properties for calendar arithmetic, settlement monotonicity, timezone independence and DST resolution.
- `docs/architecture.md`, `docs/benchmarks.md`, `SKILL.md`, `CITATION.cff`, `llms.txt`.
