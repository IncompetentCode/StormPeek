# StormPeek

StormPeek is a Windows desktop dashboard for Heroes of the Storm replays.
It shows match stats, talents, experience, and replay chat without reading
the game screen.

![StormPeek dashboard](docs/screenshot.png)

## Requirements

- Windows with Heroes of the Storm installed.
- For development: Python 3.12+, the .NET SDK, and Pillow for talent asset
  updates.
- For release builds: Visual Studio C++ build tools and the Windows SDK.
- The release also needs Edge WebView2 and the .NET runtime.

## Run

    hotspy-live.bat

To watch another replay folder:

    python hots.py PATH

## Development

    python setup.py
    powershell -NoProfile -File dev/build_release.ps1

To rebuild the current talent tables and bundled WebP icons:

    python dev/fetch_talent_names.py --force

To rebuild the local skin and tint display-name catalog:

    python dev/fetch_skin_names.py --force

The release is written to `dist/StormPeek`. Build output, caches, and replay
data are ignored by Git. See `HANDOFF.md` for testing and architecture
details.

## Credits

Built by [Sheena](https://www.heroesprofile.com/Player/Sheena%2311943/7867359/1).

Shout out to MEDICARE4ALL and DinoWitLaser.

Built with [Python](https://www.python.org/),
[pywebview](https://pywebview.flowrl.com/),
[Mistral 5 Nano](https://docs.mistral.ai/models/mistral-5-nano),
[Pi](https://pi.dev),
[Blizzard heroprotocol](https://github.com/Blizzard/heroprotocol),
[mpyq](https://github.com/ladisp/mpyq),
[Heroes.StormReplayParser](https://www.nuget.org/packages/Heroes.StormReplayParser),
[heroes-assets data](https://github.com/myrddraall/heroes-assets),
[Nexus Compendium skin names](https://nexuscompendium.com/skins),
[Pillow](https://python-pillow.org/),
[Heroes Profile](https://www.heroesprofile.com/),
[Nuitka](https://nuitka.net/), and
[PyInstaller](https://pyinstaller.org/).

## License

StormPeek's original source code is licensed under the MIT License. See
`LICENSE`. Third-party libraries and bundled assets retain their own terms;
see `THIRD_PARTY_NOTICES.md`.
