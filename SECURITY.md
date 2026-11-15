# Security policy

## Reporting a problem

Please report security problems privately through GitHub's private vulnerability reporting: open the repository's **Security** tab and choose **Report a vulnerability**.

This package computes dates and times from schedules; it holds no secrets and opens no network connections. Most problems worth reporting are correctness bugs, and for those a public issue is fine. Use the private channel if you think a bug could make a system built on this package release funds, or tell a customer funds are available, before the rail has settled them, in a way an outsider could trigger with crafted input.

Include the inputs (made-up data only), the output, what you expected and the schedule or circular that says so. You should get an acknowledgement within five working days. Fixes land on `main` with a regression test and a CHANGELOG entry that credits you unless you ask not to be named.

## Supported versions

This is a 0.x project. Only the latest commit on `main` gets fixes.

## In scope

- A settlement time earlier than the public schedule allows.
- A business day that the Reserve Banks treat as a holiday, or the reverse.
- An answer that depends on the caller's timezone.
- Inputs that make a computation loop or use time or memory out of proportion to the span asked about.

## Out of scope

- Readings documented in `docs/architecture.md`. Disagreements with those are welcome as issues.
- Bank-specific cutoffs, which the package does not model.
- Schedule changes the Reserve Banks have announced but the package has not picked up yet; please open an issue with the link.
