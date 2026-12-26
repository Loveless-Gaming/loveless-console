# Loveless Mod Console

![Loveless Mod Console 2.0: one console for 18 modded PC games](.github/banner.jpg)

One console for 18 modded PC games: a live log while you play, a check of your setup before you start, and crashes explained in plain language.

**[Download the latest version](https://github.com/Loveless-Gaming/loveless-console/releases/latest)** · [About it](https://lovelessgaming.com/tools/loveless-console/) · [Discord](https://discord.gg/qcmgVa2Fx6)

This page holds the downloads and the release notes. The source isn't public.

![The live window: load steps, errors with the name of the mod, and a crash with the first mod in the stack](screenshots/live.png)

## Games

| Done (tested in real play sessions) | Beta (needs more play time) |
|---|---|
| S.T.A.L.K.E.R. G.A.M.M.A. | Kingdom Come: Deliverance II |
| Terraria (tModLoader) | Kenshi |
| Elden Ring (Convergence) | RimWorld |
| Mass Effect Legendary Edition | Skyrim Special Edition (LoreRim) |
| | Cyberpunk 2077 |
| | Farming Simulator 25 |
| | VEIN |
| | Subnautica |
| | Sons of the Forest |
| | Going Medieval |
| | Hellgate: London |
| | State of Decay 2 |
| | The Sims 3 |
| | Starship Troopers: Terran Command |

## Start

1. Download `Loveless-Mod-Console-<version>-win64.zip` and unzip the whole folder anywhere you like. There's nothing to install.
2. Double-click the `.bat` file of your game, for example `Terraria Console.bat`.
3. Start your game. Press `?` in the console for the keys: they're the same in every game.

For Windows, 64-bit. The README in the zip explains the rest, game by game.

## Before you download

- **It isn't signed.** Windows may show a blue "Windows protected your PC" window the first time: click **More info**, then **Run anyway**. To check your download, run `Get-FileHash <the zip>` in PowerShell and compare the result with `SHA256SUMS.txt` next to the zip.
- **It reads, it doesn't change.** Your game, mods and saves stay as they are; everything it writes goes into the `data` folder next to the program. There's one exception: for Kenshi, it moves the log of the Sentient Sands mod aside once that log passes 20 MB. `"side_log_max_mb": 0` in the settings turns that off.
- **It goes online only when you ask,** with the online check (`O`). That looks up mod versions and sends only public mod numbers. No account, no statistics, no automatic updates.
- **`Enable-CrashDumps.bat` is optional** and never runs by itself. It changes one Windows setting, so Windows keeps a small file when a program crashes. That helps the console name what crashed.

## What it does

- Shows one line per event while you play, with the noise filtered out, the mod behind it where the log tells, and what to do.
- Checks your setup before you play: missing mods and dependencies, load order, duplicates, and known problems of each game.
- Explains a crash in plain language: how far the game got, the likely mods, the crash dump and what Windows logged.
- Remembers your last good setup, and lists what changed since then.
- Backs up your saves while you play, in the games where it can.
- Makes a share file for getting help, with your name, PC name, Steam IDs and folder paths removed.

| Before you play | After a crash |
|---|---|
| ![The check found one mod that is not installed and one missing dependency, each with what to do](screenshots/check.png) | ![The report: what stopped the game, how far it got, and the failed world generation](screenshots/report.png) |

The pictures show the program's own output for a made-up Terraria setup. The mods in it don't exist.

## Remove it

Delete the folder. Save backups are in its `data` folder, so copy those first if you want to keep them. If you used `Enable-CrashDumps.bat`, run `Enable-CrashDumps.bat off` before you delete it.

## Questions and bugs

Ask in the [Loveless Gaming Discord](https://discord.gg/qcmgVa2Fx6). What changed in each version: [CHANGELOG.md](CHANGELOG.md).

---

© 2026 Loveless Gaming. All rights reserved. Free to use; please don't re-upload or modify it. See [LICENSE.txt](LICENSE.txt). No games and no mods are included.

Made with AI assistance (Claude), with artwork made in Google Gemini. This is a fan-made tool: it isn't made or endorsed by the makers of these games or their mods.
