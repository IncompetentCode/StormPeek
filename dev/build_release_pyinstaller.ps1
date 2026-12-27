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

# Rebuild the helper so the bundled binary includes party values.
& dotnet build "$root\tools\TagDump\TagDump.csproj" -c Release --nologo
if ($LASTEXITCODE -ne 0) {
    throw "tag helper build failed with exit code $LASTEXITCODE"
}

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
    --add-data "$root\assets\talent_icons;assets/talent_icons" `
    --add-data "$root\assets\emoji;assets/emoji" `
    --add-data "$root\assets\audio;assets/audio" `
    --add-data "$root\assets\talent_names.json;assets/." `
    --add-data "$root\assets\talent_icons.json;assets/." `
    --add-data "$root\assets\talent_desc.json;assets/." `
    --add-data "$root\assets\skin_names.json;assets/." `
    --add-data "$root\assets\talent_builds.json;assets/." `
    --add-data "$root\assets\app_icon.ico;assets/." `
    --add-data "$root\assets\app_icon.png;assets/." `
    --add-data "$root\assets\gall_wow.png;assets/." `
    --add-data "$root\tools\TagDump\bin\Release\net10.0;tools/TagDump/bin/Release/net10.0" `
    --hidden-import six `
    --hidden-import audio_metadata `
    --hidden-import heroprotocol.decoders `
    "$root\hots.py"

$dist = Join-Path $root 'dist-pyinstaller\StormPeek'
Copy-Item "$root\LICENSE" "$dist\LICENSE"
Copy-Item "$root\THIRD_PARTY_NOTICES.md" "$dist\THIRD_PARTY_NOTICES.md"

Write-Output "release built at $dist\StormPeek.exe"