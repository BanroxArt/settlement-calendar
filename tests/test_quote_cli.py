from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from settlecal import et, quote
from settlecal.__main__ import main

D, T = dt.date, dt.time
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_quote_orders_by_settlement() -> None:
    rows = quote(et(D(2026, 11, 25), T(16, 50)), "25000")
    names = [r.name for r in rows]
    assert names[0] == "FedNow"
    assert names[1] == "Fedwire Funds, customer transfer"
    settles = [r.settlement.settles_at for r in rows if r.settlement]
    assert settles == sorted(settles)


def test_quote_reports_refusals() -> None:
    rows = quote(et(D(2026, 11, 17), T(9, 0)), "80", effective_date=D(2026, 11, 25))
    refused = [r for r in rows if r.settlement is None]
    assert len(refused) == 2 and all("window" in (r.refused or "") for r in refused)


def test_cli_holidays(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["holidays", "2027"]) == 0
    out = capsys.readouterr().out
    assert "2027-07-05  Mon  Independence Day  (falls on Sunday 2027-07-04" in out
    assert "2027-12-25  Sat  Christmas Day  (Saturday" in out


def test_cli_add(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["add", "2026-12-23", "3"]) == 0
    assert capsys.readouterr().out.strip() == "2026-12-29"


def test_cli_windows(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["windows", "2026-11-25", "--zone", "America/Los_Angeles"]) == 0
    out = capsys.readouterr().out
    assert "deadline 2026-11-25T07:30:00-08:00" in out
    assert "otherwise 2026-11-27" in out


def test_cli_quote(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["quote", "--at", "2026-11-25T13:50-08:00", "--amount", "25000"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert {r["option"] for r in rows} >= {"FedNow", "FedACH, not same day"}


def test_cli_quote_needs_offset() -> None:
    with pytest.raises(SystemExit):
        main(["quote", "--at", "2026-11-25T13:50", "--amount", "1"])


def test_cli_tplus(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["tplus", "--at", "2026-11-25T16:30-05:00", "1", "--cutoff", "16:00"]) == 0
    assert json.loads(capsys.readouterr().out)["settlement_date"] == "2026-11-30"


@pytest.mark.parametrize("name", sorted(p.name for p in EXAMPLES.glob("*.json")))
def test_cli_examples(name: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["ach", str(EXAMPLES / name)]) == 0
    rows = json.loads(capsys.readouterr().out)
    expected = json.loads((EXAMPLES / name).read_text())["expect"]
    got = [r.get("settles_at") or "refused" for r in rows]
    assert got == expected
