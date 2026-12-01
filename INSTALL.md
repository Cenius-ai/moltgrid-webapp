# Installing MoltGrid

MoltGrid is a single Python file with **no runtime dependencies** — there is nothing to
install to use it. This page covers the prerequisites, the optional setup script and how
to run the suite.

## 1. Prerequisites

| Need | Version | Notes |
| --- | --- | --- |
| Python | 3.9 or newer | `python3 -V`. Standard library only — `argparse`, `json`, `datetime`, `dataclasses`, `tempfile`, `os.replace`. |
| POSIX shell | any | Only for `demo.sh` and `install.sh`. On Windows use WSL. |

No compiler, no system libraries, no database server, no network access. Nothing else is
required and nothing is installed system-wide.

`python3 --version` must report 3.9 or higher. If it does not, install a newer Python
with your platform's own package manager — that is a system prerequisite, so it is not
something these scripts do for you.

## 2. Setup (optional)

```sh
sh install.sh
```

The script:

1. checks that `python3` is on `PATH` and is 3.9+;
2. installs the **test runner only** (`pytest`, pinned in `requirements.txt`) if it is
   missing — with `python3 -m pip install --upgrade pip setuptools wheel` first, so the
   editable-install trap on old pip does not bite;
3. runs a cheap import self-check on `moltdgrid.py`;
4. **exits**. It never starts MoltGrid and never starts a server.

It is idempotent: running it twice is a no-op the second time. It never uses `sudo`,
`apt`, `brew` or any other system package manager.

If you would rather not run it at all, skip it — `python3 moltdgrid.py --help` works on a
fresh checkout.

## 3. Run

```sh
python3 moltdgrid.py --help
python3 moltdgrid.py snake add --name Nagini --species 'Ball Python'
python3 moltdgrid.py calendar
```

MoltGrid writes its store to `~/.moltdgrid/store.json` by default and creates the
directory and file itself. Point it elsewhere with `--store PATH` or:

```sh
export MOLTGRID_STORE="$HOME/snakes.json"
```

No environment variable is required, and none carries a secret: there is no account
system, so there is no credential to configure.

## 4. Seed demo data

There is no separate seed command and no demo account — a keeper starts with their own
snakes, and the empty states tell you the exact command to run. To see a fully populated
store immediately, run the bundled demo, which builds one in `$TMPDIR` and removes it at
the end:

```sh
sh demo.sh
```

To keep the demo data instead, replay the commands from `demo.sh` with your own
`--store` path.

## 5. Test

```sh
python3 -m pytest
```

Expected: all tests pass, no network, no interactive prompt. The suite needs only
`pytest` (declared in `requirements.txt` and configured in `pyproject.toml`).

## 6. Uninstall

MoltGrid installs nothing outside its own directory. Delete the checkout and, if you want
your records gone too, delete the store:

```sh
rm -f ~/.moltdgrid/store.json
```
