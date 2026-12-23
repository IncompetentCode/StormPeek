# StormPeek TODO

Open items from the code review and the release work. Not ordered by priority.

## Hardening (from code review)

- [x] `_terminate_previous` kills whatever PID is in `data/instance.lock`.
  Verify the PID's command line before killing so a recycled PID cannot
  kill an unrelated process.
- [x] Add a startup log or a top-level exception handler that writes to a
  file. `pythonw` has no console, so startup failures are currently
  invisible.
- [x] The talents and credits vignettes share one overlay element. Any
  future vignette must reset `vigMode` on close.
  Done structurally: `openVignette(mode, index)` and `closeVignette()`
  are the only writers of the vignette state.
- [x] Provide a way to launch without terminating the existing instance, so
  testing the release exe does not replace the dev window.
  Done: a relaunch now raises the running window instead of replacing it,
  and dev and release keep separate locks and data directories, so testing
  the exe never touches the dev window.

## Release

- [x] Switch the build to Nuitka and compare the VirusTotal result. The
  onedir PyInstaller build still flags four engines.
  Done: Nuitka standalone is the release build; VirusTotal flags three
  engines on the PyInstaller exe and none on the Nuitka one.
- [x] Add version info and a manifest and wire them into
  `dev/build_release.ps1`. Nuitka's `--file-version`, `--product-version`,
  `--product-name`, `--file-description` and `--copyright` options fill the
  app exe's version info. Nuitka embeds a default manifest (asInvoker, long
  path aware, common controls v6) without DPI awareness, so the build
  replaces it with `dev/app.manifest` through mt.exe. The loader exe takes
  the same manifest and version info from `dev/boot.rc`.
- [ ] Publish to GitHub (on hold): create the repo, push the single
  `0.1 beta` commit and the `v0.1-beta` tag.