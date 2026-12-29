# Changelog

## 2.1.0 (not released yet, only in the source)

- **Hellgate: London has a character editor (`E`).** It changes palladium, unspent stat and skill points, accuracy, strength, stamina and willpower. It works only while the game is closed, shows every change before it writes, and keeps a copy of the save from before. A save it does not fully understand is refused.
- **The ready-to-run program will update itself.** It accepts only versions signed by Loveless Gaming, and you can switch it off. A console run from the source, or compiled with `build.py`, never updates itself.
- **New folder layout in the download:** the program is in `program\`, one folder per version. The `.bat` files and your `data` folder stay where they were.
- The console opens in folders with a `%` in their name.
- **Open source:** the source is public, under the GNU General Public License, version 3 or later (`LICENSE`). 2.0.0 and older keep the license they were released under.

## 2.0.0

The first full release of Console 2.0: one program for 18 modded PC games, instead of one script per game.

- **Four games done:** S.T.A.L.K.E.R. G.A.M.M.A., Terraria (tModLoader), Elden Ring (Convergence) and Mass Effect Legendary Edition.
- **Fourteen in beta:** Kingdom Come: Deliverance II, Kenshi, RimWorld, Skyrim Special Edition (LoreRim), Cyberpunk 2077, Farming Simulator 25, VEIN, Subnautica, Sons of the Forest, Going Medieval, Hellgate: London, State of Decay 2, The Sims 3 and Starship Troopers: Terran Command.
- **The same window, checks and keys in every game.**
- **No Python and nothing to install:** unzip it and start your game's `.bat` file.
- **New license:** free to use, all rights reserved (`LICENSE.txt`).

The full list, game by game, is in `CHANGELOG.txt` in the zip.

**Known issue:** for G.A.M.M.A. and Terraria the console usually can't read the game's exit code, so there it judges a crash from the logs alone.
