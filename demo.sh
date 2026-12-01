#!/bin/sh
# MoltGrid end-to-end demo: runs offline against a throwaway store, no prompts.
set -eu

cd "$(dirname "$0")"

PY=python3
if ! command -v "$PY" >/dev/null 2>&1; then
    PY=python
fi

STORE="${TMPDIR:-/tmp}/moltdgrid-demo-$$.json"
rm -f "$STORE"
trap 'rm -f "$STORE"' EXIT INT TERM

mg() {
    printf '\n$ moltdgrid %s\n' "$*"
    "$PY" moltdgrid.py --store "$STORE" "$@"
}

ago() {
    "$PY" -c 'import datetime,sys; print((datetime.date.today()-datetime.timedelta(days=int(sys.argv[1]))).isoformat())' "$1"
}

TODAY=$("$PY" -c 'import datetime; print(datetime.date.today().isoformat())')

printf 'MoltGrid %s - end-to-end demo\n' "$("$PY" moltdgrid.py --version | cut -d' ' -f2)"
printf 'store: %s\ntoday: %s\n' "$STORE" "$TODAY"

# -- the rack --------------------------------------------------------------- #
mg snake add --name Nagini --species 'Ball Python' --interval-days 14 --humidity-low 65
mg snake add --name Kaa --species 'Corn Snake' --interval-days 7 --humidity-low 45
mg snake list

# -- shed cycle for Nagini -------------------------------------------------- #
mg shed start --snake s1 --date "$(ago 58)" --notes 'cloudy eyes, refused food'
mg shed done --snake s1 --date "$(ago 52)"
mg shed start --snake s1 --date "$(ago 26)" --notes 'blue phase, cleared in one piece'
mg shed done --snake s1 --date "$(ago 20)"
mg shed start --snake s1 --date "$(ago 1)" --notes 'dull scales, going blue'

# -- feeding ---------------------------------------------------------------- #
mg feed log --snake s1 --date "$(ago 33)" --prey 'small rat' --size M
mg feed log --snake s1 --date "$(ago 26)" --prey 'small rat' --size M --refused --notes 'in shed'
mg feed log --snake s1 --date "$(ago 12)" --prey 'small rat' --size M
mg feed log --snake s2 --date "$(ago 5)" --prey 'large fuzzy' --size S

# -- vivarium humidity ------------------------------------------------------ #
mg humidity log --snake s1 --date "$(ago 6)" --pct 63 --notes 'after misting'
mg humidity log --snake s1 --date "$(ago 4)" --pct 58
mg humidity log --snake s1 --date "$(ago 2)" --pct 61
mg humidity log --snake s1 --date "$(ago 1)" --pct 56 --notes 'water bowl moved'
mg humidity log --snake s2 --date "$(ago 2)" --pct 44 --notes 'corn snake runs drier'

# -- the three views -------------------------------------------------------- #
mg shed list --snake s1
mg calendar --snake s1
mg schedule grid --snake s1
mg humidity report --snake s1

# -- machine-readable output ------------------------------------------------ #
mg schedule grid --snake s2 --json
mg humidity report --snake s1 --json

# -- the exit-code contract ------------------------------------------------- #
printf '\n$ moltdgrid shed start --snake s1   # a shed is already open\n'
set +e
"$PY" moltdgrid.py --store "$STORE" shed start --snake s1
STATUS=$?
set -e
printf 'exit code: %s (expected 1: one error line, no traceback)\n' "$STATUS"

printf '\nDemo complete. Nothing was written outside %s\n' "$STORE"
