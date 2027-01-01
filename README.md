<h1 align="center"><a href="https://lovelessgaming.com/tools/loveless-console/"><img src=".github/readme/banner.gif" width="100%" alt="Loveless Mod Console"></a></h1>

<p align="center">
  <a href="https://github.com/Loveless-Gaming/loveless-console/releases/latest"><img src=".github/readme/btn-download.png" height="40" alt="Download"></a>
  <a href="https://lovelessgaming.com/tools/loveless-console/"><img src=".github/readme/btn-about.png" height="40" alt="About"></a>
  <a href="CHANGELOG.md"><img src=".github/readme/btn-changelog.png" height="40" alt="Changelog"></a>
  <a href="https://discord.gg/qcmgVa2Fx6"><img src=".github/readme/btn-discord.png" height="40" alt="Discord"></a>
</p>

One console for 18 modded PC games: a live log while you play, a check of your setup before you start, and crashes explained in plain language.

This page holds the downloads, the release notes and the source. What changed in each version is in the [changelog](CHANGELOG.md).

![The live window: load steps, errors with the name of the mod, and a crash with the first mod in the stack](screenshots/live.png)

## <img src=".github/readme/ico-games.png" width="28" alt=""> Games

| Done (tested in real play sessions) | Beta (needs more play time) |
|---|---|
| <img src=".github/readme/game-stalker-gamma.png" width="32" align="top" alt=""> S.T.A.L.K.E.R. G.A.M.M.A. | <img src=".github/readme/game-kcd2.png" width="32" align="top" alt=""> Kingdom Come: Deliverance II |
| <img src=".github/readme/game-terraria.png" width="32" align="top" alt=""> Terraria (tModLoader) | <img src=".github/readme/game-kenshi.png" width="32" align="top" alt=""> Kenshi |
| <img src=".github/readme/game-elden-ring.png" width="32" align="top" alt=""> Elden Ring (Convergence) | <img src=".github/readme/game-rimworld.png" width="32" align="top" alt=""> RimWorld |
| <img src=".github/readme/game-mass-effect-le.png" width="32" align="top" alt=""> Mass Effect Legendary Edition | <img src=".github/readme/game-lorerim.png" width="32" align="top" alt=""> Skyrim Special Edition (LoreRim) |
| | <img src=".github/readme/game-cyberpunk-2077.png" width="32" align="top" alt=""> Cyberpunk 2077 |
| | <img src=".github/readme/game-fs25.png" width="32" align="top" alt=""> Farming Simulator 25 |
| | <img src=".github/readme/game-vein.png" width="32" align="top" alt=""> VEIN |
| | <img src=".github/readme/game-subnautica.png" width="32" align="top" alt=""> Subnautica |
| | <img src=".github/readme/game-sons-of-the-forest.png" width="32" align="top" alt=""> Sons of the Forest |
| | <img src=".github/readme/game-going-medieval.png" width="32" align="top" alt=""> Going Medieval |
| | <img src=".github/readme/game-other.png" width="32" align="top" alt=""> Hellgate: London |
| | <img src=".github/readme/game-other.png" width="32" align="top" alt=""> State of Decay 2 |
| | <img src=".github/readme/game-other.png" width="32" align="top" alt=""> The Sims 3 |
| | <img src=".github/readme/game-other.png" width="32" align="top" alt=""> Starship Troopers: Terran Command |

## <img src=".github/readme/ico-start.png" width="28" alt=""> Start

1. Download `Loveless-Mod-Console-<version>-win64.zip` and unzip the whole folder anywhere you like. There's nothing to install.
2. Double-click the `.bat` file of your game, for example `Terraria Console.bat`.
3. Start your game. Press `?` in the console for the keys: they're the same in every game.

For Windows, 64-bit. The README in the zip explains the rest, game by game.

Coming from 2.0.0? Close the console, unzip the new version to a new place, and move the `data` folder from the old one next to the new `.bat` files. Then delete the old folder. After that, updates come in by themselves.

## <img src=".github/readme/ico-shield.png" width="28" alt=""> Before you download

- **Windows doesn't know it.** It has no paid Windows certificate, so Windows may show a blue "Windows protected your PC" window the first time: click **More info**, then **Run anyway**. To check your download, run `Get-FileHash <the zip>` in PowerShell and compare the result with `SHA256SUMS.txt` next to the zip.
- **It reads, it doesn't change.** Your game, mods and saves stay as they are; everything it writes goes into the `data` folder next to the program. There are two exceptions. The Hellgate: London character editor (`E`) changes a save, but only when you confirm it, with the game closed, and after copying the save to `data`. And for Kenshi, it moves the log of the Sentient Sands mod aside once that log passes 20 MB; `"side_log_max_mb": 0` in the settings turns that off.
- **When it goes online:** to look for a new version of itself (while it is open and no game runs, at most every 6 hours), and when you ask for the online check (`O`), which sends only public mod numbers. No account, no statistics. GitHub sees your internet address, as with any download.
- **It updates itself.** Only versions signed by Loveless Gaming are accepted, they go in at the next start, and the version before is kept. `+` in the console looks now, goes back to the version before, or switches updates off (`+`, then `o`). 2.0.0 doesn't do this.
- **`Enable-CrashDumps.bat` is optional** and never runs by itself. It changes one Windows setting, so Windows keeps a small file when a program crashes. That helps the console name what crashed.

## <img src=".github/readme/ico-tools.png" width="28" alt=""> What it does

- Shows one line per event while you play, with the noise filtered out, the mod behind it where the log tells, and what to do.
- Checks your setup before you play: missing mods and dependencies, load order, duplicates, and known problems of each game.
- Explains a crash in plain language: how far the game got, the likely mods, the crash dump and what Windows logged.
- Remembers your last good setup, and lists what changed since then.
- Backs up your saves while you play, in the games where it can.
- Makes a share file for getting help, with your name, PC name, Steam IDs and folder paths removed.
- Edits a Hellgate: London character: palladium, unspent stat and skill points, and attributes.

| Before you play | After a crash |
|---|---|
| ![The check found one mod that is not installed and one missing dependency, each with what to do](screenshots/check.png) | ![The report: what stopped the game, how far it got, and the failed world generation](screenshots/report.png) |

The pictures show the program's own output for a made-up Terraria setup. The mods in it don't exist.

## <img src=".github/readme/ico-start.png" width="28" alt=""> Run it from the source

1. Install [Python](https://www.python.org/downloads/) 3.8 or newer and tick "Add python.exe to PATH". The console needs nothing else.
2. Get the source: **Code**, then **Download ZIP**, and unzip it. Or run `git clone https://github.com/Loveless-Gaming/loveless-console`.
3. Double-click the `.bat` file of your game, or `Loveless Console.bat` for a menu.

`py -m loveless_console --help` lists the options. Settings, history and save backups go into a `data` folder next to the `.bat` files.

A console run from the source never updates itself. Get the new source when you want it.

## <img src=".github/readme/ico-tools.png" width="28" alt=""> Compile it yourself

For Windows, 64-bit:

```
py -m pip install -r requirements.txt
py build.py
```

This makes the folder `build\Loveless Mod Console`, which runs without Python. The compiler is [Nuitka](https://nuitka.net). It may download a C compiler the first time, and the compile takes some minutes. The program can hold the path of the folder it was made in: if you want to share it, build with `--out` in a folder without your name in it.

The updater is left out of a program you make yourself, so our updates never replace your version. Only the downloads from Loveless Gaming update themselves, from 2.1.0 on, and they accept only versions signed by us. The signing key isn't in this repository.

## <img src=".github/readme/ico-folder.png" width="28" alt=""> Where to look

| Folder or file | What's in it |
|---|---|
| `loveless_console/core` | What all games share: following the logs (`tail.py`), sorting the lines (`analyzer.py`), crash dumps (`dumps.py`), save backups (`saves.py`), the window (`ui.py`) and the report (`report.py`) |
| `loveless_console/games` | One folder per game. `rules.py` says what a log line means and what to do about it, `__init__.py` finds the game and checks the setup |
| `loveless_console/core/pack.py` | What a game folder has to provide. Start here to add a game; `tests/demo_pack.py` is a small example |
| `docs/MANUAL.md` | Every key, option and setting, game by game, and the credits |
| `tests` | `py -m pytest tests` runs them. They use made-up data. The tests that read real play sessions aren't here |
| `build.py` | Makes the program that runs without Python |

Want to help? See [CONTRIBUTING.md](CONTRIBUTING.md). Found a security problem? See [SECURITY.md](SECURITY.md).

## <img src=".github/readme/ico-folder.png" width="28" alt=""> Remove it

Delete the folder. Save backups are in its `data` folder, so copy those first if you want to keep them. If you used `Enable-CrashDumps.bat`, run `Enable-CrashDumps.bat off` before you delete it.

## <img src=".github/readme/ico-talk.png" width="28" alt=""> Questions and bugs

Ask in the [Loveless Gaming Discord](https://discord.gg/qcmgVa2Fx6). What changed in each version: [CHANGELOG.md](CHANGELOG.md).

## License

© 2026 Loveless Gaming. Free software under the [GNU General Public License](LICENSE), version 3 or later, without any warranty. You may use, study, change and share it; a changed version you share has to stay under the GPL, with its source.

The license covers the code. The Loveless Gaming name, logo and artwork, and the pictures on this page, are not part of it: please give your own version its own name and look.

No games and no mods are included. The 2.0.0 download came out under an older license, which is in its zip.

Made with AI assistance (Claude), with artwork made in Google Gemini. This is a fan-made tool: it isn't made or endorsed by the makers of these games or their mods.

<p align="center"><a href="https://lovelessgaming.com"><img src=".github/readme/footer.png" width="100%" alt="lovelessgaming.com"></a></p>
