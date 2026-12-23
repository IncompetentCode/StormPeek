# Build the release with Nuitka (standalone directory). Publishes to
# dist\StormPeek\StormPeek.exe bundling the fonts, portraits, emoji,
# talent tables, the pywebview js and dll files and the .NET tag helper.
# Requires nuitka in the venv; Nuitka finds the MSVC compiler itself.
#
# Layout: the root holds a single loader exe (dev/boot.c); the entire
# Nuitka build, untouched, goes to app\. The loader exists because the OS
# resolves the app's python312.dll import from the executable's own
# directory before any code runs, and that DLL must not sit in the root.
# Keeping the build intact in app\ means every default search path, which
# is the executable's own directory, resolves without runtime fix-ups.
#
# Nuitka won the switch over PyInstaller on VirusTotal: the PyInstaller
# build flagged three engines, the Nuitka build is clean. The old
# PyInstaller build remains in dev/build_release_pyinstaller.ps1 and
# publishes to dist-pyinstaller.
#
# The heroprotocol protocol files ship as data, as in the PyInstaller
# build; only recent builds (~90000 and newer) are bundled to keep the
# output small. Older replays fall back to the nearest shipped build.
# Nuitka does not set sys.frozen; hots.py detects the build through the
# __compiled__ attribute instead.
#
# Raw dirs are used where the default data-dir inclusion would drop
# files it needs: it skips .py, .exe and .dll, which would lose the
# protocol sources and the tag helper binaries. webview/lib stays a
# data-dir on purpose: Nuitka's standalone DLL collector already picks
# up its x64 binaries, and a raw dir would conflict with them.
#
# Version info and the manifest: the loader exe takes both from
# dev/boot.rc (which includes dev/app.manifest). The app exe takes its
# version info from the Nuitka options below, and the build replaces the
# manifest Nuitka embeds by default with dev/app.manifest through
# mt.exe, so both exes carry the same manifest.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root '.venv\Scripts\python.exe'
$sp = & $py -c "import sysconfig; print(sysconfig.get_paths()['purelib'])"
$hpv = & $py -c "import heroprotocol.versions, os; print(os.path.dirname(heroprotocol.versions.__file__))"

# Stage the recent protocol builds, same as dev/build_release.ps1.
$stage = Join-Path $root 'build\protoset'
Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $stage | Out-Null
& $py -c "
import os, re, shutil
vp = r'$hpv'
stage = r'$stage'
for f in os.listdir(vp):
    m = re.match(r'protocol(\d+)\.py$', f)
    if m and int(m.group(1)) >= 90000:
        shutil.copy(os.path.join(vp, f), os.path.join(stage, f))
"

& $py -m nuitka `
    --mode=standalone `
    --output-dir="$root\build\nuitka" `
    --output-filename=StormPeek.exe `
    --windows-console-mode=disable `
    --windows-icon-from-ico="$root\assets\app_icon.ico" `
    --product-name=StormPeek `
    --file-version=0.1.0.0 `
    --product-version=0.1.0.0 `
    --file-description=StormPeek `
    --copyright="Copyright (c) 2026 Sheena" `
    --enable-plugin=tk-inter `
    --include-raw-dir="$stage=heroprotocol/versions" `
    --include-data-dir="$root\assets\fonts=assets/fonts" `
    --include-data-dir="$root\assets\hero_portraits=assets/hero_portraits" `
    --include-data-dir="$root\assets\emoji=assets/emoji" `
    --include-raw-dir="$root\tools\TagDump\bin\Release\net10.0=tools/TagDump/bin/Release/net10.0" `
    --include-data-dir="$sp\webview\js=webview/js" `
    --include-data-dir="$sp\webview\lib=webview/lib" `
    --include-data-files="$root\assets\app_icon.ico=assets/app_icon.ico" `
    --include-data-files="$root\assets\app_icon.png=assets/app_icon.png" `
    --include-data-files="$root\assets\talent_names.json=assets/talent_names.json" `
    --include-data-files="$root\assets\talent_icons.json=assets/talent_icons.json" `
    --include-data-files="$root\assets\talent_desc.json=assets/talent_desc.json" `
    --include-module=heroprotocol.decoders `
    --include-module=six `
    --include-module=mpyq `
    --include-module=clr `
    --include-package=clr_loader `
    --include-package=pythonnet `
    --remove-output `
    --assume-yes-for-downloads `
    "$root\hots.py"
if ($LASTEXITCODE -ne 0) {
    throw "nuitka build failed with exit code $LASTEXITCODE"
}

# Publish into dist\StormPeek: the loader in the root and the entire
# Nuitka build, untouched, in app\.
$built = Join-Path $root 'build\nuitka\hots.dist'
$dist = Join-Path $root 'dist\StormPeek'

if (Test-Path $dist) {
    Remove-Item $dist -Recurse -Force
}
New-Item -ItemType Directory -Path $dist | Out-Null
Move-Item $built (Join-Path $dist 'app')

# Replace the default manifest Nuitka embeds with the shared one. mt.exe
# ships with the Windows SDK next to rc.exe but is not on PATH after
# vcvars, so pick the newest SDK x64 copy.
$mt = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\mt.exe" |
    Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
if (-not $mt) { throw "mt.exe not found under the Windows SDK" }
& $mt /nologo /manifest "$root\dev\app.manifest" `
    "/outputresource:$dist\app\StormPeek.exe;1"
if ($LASTEXITCODE -ne 0) { throw "manifest embed failed" }

# Compile the loader into the root. Import the vcvars environment so rc and
# cl run directly; vswhere locates the toolchain.
$vswhere = Join-Path ${env:ProgramFiles(x86)} `
    'Microsoft Visual Studio\Installer\vswhere.exe'
$vsPath = (& $vswhere -latest -property installationPath)
$vcvars = Join-Path $vsPath 'VC\Auxiliary\Build\vcvars64.bat'
cmd /c "`"$vcvars`" >nul 2>&1 && set" | ForEach-Object {
    if ($_ -match '^([^=]+)=(.*)$') {
        Set-Item -Path "env:$($matches[1])" -Value $matches[2]
    }
}

Push-Location $root
try {
    & rc /nologo /fo "$root\build\boot.res" "$root\dev\boot.rc"
    if ($LASTEXITCODE -ne 0) { throw "resource compile failed" }
    & cl /nologo /O2 /W3 /Fe"$dist\StormPeek.exe" "$root\dev\boot.c" `
        "$root\build\boot.res" /link /SUBSYSTEM:WINDOWS user32.lib
    if ($LASTEXITCODE -ne 0) { throw "loader compile failed" }
    Remove-Item "$root\boot.obj" -ErrorAction SilentlyContinue
} finally {
    Pop-Location
}

Write-Output "release built at $dist\StormPeek.exe"