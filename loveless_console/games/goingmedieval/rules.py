# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""What Going Medieval's Player.log lines mean (1.2.24, Unity 2022.3 Mono).

Stamped lines read "[HH:MM:SS.ms] [INFO|WARN|ERR] [Tag] message"; the analyzer keeps "[LEVEL] [Tag] message" as the body the
rules see. Only Info, Warning and Error are written (Debug/Trace are off in release builds), so the mod loader's
"Registered ModInstance" lines never appear.

Noise rules come from the developer's vanilla run (2026-12-12 22:10) and the first modded run (2026-12-13 06:54, 3 mods enabled of 576
deployed). Mod-loader rules use the exact text of the game's log calls (ModManager, ModInstance, MultipleJsonPreprocessors,
RepositoryManager, JsonSerializer, AddressableModManager, read from the decompiled 1.2.24 Assembly-CSharp); the ones not yet
seen in a real log are marked so."""
from loveless_console.core.rules import builder

RULES, rule = builder()

# ---------------------------------------------------------------- normal on vanilla (seen 2026-12-12)
rule('gm.timer_not_started', r'\[DebugTimer\] Timer \w+ was not started', 'noise', 'game')
rule('gm.shader_ok', r'shader supported: True', 'noise', 'game')
rule('gm.watchdog', r'\[WatchDog\] (Memory usage increased|Free RAM)', 'noise', 'game')
rule('gm.effect_none', r'\[StatEffector\] Effect None has no implementation', 'noise', 'game')
rule('gm.almanac_group', r'\[AlmanacUtils\] \w+: \w+ group does not exist in Almanac\.json', 'noise', 'game')
rule('gm.goal_vanilla', r"Goal 'DressUpAnimalGoal' exists in scheduled data but not found in code", 'noise', 'game')
rule('gm.missing_script', r"The referenced script .*is missing!", 'noise', 'game')
rule('gm.mkdir', r'\[FilePathUtils\] Creating missing directory', 'noise', 'game')
rule('gm.thread_abort', r'\[PathProcessorManager\] Cancel signal sent', 'noise', 'game')
rule('gm.mem_stats', r'Failed (Allocations|count)|^\s*\[ALLOC_|Peak (usage|Allocated|Large)', 'noise', 'game')   # Unity memory report at exit
rule('gm.disk_free', r'^GetDiskFreeSpaceEx failed|^\'; path was ', 'noise', 'game')
rule('gm.render_tex', r'^Releasing render texture that is set as Camera\.targetTexture', 'noise', 'game')
rule('gm.crash_upload', r'^Failed to upload Crash Report|\[BugReporterJiraAPI\]|\[BugReporterManager\] Trying to report',
     'noise', 'game')
# the Mods screen asks Steam about each subscribed item's game-version link: logged once per item when the screen opens
# (callers: ModItemView / ModLoaderView only). Seen 54x on 2026-12-13 with 107 subscriptions; harmless.
rule('gm.ws_version', r'\[WorkshopItemVersion\] Invalid published file ID: (\d+)', 'info', 'workshop',
     'Mods screen: Workshop version lookups that found nothing', collapse='Workshop version lookups (Mods screen)')

# ---------------------------------------------------------------- mod loader (exact game text)
rule('gm.no_data_dir', r'\[ModInstance\] Data directory (?P<path>.+?) not found for mod (?P<mod>.+)$', 'warn', 'mods',
     'Mod without a Data folder: {1}',
     explain='The game loads only Data\\ (JSON, sprites, asset bundles). A mod without it is usually a code mod (BepInEx DLLs or '
             'an installer) that the game cannot load by itself. Logged at every launch, enabled or not.',
     fix='Remove it from the Mods folder, or install what its description asks for (BepInEx changes the game folder: decide '
         'that on purpose).', mod='mod', collapse='Mods without a Data folder')
rule('gm.conflict', r"Mod conflict in '(?P<id>[^']*)': mod file (?P<path>.+?) tries to (?P<act>add to|remove from) the list "
                    r"'(?P<prop>[^']+)'", 'error', 'mods', "Mod conflict: {2} '{3}' in {0}",
     explain='The mod uses #APPEND/#REMOVE on a field that is not a list in the merged data (another mod or the game made it '
             'something else, or null). The game skips that change.',
     fix='Update the mod, or load it before the mod that changed the field.', collapse='Mod conflicts (#APPEND/#REMOVE)')
rule('gm.malformed', r'Skipping malformed json mod file (?P<path>.+?): (?P<why>.*)$', 'error', 'mods',
     'Malformed JSON skipped', explain='{1}', fix='Fix the JSON (a stray comma or comment-only file); the whole file is ignored.',
     collapse='Malformed mod JSON files')
rule('gm.no_add_action', r'No Add action registered for (?:.*[\\/])?(?P<file>[^\\/]+?)\s*$', 'warn', 'mods', 'File no repository takes: {0}',
     explain='1.2.24 has no moddable repository by that file name (renamed in 1.0, or a copy such as "Research - Copie.json"). '
             'The file is ignored.', fix='Nothing breaks; the mod\'s change in that file just does not apply.',
     collapse='Files no repository takes')
# merge messages without a mod path (the analyzer names the mod being enabled when one first appears; each repeats on every
# later re-merge). "could not be found in" is followed by the target object dumped as multi-line JSON (skipped).
rule('gm.obj_missing', r'Object (?P<obj>\S+) could not be found in', 'warn', 'mods', 'Mod object dropped: {0}',
     explain='A mod sets a nested object that the merged data does not have (or has as null), so the game drops that part of '
             'the mod. Usually written for an older version of the entry.',
     fix='Harmless unless the mod\'s feature is missing in game; update the mod.')
rule('gm.not_jobject', r"Property (?P<p>\S+) exists but it's not a JObject", 'warn', 'mods', 'Mod object ignored (type mismatch): {0}',
     explain='The mod gives an object where the merged data has a value of another type; that part is skipped.')
rule('gm.not_array', r'(?P<p>\S+) in sourceModel is not an array\. This is not allowed', 'error', 'mods',
     '#APPEND/#REMOVE with a value that is not a list: {0}', explain='The mod\'s own file is wrong; that change is skipped.')
rule('gm.jtoken', r'JToken \w+ is not J(?:Object|Property)', 'error', 'mods', 'Mod file has an unexpected shape',
     explain='A mod file is not {"repository":[...]}-shaped where the merger expects it.')
rule('gm.file_missing', r'\[MultipleJsonPreprocessors\] File (?P<path>.+?) could not be found', 'error', 'mods',
     'Mod file vanished during load', explain='The file was registered but could not be read (moved, OneDrive placeholder).')
rule('gm.deserialize', r'Error deserializing (?:some of jsons of type|json) "(?P<type>[^"]+)"', 'error', 'mods',
     'Repository failed to load: {0}',
     explain='The merged JSON for this repository could not be read into the game\'s classes. The repository is emptied first, so '
             'everything in it (base game included) can be missing this run. Not yet seen in a real log.',
     fix='Look at the mods that touch this file (M lists them); the last one enabled before the error is the first suspect.')
rule('gm.dup_id', r'Mod with id (?P<id>\S+) from (?P<path>.+?) already exists\. Skipping', 'warn', 'mods',
     'Same mod id twice: {0}', explain='Two folders declare the same ModInfo id from the same source; only the first loads.',
     fix='Keep one copy.')
rule('gm.modinfo', r'(No ModInfo\.json file at path|Cannot read ModInfo\.json file at path|ModInfo\.json is empty at path|'
                   r'ModInfo\.json could not be (?:parsed|read as ModModel) at path|ModModel\.Id is null or empty at path|'
                   r'id is not defined in|Could not create ModInstance from path):? (?P<path>.+?)(?:\.\s*$|\.\n|$)', 'error', 'mods',
     'Mod not loaded: {0}', explain='The mod is missing from the mod list.', fix='Fix or replace its ModInfo.json.')
rule('gm.addressable', r'(Error loading mod at|No valid catalog file at) (?P<path>.+)$', 'error', 'mods',
     'Asset bundle mod failed: {0}', explain='The mod\'s AddressableAssets catalog is missing or was built for another game version.',
     fix='Update the mod.')
rule('gm.sprite', r'Failed to load sprite from (?P<path>.+)$', 'warn', 'mods', 'Sprite failed to load',
     collapse='Sprites that failed to load')
rule('gm.goal_unknown', r"Goal '(?P<goal>\w+)' exists in scheduled data but not found in code", 'error', 'mods',
     "Schedule uses a goal the game doesn't have: {0}",
     explain='A mod\'s ScheduleModelRepository.json names a goal that is not in 1.2.24. 1.2 split SleepGoal into SleepGoalWorker / '
             'SleepGoalNpc / SleepGoalAnimal: an old schedule mod can stop settlers sleeping.',
     fix='Update or remove the schedule mod (the pre-flight D names mods that still use SleepGoal).')
rule('gm.scenario', r'(Mod instance not found for scenario|Failed to update scenario) (?P<s>.+)', 'warn', 'mods',
     'Scenario problem: {1}')
rule('gm.mods_dir', r'(Failed to enumerate mods directory at|Root Folder path is not accessible)', 'error', 'mods',
     'The Mods folder could not be read', fix='Check Documents\\Foxy Voxel\\Going Medieval\\Mods (OneDrive placeholders, permissions).')

# ---------------------------------------------------------------- engine
rule('gm.crash', r'^Crash!!!|Fatal error in gc|^\s*ERROR: SymGetSymFromAddr', 'fatal', 'crash', 'Unity native crash',
     explain='The engine itself crashed; the dump reader names the module.')
rule('gm.oom', r'Could not allocate memory|out of memory', 'fatal', 'memory', 'Out of memory')

# ---------------------------------------------------------------- catch-alls (the analyzer groups held exceptions itself)
rule('gm.err', r'^\[ERR\] \[(?P<tag>[^\]]+)\] (?P<msg>.*)', 'error', 'game', 'Error from {0}', explain='{1}')
rule('gm.warn', r'^\[WARN\] \[(?P<tag>[^\]]+)\] (?P<msg>.*)', 'warn', 'game', 'Warning from {0}', explain='{1}')
rule('gm.exception', r'^(?:[\w.]+\.)?(?P<exc>\w+Exception)\b(?::\s*(?P<msg>.*))?', 'warn', 'game', '{0}', explain='{1}',
     collapse=True)
