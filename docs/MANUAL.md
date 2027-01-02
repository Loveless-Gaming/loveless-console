# Loveless Mod Console: the manual

Everything the console does, game by game. For the start see the [README](../README.md).

One console for every game: a live log window, a pre-flight check before you play, and a plain-language
post-mortem when the game crashes. One shared core (`loveless_console/core`) and a small pack per game
(`loveless_console/games/<game>`). Read-only toward your games, mods and saves: everything it writes goes
to `data\<game>\` next to it. Two exceptions, both said where they happen: Hellgate's character editor (`E`) writes the
save you edit (game closed, backed up first), and the Kenshi pack moves Sentient Sands' own log aside when it passes
20 MB (`"side_log_max_mb": 0` turns that off).

**Status:** GAMMA, Terraria / tModLoader, Elden Ring / Convergence and Mass Effect Legendary Edition are done (tested on real play sessions);
Kingdom Come: Deliverance II, RimWorld, Kenshi, Subnautica, Hellgate: London, Farming Simulator 25, LoreRim (Skyrim SE), Cyberpunk 2077, Sons of the Forest, VEIN, Going Medieval, State of Decay 2, The Sims 3 and Starship Troopers: Terran Command are in beta.

## Run it

* Double-click `GAMMA Console.bat`, `Terraria Console.bat`, `Elden Ring Console.bat`, `Mass Effect Console.bat`, `KCD2 Console.bat`, `RimWorld Console.bat`, `Kenshi Console.bat`, `Subnautica Console.bat`, `Hellgate Console.bat`, `FS25 Console.bat`, `LoreRim Console.bat`, `Cyberpunk Console.bat`, `Sons Console.bat`, `VEIN Console.bat`, `Going Medieval Console.bat`, `SoD2 Console.bat`, `Sims3 Console.bat` or `Terran Command Console.bat` (or `Loveless Console.bat` for a menu of the games it finds).
* From the source it needs Python 3.8 or newer and nothing else. The ready-to-run download needs no Python.
* `Enable-CrashDumps.bat` (once, optional) makes Windows keep a small dump when a game crashes, so the console
  can name the module that crashed.
* A game that hangs leaves no crash dump: Windows closes it after it stops responding. The post-mortem calls that a
  HANG, not a crash. With `"hang_dump": true` in `data\<game>\settings.json` (on by default for Hellgate) the console
  writes a small dump of the game after `hang_dump_after_s` (30) seconds of "not responding", into the session folder.
  It only reads the game's memory.
* A crash leaves one dump line even when the game and Windows both wrote a dump, and the post-mortem lists only the
  Windows events of that run (from the moment the game started; a crash event of the run before is left out).
* A crash the game always has on the way out, after saving (Hellgate's quit crash, Kenshi's exit crash), is shown as
  `CRASH(OK)` with the reason, in green, everywhere: post-mortem, report and history.
* A clean close is not always "nothing to chase": when problems appear that no earlier run had, the reading names the
  mods behind them, the ones added or changed since the last good run first (`n` lists the new problems). After a crash
  it names the first five changes since the last good run. When video memory reached red it says whether the game
  itself used that much or other programs held part of the card (a different fix).

## Keys (the same in every game)

| | | | |
|---|---|---|---|
| `s` summary | `t` load timeline | `e` problems + what to do | `n` only NEW problems |
| `x` problems by mod | `k` pre-flight | `K` run pre-flight again | `u` changed since last good run |
| `b` remember setup as good | `d` run history | `m` crash dumps | `h` Windows events |
| `g` GPU / RAM / disk | `j` keybind clashes | `w` HTML report | `S` share for help (personal details removed) |
| `a` copy logs now | `B` back up saves | `V` video memory ledger | `O` online check (opt-in) |
| `L` launch the game | `y` Gamer / Dev view | `l` level filter | `v` routine messages |
| `r` raw lines | `p` pause | `c` clear | `f` / `z` include / exclude filter |
| `o` data folder | `i` paths | `?` help | `q` quit |

Games add only capital letters that are not taken. Keys a game can't use say so instead of doing nothing.
`+` shows the updates of the console itself (below).

`r` (raw log lines) is remembered for the next start. The live view says once when the game's video memory steps up into
yellow or red (the status line shows the colour all the time). The video memory ledger (`V`) counts only runs that
reached the game, not ones that stopped at the main menu.

Run history (`d`, `--history`): a crash the game always has on the way out after saving (Hellgate's quit crash, Kenshi's
exit crash) shows as `crash(ok)` with the reason, and a `+` marks the runs that became the known-good setup. A run's
length is measured from its logs, but lines older than the game process (an appended mod log still holding the last run)
do not count, and a live run is never longer than the clock since Windows started the game. Crash dumps (`m`,
`--dumps`): a crash that left two dumps (the game's own and Windows Error Reporting's) is shown and counted once.

Terraria adds `W` world-generation attempts (seed, evil biome, the pass that failed and why), `P` mod load profiler,
`N` known issues tally, `X` caught exceptions by mod and `M` enabled mods with the version tModLoader picks.
A `Natives.log` FAudio assertion ("Failed to get IAudioClient current padding") is reported as "Audio device lost", not a
mod crash: the audio device tModLoader played to disappeared (for example monitor audio dropping when the displays change power state).

Elden Ring adds `N` natives (the profile's DLL mods vs what is really inside the game), `W` saves and backups, and `T`
settings (graphics, DLL mod configs, Seamless Co-op, Steam updates). Elden Ring writes no log of its own, so the console
follows me3, the DLL mods, Seamless Co-op and the Convergence launcher, looks inside `eldenring.exe` to tell a modded launch
from a vanilla one, and warns in red if a modded session writes your vanilla `ER0000.sl2`. `L` starts the `Start_*.bat` that
launches the active me3 profile (never Steam's Play, which would start the vanilla game with anti-cheat).

Mass Effect adds `P` places (where you went, read from the level textures TextureOverride replaces), `A` ASI plugins and
their hooks, `M` DLC mods (mount order, mounted or not, textures each one replaced) and `T` textures by mod. The games write
no log of their own; the console follows the ASI loader and the ME3Tweaks ASIs (ME1 logs every boot step), checks the boot
(core hook, every ASI attached, every hook enabled, every DLC mod mounted, shared mount priorities), warns when the boot
stalls, times launch to mods ready against your usual, looks inside the game to tell a modded launch from a vanilla one, and
backs up each save file of all three games as it is written. It follows whichever of ME1, ME2 and ME3 is running. Name or
rename places in `data\masseffect\levels.txt` (`STA=the Citadel`, `STA20=Citadel Tower`).
The pre-flight dates the last texture install from MEM's texture map (`%LOCALAPPDATA%\MassEffectModder\mele1map.bin`) and
warns about DLC mods M3 installed or updated after it (their packages carry no installed textures, and M3 takes no texture
install until a restore: batch them into the next group run with restore-before-install). It also lists the DLC mods
installed in the last week (`M` shows each mod's install date). A new launch no longer reads the previous run's autoload and
texture logs before the game rewrites them (2026-11-26: a run "10h 13m" long and a stale "Mods ready ... 0 ASI(s)"). `O`
(opt-in) checks every M3-installed DLC mod against its Nexus page (the id M3 records in `_metacmm.txt`; Nexus's public API,
no key) and ME3Tweaks Mod Manager against its GitHub releases, betas included. Mods sharing one Nexus page are listed for a
check by hand; `"online_ignore": {"<nexus id>": "why"}` in settings quiets a page whose version never matches, and
`"nexus_ids": {"DLC_MOD_folder": id}` adds the page for a mod whose moddesc names none (Quest Tracker, `DLC_MOD_TaskObjective`).

Kingdom Come: Deliverance II adds `M` mods and load order (what the game enabled against `mod_order.txt` and the folders
on disk, and the mods the last loaded save was made with against the ones enabled now), `U` pak overlaps (the same file in
two enabled mods, and which one wins), `F` find a file inside the mods, `C` console commands the mods register, and `P`
KCSE plugins and ASIs (on disk against what KCSE loaded). It follows kcd.log and every log beside it (launcher, KCSE, the
plugin and ASI logs, logs mods write in their own folder), times the boot against your usual, warns when the game was
patched since the last run (the plugins and ASIs break first), names version-disabled mods and `not found` entries with a
case or ModId hint, keeps a hand-built merge mod (`zzz_merge_patch` by default, `merge_patch` in settings) last, and backs up
each `.whs` save as it is written (autosaves too if `backup_autosaves` is on). `L` asks for a normal start or dev mode; put
your own arguments in `devmode_args` in settings (default `-devmode`; empty = no question). After a crash it reads BugSplat's
own log and the dumps BugSplat leaves hidden in `%TEMP%`, and the pre-flight tells when another mod's `dinput8.dll` has
replaced the script extender's.

RimWorld adds `M` mods (on and off, and the ones Steam updated in the last week), `T` load times and `D` the mod list and DLL
findings of the last pre-flight. It reads RimWorld 1.7 (Waylith engine: `RimWorld.exe`, `Logs\Player.log` with a level on every
line, crash reports in `LocalLow\...\Crashes`, Load Them Last's one restart) as well as 1.6; on 1.7 the pre-flight drops the
.NET 5+ check, flags the Prepatcher mod (built into 1.7) and any old `0Harmony.dll` that loads before the Harmony mod, and checks each mod DLL's Unity references against 1.7's Unity replacement (`UnityStubs.dll`): a class built on a Unity type 1.7 lacks makes RimWorld refuse the whole DLL (`unity_reject`, an error; AI Advisor is a known case: its orphaned bottom-bar button then froze the UI through Declutter UI), other missing Unity calls are warnings (`unity_api`). It follows Player.log, joins each error with its stack trace and names the mod behind it
(a `[Mod]` prefix, a Workshop path, the code namespaces of the active mods' DLLs, the Harmony patches on a stack frame, or
an earlier `[Ref]`), catches a Prepatcher abort the moment it happens, times the load to the main menu (with the Loading
Progress mod) against your usual, and backs up each `.rws` save as it is written. The pre-flight checks the active list
against what is installed (missing mods and dependencies, incompatible pairs, a packageId installed twice, mods without
this game version, leftover Workshop folders, RimSort's No-Version-Warning and Use-This-Instead lists) and reads every
active mod's DLLs: mods built for .NET 5+ (Prepatcher aborts on them) and calls into game code that no longer exists.
`dll_checks: false` in settings skips the DLLs (they take 20 to 40 seconds with 1,500 mods).

Kenshi adds `M` mods (the load order the game used against mods.cfg, entries that never loaded, slow mods) and `F` find
(which mods name the missing meshes, skeletons and textures, like KCD2's `F`; it reads every .mod, so it is slow). It reads kenshi_info.log,
the Ogre and MyGUI logs, RE_Kenshi's log, save.log (only this run's part: the file is appended to across runs), Havok and
the plugin logs, and the logs Dust and KenshiLua write in their Workshop folders. It times Play to the main menu against
your usual, names the next mod in mods.cfg when a load dies part way, and catches RE_Kenshi's crash handler. Two known
crashes of Kenshi 1.0.65 are read from the dump itself: a character's death items (it names the character and the
position of the bad entry) and a town's trade goods while saving (it names the town). The pre-flight checks mods.cfg
against the .mod files (missing files and dependencies, a dependency that loads later, lines twice, the KCF patch not
last, one mod in two places: identical, or which files differ and that the game folder's `mods\` copy loads), mods left off
on purpose that are on again (with the reason; add your own under `"left_out"` in settings), and two editions of one mod
both on. It then merges every .mod the way the game's loader does (any record creates its id, the first record type is
kept, `REMOVED` deletes, the base files first; the rules as documented by the MeitouClient project) and reports: one id used for two kinds of record (two mods saved as
`test.mod`), death items and "all trade goods" entries that are missing or are buildings, mods that remove entries from
"all trade goods" (the 2026-10-22 save crash), the log's "modified by X does not exist" edits by mod, and list entries
pointing nowhere. On one 1,384-mod install (the one it was built on) it predicted 141 of the 142 "does not exist"
lines of a real run and takes about
10 seconds (`"record_checks": false` skips it). `R` shows the last merge, `P` lists the RE_Kenshi plugin DLLs of the
enabled mods (which copy, on disk, loaded last run), and `F` now also finds any text you type. The terrain-thread crash
on the way out (after a normal shutdown) still counts as a good run; a run where RE_Kenshi caught a crash or the load did
not match mods.cfg never becomes the known-good set. Save folders are copied when written only with `"backup_saves": true`
(they are large). `--records` and `--plugins` work from the command line. Sentient Sands' `SentientSands_SDK.log` (it
appends every run and is mostly one line per fight) stays out of the main feed: `T` (or `--sidelog`) follows it in a new
Windows Terminal tab or window from this run's start, with the combat and knockout lines counted instead of shown, and at
console start a copy over 20 MB is moved to `SentientSands_SDK.log.old` (`"side_logs": false` puts it back in the feed,
`"side_log_max_mb": 0` never moves it, `"side_log_hide_events": false` shows every line). The pre-flight also flags
mods.cfg names that match a file only when capitals are ignored (the launcher matches them exactly, logs "Mod 'X' not
found" and skips the mod; the live feed shows that line as an error too), plugin DLLs and `.asi` files whose imports
are nowhere to be found (read from the import table, nothing is loaded; a mod's `PreloadPlugins` count as present),
more than one ASI loader in the game folder, a Kenshi CTD fix start that skipped or failed to rebuild the KCF patch, and
`.level` files of ON mods whose header version the game will refuse ("Invalid data file"; it names a file whose zero
bytes all became spaces, a broken upload that cannot be repaired).
"modified by X does not exist" lines the pre-flight merge predicted for mod X are marked expected and kept out of the
default feed (an unpredicted mod stays a warning); MyGUI's "duplicate resource name" lines (a UI mod redefining the core
skins, hundreds per start) are one quiet count.
At the main menu the console raises an error for any mod that loaded after the KCF patch (the launcher appends
installed mods it has not seen before when Play is pressed) and names the left-off ones among them; the pre-flight
warns about installed, switched-off mods missing from `data\__mods.list`, the ones it may append next.
`"local_ok": {"mod name": "why"}` turns a deliberate `mods\` copy that wins over its Workshop copy into a note, and an
old edition loaded before its newer edition (rules.ONE_OF pairs marked `later`) is a note instead of a warning.
Lines that carry no mod are matched to one through the pre-flight's merge (about 2 s more): a record name (squads, factions,
places, races, items: the mod that made it, or the last mod to change a base-game record; made by one mod and changed by
another, both are listed), a file the records point at
(missing skeletons, meshes, textures), a file in a mod's folder (ParticleUniverse scripts, bad textures, UI layouts), or a
mod folder in a path (unreadable `.level` files). A grouped problem then splits into one line per mod; when several mods
fit, the candidates are listed instead of a guess. Without a pre-flight (or with `record_checks` off) nothing is named, and
lines read before the pre-flight finishes (it runs in the background at console start) stay unnamed for that run.

GAMMA groups the stash loot table's "item [x] is missing info" lines into one harmless info line (those items never turn
up in stashes; the tier comes from `grok_items_tier.ltx`, so it names the mod whose copy of that file is in use rather than
the items' mods), and names the mod behind NPC loadouts (the mod whose file defines the section, not a later DLTX edit),
"function x is not loaded", and script callbacks: the winning scripts are searched for
`RegisterScriptCallback("name"`; one script names its mod, a few are listed, many are counted.

The GAMMA pre-flight compares your mod list with the one the GAMMA launcher installed. Each finding says how much of it comes
from your mods (your own, or GAMMA mods that ship switched off) and how much is in GAMMA itself; a finding that is all in GAMMA
itself drops one level. After a launcher update it reports your mods that are missing from `modlist.txt`, and mods that went
back to an older version than the console saw before. It also warns about mods and settings that Alife Plus's readme says not to
combine with it. To keep a mod without a warning, add its folder name to `"accepted_mods"` in `data\gamma\settings.json`.

Subnautica (BepInEx + Nautilus, mods in Vortex) adds `M` mods (what Vortex deployed, mods installed or updated in the last
week, two versions of one mod, a patch whose DLL replaced the real mod's), `N` Nautilus clashes (item names, recipes and
entries two mods both register), `W` world structures (how much of each Epic Structure Loader file loaded last session),
`A` save slots and their backups, `F` find a file in `BepInEx\plugins` and the Vortex mod it came from, and `D` the DLL
check of the last pre-flight. It follows `BepInEx\LogOutput.log`, joins each entry with its stack trace and names the mod
behind it (the plugin's logger, the plugin starting at the time, or the code on the stack), lists the plugins that threw
while starting, times the start to the main menu against your usual, and when a save load stops it says which mod read its
save data last and which loading routine broke before it (for example SuitLib 2.1.0 under Prototype Sub). The
pre-flight reads Vortex's deployment manifest, checks every plugin DLL against the game, Nautilus and the library mods it
calls (a library update that dropped a type shows before it hangs a load), counts the structure props that did not load,
checks the save slots for `gameinfo.json`, and lists the known problems of this build. Each save slot is copied when the
game writes it (at most once a minute). `dll_checks: false` in settings skips the DLLs.

Hellgate: London (single player, SP 1.2 + MP 2.0 patches, mods from the Revival launcher) adds `M` mods (the paks in
`Data`, which mod each one is, and the Revival launcher's last install) and `E` edit a character:
- **Edits:** palladium, unspent stat and skill points, accuracy, strength, stamina and willpower. The page shows the range each one allows. Nothing is written until you confirm the list of changes.
- **Safety:** only with the game closed. The save is copied to `data\hellgate\save-backups\before-edit` first and read back after writing. A save the editor does not fully understand is refused, not guessed at.

It follows the game's own day logs in
`Documents\My Games\Hellgate\Logs` (one file per kind per day, appended by every run: only the current run is read), times
the load to the menus and into the world, and catches the game's own "wrote mini-dump" line. It knows the shutdown crash that
comes two or three seconds after a character leaves the world (after the save is written), the same instruction in the DX9
and DX10 games: 59 of 69 real dumps on the install it was built from. That crash still counts as a good run. It also
knows the 64-bit pointer crash of the DX9 game while playing (`+0x1771e3`, and `+0x3783e6` after the older 3-fix patch).
The pre-flight names the installed `hellgate_sp_dx9_x64.exe` by its hash: the original, the 3-fix or the 4-fix pointer
patch, or a build it does not know. The pre-flight also checks the patches, two total conversions installed at once (Revival, Lost London, Nagahaku all
use the same slot), a hand-copied pak in that slot, the Revival launcher's output and error log, DX9 or DX10 in
`launcher.ini` against the crash dumps in `Error\`, the screen settings and the characters. `.hg1` saves are copied when
written. `L` starts the DX9 game by default.

Farming Simulator 25 (Steam, ModHub zips in the profile's `mods` folder, added in batches) adds `M` memory budget (estimated video memory per mod, worst case and for what is placed in
your savegame), `T` the live log in its own window (every line, coloured), and `D` hides CoursePlay's `[DEBUG]` lines in
the raw log (`r`; remembered, `hide_debug_lines` in settings). It follows `log.txt` in `Documents\My Games\FarmingSimulator2025`, joins each Lua error to its call
stack and names the mod whose frame does the work (a mod that only hands the call on through `Utils.lua` is not blamed),
groups missing files and unopened XML per mod, counts unoptimised textures per mod, and reads the graphics settings that
cost video memory from the log header. FS25 logs nothing when a savegame finishes loading, so "in game" is inferred: the
first save, a 40-second gap in the log's own clock after the mods loaded, or 40 quiet seconds with the game responding.
A log that stops without `#End.` after the game closed is a crash. The pre-flight reads every mod zip and the savegames:
broken zips, `(1)` copies, mods zipped inside a folder, packs of zips, FS22 leftovers, mods that need a newer patch, the
same mod twice, missing required mods, known conflicting pairs (Moisture System with Realistic Weather...), savegames that use mods you no longer have, and `modsDirectoryOverride` in `gameSettings.xml`. Each savegame slot is copied when the game writes it
(five copies per slot). `O` (opt-in) checks the mods against ModHub, AutoDrive and Realistic Livestock RM against their
GitHub releases, and the game against the GIANTS patch list. Dumps from FS25 Console 1.x's own crash-dump folder are read
too. `--budget` and `--import-ledger` (copies the 1.x video memory ledger) work from the command line.

Skyrim Special Edition with the LoreRim Wabbajack list (run through the list's own Mod Organizer 2; the folder is found on any drive as `LoreRim`, `Games\LoreRim` or `Lorerim`, else set `lorerim_root`) follows `skse64.log` and `EngineFixes.log` in `Documents\My Games\Skyrim Special Edition\SKSE`, and the Crash Logger report (`crash-*.log`) written during this run. Phases come from SKSE's plugin messages: loading plugins, main menu (data loaded), in game (a save loaded or a new game started). A crash report is read whole (exception, relevant objects, probable call stack) and becomes one crash named after the first mod DLL in the call stack that is not a framework every stack passes through, mapped to its MO2 mod folder. The plugins named next to the crash are listed as where you were, not as the cause. When the suspect is part of LoreRim, the reading says not to disable it and to post the crash log in the LoreRim Discord's support channel. Your own mods are the ones whose MO2 name starts with `[NoDelete]` (`user_mod_patterns` in settings), the only ones a Wabbajack update keeps. The pre-flight (`k`) checks the list version, the full-plugin limit (light plugins counted apart), active plugins with no file, missing masters and masters loading after their plugin. For your own plugins it checks Oldrim (Form 43) plugins, ELFX patches on a Lux list, deleted vanilla navmeshes and references, navmesh edits later plugins override, one plugin installed twice, plugins the Requiem patches don't cover, list files and SKSE DLLs your mods replace, and objects placed in cells LoreRim re-terrained or rebuilt. It also lists SKSE plugins that never load, aspect-ratio mods that don't match your resolution, and the Bruma / Interesting NPCs add-on order. Saves (`.ess` and `.skse`; the profile's own saves folder when it keeps local saves) are copied when written, and a run with 15 minutes in game counts as good. `L` starts Mod Organizer 2 (start SKSE from there). `O` (opt-in) compares the installed list version with the public Wabbajack modlist index. Read-only toward the LoreRim folder and the game.

Cyberpunk 2077 (Steam, with RED4ext, Cyber Engine Tweaks, redscript, ArchiveXL, TweakXL and Codeware mods deployed by Vortex) follows the newest log of each kind: RED4ext's start-up log, the ArchiveXL, TweakXL, Codeware and PhotoModeEx logs, this launch's script compile (`r6\logs\redscript_rCURRENT.log`), CET's `cyber_engine_tweaks.log` and `scripting.log` (appended across launches: older lines are skipped), and RedRequire's log and `report.txt` when they belong to this launch (RedRequire writes them only when the script compile fails). Phases: loading mods, main menu (CET's renderer up), in game (ArchiveXL patching world sectors), closing; a clean close is RED4ext's "has been shut down". It names: a RED4ext that cannot hook this patch (ArchiveXL, TweakXL, Codeware and every redscript mod were then off for the run), RED4ext plugins that failed to load or were built for another version, script errors by file and mod, two mods replacing the same method, a failed script compile with the mods RedRequire names, CET and Lua errors by mod, ArchiveXL world edits made for another version of a sector, `.xl` files ArchiveXL cannot read, and TweakXL records it cannot clone. `M` lists the frameworks and this run's RED4ext plugins, with CET, script, tweak and archive counts and errors by mod; `F` finds which mod folders hold a file or name (Enter: the mods named in this run's errors). The pre-flight (`k`) names the game patch from the exe and the Steam manifest and compares it with the patch the mod list is pinned to (2.5, Steam branch `2_5_old`; 2.51 is flagged until RED4ext supports it), warns while Steam is still updating the game, and checks: all six frameworks present, `.xl` files without ArchiveXL, `r6\tweaks` without TweakXL, an `r6\cache` older than the game exe, CET mods unpacked one folder too deep or without `init.lua`, and `red4ext\plugins` folders without a DLL. Each save folder is copied when written. `L` starts `bin\x64\Cyberpunk2077.exe` directly, as Vortex does (the Steam link opens CD Projekt's launcher first). Read-only toward the game folder.

Sons of the Forest (RedLoader 0.8.x mods) follows `_Redloader\Latest.log` and Unity's `Player.log`, lists every mod RedLoader loaded with its version (`M`), names the mod behind an exception from its [Tag] or the first stack frame in its namespace (an untagged exception is held until its stack trace is read, so repeated identical errors from different mods are counted per mod; a Harmony exception with no mod frame is named by the game method it hit, and by the one installed mod whose DLL names that method), marks the world loading from RedLoader's `=== Game Scene Initialized ===`, notes when RedLoader rebuilt its interop files, warns about settings the game refused in `SonsGameSettings.cfg`, and copies each save folder as the game writes it. The pre-flight (`D`) reads every `Mods\<Name>\manifest.json`: RedLoader files present, another loader in the folder, BepInEx-built DLLs, the same mod twice, missing dependencies, mods needing a newer RedLoader, mods that do the same job, DLLs without a manifest, and a broken settings file. Keybind clashes (`j`, `--keybinds`) compare every key setting in `UserData\*.cfg` (RedLoader, Unity KeyCode and mp3player spellings) with the game's default bindings read from `resources.assets` (cached in `data\sotf\game-binds.json`). A key used by two always-on actions is a CLASH and also a pre-flight warning; a key whose other users only act in one situation (a menu, a vehicle, build mode, near a radio) is listed as shared. Rebinds made in the game's Controls menu are not read.

Going Medieval (1.2.x data mods from `Documents\Foxy Voxel\Going Medieval\Mods` and the Steam Workshop) follows Unity's `Player.log` in `LocalLow\Foxy Voxel\Going Medieval`. It lists every mod the game enabled, in load order, with its folder and the `Data\Models` files it registered (`M`), and times the mod step. With hundreds of mods the window looks frozen for minutes while the game re-merges every file per mod, so the live view says so and counts progress every 100 mods. Loader errors are named by the mod folder in their path: `#APPEND`/`#REMOVE` conflicts, malformed JSON, files no repository takes, repositories that failed to load, duplicate ids, unreadable `ModInfo.json`, and mods without a `Data` folder. A schedule goal the game doesn't have (an old `SleepGoal` mod after the 1.2 split) is an error; the vanilla `DressUpAnimalGoal` one is not. The UI teardown exceptions of a normal quit are counted, not shown. The log's `HasMods = False` is written before mods enable, so it says nothing about them. Each settlement's `VillageSaves\<name>\*.sav` is copied as the game writes it. The pre-flight (`D`) reads every `ModInfo.json` in both places and `global.config`'s on/off list. It checks: unreadable `ModInfo.json`, the same id twice, a mod enabled from both the local folder and the Workshop (the game applies both), enabled entries with no folder, enabled mods without `Data`, malformed JSON, schedule mods still using `SleepGoal`, `Job.json` mods (they hung loading in 1.2.17-1.2.20), `Data\Models` names 1.2.24 ignores (checked against the 177 moddable repositories), non-flat `tags`, DLL mods without BepInEx, and programs or scripts in mod folders. It also reports the All The Mods build marker (`.atm_build_manifest.json`: folder count against the build) and a game run whose saves went into an app container's private `LocalLow`. It is read-only toward the game, the Mods folder and `global.config`.

VEIN (UE4SS Lua/C++ mods and `~mods` paks) follows `Vein\Saved\Logs\Vein.log` (UTC stamps) and `ue4ss\UE4SS.log` (local-time stamps), put on one clock so they merge in order: start, UE4SS starting mods, main menu, loading a world, in world (a return to the menu is followed), a normal quit at `LogExit: Exiting.`, every autosave. It lists the UE4SS mods started and the mod paks mounted (`M`). A UE4SS `Fatal Error:` is not a game crash (the game plays on with no Lua mods): it is shown as "UE4SS stopped: mods did not run", and mods printed as started before it are marked so. Sentry crash blocks and appError are read whole and named (asset-loading crash with paks mounted, impossible array size, GPU); the mod paks mounted are attached to the crash. The pre-flight (`D`) checks UE4SS and its proxy DLL, `UE4SS-settings.ini` against the game's engine (override version, `bForceGUObjectArrayForIteration`, HookLoadMap = 0 with mods that set up in the LoadMap hook), the Mods folder (folders one level too deep, leftover folders with no mod files, enabled.txt overriding mods.txt), native helper logs that say the exe changed ("Safety check failed: unsupported VEIN build", "MISSING SYMBOLS"), paks older than VEIN 0.024 (UE 5.4), keys bound by two mods or by the game, and Vortex ownership. Pak blame (`P`) reads every kept `Vein-backup-*.log`: each launch's outcome (a cut-off log with a UE4SS crash dump at that minute counts as a crash) against the paks mounted; a pak in two or more crashes and no clean exit is a pre-flight error.
State of Decay 2 (Steam build 16535856, Update 38, the final patch; paks deployed by So2 Mod Loader, solo play) writes no useful text log, so the crash reporter's minidump is the crash record: each new `Saved\Logs\unreal-v0-*.dmp` is read the moment it is written (its name carries the launch time, the crash time is its date) for the exception, `module+offset` and the read/write target, plus the map, uptime and save from the crash reporter's `Saved\<pid>.CrashContext.json`. Two crashes of this build are named: `exe+0x73a37f`, the save-data crash when hovering certain survivors (it happens with no mods), and `exe+0x469ef1`, a null read at 0x129 the moment the base menu opens (under investigation). It also follows So2 Mod Loader's `So2-ModLoader\Logs\modloader-events.log` (each deploy, and how long before the launch the last one finished; its old lines never stretch a run, which spans the game process), marks a run as in game once a `SaveGame_*.sav` is written (inferred: the game also saves 30-50 s after launch), with the game closed dates the last run from the `Saved\Logs\UE4CC-Windows-*` folder each launch leaves and the last save after it (the crash reporter's context file when that run crashed), and copies each `Saved\Steam\<steamid>\<id>\Release\v2\*.sav` as it is written. The pre-flight lists `Saved\Paks` and flags paks that are not pak version 3 or not paks at all, paks in sub-folders (most likely mounted too, outside So2's order), leftover Vortex folders, loose cooked files (in Paks and in `Saved\StateOfDecay2\Content`), a missing or stale `000-0ModIntegration_P.pak` (against `ModLoader\generated\integration\<profile>-<platform>\` and the profile's last change), number prefixes used twice and one mod under two numbers. It compares the folder with So2's last deploy manifest (missing, extra and changed paks, by size and SHA-256, cached in `data\sod2\pak-hashes.json`; `"hash_paks": false` skips the hashes) and the profile with that deploy, warns while Vortex still holds a pak deployment manifest in `Saved\Paks`, and lists the last deploy report's integration messages (`Reports\deploy\<latest>\deploy-manifest.csv`, the `integration` row: hooks skipped because a mod points at an asset no active pak has). `M` lists the live paks, `U` (or `--overlaps`) the assets two paks both carry and which wins (the highest number, So2's `highest-number-wins`; read from the paks' own indexes, with So2's `scan\out\assets.csv` as the fallback for an unreadable pak when that scan is current), and `D` the So2 deploys and the last integration messages. Read-only toward the game, `Saved\Paks`, the So2 library and Vortex.

The Sims 3 (1.67.2 disc or 1.69; mods in `Mods\Packages`, custom content through CC Magic; both optional) writes no running log, so the pack puts together what there is: `S3SS_LOG.txt` (Sims3SettingsSetter, when installed), `DeviceConfig.log`, each new `xcpt*.txt` crash file and NRaas ErrorTrap's `ScriptError*.xml`. A crash file gives the exception, `module+offset`, whether the address had been freed and how much of the 4 GB was left; low free memory is called out of memory, and one spot is named (`TS3W.exe+0x2E73AC` on 1.67.2, the live-settings reader), with advice that knows which Sims3SettingsSetter version crashed and which is installed now. A crash dump beside it gets the same reading (`m`). ErrorTrap reports name the mod under a script error and the Sims it removed from the save. While the game runs it reads the free address space (`A`) and warns once each at 800, 500 and 300 MB (`memory_warn_mb` in settings.json), and again if a save is written below the last step. A run that got that low, or ran without Sims3SettingsSetter or part of its CC, never becomes the known-good setup. "A save is open" comes from `CurrentGame.sims3`. The pre-flight checks the 4 GB flag, 64-bit DLLs and more than one ASI loader in `Bin`, a doubled Smooth Patch, the S3SS version, `GraphicsRules.sgr` / `GraphicsCards.sgr` against the card found, `Resource.cfg`, damaged, doubled and conflicting packages, Sims3Packs in the wrong folder, NRaas versions (read from the scripts) and missing parent mods, saves without a backup, and repeated crashes (`X`). `M` lists the native mods, NRaas mods and other packages, `D` every pre-flight finding in full, `F` finds a package or Sims3Pack by name or resource id, `U` shows packages that change the same thing (also against CC Magic's cache), and `j` checks the Sims3SettingsSetter overlay key against the game's keys. Pre-flight also warns about engine values Sims3SettingsSetter forces and its lot streaming bug, and knows DXVK. For CC Magic (`C`) it finds zeroed, cut-short and Store-encrypted packs, which CC Magic skips without a word, and compares its merged cache with its content resource by resource. Beta: two real runs so far (an out-of-memory crash and a clean one, both read correctly).

## Updates

(Only the official ready-to-run program updates itself, from 2.1.0 on. A run from the source never does, and neither does a
program made with `build.py`.)

New versions come in by themselves:

* While the console is open and no game runs, it looks at its download page on GitHub (at most every 6 hours) and gets a
  newer version if there is one. It goes in the next time you start the console, and the window says what changed.
* Only a version signed by Loveless Gaming is accepted.
* It never looks, downloads or switches while a game runs, and says nothing when you are offline.
* Your `data` folder is never part of an update. The version before stays next to the new one: press `+`, then `b`, to go
  back. If a new version does not start, the old one carries on by itself. If the window does not even open any more,
  double-click `go-back.bat` in the `program` folder.
* **To switch updates off:** press `+`, then `o`. Or put `{"auto_update": false}` in `data\console.json`.
* GitHub sees what it sees with any download (your internet address). The console sends no name, no number and no statistics.
* Make shortcuts to the `.bat` files, not to the `.exe`: its folder changes with every version.

`--updates` shows how it stands; `--updates now`, `on`, `off` and `back` do the same as the keys.

## Command line

`python -m loveless_console --game gamma --check | --analyze [LOG] | --report | --share | --history | --changes | --bless | --dumps | --events | --keybinds | --online-check | --tail | --list`

`--online-check` runs the online update check once (the live console's O key), prints it and exits; asking for it is the opt-in. `--online` only allows online checks for one live-console session.

Starship Troopers: Terran Command (6.5.0, vanilla or with Data table mods and Workshop missions) follows Unity's `Player.log` in `LocalLow\The Artistocrats\Starship Troopers`. It drops the C# call stacks the game prints under nearly every line, shows the phases, and lists each mission with its source, the game version it was made in, its result and its saves (`M`). It says whether the game saw changed Data files (its integrity check): saves from such a run are marked as modded, and `M` shows which saves are. It counts pauses of 0.1 s or more that the game's music engine noticed, with the longest one. The log has no clock of its own, so times come from the nearest music or save line. The pre-flight (`D`) compares an applied Loveless Terran Command patch with the files on disk (a game update puts originals back), and reports damaged Data tables, extra DLLs next to the game, graphics settings another program wrote, and saves without readable details. Each `Save-*` folder is copied as the game writes it. Read-only toward the game and its settings.

Exit codes: `--check` gives 0 clean, 1 warnings, 2 problems. 3 means the console could not do what was asked (unknown
game, bad option, no log, an error inside the console); the launcher `.bat` keeps its window open on 3 so the message stays
readable.

`--path KEY=DIR` overrides a detected folder for one run (for example `--path gamma_root=D:\GAMMA`, or for Terraria
`game_dir`, `user_dir`, `workshop_dir`, `logs`; for Elden Ring `mod_root`, `game_dir`, `save_dir`, `me3_logs`,
`launcher_dir`; for Mass Effect `game_dir`, `save_dir`; for KCD2 `game_dir`, `mods_dir`,
`save_dir`, `staging`; for RimWorld `game_dir`, `user_dir`, `workshop_dir`, `rimsort_dbs`; for Kenshi `game_dir`, `workshop_dir`, `save_dir`; for Subnautica `game_dir`, `user_dir`, `staging`; for Hellgate `game_dir`, `user_dir`, `revival_launcher`; for FS25 `game_dir`, `profile_dir`, `mods_dir`; for Sons `game_dir`, `user_dir`; for VEIN `game_dir`, `save_root`; for Going Medieval `game_dir`, `user_dir`, `mods_dir`, `workshop_dir`; for State of Decay 2 `game_dir`, `saved_dir`, `so2_dir`; for The Sims 3 `game_dir`, `user_dir`, `ccmagic_dir`; for Terran Command `game_dir`, `user_dir`, `log_dir`, `workshop_dir`; for LoreRim `lorerim_root`, `profile` (the MO2 profile name), `game_dir`; for Cyberpunk `game_dir`, `save_root`, `appmanifest` (a Steam `appmanifest_1091500.acf`)); put it under
`"paths"` in `data\<game>\settings.json` to keep it.

## Credits

- **MeitouClient** (GPL-3.0): the Kenshi pack's .mod merge follows the load rules in its format notes
  (`docs/formats/fcs-mod.md`). Facts only; no MeitouClient code is used.
- **LZO** by Markus F.X.J. Oberhumer (GPL, version 2 or later): the GAMMA pack's reader for the game's .db archives follows how
  it unpacks files.
