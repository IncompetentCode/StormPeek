# StormPeek handoff state

Snapshot of what works, what was tried, what is known to be fragile, and
what is left open. Updated through the direct Nuitka release layout, and the
single-instance, startup-logging and console-suppression work.

## Verified working

- Replay chat extraction, both teams, from any replay folder. Merged from
  the two chat streams with dedupe; 2000+ local replays parsed with zero
  failures in a full batch run.
- BattleTag and party extraction per replay through the .NET helper;
  cached. Party badges use `StormPlayer.PartyValue` from
  `replay.server.battlelobby`. The tag cache is versioned, and cached match
  decodes refresh the party overlay so older caches gain the missing data.
- Local win-rate collection was removed by decision; the per-match Win/Loss
  chip comes from each replay's own result field.
- Final scoreboard numbers per player from `SScoreResultEvent` tracks,
  cached per replay in `data/scorestats.json`: kills, longest kill streak
  (⚔), takedowns, deaths, experience, hero damage, siege damage, damage
  taken, healing, shielding, time spent dead, time on fire, CC applied, and
  stun/root/silence CC breakdown. Time on fire is the player's own
  performance-based On Fire portrait-flame duration, not fire applied to
  enemies. Dead, fire, and CC values are displayed as M:SS. The CC hover
  also notes that slows and stasis are included in the aggregate total.
  Per-team experience breakdown from `EndOfGameXPBreakdown`
  (fixed-point by 4096, emitted once per player but identical within a
  team; its sum equals the MetaExperience track). Battle tags copy to the
  clipboard on click.
- Talent choices per player from `TalentChosen` stat events, with display
  names resolved from the current talent catalog.
- Player index alignment for both, via `SPlayerSetupEvent`, cross-checked
  against hero deaths counted from unit events on a real match.
- Clickable portraits opening the player's Heroes Profile page via the
  site's own route, Player/<battletag>/<blizz_id>/<region>.
- Hero names open the Talents vignette directly; the score table has no
  separate Talents column.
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
  healing columns follow the game's split: 💉 is the direct Healing track
  (to allies) and 🤳 is the direct SelfHealing track. SelfHealing is the
  game's self-healing/self-shielding score, so it can be nonzero without an
  explicit self-healing talent. ProtectionGivenToAllies is read separately
  as allied shielding and is not added to either displayed value. The
  recording player's row gets a single outline around the whole row. The battle tag is shown as its numeric
  suffix only. The talents vignette labels each talent with the level it was
  taken at (1, 4, 7, 10, 13, 16, 20), derived from the chronological
  TalentChosen order. It is a larger table showing level, icon and name;
  names and descriptions come from current heroes-assets data. Icons are
  bundled as WebP files under `assets/talent_icons/` and served locally.
  The score table includes mercenary camps (🙇‍♂️), damage taken (🛡), and
  longest-kill-streak (⚔) columns. The shield column is the direct
  DamageTaken track and appears after SIEGE. Column headers have hover
  descriptions and sort instructions. Native WebView2 validation at the
  app's 1280×720 window request produced a 1266×683 viewport at DPR 1.25
  with no document, body, stage, or scoreboard overflow.
  Group and end-of-match award badges appear on the player/battle-tag line
  with hover descriptions. The local Nexus Compendium catalog shows full
  skin and tint display names next to the hero name, with the raw replay ID
  in the tooltip. Unknown IDs fall back to the raw text; no skin image is
  loaded. The experience Diff column shows the signed difference
  with the percentage and colour.
- Replay picker: the header carries Last and Open buttons left of the
  separator and credits. Last (the default) follows the newest replay and
  is highlighted while active. Open stops the watch loop for the newest
  replay and opens a native file dialog at the folder holding the newest
  replay; the picked file is pinned and shown, cancelling leaves the view
  frozen, and Last resumes following. The left heading changes between
  Most recent game in Last mode and Selected replay in Open mode. The mode
  travels in the state as
  'mode' and 'pinned_name', and /api/mode carries the same switch as the
  js api so a plain browser page can drive it. webui.run honors HOTS_PORT
  so a second instance can run beside a live one.
- The command line is a single entry point: `python hots.py [folder]`
  opens the dashboard for that folder, or the documents folder when absent.
  If the default folder is missing or contains no replays, StormPeek offers
  folder selection or Quit; explicit folder arguments bypass the prompt.
  The text, JSON, CSV and filter modes and the Tkinter watch window were
  removed as redundant with the UI.
- Packaged Windows launches check for Edge WebView2 Runtime and .NET 10
  Desktop Runtime before starting the dashboard. Missing components open a
  setup dialog with per-runtime Install and Download buttons plus Quit.
  Installation downloads the official installer, may request elevation, and
  asks the user to rerun after completion. Download opens the official page
  and asks for a rerun. Development launches can enable the same check with
  `STORMPEEK_CHECK_PREREQS=1`.
- Header carries the app icon left of the title and a credits button; the
  credits vignette is a centered card with a large Metronics StormPeek banner
  below the Gall Cool emoji. It lists the author (Sheena, linked to her Heroes
  Profile), the shout-outs, and build tools as links to their project pages,
  including Mistral 5 Nano and Pi. Its Close control is a prominent button.
- The header Gall Cool emoji toggles to Gall Wow and plays the bundled
  `my_hero_of_the_storm.opus` Easter egg. The credits Gall Cool image starts
  the bundled `hop_on_hots.opus` track with the same Gall Wow and music-popup
  behavior. A second click on either image restores Gall Cool, pauses the
  music, and resets it to the beginning. Both images follow playback state.
  Audio is served from `assets/audio/`; there is no runtime dependency on
  `Z:`. The popup includes a small 24-second looping title banner below the
  volume slider, with the same 64 px width so the controls stay aligned. It
  remains visible above the credits overlay. The right-side stop button
  closes the widget, while pause/play keeps it open and pauses the visualizer
  and title animation. The local metadata endpoint
  reads ID3 titles and Opus TITLE comments from bundled audio only. The
  current Opus tags are `My Hero of the Storm ♥` and `Hop on HotS 🤗`.
- New replay data fades in over the main content when a different match is
  rendered. While a replay decodes or a cached match is being prepared,
  the loading dimmer and ghost emoji cover the view and the status line
  names the file. Both Last and Open mode changes enter the loading phase
  immediately. The page re-polls as soon as the switch call returns, so
  the indicator shows without waiting out the poll interval or stability
  sleep. While loading, the status chip sits centred below the ghost
  emoji; in other phases it stays in the top-right corner.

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
  `dist/StormPeek/StormPeek.exe` is the Nuitka executable, with its DLLs and
  support files beside it. No separate C++ loader is used. The release
  bundles the assets, talent tables, pywebview files, protocol sources, and
  .NET tag helper. The PyInstaller fallback remains in
  `dev/build_release_pyinstaller.ps1` and publishes to `dist-pyinstaller`.
- The release executable carries version info 0.4.0.0 and the shared
  manifest `dev/app.manifest`: asInvoker, system DPI aware, long path aware,
  and common controls v6. Nuitka fills the version info from build flags;
  the build replaces the default manifest with the shared one through
  mt.exe. The manifest identity version and Nuitka version options must be
  bumped together.
- Beta releases with `beta` in the tag are published as full releases and
  marked Latest by `.github/workflows/beta-release-latest.yml`. The workflow
  sets `prerelease:false` and `make_latest:true` and avoids retriggering.

## Deliberate choices worth keeping

- Read-only everywhere. No injection, no memory reading, no synthetic
  input except none at all now that the OCR layer is gone.
- The live screen-OCR layer was removed by owner decision: reading the
  match from the screen was hit-or-miss and pressing Tab mid-match was not
  acceptable. Do not reintroduce it without asking.
- Portraits local, network fetch only in `dev/fetch_heroes.py`.
- Talent icons are local WebP assets. `dev/fetch_talent_names.py` rebuilds
  them from heroes-assets with Pillow; the dashboard does not download them.
- Skin names are local JSON. `dev/fetch_skin_names.py` rebuilds the catalog
  from Nexus Compendium; the dashboard does not call the network at runtime.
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

- Skin names come from `assets/skin_names.json`, built by
  `dev/fetch_skin_names.py` from Nexus Compendium's public skin pages.
  This is a third-party catalog, not a Blizzard API. Unknown or removed
  IDs fall back to the raw `m_skin` identifier. `Random` and missing values
  are omitted because they do not identify a skin.
- Talent names come from `assets/talent_names.json`, the real id -> display name
  table built by `dev/fetch_talent_names.py` from current heroes-assets data
  (talentId and linkId -> name, icon, and description). It contains the current
  live catalog only. The HERO_ID_ALIASES and prefix-stripping in `hots.py` are
  only a fallback for ids missing from the table.
  `assets/talent_builds.json` stores each hero's seven tier lists and aliases;
  the talents vignette copies the resulting `[T...,Hero]` build code. Rows with
  fewer than seven recorded picks leave the copy control disabled.
- `kills` maps to the SoloKill track (the in-game Kills column, confirmed),
  `highest_kill_streak` maps to HighestKillStreak, `damage_taken` maps to the
  direct DamageTaken track, and `shielding` maps to ProtectionGivenToAllies.
  `self_healing` maps to SelfHealing and includes the game's self-shielding
  score. `shielding` maps separately to ProtectionGivenToAllies. Do not add
  those tracks: allied shielding is not self-healing, and scoring quirks can
  attribute related effects to more than one track.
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
- `audio_metadata.py` standard-library ID3 and Opus track-title reader.
- `dev/heroesprofile.py` Cloudflare-blocked profile fetch, fails closed.
- `heroassets.py` local portrait lookup; `dev/fetch_heroes.py` downloads them.
- `dev/fetch_talent_names.py` builds `assets/talent_names.json`,
  `assets/talent_icons.json` and `assets/talent_desc.json` from current
  heroes-assets data. It also crops the WebP sheets into
  `assets/talent_icons/`; Pillow is required for that update.
- `dev/fetch_skin_names.py` builds `assets/skin_names.json` from the
  Nexus Compendium skin and tint pages. The dashboard embeds this local
  catalog and retains raw IDs as a fallback.
- `tools/TagDump` .NET helper reading `replay.server.battlelobby`.
- `dev/build_release.ps1` builds the Nuitka release directly into
  `dist/StormPeek`. `dev/build_release_pyinstaller.ps1` is the fallback
  build into `dist-pyinstaller`. `dev/app.manifest` is the shared manifest.
  `assets/app_icon.ico` / `.png` use the `gall_cool` emoji (`:gallcool:`)
  from the live `heroes-assets` `GallEmoticonPack2` sheet.
- `setup.py` installs, syncs protocols, builds helper, fetches portraits.
- `dev/live_probe.py` diagnostic that proved nothing writes mid-match.
- `assets/` fonts, portraits, emoji, audio, talent tables, and WebP talent
  icons (committed). The MP3 files in `assets/audio/` play when
  **MEDICARE4ALL** or **DinoWitLaser** is clicked in the credits page.
  `assets/gall_wow.png` is the `gall_surprised` (`:gallwow:`) image; the
  header and credits Easter-egg tracks are `my_hero_of_the_storm.opus` and
  `hop_on_hots.opus`. While either track plays, a compact pastel visualizer
  with 40 logarithmically spaced bands and a volume slider appears left of
  **Last**. A 4096-point
  FFT feeds per-band recent-range calibration in the dB domain. Each band
  tracks its own floor and ceiling, keeps 3 dB of peak headroom, and gently
  recenters sustained levels so loud passages do not pin the display at 1.0.
  The popup overlays the header without changing its height. Pause keeps it
  open, and stop closes it. The icon has no hover title.
- `data/` writable replay and dashboard caches (ignored).
- `dev/test_single_instance.py` checks the raise-on-relaunch behaviour and
  its fallbacks; it opens real windows briefly.
- `dev/test_terminate_previous.py` checks the single-instance command-line
  guard and the replacement flow; it opens real windows briefly.
- `dev/test_startup_errors.py` checks the top-level failure handler and the
  failure flow end to end; it opens real windows briefly.
- `dev/test_vignette.py` drives every vignette path and the music popup in
  Chromium through Playwright and asserts the state after each step.
- `dev/test_credits.py` checks the credits banner, bundled assets, new credit
  links, close-button styling, and viewport fit without starting a dashboard.
- `dev/test_music_track.py` checks ID3 and Opus metadata, the isolated local
  endpoint, the scrolling title banner, and playback layout without starting
  the normal dashboard.
- `dev/test_kill_streak.py` checks the HighestKillStreak mapping, the ⚔
  column, sorting, tooltips, and cached-row refresh.
- `dev/test_damage_taken.py` checks the DamageTaken mapping, cache refresh,
  emoji column placement, values, tooltips, sorting, table width, and the
  self-healing/shielding tooltip.
- `dev/test_skin_names.py` checks local display-name lookup, variant and
  fallback text, badge placement, and browser layout without starting a
  dashboard.
- `dev/test_replay_picker.py` checks the Last and Open header buttons end
  to end, including cancelling and confirming the native dialog through
  Win32 messages; it opens real windows briefly.
- `dev/probe_consoles.py` counts the console windows that flash during a
  simulated launch; it opens real windows briefly.
- `dev/launch_windowed.ps1` and `stormpeek-dev.bat` are the development
  entry points. `stormpeek-dev.bat` is the user entry; `dev/launch_windowed.ps1`
  stops the previous instance, opens the same window and probes the port.
  Launching via `cmd /c start` leaves a console behind, so test launches use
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
   opens a centered credits card that closes on its backdrop or Close button.
8. The header shows Last and Open left of the separator, with Last
   highlighted. Click Open and cancel the dialog: the view stays. Pick an
   older replay: the table shows it. Click Last: the newest replay
   returns and Last is highlighted again.

Automated checks live in `dev/`: `test_single_instance.py`,
`test_terminate_previous.py`, `test_startup_errors.py`, `test_vignette.py`
and `test_replay_picker.py` each open real windows briefly and exit nonzero
on failure;
`probe_consoles.py` checks that a launch shows no console windows.
`test_credits.py`, `test_music_track.py`, `test_skin_names.py`,
`test_kill_streak.py`, `test_damage_taken.py`, `test_mode_loading.py`,
`test_party_indicator.py`, and `test_talent_build.py` use direct browser pages
and do not start a dashboard.