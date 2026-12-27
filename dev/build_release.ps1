# Build the release with Nuitka (standalone directory). Publishes to
# dist\StormPeek\StormPeek.exe with all required files beside it.
# The Nuitka executable is used directly; no separate launcher is needed.
# Requires nuitka in the venv; Nuitka finds the MSVC compiler itself.
#
# The PyInstaller fallback remains in dev/build_release_pyinstaller.ps1 and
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
# Version info and the manifest: Nuitka takes the version info from the
# options below. The build replaces the default manifest Nuitka embeds
# with dev/app.manifest through mt.exe.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root '.venv\Scripts\python.exe'
$sp = & $py -c "import sysconfig; print(sysconfig.get_paths()['purelib'])"
$hpv = & $py -c "import heroprotocol.versions, os; print(os.path.dirname(heroprotocol.versions.__file__))"

# Rebuild the helper so the bundled binary includes party values.
& dotnet build "$root\tools\TagDump\TagDump.csproj" -c Release --nologo
if ($LASTEXITCODE -ne 0) {
    throw "tag helper build failed with exit code $LASTEXITCODE"
}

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
    --file-version=0.2.0.0 `
    --product-version=0.2.0.0 `
    --file-description=StormPeek `
    --copyright="Copyright (c) 2026 Sheena" `
    --enable-plugin=tk-inter `
    --include-raw-dir="$stage=heroprotocol/versions" `
    --include-data-dir="$root\assets\fonts=assets/fonts" `
    --include-data-dir="$root\assets\hero_portraits=assets/hero_portraits" `
    --include-data-dir="$root\assets\talent_icons=assets/talent_icons" `
    --include-data-dir="$root\assets\emoji=assets/emoji" `
    --include-data-dir="$root\assets\audio=assets/audio" `
    --include-raw-dir="$root\tools\TagDump\bin\Release\net10.0=tools/TagDump/bin/Release/net10.0" `
    --include-data-dir="$sp\webview\js=webview/js" `
    --include-data-dir="$sp\webview\lib=webview/lib" `
    --include-data-files="$root\assets\app_icon.ico=assets/app_icon.ico" `
    --include-data-files="$root\assets\app_icon.png=assets/app_icon.png" `
    --include-data-files="$root\assets\gall_wow.png=assets/gall_wow.png" `
    --include-data-files="$root\assets\talent_names.json=assets/talent_names.json" `
    --include-data-files="$root\assets\talent_icons.json=assets/talent_icons.json" `
    --include-data-files="$root\assets\talent_desc.json=assets/talent_desc.json" `
    --include-data-files="$root\assets\skin_names.json=assets/skin_names.json" `
    --include-data-files="$root\assets\talent_builds.json=assets/talent_builds.json" `
    --include-module=heroprotocol.decoders `
    --include-module=audio_metadata `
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

# Publish the Nuitka output directly. Its executable and DLLs stay together,
# so no custom loader is required.
$built = Join-Path $root 'build\nuitka\hots.dist'
$dist = Join-Path $root 'dist\StormPeek'

if (Test-Path $dist) {
    Remove-Item $dist -Recurse -Force
}
New-Item -ItemType Directory -Path (Split-Path -Parent $dist) -Force | Out-Null
Move-Item $built $dist

# Replace the default manifest Nuitka embeds with the shared one. mt.exe
# ships with the Windows SDK; pick the newest x64 copy.
$mt = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\mt.exe" |
    Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
if (-not $mt) { throw "mt.exe not found under the Windows SDK" }
& $mt /nologo /manifest "$root\dev\app.manifest" `
    "/outputresource:$dist\StormPeek.exe;1"
if ($LASTEXITCODE -ne 0) { throw "manifest embed failed" }

Copy-Item "$root\LICENSE" "$dist\LICENSE"
Copy-Item "$root\THIRD_PARTY_NOTICES.md" "$dist\THIRD_PARTY_NOTICES.md"

Write-Output "release built at $dist\StormPeek.exe"