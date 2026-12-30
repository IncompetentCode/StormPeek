# StormPeek

Clicked off the score screen by mistake?
Don't want to load a replay just to look up one thing?
Too lazy to open up heroesprofile.com?
Ever wonder what the enemy team was saying about you behind your back?

StormPeek has you covered. It's a Windows desktop dashboard for Heroes of
the Storm that parses replay files and shows match stats, talents,
experience, and replay chat.

No telemetry, no ads, open source.

![StormPeek dashboard showing a completed match](docs/screenshot.webp)

See [CHANGELOG.md](CHANGELOG.md) for release history.

## Requirements

- Windows with Heroes of the Storm installed.
- For the packaged app: [Edge WebView2 Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/)
  and the [.NET 10 Runtime](https://dotnet.microsoft.com/download/dotnet/10.0).
  The .NET runtime is needed by the bundled BattleTag helper.
- For development only: Python 3.12+, the .NET SDK, and Pillow for talent
  asset updates.
- For release builds only: Visual Studio C++ build tools and the Windows SDK.

## Run the packaged app

1. Download and extract the complete `StormPeek` release folder. Keep
   `StormPeek.exe` and all accompanying files together. In the repository,
   the package is `dist/StormPeek`.
2. Install Edge WebView2 Runtime and the .NET 10 Runtime if they are not
   already installed.
3. Double-click `StormPeek.exe` (`dist/StormPeek/StormPeek.exe` in the
   repository).

> **Antivirus note:** The VirusTotal/Microsoft Defender
> `Trojan:Win32/Wacatac.B!ml` detection for `StormPeek.exe` is being reviewed
> as a false positive. Resolution is in progress.

The app opens the newest replay in the Heroes of the Storm documents folder.
Use **Open** to choose a replay from another folder, and **Last** to return
to the newest replay. Python and the development tools are not needed when
you use the packaged app.

## Development

For a source checkout, install the development requirements and run:

    python setup.py
    python hots.py [PATH]

`stormpeek-dev.bat` is the development launcher. It is not needed for the
packaged app.

To build the release:

    powershell -NoProfile -File dev/build_release.ps1

To rebuild the current talent tables and bundled WebP icons:

    python dev/fetch_talent_names.py --force

To rebuild only the offline talent build-code catalog:

    python dev/fetch_talent_names.py --builds-only

To rebuild the local skin and tint display-name catalog:

    python dev/fetch_skin_names.py --force

The release is written to `dist/StormPeek`. Build output, caches, and replay
data are ignored by Git. See `HANDOFF.md` for testing and architecture
details.

## Credits

Built by [Sheena](https://www.heroesprofile.com/Player/Sheena%2311943/7867359/1).

Shout out to MEDICARE4ALL, DinoWitLaser, BonClay, TheBloodHawk, empy,
Labyrinth, Lukielau, Prolith, ScorpioN, AngryPanda, and JackJack🐶.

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
