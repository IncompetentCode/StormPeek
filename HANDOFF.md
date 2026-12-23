# StormPeek handoff state

Snapshot of what works, what was tried, what is known to be fragile, and
what is left open. Updated through the Nuitka release switch, the single-exe
loader layout, and the single-instance, startup-logging and console-suppression
work.

## Verified working

- Replay chat extraction, both teams, from any replay folder. Merged from
  the two chat streams with dedupe; 2000+ local replays parsed with zero
  failures in a full batch run.
- BattleTag extraction per replay through the .NET helper; cached.
- Local win-rate collection was removed by decision; the per-match Win/Loss
  chip comes from each replay's own result field.
- Final scoreboard numbers per player from `SScoreResultEvent` tracks,
  cached per replay in `data/scorestats.json`: kills, takedowns, deaths,
  experience, hero damage, siege damage, healing, shielding, time spent
  dead. Per-team experience breakdown from `EndOfGameXPBreakdown`
  (fixed-point by 4096, emitted once per player but identical within a
  team; its sum equals the MetaExperience track). Battle tags copy to the
  clipboard on click.
- Talent choices per player from `TalentChosen` stat events, humanised
  from internal ids, shown in the details vignette.
- Player index alignment for both, via `SPlayerSetupEvent`, cross-checked
  against hero deaths counted from unit events on a real match.
- Clickable portraits opening the player's Heroes Profile page via the
  site's own route, Player/<battletag>/<blizz_id>/<region>.
- Details vignette: overlay panel with only the talent choices, survives
  auto-refresh, closes on backdrop or link.
- Vignette controller: one overlay element driven by `vigMode` and
  `vigIndex`. Every open goes through `openVignette(mode, index)` and
  every close through `closeVignette()`, which are the only writers of
  that state, so a future vignette cannot leave stale state behind: it
  adds a draw branch in `drawVignette` and opens with `openVignette`.
- Side-by-side experience table in the right column above the replay chat
  with per-team minion,
  creep, structure, hero and trickle XP, totals, and the game time each
  team hit level 10 and 20 (earliest LevelUp event per team, from the
  LevelUp stat events); leading side bold, earlier level bold.
- Fonts: headings Metronic for Blizzard (Bold OTF, MaisFontes, test-use
  licence), data Myriad Pro Regular (GitHub mirror fontfen/myriad-pro);
  both local under assets/fonts/, served by the dashboard. They came from
  the web and are committed assets.
- Dashboard: a stage that fills the whole window, in a frameless native
  window with custom minimize/close controls in the header and a top-right
  status chip reporting the live load step. The score table is modelled on the in-game Tab screen
  (team-tinted rows with the recording player's team on the blue "your team"
  side, rows ordered your-team-first so the order matches the footer and
  experience-table labels, column leaders, a team footer carrying the
  win/loss chips, takedowns, level and kills), talents drill-down, color
  coded replay chat,
  local hero portraits, auto port selection with `data/dashboard_port.txt`. The
  healing columns follow the game's split: HEAL is the Healing track (to
  allies) and SELF is the SelfHealing track; protection given to allies is
  still read but not shown. The recording player's row gets a single
  outline around the whole row. The battle tag is shown as its numeric
  suffix only. The talents vignette labels each talent with the level it was
  taken at (1, 4, 7, 10, 13, 16, 20), derived from the chronological
  TalentChosen order. It is a larger table showing level, icon and name;
  icons and descriptions are fetched from the heroes-talents repository and
  cached under `data/talent_icons/` (gitignored). The score table includes a
  mercenary camps column; end-of-match awards appear as badges next to the
  hero name with a hover description; the experience Diff column shows the
  signed difference with the percentage and colour.
- Replay picker: the header carries Last and Open buttons left of the
  separator and credits. Last (the default) follows the newest replay and
  is highlighted while active. Open stops the watch loop for the newest
  replay and opens a native file dialog at the folder holding the newest
  replay; the picked file is pinned and shown, cancelling leaves the view
  frozen, and Last resumes following. The mode travels in the state as
  'mode' and 'pinned_name', and /api/mode carries the same switch as the
  js api so a plain browser page can drive it. webui.run honors HOTS_PORT
  so a second instance can run beside a live one.
- The command line is a single entry point: `python hots.py [folder]`
  opens the dashboard for that folder, or the documents folder when absent.
  The text, JSON, CSV and filter modes and the Tkinter watch window were
  removed as redundant with the UI.
- Header carries the app icon left of the title and a credits button; the
  credits vignette is a centered card listing the author (Sheena, linked to
  her Heroes Profile), the shout-outs, and the build tools as links to their
  project pages.
- New replay data fades in over the main content when a different match is
  rendered. While a replay decodes, the loading dimmer and the ghost emoji
  cover the view and the status line names the file, in Last and Open modes
  alike; a pinned replay is already complete, so the file-changed branch
  never runs and the phase is set at the start of the decode instead. A
  mode change wakes the watcher loop and the page re-polls as soon as the
  switch call returns, so the indicator shows without waiting out the poll
  interval or the stability sleep. While loading, the status chip sits
  centred below the ghost emoji; in other phases it stays in the top-right
  corner.

## Runtime and packaging

- Single instance per installation: each launch writes `data/instance.lock`
  (pid + port). A relaunch checks the locked pid's command line so a
  recycled pid cannot be mistaken for ours, and raises the running window
  to the foreground instead of replacing it. The kill-and-replace path
  remains for a locked process whose window is gone; if the command line
  cannot be read nothing is killed, leaving at worst a duplicate window.
  The lock is per installation, so the dev copy (`data/`) and the release
  build (`%LOCALAPPDATA%\HotsSpy`) can run side by side. There is always
  one live server and one window per installation; an orphaned page
  reloads itself if it loses its server.
- The decoded match is cached in `data/match_cache.json` keyed by the replay
  file's size and timestamp, so restarts skip the replay decode.
- A top-level handler in `hots.py` catches any failure from `main()`: it
  appends the traceback to `data/startup_errors.log`, and under `pythonw`
  also shows a message box with the log path. With a console the exception
  is re-raised so the traceback prints as before.
- The window is frameless by default; `HOTS_FRAMELESS=0` restores the
  standard title bar. Teardown (stop watcher, shut server) runs in a finally
  on window close.
- The release is a Nuitka standalone build by `dev/build_release.ps1`.
  The root `dist/StormPeek/StormPeek.exe` is a small loader (`dev/boot.c`);
  the real executable and its support files, including the assets, talent
  tables, pywebview js and dll files and the .NET tag helper, are in
  `dist/StormPeek/app/`. The loader exists because the OS resolves the
  app's python312.dll import from the executable's own directory before
  any code runs, and that DLL must not sit in the release root. Nuitka won
  the switch over PyInstaller on VirusTotal: the PyInstaller onedir build
  flagged three engines, the Nuitka build is clean. The PyInstaller build
  is kept in `dev/build_release_pyinstaller.ps1` and publishes to
  `dist-pyinstaller`.
- Both exes carry version info 0.1.0.0 and one shared manifest,
  `dev/app.manifest`: asInvoker, system DPI aware, long path aware and
  common controls v6. Nuitka fills the app exe's version info from build
  flags; `dev/boot.rc` gives the loader the same version info and the
  manifest; the build replaces the default manifest Nuitka embeds in the
  app exe with the shared one through mt.exe. The manifest identity
  version, the VERSIONINFO in `dev/boot.rc` and the Nuitka version options
  must be bumped together.

## Deliberate choices worth keeping

- Read-only everywhere. No injection, no memory reading, no synthetic
  input except none at all now that the OCR layer is gone.
- The live screen-OCR layer was removed by owner decision: reading the
  match from the screen was hit-or-miss and pressing Tab mid-match was not
  acceptable. Do not reintroduce it without asking.
- Portraits local, network fetch only in `dev/fetch_heroes.py`.
- Heroes Profile fetch fails closed instead of blocking the UI.
- The no-window (headless) mode was removed by owner decision: the window is
  the thing under test, so the server and watcher live and die with it and
  nothing runs in the background.
- `dev/launch_windowed.ps1` for development: it stops the previous instance
  and reopens the window, so iteration never leaves a console behind.
- Console child processes are launched hidden. The single-instance powershell
  check, the tag helper and taskkill are all console apps; they run with
  `CREATE_NO_WINDOW` (the `NO_WINDOW` flag in `hots.py`) so a double-click
  launch does not flash console windows. `dev/probe_consoles.py` counts them
  during a simulated launch.

## Known fragile points

- Talent names come from `assets/talent_names.json`, the real id -> display name
  table built by `dev/fetch_talent_names.py` from the heroes-talents repository
  (talentTreeId -> name). The HERO_ID_ALIASES and prefix-stripping in
  `hots.py` are only a fallback for ids missing from the table.
- `kills` maps to the SoloKill track (the in-game Kills column, confirmed)
  and `shielding` to ProtectionGivenToAllies. The healing column is the sum
  of the Healing and SelfHealing tracks. Adjust `SCORE_STATUSES` in
  `hots.py` if any mapping proves wrong.
- The Heroes Profile link uses the site's route table
  (`Player/{battletag}/{blizz_id}/{region}` from routes/web.php in the
  open-source repo), with tag, toon id and toon region from the replay.
  Cloudflare blocks automated checks, so confirm by clicking one portrait
  in a real browser; the route match is strong but unobserved.
- The default port is 8899, chosen to stay clear of other local services
  (ComfyUI, the TTS voice server, a FastAPI app have all held 8765). The
  dashboard walks upward if taken and records the port; anything assuming a
  port must read `data/dashboard_port.txt`.
- When stopping processes for testing, identify them precisely: match the
  command line (e.g. `hots.py` / `StormPeek`) or the PID that owns the port,
  rather than killing every `python`/`pythonw`, which also terminates
  unrelated services such as ComfyUI and the TTS server.
- The venv `pythonw.exe` spawns the base interpreter as a child process,
  so one dashboard window appears as two processes. Not a bug.
- The frameless pywebview window is intermittently flaky on this machine:
  it can report "Not Responding" for a few seconds after load (a Windows
  message-pump / accessibility quirk) and recovers on its own. `HOTS_FRAMELESS=0`
  gives a standard title bar if that is preferred.
- pywebview reflects over the js_api object and recurses into every public
  non-callable attribute. The stored window reference on `WindowAPI` is
  therefore underscored (`_window`); making it public made the reflection
  poke the winforms form from a background thread and deadlock against the
  UI thread. Likewise the window icon must be passed to
  `webview.start(icon=...)` so the winforms backend applies it on the UI
  thread; setting `native.Icon` from a background thread deadlocks before
  the message loop starts.
- Cloudflare Turnstile blocks automated access to Heroes Profile. Failed
  attempts: curl_cffi TLS impersonation, headless and headed Chromium with
  stealth patches and automation-flag removal, persistent Chrome profiles,
  clicking the checkbox, waiting past 45 seconds. A real browser passes.

## Open items

- Resolved: the Kills column maps to the SoloKill track and the Heroes
  Profile portrait links open (confirmed for North America; other regions
  untested and cannot be tested here). Lifetime rank and win rate are
  skipped by decision; the portrait link to Heroes Profile is how a player
  sees them. `dev/heroesprofile.py` is kept but no longer called.
- The project is under git. The `.gitignore` excludes the venv, caches,
  logs and build artefacts; `assets/` is committed, `data/` is ignored.
- Playwright and its Chromium download sit in the venv unused at runtime;
  kept by decision for possible future use.
- Open release items are tracked in `TODO.md`: the GitHub publish, which is
  on hold. The code-review hardening list, the Nuitka switch and the
  version info and manifest are complete.

## File map

- `dev/` development-only utilities and launch scripts; end users do not
  need them.
- `hots.py` replay parsing, command line modes, `imp` shim, caches,
  `read_match_stats` for scoreboard numbers and talent picks.
- `webui.py` dashboard server, page, watcher threads.
- `dev/heroesprofile.py` Cloudflare-blocked profile fetch, fails closed.
- `heroassets.py` local portrait lookup; `dev/fetch_heroes.py` downloads them.
- `dev/fetch_talent_names.py` builds `assets/talent_names.json`, `assets/talent_icons.json`
  and `assets/talent_desc.json`, the real talent id -> name / icon / description
  tables from the heroes-talents repository.
- `tools/TagDump` .NET helper reading `replay.server.battlelobby`.
- `dev/build_release.ps1` builds the Nuitka release into `dist/StormPeek`:
  the root exe is a loader compiled from `dev/boot.c`, and the Nuitka build
  goes into `dist/StormPeek/app/`. `dev/build_release_pyinstaller.ps1` is
  the fallback build into `dist-pyinstaller`. `dev/app.manifest` is the
  shared manifest and `dev/boot.rc` holds the loader icon, the manifest
  include and the loader version info. `assets/app_icon.ico` /
  `.png` are the Heroes-of-the-Storm shield with the eye over its center.
- `setup.py` installs, syncs protocols, builds helper, fetches portraits.
- `dev/live_probe.py` diagnostic that proved nothing writes mid-match.
- `assets/` fonts, portraits, emoji and talent tables (committed).
- `data/` writable caches and the talent icon download cache (ignored).
- `dev/test_single_instance.py` checks the raise-on-relaunch behaviour and
  its fallbacks; it opens real windows briefly.
- `dev/test_terminate_previous.py` checks the single-instance command-line
  guard and the replacement flow; it opens real windows briefly.
- `dev/test_startup_errors.py` checks the top-level failure handler and the
  failure flow end to end; it opens real windows briefly.
- `dev/test_vignette.py` drives every vignette path in Chromium through
  Playwright and asserts the vignette state after each step.
- `dev/test_replay_picker.py` checks the Last and Open header buttons end
  to end, including cancelling and confirming the native dialog through
  Win32 messages; it opens real windows briefly.
- `dev/probe_consoles.py` counts the console windows that flash during a
  simulated launch; it opens real windows briefly.
- `dev/launch_windowed.ps1`, `hotspy-live.bat`, `hotspy.bat` entry points.
  `hotspy-live.bat` is the user entry; `dev/launch_windowed.ps1` stops the
  previous instance, opens the same window and probes the port. Launching via
  `cmd /c start` leaves a console behind, so test launches use
  `Start-Process` on `pythonw.exe` directly and wait ~12 s before probing;
  the port the instance bound is in `data/dashboard_port.txt`.

## How to check it still works

1. `powershell -NoProfile -File dev/launch_windowed.ps1` should print the
   dashboard status line and port and open the window.
2. In the window confirm one column of team cards with portraits, chips
   and a talents button per player.
3. Click a talents button: a vignette opens with only that player's
   talent list; close it with the link or the backdrop.
4. In the right column an experience table shows the teams side by side with
   bold leaders and the level 10/20 timings.
5. Click a portrait: a Heroes Profile tab opens for that BattleTag.
6. `python hots.py <replay-folder>` opens the dashboard for that folder.
7. The header shows the app icon left of the title; the credits button
   opens a centered credits card that closes on its backdrop or the close
   link.
8. The header shows Last and Open left of the separator, with Last
   highlighted. Click Open and cancel the dialog: the view stays. Pick an
   older replay: the table shows it. Click Last: the newest replay
   returns and Last is highlighted again.

Automated checks live in `dev/`: `test_single_instance.py`,
`test_terminate_previous.py`, `test_startup_errors.py`, `test_vignette.py`
and `test_replay_picker.py` each open real windows briefly and exit nonzero
on failure;
`probe_consoles.py` checks that a launch shows no console windows.