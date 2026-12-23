# StormPeek

A desktop companion for Heroes of the Storm. It shows your most recent match
next to the replay chat, laid out like the in-game score screen, and can
extract chat, battle tags and win rates from your saved replay library.

![StormPeek dashboard](docs/screenshot.png)

## Requirements

- Windows with a Heroes of the Storm client installed.
- Python 3.12 or newer. The project ships a virtualenv in `.venv`.
- .NET SDK, only to build the BattleTag helper in `tools/TagDump`.

## Setup

    python setup.py

Installs dependencies, syncs the heroprotocol protocol tables, builds the tag
helper and downloads the hero portrait set. Every step is safe to re-run.

Then build the talent name table once (needs network, safe to re-run):

    python dev/fetch_talent_names.py

## Running

    hotspy-live.bat                 # dashboard in its own fixed-size window
    powershell -NoProfile -File dev/launch_windowed.ps1   # dev restart with window
    python hots.py PATH ...         # dashboard watching another folder

The dashboard opens as a native 1280x720 window and serves the page on
localhost; the bound port is written to `data/dashboard_port.txt`. One
instance runs per installation; launching again brings the running window
to the front. The dev copy and the release build keep separate data under
`data/` and `%LOCALAPPDATA%\HotsSpy`, so they can run side by side.

`python hots.py PATH ...` opens the dashboard for another folder; with no
argument it watches the documents folder. The dashboard is the whole
interface: the earlier text, JSON and CSV extraction modes and the older
Tkinter watch window were removed because the UI covers what they did.

## The interface

The stage fills the window. While a replay loads, a dimmed overlay and an
animated Ghost Boogie emoji are shown, then fade out as the data arrives.

- Score table (left), modelled on the in-game Tab screen. Rows are tinted by
  team relative to the recording player (your team on top, blue; enemy below,
  red), with a glowing outline around your own row. Columns show kill
  participation, kills, takedowns, deaths, hero damage, siege damage, healing
  (to allies), self-healing, experience, time spent dead and mercenary camps
  captured; the column leader is highlighted. Clicking a column header sorts
  it (descending, then ascending, then off). Award badges appear next to the
  hero name and explain themselves on hover. The battle tag shows only its
  numeric suffix; clicking it copies the full tag.
- Experience table (top right) compares the two teams on minion, creep,
  structure, hero and trickle XP plus totals and the level 10/20 timings, with
  a signed Diff column (green when ahead, red when behind; inverted for the
  level timers).
- Replay chat (right), colour coded per player.
- The talents button opens a vignette listing that player's talent choices by
  level, with icon, name and in-game description.

Headings use Metronic for Blizzard and body text Myriad Pro, both served from
`assets/fonts/`. Portraits link to each player's Heroes Profile page.

## How data is collected

Read-only, from the replay file; nothing is written to the game.

- Scoreboard numbers are named per-player tracks in `SScoreResultEvent`; the
  last event wins. `kills` is the SoloKill track, healing is the sum of the
  Healing and SelfHealing tracks. See `SCORE_STATUSES` in `hots.py`.
- Talent choices come from `TalentChosen` events; names are resolved from
  `assets/talent_names.json` (built by `dev/fetch_talent_names.py`).
- `.StormReplay` files are MPQ archives read with `mpyq` and decoded with
  Blizzard's `heroprotocol`; `setup.py` refreshes the protocol tables.
- Chat is merged from the game and message event streams.
- Battle tags come from `replay.server.battlelobby` via the .NET helper and
  are cached in `data/battletags.json`.

## Layout

- `hots.py`, `webui.py`, `heroassets.py` — the application.
- `assets/` — fonts, portraits, emoji and talent tables (committed).
- `data/` — writable caches and the talent icon download cache (ignored).
- `dev/` — development-only utilities and launch scripts.
- `tools/TagDump` — the .NET BattleTag helper.
- `dist/StormPeek/` — the release build folder (see `dev/build_release.ps1`).

## Notes

- Lifetime rank and win rate are not fetched; clicking a portrait opens the
  player's Heroes Profile page. `dev/heroesprofile.py` is kept but unused.
- `watch_errors.log` is written when a dashboard callback raises.
- `startup_errors.log` is written when the app fails; under `pythonw` a
  message box also shows the log path.
- The release build bundles the assets and the tag helper; it still needs the
  Edge WebView2 runtime for the window and the .NET runtime for battle tags.