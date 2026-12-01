"""End-to-end tests for the MoltGrid store, registry, shed cycle and calendar."""

import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "moltdgrid.py"


def days_ago(count: int) -> str:
    return (date.today() - timedelta(days=count)).isoformat()


def clean_env(**overrides: str) -> dict[str, str]:
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"MOLTGRID_STORE", "NO_COLOR"}
    }
    environment.update(overrides)
    return environment


def cli(store: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--store", str(store), *args],
        capture_output=True,
        text=True,
        timeout=60,
        env=clean_env(**(env or {})),
    )


@pytest.fixture
def store(tmp_path: Path) -> Path:
    return tmp_path / "store.json"


@pytest.fixture
def one_snake(store: Path) -> Path:
    result = cli(
        store,
        "snake",
        "add",
        "--name",
        "Nagini",
        "--species",
        "Ball Python",
        "--humidity-low",
        "60",
    )
    assert result.returncode == 0, result.stderr
    return store


# --------------------------------------------------------------------------- #
# F9 - JSON store
# --------------------------------------------------------------------------- #


def test_read_creates_an_empty_store(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "store.json"
    result = cli(path, "snake", "list")
    assert result.returncode == 0
    assert "No snakes yet. Add one with: moltdgrid snake add --name <name>" in result.stdout
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["snakes"] == []
    assert payload["sheds"] == []
    assert payload["feeds"] == []
    assert payload["humidity_notes"] == []


def test_save_is_atomic_and_leaves_no_temporary_files(one_snake: Path) -> None:
    cli(one_snake, "shed", "start")
    leftovers = sorted(item.name for item in one_snake.parent.iterdir() if item.name != one_snake.name)
    assert leftovers == []
    payload = json.loads(one_snake.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1


def test_corrupt_store_is_reported_and_never_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    path.write_text("{not json", encoding="utf-8")
    result = cli(path, "snake", "list")
    assert result.returncode == 1
    assert result.stdout == ""
    assert "is not valid JSON - move it aside and retry" in result.stderr
    assert path.read_text(encoding="utf-8") == "{not json"


def test_store_records_survive_between_runs(one_snake: Path) -> None:
    cli(one_snake, "shed", "start", "--date", days_ago(4))
    first = cli(one_snake, "shed", "list")
    second = cli(one_snake, "shed", "list")
    assert first.stdout == second.stdout
    assert days_ago(4) in first.stdout


def test_store_path_can_come_from_the_environment(tmp_path: Path) -> None:
    path = tmp_path / "env-store.json"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "snake", "add", "--name", "EnvSnake"],
        capture_output=True,
        text=True,
        timeout=60,
        env=clean_env(MOLTGRID_STORE=str(path)),
    )
    assert result.returncode == 0
    assert json.loads(path.read_text(encoding="utf-8"))["snakes"][0]["name"] == "EnvSnake"


def test_default_store_lives_under_home(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "snake", "list"],
        capture_output=True,
        text=True,
        timeout=60,
        env=clean_env(HOME=str(tmp_path)),
    )
    assert result.returncode == 0
    assert (tmp_path / ".moltdgrid" / "store.json").exists()


def test_store_flag_is_accepted_after_the_command(store: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "snake", "list", "--store", str(store)],
        capture_output=True,
        text=True,
        timeout=60,
        env=clean_env(),
    )
    assert result.returncode == 0
    assert "No snakes yet" in result.stdout


# --------------------------------------------------------------------------- #
# F8 - help and the uniform exit-code contract
# --------------------------------------------------------------------------- #


def test_help_lists_every_command() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"],
        capture_output=True,
        text=True,
        timeout=60,
        env=clean_env(),
    )
    assert result.returncode == 0
    for command in ("snake", "shed", "calendar", "feed", "schedule", "humidity"):
        assert command in result.stdout


def test_every_subcommand_has_help() -> None:
    for noun in ("snake", "shed", "feed", "schedule", "humidity", "calendar"):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), noun, "--help"],
            capture_output=True,
            text=True,
            timeout=60,
            env=clean_env(),
        )
        assert result.returncode == 0, noun
        assert "usage: moltdgrid" in result.stdout


def test_no_arguments_prints_usage_and_error() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=60,
        env=clean_env(),
    )
    assert result.returncode == 1
    lines = result.stderr.splitlines()
    assert lines[0].startswith("usage: moltdgrid")
    assert any(line == "error: a subcommand is required" for line in lines)


def test_unknown_command_is_one_error_line_with_exit_1() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "bogus"],
        capture_output=True,
        text=True,
        timeout=60,
        env=clean_env(),
    )
    assert result.returncode == 1
    assert result.stderr.strip() == "error: unknown command bogus (try: moltdgrid --help)"


@pytest.mark.parametrize(
    "args",
    [
        ("bogus",),
        ("snake",),
        ("snake", "add"),
        ("snake", "add", "--name", "Dup", "--interval-days", "0"),
        ("humidity", "log", "--pct", "101"),
        ("feed", "log", "--prey", "rat", "--size", "XL"),
        ("calendar", "--month", "nope"),
        ("shed", "list", "--limit", "zero"),
    ],
)
def test_failures_exit_1_with_exactly_one_error_line(store: Path, args: tuple[str, ...]) -> None:
    result = cli(store, *args)
    assert result.returncode == 1
    error_lines = [line for line in result.stderr.splitlines() if line.startswith("error:")]
    assert len(error_lines) == 1
    assert "Traceback" not in result.stderr


# --------------------------------------------------------------------------- #
# F1 - snake registry and default-snake resolution
# --------------------------------------------------------------------------- #


def test_snake_add_and_list(store: Path) -> None:
    added = cli(
        store,
        "snake",
        "add",
        "--name",
        "Nagini",
        "--species",
        "Ball Python",
        "--humidity-low",
        "70",
    )
    assert added.returncode == 0
    assert added.stdout.strip() == "Added snake s1: Nagini (Ball Python)"

    listed = cli(store, "snake", "list")
    assert listed.returncode == 0
    assert "Nagini" in listed.stdout
    assert "Ball Python" in listed.stdout
    assert "14" in listed.stdout
    assert "70%" in listed.stdout
    assert "1 snake" in listed.stdout


def test_snake_add_without_species(store: Path) -> None:
    added = cli(store, "snake", "add", "--name", "Kaa")
    assert added.returncode == 0
    assert added.stdout.strip() == "Added snake s1: Kaa"


def test_snake_ids_are_assigned_in_creation_order(store: Path) -> None:
    cli(store, "snake", "add", "--name", "Nagini")
    cli(store, "snake", "add", "--name", "Kaa")
    payload = json.loads(store.read_text(encoding="utf-8"))
    assert [snake["id"] for snake in payload["snakes"]] == ["s1", "s2"]


def test_duplicate_snake_name_is_rejected(one_snake: Path) -> None:
    result = cli(one_snake, "snake", "add", "--name", "nagini")
    assert result.returncode == 1
    assert "already exists (s1)" in result.stderr


@pytest.mark.parametrize(
    "args, message",
    [
        (("--interval-days", "0"), "--interval-days must be between 1 and 120"),
        (("--interval-days", "121"), "--interval-days must be between 1 and 120"),
        (("--humidity-low", "-1"), "--humidity-low must be between 0 and 100"),
        (("--humidity-low", "101"), "--humidity-low must be between 0 and 100"),
    ],
)
def test_snake_field_validation(store: Path, args: tuple[str, str], message: str) -> None:
    result = cli(store, "snake", "add", "--name", "Nagini", *args)
    assert result.returncode == 1
    assert message in result.stderr


def test_more_than_one_snake_requires_the_flag(store: Path) -> None:
    cli(store, "snake", "add", "--name", "Nagini")
    cli(store, "snake", "add", "--name", "Kaa")
    for args in (
        ("shed", "start"),
        ("shed", "done"),
        ("shed", "list"),
        ("calendar",),
        ("schedule", "grid"),
        ("humidity", "report"),
        ("feed", "log", "--prey", "rat"),
    ):
        result = cli(store, *args)
        assert result.returncode == 1, args
        assert (
            "error: --snake is required when more than one snake exists (see moltdgrid snake list)"
            in result.stderr
        ), args


def test_a_lone_snake_is_selected_automatically(one_snake: Path) -> None:
    result = cli(one_snake, "shed", "start", "--date", days_ago(3))
    assert result.returncode == 0
    assert "for Nagini" in result.stdout


def test_snake_flag_accepts_a_name(store: Path) -> None:
    cli(store, "snake", "add", "--name", "Nagini")
    cli(store, "snake", "add", "--name", "Kaa")
    result = cli(store, "schedule", "grid", "--snake", "kaa")
    assert result.returncode == 0
    assert "Kaa - interval" in result.stdout


def test_unknown_snake_is_rejected(one_snake: Path) -> None:
    result = cli(one_snake, "shed", "list", "--snake", "s9")
    assert result.returncode == 1
    assert "unknown snake 's9'" in result.stderr


# --------------------------------------------------------------------------- #
# F2 - shed start and completion
# --------------------------------------------------------------------------- #


def test_shed_start_then_done(one_snake: Path) -> None:
    started = cli(one_snake, "shed", "start", "--date", days_ago(6), "--notes", "cloudy eyes")
    assert started.returncode == 0
    assert started.stdout.strip() == f"Shed started {days_ago(6)} for Nagini (open)"

    done = cli(one_snake, "shed", "done", "--date", days_ago(1))
    assert done.returncode == 0
    assert done.stdout.strip() == f"Shed completed {days_ago(1)} (5 days)"

    payload = json.loads(one_snake.read_text(encoding="utf-8"))
    assert payload["sheds"][0]["completed_on"] == days_ago(1)
    assert payload["sheds"][0]["notes"] == "cloudy eyes"


def test_second_open_shed_is_rejected(one_snake: Path) -> None:
    cli(one_snake, "shed", "start", "--date", days_ago(3))
    result = cli(one_snake, "shed", "start")
    assert result.returncode == 1
    assert result.stderr.strip() == (
        f"error: Nagini already has an open shed since {days_ago(3)}"
    )


def test_shed_done_without_an_open_shed(one_snake: Path) -> None:
    result = cli(one_snake, "shed", "done")
    assert result.returncode == 1
    assert result.stderr.strip() == (
        "error: no open shed for Nagini - start one with: moltdgrid shed start --snake s1"
    )


def test_completion_before_the_start_is_rejected(one_snake: Path) -> None:
    cli(one_snake, "shed", "start", "--date", days_ago(2))
    result = cli(one_snake, "shed", "done", "--date", days_ago(5))
    assert result.returncode == 1
    assert "is before the shed started on" in result.stderr
    payload = json.loads(one_snake.read_text(encoding="utf-8"))
    assert payload["sheds"][0]["completed_on"] is None


def test_future_dates_are_rejected(one_snake: Path) -> None:
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert cli(one_snake, "shed", "start", "--date", tomorrow).returncode == 1
    assert cli(one_snake, "feed", "log", "--prey", "rat", "--date", tomorrow).returncode == 1
    humidity = cli(one_snake, "humidity", "log", "--pct", "50", "--date", tomorrow)
    assert humidity.returncode == 1
    assert "--date cannot be in the future" in humidity.stderr


def test_malformed_date_is_rejected(one_snake: Path) -> None:
    result = cli(one_snake, "shed", "start", "--date", "01-06-2024")
    assert result.returncode == 1
    assert "--date must be YYYY-MM-DD" in result.stderr


def test_done_only_closes_the_selected_snakes_shed(store: Path) -> None:
    cli(store, "snake", "add", "--name", "Nagini")
    cli(store, "snake", "add", "--name", "Kaa")
    cli(store, "shed", "start", "--snake", "s1", "--date", days_ago(8))
    cli(store, "shed", "start", "--snake", "s2", "--date", days_ago(6))
    result = cli(store, "shed", "done", "--snake", "s2", "--date", days_ago(1))
    assert result.returncode == 0
    payload = json.loads(store.read_text(encoding="utf-8"))
    by_id = {shed["snake_id"]: shed for shed in payload["sheds"]}
    assert by_id["s1"]["completed_on"] is None
    assert by_id["s2"]["completed_on"] == days_ago(1)


# --------------------------------------------------------------------------- #
# F4 - shed history list
# --------------------------------------------------------------------------- #


def test_shed_list_orders_by_date_then_id_descending(one_snake: Path) -> None:
    cli(one_snake, "shed", "start", "--date", days_ago(20), "--notes", "first")
    cli(one_snake, "shed", "done", "--date", days_ago(18))
    cli(one_snake, "shed", "start", "--date", days_ago(10), "--notes", "second")
    cli(one_snake, "shed", "done", "--date", days_ago(8))
    cli(one_snake, "shed", "start", "--date", days_ago(10), "--notes", "tie")

    result = cli(one_snake, "shed", "list")
    assert result.returncode == 0
    same_day_rows = [line for line in result.stdout.splitlines() if line.startswith(days_ago(10))]
    assert len(same_day_rows) == 2
    assert "tie" in same_day_rows[0]
    assert "second" in same_day_rows[1]
    assert result.stdout.index(days_ago(10)) < result.stdout.index(days_ago(20))
    assert "3 sheds" in result.stdout
    assert "cloudy" not in result.stdout


def test_shed_list_shows_duration_open_state_and_notes(one_snake: Path) -> None:
    cli(one_snake, "shed", "start", "--date", days_ago(5), "--notes", "cloudy eyes")
    result = cli(one_snake, "shed", "list")
    assert "cloudy eyes" in result.stdout
    assert "open" in result.stdout
    assert " 5 " in result.stdout


def test_shed_list_limit(one_snake: Path) -> None:
    for offset in (30, 20, 10):
        cli(one_snake, "shed", "start", "--date", days_ago(offset))
        cli(one_snake, "shed", "done", "--date", days_ago(offset - 2))
    result = cli(one_snake, "shed", "list", "--limit", "2")
    assert result.returncode == 0
    assert days_ago(10) in result.stdout
    assert days_ago(20) in result.stdout
    assert days_ago(30) not in result.stdout
    assert "2 sheds shown, 3 sheds logged" in result.stdout


def test_shed_list_empty_state(one_snake: Path) -> None:
    result = cli(one_snake, "shed", "list")
    assert result.returncode == 0
    assert (
        "No sheds logged yet for Nagini. Start one with: "
        "moltdgrid shed start --snake s1" in result.stdout
    )


# --------------------------------------------------------------------------- #
# F3 - calendar and next-shed prediction
# --------------------------------------------------------------------------- #


def test_calendar_prediction_uses_the_mean_interval(one_snake: Path) -> None:
    for start, end in (("2024-01-01", "2024-01-05"), ("2024-02-01", "2024-02-05")):
        assert cli(one_snake, "shed", "start", "--date", start).returncode == 0
        assert cli(one_snake, "shed", "done", "--date", end).returncode == 0
    result = cli(one_snake, "calendar", "--month", "2024-03")
    assert result.returncode == 0
    assert "March 2024" in result.stdout
    assert "Nagini" in result.stdout
    assert "Predicted next shed: 2024-03-03 (mean interval 31 days)" in result.stdout


def test_calendar_single_shed_falls_back_to_45_days(one_snake: Path) -> None:
    cli(one_snake, "shed", "start", "--date", "2024-02-01")
    result = cli(one_snake, "calendar", "--month", "2024-02")
    assert "Predicted next shed: 2024-03-17 (default 45 days - not enough history)" in result.stdout


def test_calendar_without_sheds_still_shows_markers(one_snake: Path) -> None:
    cli(one_snake, "feed", "log", "--prey", "small rat")
    cli(one_snake, "humidity", "log", "--pct", "68")
    result = cli(one_snake, "calendar")
    assert result.returncode == 0
    expected = (date.today() + timedelta(days=45)).isoformat()
    assert f"Predicted next shed: {expected} (today + 45 days - no sheds logged)" in result.stdout
    today_cell = f"{date.today().day:>2} FH"
    assert today_cell in result.stdout
    assert "No sheds logged for Nagini yet" in result.stdout


def test_calendar_is_scoped_to_one_snake(store: Path) -> None:
    cli(store, "snake", "add", "--name", "Nagini")
    cli(store, "snake", "add", "--name", "Kaa")
    cli(store, "shed", "start", "--snake", "s1")
    cli(store, "humidity", "log", "--snake", "s2", "--pct", "55")

    day = f"{date.today().day:>2}"
    nagini = cli(store, "calendar", "--snake", "s1")
    assert "Nagini (s1)" in nagini.stdout
    assert f"{day} S" in nagini.stdout
    assert f"{day} H" not in nagini.stdout

    kaa = cli(store, "calendar", "--snake", "s2")
    assert "Kaa (s2)" in kaa.stdout
    assert f"{day} H" in kaa.stdout
    assert f"{day} S" not in kaa.stdout


def test_calendar_rejects_a_bad_month(one_snake: Path) -> None:
    for value in ("2024-13", "2024-3", "June"):
        result = cli(one_snake, "calendar", "--month", value)
        assert result.returncode == 1
        assert "--month must be YYYY-MM" in result.stderr


def test_calendar_renders_a_week_header_and_legend(one_snake: Path) -> None:
    result = cli(one_snake, "calendar", "--month", "2024-03")
    assert "Mo Tu We Th Fr Sa Su" in result.stdout
    assert "S shed start" in result.stdout
    assert "H humidity" in result.stdout
