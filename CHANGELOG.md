# Changelog

## 2.1.1

A bug-fix release, from our own audit of 2026-12-31.

- **A run is no longer called clean because of an older run.** A "clean exit" line left in the log by an earlier session no longer counts for the run you just played.
- **More crashes are named as crashes:** a BREAKPOINT exit and a graphics-driver "device removed" exit (`DXGI_ERROR_DEVICE_REMOVED` and its neighbours). Elden Ring's quit-save rule still turns a BREAKPOINT right after saving into a clean quit.
- **One unreadable crash dump no longer hides the others.**
- **History and the video memory ledger are never overwritten after a failed read.** A damaged file is kept aside as `<name>.broken-<date>` and a new one is started. Every write goes to a temporary file first.
- **Old runs that closed normally with exit code -1 show as clean,** and a run written twice shows once.
- **A log the game rewrites with the same first lines is noticed** and read again from the start.
- **G.A.M.M.A.:** a shader error logged with only a line number (`(23,2-32): error X3017: ...`, no file name) is read as the crash it is. Before, such a crash got no cause.
- **Cyberpunk 2077:** patch 2.51 is an error only while your RED4ext is 1.31.1, the version that can't hook it. With a newer RED4ext it is a warning to check RED4ext's release notes.
- **Terraria:** a mod with a damaged Info entry still counts as installed (it is reported, with a fix), and a crafted entry can't use up memory.
- **State of Decay 2:** a damaged or crafted `.pak` index is refused at once.
- **Farming Simulator 25:** `P` / `--plan` appear only when a modpack plan is set.
- **Options:** `--no-open` stops every report and folder from opening. `--launch` goes through the same check as `L` and says whether the start worked. A pack that fails to start says so. `"min_ingame_s"` in `settings.json` is used.
- **Updates:** a new version that quits within 5 seconds of its first start is not kept as working. `--updates` in a copy without the updater says so.
- The per-game `.bat` files work from a folder with `%` in its name.

**Coming from 2.1.0:** nothing to do. The console finds 2.1.1 by itself, checks the Loveless Gaming signature, and switches at the next start. **Coming from 2.0.0:** see the note under 2.1.0.

## 2.1.0

- **Hellgate: London has a character editor (`E`).** It changes palladium, unspent stat and skill points, accuracy, strength, stamina and willpower. It works only while the game is closed, shows every change before it writes, and keeps a copy of the save from before. A save it does not fully understand is refused.
- **The ready-to-run program updates itself.** It accepts only versions signed by Loveless Gaming, and you can switch it off. A console run from the source, or compiled with `build.py`, never updates itself.
- **New folder layout in the download:** the program is in `program\`, one folder per version. The `.bat` files and your `data` folder stay where they were.
- The console opens in folders with a `%` in their name.
- **GAMMA pre-flight, clearer and with fewer false alarms:**
  - each problem says whether it comes from your own mods or from GAMMA itself; what every GAMMA install has counts one level lower;
  - an error when a launcher update left your mods out of the mod list, or put back an older version of a mod you had updated;
  - a warning for mods that Alife Plus's readme says not to combine with it;
  - keybind clashes skip features that are switched off and settings left behind by mods that are off;
  - mods you keep on purpose can go in `accepted_mods` in `settings.json`, and no longer give a warning.
- **The online check (`O`) for GAMMA** also says whether GAMMA itself has an update, not only the engine.
- **Crash dumps in a game's own dump folder are found** (a per-game `LocalDumps` setting, which older tools leave behind). Before, those dumps were never read and the advice said Windows had none.
- **A finished run is always recorded.** If a step of the post-mortem fails, the run still gets its line in the history (as "unknown", with the error) and the console goes back to waiting. Quitting while a run is still being written asks first.
- **A save backup that failed is not counted as one.** A failed copy (save locked, disk full) is dropped and shown as "not backed up", and the older backups are kept.
- **Open source:** the source is public, under the GNU General Public License, version 3 or later (`LICENSE`). 2.0.0 and older keep the license they were released under.

**Coming from 2.0.0:** this one update is by hand. Close the console, unzip 2.1.0 to a new place, move the `data` folder from the old one next to the new `.bat` files, then delete the old folder. `data` holds your settings, history and save backups.

## 2.0.0

The first full release of Console 2.0: one program for 18 modded PC games, instead of one script per game.

- **Four games done:** S.T.A.L.K.E.R. G.A.M.M.A., Terraria (tModLoader), Elden Ring (Convergence) and Mass Effect Legendary Edition.
- **Fourteen in beta:** Kingdom Come: Deliverance II, Kenshi, RimWorld, Skyrim Special Edition (LoreRim), Cyberpunk 2077, Farming Simulator 25, VEIN, Subnautica, Sons of the Forest, Going Medieval, Hellgate: London, State of Decay 2, The Sims 3 and Starship Troopers: Terran Command.
- **The same window, checks and keys in every game.**
- **No Python and nothing to install:** unzip it and start your game's `.bat` file.
- **New license:** free to use, all rights reserved (`LICENSE.txt`).

The full list, game by game, is in `CHANGELOG.txt` in the zip.

**Known issue:** for G.A.M.M.A. and Terraria the console usually can't read the game's exit code, so there it judges a crash from the logs alone.
