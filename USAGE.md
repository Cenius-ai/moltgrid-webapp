# Using MoltGrid

Walkthroughs for the five things MoltGrid does. Every command and every output block
below was produced by the shipped `moltdgrid.py`; dates come from a demo store built with
[`demo.sh`](demo.sh), so your own dates will differ.

Set up a shell shortcut first if you like:

```sh
alias mg='python3 moltdgrid.py --store ~/snakes.json'
```

---

## 1. Start the rack

```sh
$ python3 moltdgrid.py snake add --name Nagini --species 'Ball Python' --interval-days 14 --humidity-low 65
Added snake s1: Nagini (Ball Python)

$ python3 moltdgrid.py snake add --name Kaa --species 'Corn Snake' --interval-days 7 --humidity-low 45
Added snake s2: Kaa (Corn Snake)

$ python3 moltdgrid.py snake list
id  name    species      interval  humidity low
--  ------  -----------  --------  ------------
s1  Nagini  Ball Python        14           65%
s2  Kaa     Corn Snake          7           45%

2 snakes
```

Ids are assigned in creation order and never reused. Species may be omitted
(`snake add --name Nagini` prints `Added snake s1: Nagini`), and so may `--interval-days`
(default 14) and `--humidity-low` (default 60).

**With one snake** every later command may skip `--snake`. **With two or more** the flag
is required, and leaving it out is a single error line:

```sh
$ python3 moltdgrid.py shed start
error: --snake is required when more than one snake exists (see moltdgrid snake list)
```

`--snake` takes an id (`s2`) or a name (`Kaa`, case-insensitive).

## 2. Run a shed cycle

Start when you notice the pre-shed signs; close it when the skin is off. Both accept a
backdate and a note.

```sh
$ python3 moltdgrid.py shed start --snake s1 --date 2026-10-04 --notes 'cloudy eyes, refused food'
Shed started 2026-10-04 for Nagini (open)

$ python3 moltdgrid.py shed done --snake s1 --date 2026-10-10
Shed completed 2026-10-10 (6 days)

$ python3 moltdgrid.py shed start --snake s1 --date 2026-11-05 --notes 'blue phase'
Shed started 2026-11-05 for Nagini (open)
```

Only one shed can be open per snake:

```sh
$ python3 moltdgrid.py shed start --snake s1
error: Nagini already has an open shed since 2026-11-05
```

Closing one that is not open tells you how to open it:

```sh
$ python3 moltdgrid.py shed done --snake s2
error: no open shed for Kaa - start one with: moltdgrid shed start --snake s2
```

Dates are validated: `YYYY-MM-DD`, not in the future, and a completion cannot precede
its start.

```sh
$ python3 moltdgrid.py shed done --snake s1 --date 2026-10-01
error: completion date 2026-10-01 is before the shed started on 2026-11-05
```

Close it, replacing the note with what you actually saw:

```sh
$ python3 moltdgrid.py shed done --snake s1 --date 2026-11-11 --notes 'cleared in one piece'
Shed completed 2026-11-11 (6 days)
```

### The history

```sh
$ python3 moltdgrid.py shed list --snake s1
start       end         days  note
----------  ----------  ----  --------------------------------
2026-11-05  2026-11-11     6  cleared in one piece
2026-10-04  2026-10-10     6  cloudy eyes, refused food

2 sheds
```

Rows are ordered by start date descending, ties broken by record id descending.
`--limit N` caps the rows and the footer says so (`1 shed shown, 2 sheds logged`).

## 3. Read the calendar and the prediction

```sh
$ python3 moltdgrid.py shed start --snake s1 --date 2026-11-30 --notes 'dull scales, going blue'
Shed started 2026-11-30 for Nagini (open)

$ python3 moltdgrid.py calendar --snake s1
December 2026 - Nagini (s1) - Ball Python
Mo Tu We Th Fr Sa Su
          1 H      2        3        4        5        6
 7        8        9       10       11       12       13
14       15       16       17       18       19       20
21       22       23       24       25       26       27
28       29       30       31

S shed start  C shed done  F feed accepted  X feed refused  H humidity
Today: 2026-12-02
Predicted next shed: 2026-12-29 (mean interval 29 days)
```

`--month YYYY-MM` renders any month, past or future. The prediction always comes from
shed **starts**: the mean of consecutive start-to-start gaps, applied to the most recent
start (here 32 days then 25 days, so 29). With only one shed on record the basis changes
and says so:

```sh
Predicted next shed: 2024-03-17 (default 45 days - not enough history)
```

With no sheds at all the month still shows feeds and humidity, and the prediction anchors
on today:

```sh
Predicted next shed: 2027-01-15 (today + 45 days - no sheds logged)
```

## 4. Keep the feeding clock

```sh
$ python3 moltdgrid.py feed log --snake s1 --date 2026-11-19 --prey 'small rat' --size M
Logged feed for Nagini: small rat (M) accepted 2026-11-19

$ python3 moltdgrid.py schedule grid --snake s1
Nagini - interval 14 days - last fed 13 days ago - next feed due 2026-12-03 (in 1 day)

Upcoming feedings (every 14 days)
due         state
----------  ----------
2026-12-03  in 1 day
2026-12-17  in 15 days
2026-12-31  in 29 days
2027-01-14  in 43 days
2027-01-28  in 57 days
2027-02-11  in 71 days

Recent offers
  2026-11-19  accepted  small rat (M)
  2026-11-05  refused  small rat (M)
  2026-10-29  accepted  small rat (M)
```

A refusal is recorded and displayed but **does not move the due date**:

```sh
$ python3 moltdgrid.py feed log --snake s1 --prey 'small rat' --refused
small rat refused on 2026-12-02 - schedule unchanged
```

A snake that is late says so before the date:

```sh
Nagini - interval 14 days - last fed 17 days ago - OVERDUE by 3 days - next feed due 2026-11-28
```

A snake with no accepted feeds gets a baseline state instead of an invented due date:

```sh
$ python3 moltdgrid.py schedule grid --snake s2
Kaa - interval 7 days - no accepted feeds logged
Log the first accepted feed with: moltdgrid feed log --snake s2 --prey 'small rat'
Next due: not scheduled until an accepted feed is logged
```

The first accepted feed afterwards becomes the baseline. Change the cadence for one
snake only:

```sh
$ python3 moltdgrid.py schedule set --snake s2 --interval 10
Feeding interval for Kaa set to 10 days
```

## 5. Watch the humidity

Record the reading you took, with an optional note:

```sh
$ python3 moltdgrid.py humidity log --snake s1 --pct 63 --notes 'after misting'
Recorded 63% RH for Nagini on 2026-11-26
```

`--pct` is required and must be 0-100:

```sh
$ python3 moltdgrid.py humidity log --snake s1
error: --pct is required (0-100)

$ python3 moltdgrid.py humidity log --snake s1 --pct 140
error: --pct must be between 0 and 100
```

Set the target that defines "too dry" for this animal (same field as
`snake add --humidity-low`):

```sh
$ python3 moltdgrid.py humidity target --snake s1 --low 65
Humidity target for Nagini set to 65% low
```

And read the week:

```sh
$ python3 moltdgrid.py humidity report --snake s1
Nagini (s1) - humidity report
Latest: 56% on 2026-12-01
Note: water bowl moved
Window: last 7 days (2026-11-26 to 2026-12-02)
Target low: 65%
7-day mean: 59.5% (4 readings)
Min: 56% / Max: 63%
DRY: 7-day mean 59.5% is below the 65% target - mist and re-check
```

A mean at or above the target reads `OK: mean is at or above the 65% target`. Readings
older than the seven-day window stay in the store and still show as `Latest:` when
nothing newer exists — the report then says `No readings in the last 7 days` and prints
the exact command to log one. A snake with no readings at all gets:

```sh
$ python3 moltdgrid.py humidity report --snake s2
No humidity readings yet. Log one with: moltdgrid humidity log --pct 65
```

That is not an error: exit code 0.

## 6. Script against it

`--json` turns the human tables into stable JSON on `snake list`, `shed list`,
`schedule grid` and `humidity report`:

```sh
$ python3 moltdgrid.py humidity report --snake s1 --json
{
  "snake_id": "s1",
  "snake": "Nagini",
  "target_low": 65,
  "window_start": "2026-11-26",
  "window_end": "2026-12-02",
  "latest": {
    "recorded_on": "2026-12-01",
    "pct": 56,
    "notes": "water bowl moved"
  },
  "sample_size": 4,
  "mean": 59.5,
  "min": 56,
  "max": 63,
  "verdict": "DRY"
}
```

Which makes a daily check trivial without any cron job inside the tool:

```sh
python3 moltdgrid.py humidity report --json | jq -e '.verdict != "DRY"'
```

Exit codes are uniform: `0` success, `1` for any parse or validation failure — always
exactly one `error:` line on stderr, never a traceback and never `2`. Records go to
stdout, messages to stderr, so pipes stay clean. Colour appears only on an interactive
terminal and only on `DRY` / `DUE` / `OVERDUE`.

## 7. Back up or move the store

```sh
cp ~/.moltdgrid/store.json ~/backups/snakes-$(date +%F).json
python3 moltdgrid.py --store ~/backups/snakes-2026-12-02.json shed list --snake s1
```

The store is a plain JSON document (`schema_version: 1`), so a backup is a copy and a
restore is a copy back. If something outside MoltGrid ever truncates the file, the tool
refuses to touch it and says so:

```sh
error: store file /path/store.json is not valid JSON - move it aside and retry
```
