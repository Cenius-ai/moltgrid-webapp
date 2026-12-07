# MoltGrid — complete Full-stack app command-line tool example app

**MoltGrid** is Apache-2.0-licensed and fully open-source: a command-line tool written in Full-stack app that you can run, modify, and ship commercially without restrictions. MoltGrid is a clean-and-minimal, single-file Python 3 command-line tool (standard library only) that keeps a reptile keeper's husbandry records in one human-readable moltrgrid_data.json saved next to the script: it re…. Grab MoltGrid from this repo and self-host it, or [remix it on cenius.ai](https://cenius.ai/marketplace/p/moltgrid?ref=gh&utm_campaign=moltgrid-webapp) — the platform grants full rebrand rights on every change.


[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE) ![Stack](https://img.shields.io/badge/Stack-Full--stack%20app-3b82f6) [![Built with cenius.ai](https://img.shields.io/badge/Built%20with-cenius.ai-8b5cf6)](https://cenius.ai)

[![Open in cenius.ai](https://img.shields.io/badge/▶%20Open%20%26%20edit%20in-cenius.ai-8b5cf6?style=for-the-badge)](https://cenius.ai/marketplace/p/moltgrid?ref=gh&utm_campaign=moltgrid-webapp)

> **▶ [Open & edit in cenius.ai](https://cenius.ai/marketplace/p/moltgrid?ref=gh&utm_campaign=moltgrid-webapp)** — one click to an editable workspace: describe changes in plain English, get an instant preview, one-click deploy and host. Modifications made on the platform come with full rebrand & relicense rights.

_Local clone? See [Quick start](#quick-start) below. cenius.ai is the zero-setup path._

## Demo

![MoltGrid demo — command-line tool built with Full-stack app](.github/media/hero.gif)

▶ **[Video walkthrough](https://cenius.ai/marketplace/p/moltgrid?ref=gh&utm_campaign=moltgrid-webapp)** — see the app in action on the cenius.ai project page · [MP4 file](.github/media/demo.mp4)

## Screenshots

<img src=".github/media/shot-1.png" width="32%" alt="MoltGrid command-line tool screenshot 1"/>

## Features

- Persistent local store and snake registry
- Shed cycle logging
- Shed cycle calendar with next-shed prediction
- Feeding log
- Feeding schedule grid
- Vivarium humidity notes
- Today digest
- Input validation and clean-minimal output

## Quick start

```bash
./install.sh   # installs dependencies + seeds demo data
```

See [`INSTALL.md`](INSTALL.md) for full setup and usage instructions.

## Architecture

Full-stack app project, delivered as a complete runnable codebase (16 files). Top-level layout: `tests/`. `install.sh` provisions dependencies and seeds demo data so the app starts with something real to explore. Step-by-step setup guide: [`INSTALL.md`](INSTALL.md).

## Usage guide

Walkthroughs for the five things MoltGrid does. Every command and every output block
below was produced by the shipped `moltdgrid.py`; dates come from a demo store built with
[`demo.sh`](demo.sh), so your own dates will differ.

Set up a shell shortcut first if you like:

```sh
alias mg='python3 moltdgrid.py --store ~/snakes.json'
```

---

### 1. Start the rack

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

### 2. Run a shed cycle

Start when you notice the pre-shed signs; close it when the skin is off. Both accept a
backdate and a note.

_Full guide: [`USAGE.md`](USAGE.md)_

## FAQ

### What does it take to self-host MoltGrid?

Clone this repository and run `./install.sh`, then start the app as described in [`INSTALL.md`](INSTALL.md). MoltGrid is fully self-hostable — no external services are required to try it.

### How do I customise MoltGrid's branding?

Yes. The MIT license lets you remove the original branding and ship under your own name. For a guided approach, [remix it on cenius.ai](https://cenius.ai/marketplace/p/moltgrid?ref=gh&utm_campaign=moltgrid-webapp): you get a fresh build with full rebrand and relicense rights.

### Can I build a business on MoltGrid?

It is. Apache-2.0 licensing means you can build a product on it, sell it, or use it inside a company with no fees. Details: [LICENSE](LICENSE).

### What is MoltGrid built with?

Full-stack app. The full source in this repository is exactly what the app runs. Highlights include feeding schedule grid.

### What if I want to add features to MoltGrid without coding?

[cenius.ai](https://cenius.ai/marketplace/p/moltgrid?ref=gh&utm_campaign=moltgrid-webapp) handles the implementation. Tell it what you want in everyday words, pick up the updated build. No coding needed.

## License & rebranding

Released under the [Apache License 2.0](LICENSE) (© 2026 Cenius AI) — free for personal and commercial use. The Cenius name/logo are trademarks (see NOTICE).

**Need a customized version?** [Remix this app on cenius.ai](https://cenius.ai/marketplace/p/moltgrid?ref=gh&utm_campaign=moltgrid-webapp) — modifications made on the platform come with **full rebrand & relicense rights** over your derivative.

## Built with cenius.ai

This entire application — code, design, seeded demo data — was generated on **[cenius.ai](https://cenius.ai)** from a plain-English description.

- 🚀 [Build your own app on cenius.ai](https://cenius.ai)
- 🎛️ [Remix MoltGrid on the marketplace](https://cenius.ai/marketplace/p/moltgrid?ref=gh&utm_campaign=moltgrid-webapp) — open it in a workspace, prompt for changes, and ship your own version.

More open-source apps: [the Cenius-ai catalog](https://github.com/Cenius-ai) · [showcase index](https://github.com/Cenius-ai/showcase)
