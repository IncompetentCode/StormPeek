# Build the directory-based release executable with PyInstaller. The
# canonical release build is the Nuitka one in dev/build_release.ps1;
# this is kept as the fallback and publishes to dist-pyinstaller so it
# never clobbers dist/StormPeek. Requires pyinstaller in the venv.
#
# The heroprotocol library loads its protocol tables from disk by file path,
# so the needed .py sources are shipped as data. Only recent protocol builds
# are bundled (the replay library's oldest builds are ~92k) to keep the
# executable small; older replays fall back to the nearest shipped build.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root '.venv\Scripts\python.exe'
$hpv = & $py -c "import heroprotocol.versions, os; print(os.path.dirname(heroprotocol.versions.__file__))"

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

& $py -m PyInstaller --noconfirm --clean --windowed --name StormPeek `
    --distpath "$root\dist-pyinstaller" `
    --icon "$root\assets\app_icon.ico" `
    --add-data "$stage;heroprotocol/versions" `
    --add-data "$root\assets\fonts;assets/fonts" `
    --add-data "$root\assets\hero_portraits;assets/hero_portraits" `
    --add-data "$root\assets\emoji;assets/emoji" `
    --add-data "$root\assets\talent_names.json;assets/." `
    --add-data "$root\assets\talent_icons.json;assets/." `
    --add-data "$root\assets\talent_desc.json;assets/." `
    --add-data "$root\assets\app_icon.ico;assets/." `
    --add-data "$root\assets\app_icon.png;assets/." `
    --add-data "$root\tools\TagDump\bin\Release\net10.0;tools/TagDump/bin/Release/net10.0" `
    --hidden-import six `
    --hidden-import heroprotocol.decoders `
    "$root\hots.py"

Write-Output "release built at $root\dist-pyinstaller\StormPeek\StormPeek.exe"