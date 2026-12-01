#!/usr/bin/env python3
"""MoltGrid - shed cycles, feeding schedule and humidity notes for captive snakes.

MoltGrid is a single-file, standard-library-only command line tool. All state
lives in one JSON document that is rewritten atomically, so an interrupted run
can never leave a half-written store behind.

Design source of truth - the committed "Dark Precision" (OLED) direction. The
full token set and the font pair live in theme.css and are mirrored in the
DESIGN mapping below, which is what this tool actually consumes:

    background       #110a09     foreground       #f5eeed
    card             #1c1514     card-foreground  #f5eeed
    muted            #27201e     muted-foreground #a69c9a
    secondary        #27201e     on-secondary     #f5eeed
    border           #342c2a     ring             #f16935
    accent           #f16935     on-accent        #111111
    primary          #f16935     on-primary       #111111
    destructive      #c9302d     on-destructive   #ffffff
    accent (oklch)   oklch(0.68 0.18 40)

    heading  "Rajdhani"     (weights 400, 600, 700)
    body     "Chakra Petch" (weights 400, 500, 700)

MoltGrid has exactly one surface - the terminal - so the tokens reach it as
24-bit ANSI colour, and F11 keeps that colour to the DRY / DUE / OVERDUE
verdict markers, only when stdout is a TTY (see use_colour()). Piped and
redirected output therefore stays plain text. The font pair is bound by the
keeper's terminal profile; theme.css carries the same tokens and the
@import for any surface that can render them.

Run `python3 moltdgrid.py --help` for the command reference.
"""

from __future__ import annotations

import argparse
import calendar as calendar_module
import json
import os
import re
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Sequence

__version__ = "1.0.0"

PROG = "moltdgrid"
SCHEMA_VERSION = 1
DEFAULT_INTERVAL_DAYS = 14
DEFAULT_HUMIDITY_LOW = 60
DEFAULT_SHED_FALLBACK_DAYS = 45
HUMIDITY_WINDOW_DAYS = 7
MAX_LINE_WIDTH = 100
MAX_NAME_LENGTH = 40

# Committed design direction - "Dark Precision" (OLED), BRAND register.
# theme.css is the written source of truth for these tokens and for the font
# pair; this mapping is the copy the terminal surface reads. Changing a token
# here without changing theme.css (or the reverse) is a defect.
DESIGN = {
    "palette": {
        "card": "#1c1514",
        "ring": "#f16935",
        "muted": "#27201e",
        "accent": "#f16935",
        "border": "#342c2a",
        "primary": "#f16935",
        "on-accent": "#111111",
        "secondary": "#27201e",
        "background": "#110a09",
        "foreground": "#f5eeed",
        "on-primary": "#111111",
        "destructive": "#c9302d",
        "on-secondary": "#f5eeed",
        "on-destructive": "#ffffff",
        "card-foreground": "#f5eeed",
        "muted-foreground": "#a69c9a",
    },
    "accent_oklch": "oklch(0.68 0.18 40)",
    "fonts": {
        "heading": "'Rajdhani', sans-serif",
        "body": "'Chakra Petch', sans-serif",
        "import": (
            "@import url('https://fonts.googleapis.com/css2?"
            "family=Rajdhani:wght@400;600;700&"
            "family=Chakra+Petch:wght@400;500;700&display=swap');"
        ),
    },
    "motion": {"lift_ms": 200, "max_ms": 250, "easing": "ease-out"},
}


def ansi_from_hex(token: str) -> str:
    """'#f16935' -> '38;2;241;105;53', the 24-bit foreground SGR fragment."""
    value = token.lstrip("#")
    red, green, blue = (int(value[index:index + 2], 16) for index in (0, 2, 4))
    return f"38;2;{red};{green};{blue}"


# Roles -> ANSI fragments, derived from the committed tokens (never re-typed).
PALETTE = {
    "accent": ansi_from_hex(DESIGN["palette"]["accent"]),            # DUE
    "destructive": ansi_from_hex(DESIGN["palette"]["destructive"]),  # OVERDUE / DRY
}

ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ISO_MONTH = re.compile(r"^\d{4}-\d{2}$")
INVALID_CHOICE = re.compile(r"^argument (?P<argument>[^:]+): invalid choice: '(?P<value>[^']*)'")

MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


class UserError(Exception):
    """An expected, user-correctable failure: one `error:` line, exit 1."""


def today_iso() -> str:
    return date.today().isoformat()


def record_seq(record_id: str) -> int:
    """Numeric part of an id such as 'sh12' - used to break same-date ties."""
    digits = "".join(character for character in record_id if character.isdigit())
    return int(digits) if digits else 0


def plural(count: int, singular: str, plural_form: str | None = None) -> str:
    if count == 1:
        return f"{count} {singular}"
    return f"{count} {plural_form or singular + 's'}"


def days_label(count: int) -> str:
    return f"{count} day" if abs(count) == 1 else f"{count} days"


def clean_text(value: str | None) -> str | None:
    """Collapse an optional free-text flag; blank input is stored as null."""
    if value is None:
        return None
    text = " ".join(value.split())
    return text or None


def truncate(text: str, limit: int) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    if limit < 4:
        return text[:limit]
    return text[: limit - 3] + "..."


def format_number(value: float) -> str:
    rounded = round(float(value), 1)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.1f}"


def use_colour(stream: Any) -> bool:
    """Colour only for an interactive terminal - never for pipes or files."""
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError):
        return False


def paint(text: str, role: str) -> str:
    if not use_colour(sys.stdout):
        return text
    return f"\x1b[{PALETTE[role]}m{text}\x1b[0m"


def parse_flag_date(value: str | None, flag: str) -> date:
    if value is None:
        return date.today()
    text = value.strip()
    if not ISO_DATE.match(text):
        raise UserError(f"{flag} must be YYYY-MM-DD (got '{value}')")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise UserError(f"{flag} is not a real calendar date: '{value}'") from None


def ensure_not_future(value: date, flag: str) -> None:
    if value > date.today():
        raise UserError(f"{flag} cannot be in the future")


def parse_month(value: str | None) -> tuple[int, int]:
    if value is None:
        today = date.today()
        return today.year, today.month
    text = value.strip()
    if not ISO_MONTH.match(text):
        raise UserError(f"--month must be YYYY-MM (got '{value}')")
    year_text, _, month_text = text.partition("-")
    year, month = int(year_text), int(month_text)
    if not 1 <= month <= 12:
        raise UserError(f"--month must be YYYY-MM with a month from 01 to 12 (got '{value}')")
    return year, month


def month_label(year: int, month: int) -> str:
    return f"{MONTH_NAMES[month - 1]} {year}"


def render_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    caps: Sequence[int] | None = None,
    aligns: Sequence[str] | None = None,
) -> list[str]:
    column_caps = list(caps or [MAX_LINE_WIDTH] * len(headers))
    column_aligns = list(aligns or ["left"] * len(headers))
    cells = [
        [truncate(str(value), column_caps[index]) for index, value in enumerate(row)]
        for row in rows
    ]
    widths: list[int] = []
    for index, header in enumerate(headers):
        column = [row[index] for row in cells]
        widths.append(max([len(header)] + [len(cell) for cell in column]))

    def format_row(values: Sequence[str]) -> str:
        parts = [
            f"{value:<{widths[index]}}" if column_aligns[index] == "left"
            else f"{value:>{widths[index]}}"
            for index, value in enumerate(values)
        ]
        return "  ".join(parts).rstrip()

    lines = [format_row(headers), "  ".join("-" * width for width in widths)]
    lines.extend(format_row(row) for row in cells)
    return lines


@dataclass
class Snake:
    id: str
    name: str
    species: str = ""
    interval_days: int = DEFAULT_INTERVAL_DAYS
    humidity_low: int = DEFAULT_HUMIDITY_LOW
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Snake":
        return cls(
            id=str(raw["id"]),
            name=str(raw["name"]),
            species=str(raw.get("species") or ""),
            interval_days=int(raw.get("interval_days", DEFAULT_INTERVAL_DAYS)),
            humidity_low=int(raw.get("humidity_low", DEFAULT_HUMIDITY_LOW)),
            created_at=str(raw.get("created_at") or ""),
        )

    @property
    def display(self) -> str:
        return f"{self.name} ({self.species})" if self.species else self.name


@dataclass
class Shed:
    id: str
    snake_id: str
    started_on: str
    completed_on: str | None = None
    notes: str | None = None

    @property
    def is_open(self) -> bool:
        return self.completed_on is None

    def days(self, today: date) -> int:
        end = date.fromisoformat(self.completed_on) if self.completed_on else today
        return (end - date.fromisoformat(self.started_on)).days

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "snake_id": self.snake_id,
            "started_on": self.started_on,
            "completed_on": self.completed_on,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Shed":
        completed = raw.get("completed_on")
        notes = raw.get("notes")
        return cls(
            id=str(raw["id"]),
            snake_id=str(raw["snake_id"]),
            started_on=str(raw["started_on"]),
            completed_on=str(completed) if completed else None,
            notes=str(notes) if notes else None,
        )


@dataclass
class Feed:
    id: str
    snake_id: str
    fed_on: str
    prey: str
    size: str = "M"
    refused: bool = False
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Feed":
        notes = raw.get("notes")
        return cls(
            id=str(raw["id"]),
            snake_id=str(raw["snake_id"]),
            fed_on=str(raw["fed_on"]),
            prey=str(raw.get("prey") or ""),
            size=str(raw.get("size") or "M"),
            refused=bool(raw.get("refused", False)),
            notes=str(notes) if notes else None,
        )


@dataclass
class HumidityNote:
    id: str
    snake_id: str
    recorded_on: str
    pct: int
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "HumidityNote":
        notes = raw.get("notes")
        return cls(
            id=str(raw["id"]),
            snake_id=str(raw["snake_id"]),
            recorded_on=str(raw["recorded_on"]),
            pct=int(raw["pct"]),
            notes=str(notes) if notes else None,
        )


@dataclass
class Store:
    path: Path
    schema_version: int = SCHEMA_VERSION
    counters: dict[str, int] = field(
        default_factory=lambda: {"snake": 0, "shed": 0, "feed": 0, "humidity": 0}
    )
    snakes: list[Snake] = field(default_factory=list)
    sheds: list[Shed] = field(default_factory=list)
    feeds: list[Feed] = field(default_factory=list)
    humidity_notes: list[HumidityNote] = field(default_factory=list)

    def allocate(self, kind: str, prefix: str) -> str:
        """Ids come from a monotonic per-entity counter and are never reused."""
        current = int(self.counters.get(kind, 0)) + 1
        self.counters[kind] = current
        return f"{prefix}{current}"

    def find_snake(self, key: str) -> Snake | None:
        text = key.strip()
        for snake in self.snakes:
            if snake.id == text:
                return snake
        lowered = text.lower()
        for snake in self.snakes:
            if snake.name.lower() == lowered:
                return snake
        return None

    def sheds_for(self, snake_id: str) -> list[Shed]:
        return [shed for shed in self.sheds if shed.snake_id == snake_id]

    def open_shed_for(self, snake_id: str) -> Shed | None:
        open_sheds = [shed for shed in self.sheds_for(snake_id) if shed.is_open]
        if not open_sheds:
            return None
        return max(open_sheds, key=lambda shed: (shed.started_on, record_seq(shed.id)))

    def feeds_for(self, snake_id: str) -> list[Feed]:
        return [feed for feed in self.feeds if feed.snake_id == snake_id]

    def humidity_for(self, snake_id: str) -> list[HumidityNote]:
        return [note for note in self.humidity_notes if note.snake_id == snake_id]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "counters": dict(self.counters),
            "snakes": [snake.to_dict() for snake in self.snakes],
            "sheds": [shed.to_dict() for shed in self.sheds],
            "feeds": [feed.to_dict() for feed in self.feeds],
            "humidity_notes": [note.to_dict() for note in self.humidity_notes],
        }


def resolve_store_path(cli_value: str | None) -> Path:
    if cli_value:
        return Path(cli_value).expanduser()
    env_value = os.environ.get("MOLTGRID_STORE")
    if env_value:
        return Path(env_value).expanduser()
    try:
        home = Path.home()
    except RuntimeError:  # no resolvable home directory - keep the store local
        home = Path(".")
    return home / ".moltdgrid" / "store.json"


def load_store(path: Path) -> Store:
    """Read the store, creating an empty one when the file does not exist yet."""
    if not path.exists():
        store = Store(path=path)
        save_store(store)
        return store
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise UserError(f"cannot read store file {path}: {exc.strerror or exc}") from None
    try:
        raw = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError:
        raise UserError(
            f"store file {path} is not valid JSON - move it aside and retry"
        ) from None
    if not isinstance(raw, dict):
        raise UserError(f"store file {path} is not a MoltGrid store - move it aside and retry")
    version = raw.get("schema_version", SCHEMA_VERSION)
    if version != SCHEMA_VERSION:
        raise UserError(
            f"store file {path} has schema_version {version}; this build supports "
            f"{SCHEMA_VERSION} - move it aside and retry"
        )
    try:
        store = Store(path=path)
        for kind, value in (raw.get("counters") or {}).items():
            store.counters[str(kind)] = int(value)
        store.snakes = [Snake.from_dict(item) for item in raw.get("snakes") or []]
        store.sheds = [Shed.from_dict(item) for item in raw.get("sheds") or []]
        store.feeds = [Feed.from_dict(item) for item in raw.get("feeds") or []]
        store.humidity_notes = [
            HumidityNote.from_dict(item) for item in raw.get("humidity_notes") or []
        ]
    except (KeyError, TypeError, ValueError, AttributeError):
        raise UserError(
            f"store file {path} is not a valid MoltGrid store - move it aside and retry"
        ) from None
    sync_counters(store)
    return store


def sync_counters(store: Store) -> None:
    """Never reuse an id, even when the counters block is missing or stale."""
    for kind, records in (
        ("snake", store.snakes),
        ("shed", store.sheds),
        ("feed", store.feeds),
        ("humidity", store.humidity_notes),
    ):
        highest = max((record_seq(record.id) for record in records), default=0)
        store.counters[kind] = max(int(store.counters.get(kind, 0)), highest)


def save_store(store: Store) -> None:
    """Write the whole document to a temp file, then os.replace it into place."""
    payload = json.dumps(store.to_dict(), indent=2, ensure_ascii=False) + "\n"
    path = store.path
    parent = path.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise UserError(f"cannot create store directory {parent}: {exc.strerror or exc}") from None

    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=str(parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = handle.name
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        temporary = None
    except OSError as exc:
        raise UserError(f"cannot write store file {path}: {exc.strerror or exc}") from None
    finally:
        if temporary and os.path.exists(temporary):
            try:
                os.unlink(temporary)  # best effort; the committed store is untouched
            except OSError:
                pass


def select_snake(store: Store, requested: str | None) -> Snake:
    """Default-snake rule: auto-pick a lone snake, demand --snake otherwise."""
    if requested:
        snake = store.find_snake(requested)
        if snake is None:
            raise UserError(f"unknown snake '{requested}' (see moltdgrid snake list)")
        return snake
    if len(store.snakes) == 1:
        return store.snakes[0]
    if not store.snakes:
        raise UserError("no snakes yet - add one with: moltdgrid snake add --name <name>")
    raise UserError(
        "--snake is required when more than one snake exists (see moltdgrid snake list)"
    )


def predict_next_shed(store: Store, snake: Snake, today: date) -> tuple[date, str]:
    """Start-to-start prediction: mean of consecutive shed starts, else 45 days."""
    starts = sorted(date.fromisoformat(shed.started_on) for shed in store.sheds_for(snake.id))
    if len(starts) >= 2:
        gaps = [(later - earlier).days for earlier, later in zip(starts, starts[1:])]
        mean = sum(gaps) / len(gaps)
        interval = max(1, int(mean + 0.5))
        return starts[-1] + timedelta(days=interval), f"mean interval {interval} days"
    if len(starts) == 1:
        return (
            starts[-1] + timedelta(days=DEFAULT_SHED_FALLBACK_DAYS),
            f"default {DEFAULT_SHED_FALLBACK_DAYS} days - not enough history",
        )
    return (
        today + timedelta(days=DEFAULT_SHED_FALLBACK_DAYS),
        f"today + {DEFAULT_SHED_FALLBACK_DAYS} days - no sheds logged",
    )


def feeding_schedule(store: Store, snake: Snake, today: date) -> dict[str, Any]:
    """Forward feeding cadence; refused offers never move the due date."""
    accepted = sorted(
        (feed for feed in store.feeds_for(snake.id) if not feed.refused),
        key=lambda feed: (feed.fed_on, record_seq(feed.id)),
    )
    last = accepted[-1] if accepted else None
    if last is None:
        return {
            "snake_id": snake.id,
            "snake": snake.name,
            "interval_days": snake.interval_days,
            "last_accepted": None,
            "days_since_last_accepted": None,
            "next_due": None,
            "days_until_due": None,
            "status": "NO_BASELINE",
            "upcoming": [],
        }
    last_date = date.fromisoformat(last.fed_on)
    due = last_date + timedelta(days=snake.interval_days)
    delta = (due - today).days
    if delta < 0:
        status = "OVERDUE"
    elif delta == 0:
        status = "DUE"
    else:
        status = "UPCOMING"
    upcoming = []
    for step in range(6):
        due_date = due + timedelta(days=step * snake.interval_days)
        days_until = (due_date - today).days
        if days_until < 0:
            step_status = "OVERDUE"
        elif days_until == 0:
            step_status = "DUE"
        else:
            step_status = "UPCOMING"
        upcoming.append(
            {"due_on": due_date.isoformat(), "days_until": days_until, "status": step_status}
        )
    return {
        "snake_id": snake.id,
        "snake": snake.name,
        "interval_days": snake.interval_days,
        "last_accepted": last.to_dict(),
        "days_since_last_accepted": (today - last_date).days,
        "next_due": due.isoformat(),
        "days_until_due": delta,
        "status": status,
        "upcoming": upcoming,
    }


def humidity_summary(store: Store, snake: Snake, today: date) -> dict[str, Any]:
    """Latest reading, 7-day mean/min/max and the OK/DRY verdict."""
    readings = sorted(
        store.humidity_for(snake.id),
        key=lambda note: (note.recorded_on, record_seq(note.id)),
    )
    window_start = today - timedelta(days=HUMIDITY_WINDOW_DAYS - 1)
    in_window = [
        note for note in readings if date.fromisoformat(note.recorded_on) >= window_start
    ]
    latest = readings[-1] if readings else None
    summary: dict[str, Any] = {
        "snake_id": snake.id,
        "snake": snake.name,
        "target_low": snake.humidity_low,
        "window_start": window_start.isoformat(),
        "window_end": today.isoformat(),
        "latest": (
            {"recorded_on": latest.recorded_on, "pct": latest.pct, "notes": latest.notes}
            if latest else None
        ),
        "sample_size": len(in_window),
        "mean": None,
        "min": None,
        "max": None,
        "verdict": None,
    }
    if in_window:
        percentages = [note.pct for note in in_window]
        mean = sum(percentages) / len(percentages)
        summary["mean"] = round(mean, 1)
        summary["min"] = min(percentages)
        summary["max"] = max(percentages)
        summary["verdict"] = "OK" if mean >= snake.humidity_low else "DRY"
    return summary


def emit_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


# --------------------------------------------------------------------------- #
# Commands: snake
# --------------------------------------------------------------------------- #


def cmd_snake_add(store: Store, args: argparse.Namespace) -> int:
    name = (args.name or "").strip()
    if not name:
        raise UserError("--name is required (1-40 characters)")
    if len(name) > MAX_NAME_LENGTH:
        raise UserError(f"--name must be at most {MAX_NAME_LENGTH} characters")
    duplicate = next((snake for snake in store.snakes if snake.name.lower() == name.lower()), None)
    if duplicate is not None:
        raise UserError(f"a snake named {name} already exists ({duplicate.id})")
    interval = DEFAULT_INTERVAL_DAYS if args.interval_days is None else args.interval_days
    if not 1 <= interval <= 120:
        raise UserError("--interval-days must be between 1 and 120")
    humidity_low = DEFAULT_HUMIDITY_LOW if args.humidity_low is None else args.humidity_low
    if not 0 <= humidity_low <= 100:
        raise UserError("--humidity-low must be between 0 and 100")
    species = (args.species or "").strip()
    snake = Snake(
        id=store.allocate("snake", "s"),
        name=name,
        species=species,
        interval_days=interval,
        humidity_low=humidity_low,
        created_at=today_iso(),
    )
    store.snakes.append(snake)
    save_store(store)
    print(f"Added snake {snake.id}: {snake.display}")
    return 0


def cmd_snake_list(store: Store, args: argparse.Namespace) -> int:
    if args.json:
        emit_json([snake.to_dict() for snake in store.snakes])
        return 0
    if not store.snakes:
        print("No snakes yet. Add one with: moltdgrid snake add --name <name>")
        return 0
    rows = [
        [
            snake.id,
            snake.name,
            snake.species or "-",
            str(snake.interval_days),
            f"{snake.humidity_low}%",
        ]
        for snake in store.snakes
    ]
    lines = render_table(
        ["id", "name", "species", "interval", "humidity low"],
        rows,
        caps=[6, 20, 24, 8, 12],
        aligns=["left", "left", "left", "right", "right"],
    )
    print("\n".join(lines))
    print()
    print(plural(len(store.snakes), "snake"))
    return 0


# --------------------------------------------------------------------------- #
# Commands: shed
# --------------------------------------------------------------------------- #


def cmd_shed_start(store: Store, args: argparse.Namespace) -> int:
    snake = select_snake(store, args.snake)
    started = parse_flag_date(args.date, "--date")
    ensure_not_future(started, "--date")
    open_shed = store.open_shed_for(snake.id)
    if open_shed is not None:
        raise UserError(f"{snake.name} already has an open shed since {open_shed.started_on}")
    shed = Shed(
        id=store.allocate("shed", "sh"),
        snake_id=snake.id,
        started_on=started.isoformat(),
        completed_on=None,
        notes=clean_text(args.notes),
    )
    store.sheds.append(shed)
    save_store(store)
    print(f"Shed started {shed.started_on} for {snake.name} (open)")
    return 0


def cmd_shed_done(store: Store, args: argparse.Namespace) -> int:
    snake = select_snake(store, args.snake)
    completed = parse_flag_date(args.date, "--date")
    ensure_not_future(completed, "--date")
    open_shed = store.open_shed_for(snake.id)
    if open_shed is None:
        raise UserError(
            f"no open shed for {snake.name} - start one with: "
            f"moltdgrid shed start --snake {snake.id}"
        )
    started = date.fromisoformat(open_shed.started_on)
    if completed < started:
        raise UserError(
            f"completion date {completed.isoformat()} is before the shed started on "
            f"{open_shed.started_on}"
        )
    open_shed.completed_on = completed.isoformat()
    note = clean_text(args.notes)
    if note is not None:
        open_shed.notes = note
    save_store(store)
    print(f"Shed completed {open_shed.completed_on} ({(completed - started).days} days)")
    return 0


def cmd_shed_list(store: Store, args: argparse.Namespace) -> int:
    snake = select_snake(store, args.snake)
    limit = args.limit
    if limit is not None and limit < 1:
        raise UserError("--limit must be 1 or greater")
    sheds = store.sheds_for(snake.id)
    sheds.sort(key=lambda shed: (shed.started_on, record_seq(shed.id)), reverse=True)
    total = len(sheds)
    shown = sheds if limit is None else sheds[:limit]
    if args.json:
        emit_json([shed.to_dict() for shed in shown])
        return 0
    if not shown:
        print(
            f"No sheds logged yet for {snake.name}. Start one with: "
            f"moltdgrid shed start --snake {snake.id}"
        )
        return 0
    today = date.today()
    rows = []
    for shed in shown:
        end = shed.completed_on or "open"
        note = shed.notes or "-"
        rows.append([shed.started_on, end, str(shed.days(today)), note])
    lines = render_table(
        ["start", "end", "days", "note"],
        rows,
        caps=[12, 12, 6, 46],
        aligns=["left", "left", "right", "left"],
    )
    print("\n".join(lines))
    print()
    footer = plural(len(shown), "shed")
    if limit is not None and total > len(shown):
        footer = f"{footer} shown, {plural(total, 'shed')} logged"
    print(footer)
    return 0


# --------------------------------------------------------------------------- #
# Commands: calendar
# --------------------------------------------------------------------------- #


def build_month_markers(store: Store, snake: Snake, year: int, month: int) -> dict[int, str]:
    """Day-of-month -> marker letters for one snake's shed, feed and RH records."""
    marks: dict[int, list[str]] = {}

    def add(iso_day: str, letter: str) -> None:
        day = date.fromisoformat(iso_day)
        if day.year == year and day.month == month:
            bucket = marks.setdefault(day.day, [])
            if letter not in bucket:
                bucket.append(letter)

    for shed in store.sheds_for(snake.id):
        add(shed.started_on, "S")
        if shed.completed_on:
            add(shed.completed_on, "C")
    for feed in store.feeds_for(snake.id):
        add(feed.fed_on, "X" if feed.refused else "F")
    for note in store.humidity_for(snake.id):
        add(note.recorded_on, "H")

    order = "SCFXH"
    return {day: "".join(sorted(letters, key=order.index)) for day, letters in marks.items()}


def cmd_calendar(store: Store, args: argparse.Namespace) -> int:
    snake = select_snake(store, args.snake)
    year, month = parse_month(args.month)
    today = date.today()
    markers = build_month_markers(store, snake, year, month)

    header = f"{month_label(year, month)} - {snake.name} ({snake.id})"
    if snake.species:
        header += f" - {snake.species}"
    lines = [header]
    lines.append("Mo Tu We Th Fr Sa Su")
    for week in calendar_module.Calendar(firstweekday=0).monthdayscalendar(year, month):
        cells = []
        for day in week:
            if day == 0:
                cells.append(" " * 8)
            else:
                cells.append(f"{day:>2} {markers.get(day, ''):<5}")
        lines.append(" ".join(cells).rstrip())
    lines.append("")
    lines.append("S shed start  C shed done  F feed accepted  X feed refused  H humidity")
    if (today.year, today.month) == (year, month):
        lines.append(f"Today: {today.isoformat()}")

    predicted, basis = predict_next_shed(store, snake, today)
    lines.append(f"Predicted next shed: {predicted.isoformat()} ({basis})")

    shed_count = len(store.sheds_for(snake.id))
    if shed_count == 0:
        lines.append(f"No sheds logged for {snake.name} yet - start one with: "
                     f"moltdgrid shed start --snake {snake.id}")
    print("\n".join(lines))
    return 0


# --------------------------------------------------------------------------- #
# Commands: feed
# --------------------------------------------------------------------------- #


def cmd_feed_log(store: Store, args: argparse.Namespace) -> int:
    snake = select_snake(store, args.snake)
    prey = " ".join((args.prey or "").split())
    if not prey:
        raise UserError("--prey is required (e.g. --prey 'small rat')")
    if len(prey) > 60:
        raise UserError("--prey must be at most 60 characters")
    fed_on = parse_flag_date(args.date, "--date")
    ensure_not_future(fed_on, "--date")
    size = (args.size or "M").upper()
    if size not in {"S", "M", "L"}:
        raise UserError("--size must be one of S, M or L")
    feed = Feed(
        id=store.allocate("feed", "fd"),
        snake_id=snake.id,
        fed_on=fed_on.isoformat(),
        prey=prey,
        size=size,
        refused=bool(args.refused),
        notes=clean_text(args.notes),
    )
    store.feeds.append(feed)
    save_store(store)
    if feed.refused:
        print(f"{prey} refused on {feed.fed_on} - schedule unchanged")
    else:
        print(f"Logged feed for {snake.name}: {prey} ({size}) accepted {feed.fed_on}")
    return 0


# --------------------------------------------------------------------------- #
# Commands: schedule
# --------------------------------------------------------------------------- #


def render_schedule_grid(store: Store, snake: Snake, today: date) -> int:
    schedule = feeding_schedule(store, snake, today)
    interval = schedule["interval_days"]
    if schedule["status"] == "NO_BASELINE":
        print(f"{snake.name} - interval {interval} days - no accepted feeds logged")
        offers = sorted(
            store.feeds_for(snake.id),
            key=lambda feed: (feed.fed_on, record_seq(feed.id)),
            reverse=True,
        )
        if offers:
            latest_offer = offers[0]
            print(f"Last offer: {latest_offer.fed_on} "
                  f"{'refused' if latest_offer.refused else 'accepted'} ({latest_offer.prey})")
        print(f"Log the first accepted feed with: moltdgrid feed log --snake {snake.id} "
              f"--prey 'small rat'")
        print("Next due: not scheduled until an accepted feed is logged")
        return 0

    days_since = schedule["days_since_last_accepted"]
    due = schedule["next_due"]
    delta = schedule["days_until_due"]
    if schedule["status"] == "OVERDUE":
        status = paint(f"OVERDUE by {days_label(-delta)}", "destructive")
    elif schedule["status"] == "DUE":
        status = paint("DUE today", "accent")
    else:
        status = None
    header = f"{snake.name} - interval {interval} days - last fed {days_label(days_since)} ago"
    if status:
        header += f" - {status}"
    header += f" - next feed due {due}"
    if delta > 0:
        header += f" (in {days_label(delta)})"
    print(header)
    print()
    print(f"Upcoming feedings (every {interval} days)")
    rows = []
    for entry in schedule["upcoming"]:
        if entry["status"] == "OVERDUE":
            marker = paint(f"OVERDUE by {days_label(-entry['days_until'])}", "destructive")
        elif entry["status"] == "DUE":
            marker = paint("DUE today", "accent")
        else:
            marker = f"in {days_label(entry['days_until'])}"
        rows.append([entry["due_on"], marker])
    lines = render_table(["due", "state"], rows, caps=[12, 24])
    print("\n".join(lines))

    offers = sorted(
        store.feeds_for(snake.id),
        key=lambda feed: (feed.fed_on, record_seq(feed.id)),
        reverse=True,
    )[:3]
    if offers:
        print()
        print("Recent offers")
        for offer in offers:
            state = "refused" if offer.refused else "accepted"
            print(f"  {offer.fed_on}  {state}  {truncate(offer.prey, 30)} ({offer.size})")
    return 0


def cmd_schedule_grid(store: Store, args: argparse.Namespace) -> int:
    snake = select_snake(store, args.snake)
    today = date.today()
    if args.json:
        emit_json(feeding_schedule(store, snake, today))
        return 0
    return render_schedule_grid(store, snake, today)


def cmd_schedule_set(store: Store, args: argparse.Namespace) -> int:
    snake = select_snake(store, args.snake)
    if args.interval is None:
        raise UserError("--interval is required (1-120)")
    if not 1 <= args.interval <= 120:
        raise UserError("--interval must be between 1 and 120")
    snake.interval_days = args.interval
    save_store(store)
    print(f"Feeding interval for {snake.name} set to {args.interval} days")
    return 0


# --------------------------------------------------------------------------- #
# Commands: humidity
# --------------------------------------------------------------------------- #


def cmd_humidity_log(store: Store, args: argparse.Namespace) -> int:
    snake = select_snake(store, args.snake)
    if args.pct is None:
        raise UserError("--pct is required (0-100)")
    if not 0 <= args.pct <= 100:
        raise UserError("--pct must be between 0 and 100")
    recorded_on = parse_flag_date(args.date, "--date")
    ensure_not_future(recorded_on, "--date")
    note = HumidityNote(
        id=store.allocate("humidity", "hm"),
        snake_id=snake.id,
        recorded_on=recorded_on.isoformat(),
        pct=args.pct,
        notes=clean_text(args.notes),
    )
    store.humidity_notes.append(note)
    save_store(store)
    print(f"Recorded {note.pct}% RH for {snake.name} on {note.recorded_on}")
    return 0


def cmd_humidity_target(store: Store, args: argparse.Namespace) -> int:
    snake = select_snake(store, args.snake)
    if args.low is None:
        raise UserError("--low is required (0-100)")
    if not 0 <= args.low <= 100:
        raise UserError("--low must be between 0 and 100")
    snake.humidity_low = args.low
    save_store(store)
    print(f"Humidity target for {snake.name} set to {args.low}% low")
    return 0


def cmd_humidity_report(store: Store, args: argparse.Namespace) -> int:
    snake = select_snake(store, args.snake)
    today = date.today()
    summary = humidity_summary(store, snake, today)
    if args.json:
        emit_json(summary)
        return 0
    latest = summary["latest"]
    if latest is None:
        print("No humidity readings yet. Log one with: moltdgrid humidity log --pct 65")
        return 0

    lines = [f"{snake.name} ({snake.id}) - humidity report"]
    lines.append(f"Latest: {latest['pct']}% on {latest['recorded_on']}")
    if latest.get("notes"):
        lines.append(f"Note: {truncate(str(latest['notes']), 60)}")
    lines.append(
        f"Window: last {HUMIDITY_WINDOW_DAYS} days "
        f"({summary['window_start']} to {summary['window_end']})"
    )
    lines.append(f"Target low: {snake.humidity_low}%")
    if summary["verdict"] is None:
        lines.append(
            f"No readings in the last {HUMIDITY_WINDOW_DAYS} days - log one with: "
            f"moltdgrid humidity log --snake {snake.id} --pct {snake.humidity_low}"
        )
        print("\n".join(lines))
        return 0

    mean_text = format_number(summary["mean"])
    lines.append(f"7-day mean: {mean_text}% ({plural(summary['sample_size'], 'reading')})")
    lines.append(f"Min: {summary['min']}% / Max: {summary['max']}%")
    if summary["verdict"] == "DRY":
        lines.append(
            paint(
                f"DRY: 7-day mean {mean_text}% is below the {snake.humidity_low}% target "
                f"- mist and re-check",
                "destructive",
            )
        )
    else:
        lines.append(f"OK: mean is at or above the {snake.humidity_low}% target")
    print("\n".join(lines))
    return 0


HANDLERS: dict[tuple[str, str | None], Callable[[Store, argparse.Namespace], int]] = {
    ("snake", "add"): cmd_snake_add,
    ("snake", "list"): cmd_snake_list,
    ("shed", "start"): cmd_shed_start,
    ("shed", "done"): cmd_shed_done,
    ("shed", "list"): cmd_shed_list,
    ("calendar", None): cmd_calendar,
    ("feed", "log"): cmd_feed_log,
    ("schedule", "grid"): cmd_schedule_grid,
    ("schedule", "set"): cmd_schedule_set,
    ("humidity", "log"): cmd_humidity_log,
    ("humidity", "target"): cmd_humidity_target,
    ("humidity", "report"): cmd_humidity_report,
}


# --------------------------------------------------------------------------- #
# Argument parsing
# --------------------------------------------------------------------------- #


class MoltParser(argparse.ArgumentParser):
    """Parser whose failures become one `error:` line with exit code 1, never 2."""

    choice_noun = "command"

    def error(self, message: str) -> None:
        match = INVALID_CHOICE.match(message)
        if match and not match.group("argument").startswith("-"):
            raise UserError(
                f"unknown {self.choice_noun} {match.group('value')} (try: {self.prog} --help)"
            )
        raise UserError(message)


STORE_HELP = "store file to use (default: $MOLTGRID_STORE or ~/.moltdgrid/store.json)"


def _store_parent() -> MoltParser:
    parent = MoltParser(add_help=False)
    parent.add_argument("--store", metavar="PATH", default=argparse.SUPPRESS, help=STORE_HELP)
    return parent


def build_parser() -> MoltParser:
    store_parent = _store_parent()
    parser = MoltParser(
        prog=PROG,
        parents=[store_parent],
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "MoltGrid - shed cycles, feeding schedule and humidity notes for captive snakes.\n"
            "Records live in one local JSON store; nothing leaves the machine."
        ),
        epilog=(
            "examples:\n"
            "  moltdgrid snake add --name Nagini --species 'Ball Python' --humidity-low 65\n"
            "  moltdgrid shed start --notes 'cloudy eyes'\n"
            "  moltdgrid calendar --month 2024-06\n"
            "  moltdgrid schedule grid\n"
            "  moltdgrid humidity report\n\n"
            "every command exits 0 on success and 1 with a single 'error:' line on failure"
        ),
    )
    parser.add_argument("--version", action="version", version=f"MoltGrid {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="<command>", title="commands")

    snake = commands.add_parser(
        "snake",
        parents=[store_parent],
        prog=f"{PROG} snake",
        help="register a snake, list the rack",
        description="Register snakes and list the rack.",
    )
    snake.choice_noun = "action"
    snake_actions = snake.add_subparsers(
        dest="action", metavar="<action>", title="actions", required=True
    )

    snake_add = snake_actions.add_parser(
        "add",
        parents=[store_parent],
        prog=f"{PROG} snake add",
        help="register a snake",
        description="Register a snake. Ids are assigned in creation order and never reused.",
    )
    snake_add.add_argument("--name", metavar="NAME", help="snake name, 1-40 characters, unique")
    snake_add.add_argument(
        "--species", metavar="SPECIES", default="", help="species, e.g. 'Ball Python'"
    )
    snake_add.add_argument(
        "--interval-days", type=int, metavar="N",
        help=f"feeding interval in days, 1-120 (default {DEFAULT_INTERVAL_DAYS})",
    )
    snake_add.add_argument(
        "--humidity-low", type=int, metavar="PCT",
        help=f"humidity target low as a percentage, 0-100 (default {DEFAULT_HUMIDITY_LOW})",
    )

    snake_list = snake_actions.add_parser(
        "list",
        parents=[store_parent],
        prog=f"{PROG} snake list",
        help="list registered snakes",
        description="List every registered snake with its feeding interval and humidity target.",
    )
    snake_list.add_argument("--json", action="store_true", help="emit a JSON array of snakes")

    shed = commands.add_parser(
        "shed",
        parents=[store_parent],
        prog=f"{PROG} shed",
        help="open, close and review shed cycles",
        description="Open and close shed cycles, and review the history.",
    )
    shed.choice_noun = "action"
    shed_actions = shed.add_subparsers(
        dest="action", metavar="<action>", title="actions", required=True
    )

    for name, help_text, description in (
        ("start", "open a shed cycle", "Open a shed cycle for one snake."),
        (
            "done",
            "close the open shed cycle",
            "Close the most recent open shed cycle for one snake.",
        ),
    ):
        shed_action = shed_actions.add_parser(
            name,
            parents=[store_parent],
            prog=f"{PROG} shed {name}",
            help=help_text,
            description=description,
        )
        shed_action.add_argument("--snake", metavar="SNAKE", help="snake id or name")
        shed_action.add_argument(
            "--date", metavar="YYYY-MM-DD", help="date to record (default today)"
        )
        shed_action.add_argument("--notes", metavar="TEXT", help="note stored with the cycle")

    shed_list = shed_actions.add_parser(
        "list",
        parents=[store_parent],
        prog=f"{PROG} shed list",
        help="list shed history",
        description="List shed cycles newest first, with duration and note.",
    )
    shed_list.add_argument("--snake", metavar="SNAKE", help="snake id or name")
    shed_list.add_argument("--limit", type=int, metavar="N", help="show at most N rows")
    shed_list.add_argument("--json", action="store_true", help="emit a JSON array of sheds")

    calendar = commands.add_parser(
        "calendar",
        parents=[store_parent],
        prog=f"{PROG} calendar",
        help="month grid with markers and next-shed prediction",
        description=(
            "Render one snake's month: shed starts and completions, accepted and refused "
            "feeds, humidity readings, plus a predicted next shed."
        ),
    )
    calendar.add_argument("--snake", metavar="SNAKE", help="snake id or name")
    calendar.add_argument("--month", metavar="YYYY-MM", help="month to render (default this month)")

    feed = commands.add_parser(
        "feed",
        parents=[store_parent],
        prog=f"{PROG} feed",
        help="log an offered feed",
        description="Log what was offered and whether the snake took it.",
    )
    feed.choice_noun = "action"
    feed_actions = feed.add_subparsers(
        dest="action", metavar="<action>", title="actions", required=True
    )
    feed_log = feed_actions.add_parser(
        "log",
        parents=[store_parent],
        prog=f"{PROG} feed log",
        help="record one feeding attempt",
        description="Record one feeding attempt, accepted or refused.",
    )
    feed_log.add_argument("--snake", metavar="SNAKE", help="snake id or name")
    feed_log.add_argument("--prey", metavar="TEXT", help="what was offered, e.g. 'small rat'")
    feed_log.add_argument("--size", metavar="S|M|L", help="prey size (default M)")
    feed_log.add_argument("--date", metavar="YYYY-MM-DD", help="date offered (default today)")
    feed_log.add_argument("--refused", action="store_true", help="the snake refused the offer")
    feed_log.add_argument("--notes", metavar="TEXT", help="note stored with the record")

    schedule = commands.add_parser(
        "schedule",
        parents=[store_parent],
        prog=f"{PROG} schedule",
        help="show the feeding grid, set the interval",
        description="Show a snake's forward feeding grid or change its interval.",
    )
    schedule.choice_noun = "action"
    schedule_actions = schedule.add_subparsers(
        dest="action", metavar="<action>", title="actions", required=True
    )
    schedule_grid = schedule_actions.add_parser(
        "grid",
        parents=[store_parent],
        prog=f"{PROG} schedule grid",
        help="forward feeding grid with due/overdue state",
        description="Forward feeding grid showing the next due date and its state.",
    )
    schedule_grid.add_argument("--snake", metavar="SNAKE", help="snake id or name")
    schedule_grid.add_argument("--json", action="store_true", help="emit the grid as JSON")
    schedule_set = schedule_actions.add_parser(
        "set",
        parents=[store_parent],
        prog=f"{PROG} schedule set",
        help="write the feeding interval",
        description="Write one snake's feeding interval in days.",
    )
    schedule_set.add_argument("--snake", metavar="SNAKE", help="snake id or name")
    schedule_set.add_argument("--interval", type=int, metavar="N", help="interval in days, 1-120")

    humidity = commands.add_parser(
        "humidity",
        parents=[store_parent],
        prog=f"{PROG} humidity",
        help="log readings, set the target, read the DRY report",
        description="Record enclosure humidity, set the target low and review the last 7 days.",
    )
    humidity.choice_noun = "action"
    humidity_actions = humidity.add_subparsers(
        dest="action", metavar="<action>", title="actions", required=True
    )
    humidity_log = humidity_actions.add_parser(
        "log",
        parents=[store_parent],
        prog=f"{PROG} humidity log",
        help="record one humidity reading",
        description="Record one relative-humidity reading. --pct is required.",
    )
    humidity_log.add_argument("--snake", metavar="SNAKE", help="snake id or name")
    humidity_log.add_argument("--pct", type=int, metavar="PCT", help="relative humidity 0-100")
    humidity_log.add_argument("--date", metavar="YYYY-MM-DD", help="date recorded (default today)")
    humidity_log.add_argument("--notes", metavar="TEXT", help="note stored with the reading")
    humidity_target = humidity_actions.add_parser(
        "target",
        parents=[store_parent],
        prog=f"{PROG} humidity target",
        help="write the humidity target low",
        description="Write the per-snake humidity target low used by the DRY check.",
    )
    humidity_target.add_argument("--snake", metavar="SNAKE", help="snake id or name")
    humidity_target.add_argument("--low", type=int, metavar="PCT", help="target low, 0-100")
    humidity_report = humidity_actions.add_parser(
        "report",
        parents=[store_parent],
        prog=f"{PROG} humidity report",
        help="latest reading, 7-day mean and DRY verdict",
        description="Latest reading, 7-day mean, min/max and an OK or DRY verdict.",
    )
    humidity_report.add_argument("--snake", metavar="SNAKE", help="snake id or name")
    humidity_report.add_argument("--json", action="store_true", help="emit the report as JSON")

    return parser


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def report_error(exc: UserError) -> int:
    sys.stderr.write(f"error: {exc}\n")
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    try:
        args = parser.parse_args(arguments)
    except SystemExit as exc:  # argparse's own --help / --version exit path
        return int(exc.code or 0)
    except UserError as exc:
        return report_error(exc)

    try:
        command = getattr(args, "command", None)
        if not command:
            sys.stderr.write(parser.format_usage())
            sys.stderr.write("error: a subcommand is required\n")
            sys.stderr.write("hint: run 'moltdgrid --help' for every command and flag\n")
            return 1
        handler = HANDLERS[(command, getattr(args, "action", None))]
        store = load_store(resolve_store_path(getattr(args, "store", None)))
        return handler(store, args)
    except UserError as exc:
        return report_error(exc)
    except BrokenPipeError:
        return 0
    except OSError as exc:
        return report_error(UserError(str(exc.strerror or exc)))


if __name__ == "__main__":
    sys.exit(main())
