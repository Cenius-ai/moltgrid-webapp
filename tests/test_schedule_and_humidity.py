"""Tests for MoltGrid feeding, schedule, humidity, JSON output and TTY colour."""

import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from .test_cli import clean_env, cli, days_ago

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(ROOT))
import moltdgrid  # noqa: E402


@pytest.fixture
def store(tmp_path: Path) -> Path:
    return tmp_path / "store.json"


@pytest.fixture
def one_snake(store: Path) -> Path:
    result = cli(store, "snake", "add", "--name", "Nagini")
    assert result.returncode == 0, result.stderr
    return store


# --------------------------------------------------------------------------- #
# F7 - feed logging
# --------------------------------------------------------------------------- #


def test_feed_log_accepted(one_snake: Path) -> None:
    result = cli(one_snake, "feed", "log", "--prey", "small rat", "--size", "M")
    assert result.returncode == 0
    assert result.stdout.strip() == (
        f"Logged feed for Nagini: small rat (M) accepted {date.today().isoformat()}"
    )
    payload = json.loads(one_snake.read_text(encoding="utf-8"))
    assert payload["feeds"][0]["refused"] is False
    assert payload["feeds"][0]["size"] == "M"


def test_feed_log_refused(one_snake: Path) -> None:
    result = cli(one_snake, "feed", "log", "--prey", "small rat", "--refused")
    assert result.returncode == 0
    assert result.stdout.strip() == (
        f"small rat refused on {date.today().isoformat()} - schedule unchanged"
    )
    payload = json.loads(one_snake.read_text(encoding="utf-8"))
    assert payload["feeds"][0]["refused"] is True


def test_feeds_appear_as_calendar_markers(one_snake: Path) -> None:
    cli(one_snake, "feed", "log", "--prey", "small rat")
    cli(one_snake, "feed", "log", "--prey", "small rat", "--refused")
    result = cli(one_snake, "calendar")
    assert f"{date.today().day:>2} FX" in result.stdout


def test_feed_log_requires_prey(one_snake: Path) -> None:
    result = cli(one_snake, "feed", "log")
    assert result.returncode == 1
    assert "--prey is required" in result.stderr


def test_feed_size_is_validated(one_snake: Path) -> None:
    result = cli(one_snake, "feed", "log", "--prey", "rat", "--size", "XL")
    assert result.returncode == 1
    assert "--size" in result.stderr


# --------------------------------------------------------------------------- #
# F5 - feeding schedule grid and interval
# --------------------------------------------------------------------------- #


def test_schedule_grid_counts_down_to_the_next_feed(one_snake: Path) -> None:
    cli(one_snake, "feed", "log", "--prey", "small rat", "--date", days_ago(10))
    due = (date.today() + timedelta(days=4)).isoformat()
    result = cli(one_snake, "schedule", "grid")
    assert result.returncode == 0
    assert (
        f"Nagini - interval 14 days - last fed 10 days ago - next feed due {due} (in 4 days)"
        in result.stdout
    )
    assert due in result.stdout


def test_schedule_grid_marks_an_overdue_snake(one_snake: Path) -> None:
    cli(one_snake, "feed", "log", "--prey", "small rat", "--date", days_ago(17))
    result = cli(one_snake, "schedule", "grid")
    header = result.stdout.splitlines()[0]
    assert "last fed 17 days ago" in header
    assert "OVERDUE by 3 days" in header
    assert header.index("OVERDUE by 3 days") < header.index("next feed due")


def test_schedule_grid_marks_a_feed_due_today(one_snake: Path) -> None:
    cli(one_snake, "feed", "log", "--prey", "small rat", "--date", days_ago(14))
    header = cli(one_snake, "schedule", "grid").stdout.splitlines()[0]
    assert "DUE today" in header
    assert header.startswith("Nagini - interval 14 days - last fed 14 days ago")


def test_schedule_grid_without_accepted_feeds(one_snake: Path) -> None:
    cli(one_snake, "feed", "log", "--prey", "small rat", "--refused")
    result = cli(one_snake, "schedule", "grid")
    assert result.returncode == 0
    assert "Nagini - interval 14 days - no accepted feeds logged" in result.stdout
    assert "DUE" not in result.stdout
    assert "feed log" in result.stdout


def test_first_accepted_feed_becomes_the_baseline(one_snake: Path) -> None:
    cli(one_snake, "feed", "log", "--prey", "small rat", "--refused", "--date", days_ago(9))
    before = cli(one_snake, "schedule", "grid")
    assert "no accepted feeds logged" in before.stdout
    cli(one_snake, "feed", "log", "--prey", "small rat")
    after = cli(one_snake, "schedule", "grid")
    assert "last fed 0 days ago" in after.stdout


def test_schedule_set_writes_one_snake_only(store: Path) -> None:
    cli(store, "snake", "add", "--name", "Nagini")
    cli(store, "snake", "add", "--name", "Kaa")
    result = cli(store, "schedule", "set", "--snake", "s2", "--interval", "21")
    assert result.returncode == 0
    assert result.stdout.strip() == "Feeding interval for Kaa set to 21 days"
    assert "interval 21 days" in cli(store, "snake", "list").stdout or "21" in cli(
        store, "snake", "list"
    ).stdout
    assert "interval 14 days" in cli(store, "schedule", "grid", "--snake", "s1").stdout


@pytest.mark.parametrize("value", ["0", "121", "-3"])
def test_schedule_set_validates_the_interval(store: Path, value: str) -> None:
    cli(store, "snake", "add", "--name", "Nagini")
    result = cli(store, "schedule", "set", "--interval", value)
    assert result.returncode == 1
    assert "--interval must be between 1 and 120" in result.stderr


def test_schedule_grid_json_contract(one_snake: Path) -> None:
    cli(one_snake, "feed", "log", "--prey", "small rat", "--date", days_ago(10))
    result = cli(one_snake, "schedule", "grid", "--json")
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["snake_id"] == "s1"
    assert payload["interval_days"] == 14
    assert payload["status"] == "UPCOMING"
    assert payload["next_due"] == (date.today() + timedelta(days=4)).isoformat()
    assert payload["days_until_due"] == 4
    assert len(payload["upcoming"]) == 6


# --------------------------------------------------------------------------- #
# F6 / F10 - humidity log, target and DRY report
# --------------------------------------------------------------------------- #


def test_humidity_log_requires_a_percentage(one_snake: Path) -> None:
    result = cli(one_snake, "humidity", "log")
    assert result.returncode == 1
    assert result.stderr.strip() == "error: --pct is required (0-100)"
    payload = json.loads(one_snake.read_text(encoding="utf-8"))
    assert payload["humidity_notes"] == []


@pytest.mark.parametrize("value", ["101", "-1"])
def test_humidity_log_validates_the_percentage(one_snake: Path, value: str) -> None:
    result = cli(one_snake, "humidity", "log", "--pct", value)
    assert result.returncode == 1
    assert "--pct must be between 0 and 100" in result.stderr


def test_humidity_log_and_target(one_snake: Path) -> None:
    logged = cli(one_snake, "humidity", "log", "--pct", "62", "--notes", "misted")
    assert logged.returncode == 0
    assert logged.stdout.strip() == (
        f"Recorded 62% RH for Nagini on {date.today().isoformat()}"
    )
    target = cli(one_snake, "humidity", "target", "--low", "70")
    assert target.returncode == 0
    assert target.stdout.strip() == "Humidity target for Nagini set to 70% low"
    assert "70%" in cli(one_snake, "snake", "list").stdout
    payload = json.loads(one_snake.read_text(encoding="utf-8"))
    assert payload["snakes"][0]["humidity_low"] == 70


def test_humidity_target_is_validated(one_snake: Path) -> None:
    missing = cli(one_snake, "humidity", "target")
    assert missing.returncode == 1
    assert "--low is required (0-100)" in missing.stderr
    out_of_range = cli(one_snake, "humidity", "target", "--low", "140")
    assert out_of_range.returncode == 1
    assert "--low must be between 0 and 100" in out_of_range.stderr


def test_humidity_report_ok(one_snake: Path) -> None:
    for pct, offset in ((50, 6), (60, 3), (70, 0)):
        cli(one_snake, "humidity", "log", "--pct", str(pct), "--date", days_ago(offset))
    result = cli(one_snake, "humidity", "report")
    assert result.returncode == 0
    assert "Latest: 70%" in result.stdout
    assert "7-day mean: 60%" in result.stdout
    assert "Min: 50% / Max: 70%" in result.stdout
    assert "OK: mean is at or above the 60% target" in result.stdout


def test_humidity_report_dry(one_snake: Path) -> None:
    for pct, offset in ((50, 4), (54, 1)):
        cli(one_snake, "humidity", "log", "--pct", str(pct), "--date", days_ago(offset))
    result = cli(one_snake, "humidity", "report")
    assert result.returncode == 0
    assert "7-day mean: 52%" in result.stdout
    assert "DRY: 7-day mean 52% is below the 60% target - mist and re-check" in result.stdout


def test_humidity_report_empty_state(one_snake: Path) -> None:
    result = cli(one_snake, "humidity", "report")
    assert result.returncode == 0
    assert (
        "No humidity readings yet. Log one with: moltdgrid humidity log --pct 65"
        in result.stdout
    )


def test_humidity_report_ignores_readings_outside_the_window(one_snake: Path) -> None:
    cli(one_snake, "humidity", "log", "--pct", "55", "--date", days_ago(30))
    result = cli(one_snake, "humidity", "report")
    assert result.returncode == 0
    assert f"Latest: 55% on {days_ago(30)}" in result.stdout
    assert "No readings in the last 7 days" in result.stdout
    assert "7-day mean" not in result.stdout


def test_humidity_report_json_contract(one_snake: Path) -> None:
    for pct, offset in ((50, 6), (70, 0)):
        cli(one_snake, "humidity", "log", "--pct", str(pct), "--date", days_ago(offset))
    result = cli(one_snake, "humidity", "report", "--json")
    payload = json.loads(result.stdout)
    assert {"latest", "mean", "min", "max", "target_low", "verdict"} <= set(payload)
    assert payload["latest"]["pct"] == 70
    assert payload["mean"] == 60
    assert payload["min"] == 50
    assert payload["max"] == 70
    assert payload["target_low"] == 60
    assert payload["verdict"] == "OK"


# --------------------------------------------------------------------------- #
# F10 - JSON output for the remaining commands
# --------------------------------------------------------------------------- #


def test_snake_list_json(one_snake: Path) -> None:
    payload = json.loads(cli(one_snake, "snake", "list", "--json").stdout)
    assert isinstance(payload, list) and len(payload) == 1
    assert payload[0]["name"] == "Nagini"
    assert payload[0]["interval_days"] == 14


def test_shed_list_json(one_snake: Path) -> None:
    cli(one_snake, "shed", "start", "--date", days_ago(9), "--notes", "blue phase")
    payload = json.loads(cli(one_snake, "shed", "list", "--json").stdout)
    assert isinstance(payload, list) and len(payload) == 1
    assert set(payload[0]) == {"id", "snake_id", "started_on", "completed_on", "notes"}
    assert payload[0]["notes"] == "blue phase"
    assert payload[0]["completed_on"] is None


# --------------------------------------------------------------------------- #
# F11 - TTY-only colour
# --------------------------------------------------------------------------- #


def test_no_ansi_escape_codes_when_output_is_redirected(one_snake: Path) -> None:
    cli(one_snake, "humidity", "log", "--pct", "40")
    cli(one_snake, "feed", "log", "--prey", "small rat", "--date", days_ago(30))
    report = cli(one_snake, "humidity", "report")
    grid = cli(one_snake, "schedule", "grid")
    assert "\x1b[" not in report.stdout
    assert "\x1b[" not in grid.stdout
    assert "DRY" in report.stdout
    assert "OVERDUE" in grid.stdout


def test_markers_are_coloured_on_a_tty(one_snake: Path, monkeypatch, capsys) -> None:
    cli(one_snake, "humidity", "log", "--pct", "40")
    monkeypatch.setattr(moltdgrid, "use_colour", lambda stream: True)
    code = moltdgrid.main(["--store", str(one_snake), "humidity", "report"])
    captured = capsys.readouterr()
    assert code == 0
    assert "\x1b[" in captured.out
    assert "DRY" in captured.out


def test_colour_is_disabled_by_no_color(monkeypatch) -> None:
    class FakeTty:
        def isatty(self) -> bool:
            return True

    assert moltdgrid.use_colour(FakeTty()) is True
    monkeypatch.setenv("NO_COLOR", "1")
    assert moltdgrid.use_colour(FakeTty()) is False


def test_colour_is_disabled_for_a_pipe(monkeypatch) -> None:
    class FakePipe:
        def isatty(self) -> bool:
            return False

    monkeypatch.delenv("NO_COLOR", raising=False)
    assert moltdgrid.use_colour(FakePipe()) is False


# --------------------------------------------------------------------------- #
# F13 - reproducible demo
# --------------------------------------------------------------------------- #


def test_demo_script_runs_end_to_end() -> None:
    result = subprocess.run(
        ["sh", str(ROOT / "demo.sh")],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=str(ROOT),
        env=clean_env(),
    )
    assert result.returncode == 0, result.stderr
    for expected in (
        "Added snake s1: Nagini (Ball Python)",
        "Predicted next shed:",
        "next feed due",
        "humidity report",
        "sheds",
    ):
        assert expected in result.stdout, expected
