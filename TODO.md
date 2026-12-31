# StormPeek TODO

Open items from the code review and the release work. Not ordered by priority.

## Planned features

- [ ] Data graphing
- [x] Automatically detect missing prerequisites and offer optional install
  or download links for Edge WebView2 Runtime and the .NET 10 Desktop Runtime.
- [x] Make replay chat selectable.
- [ ] Optimize dashboard and packaged application performance.
- [x] Add more Easter eggs.
- [x] Add more shoutouts.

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

- [x] Switch the release build to Nuitka. The PyInstaller fallback remains
  available in `dev/build_release_pyinstaller.ps1`.
- [x] Add version info and a manifest and wire them into
  `dev/build_release.ps1`. Nuitka's `--file-version`, `--product-version`,
  `--product-name`, `--file-description` and `--copyright` options fill the
  executable's version info. The build replaces Nuitka's default manifest
  with `dev/app.manifest` through mt.exe.
- [x] Verify the release executable on VirusTotal after removing the custom
  C++ launcher. The scanned Nuitka executable had 0 malicious and 0
  suspicious detections; one engine failed and four did not support the
  file type.
- [x] Publish `v0.1-beta` and `v0.2-beta` to GitHub with their Nuitka zip
  assets.