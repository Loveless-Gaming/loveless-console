# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""What VEIN's Vein.log and UE4SS's UE4SS.log lines mean.

Built from the developer's real logs of 2026-10-17 (0.025 hotfix 3, build 25970224, UE 5.6.1, UE4SS 3.0.1-1176 deployed by Vortex):
eleven launches, four crashes while mod paks mounted, one launch where UE4SS stopped at a fatal error and the game played on.
Vein.log body after the "[2026.10.17-15.08.26:785][  0]" prefix: "LogCategory: Verbosity: message" (Display/Log lines have
no verbosity word). UE4SS lines are "[2026-10-17 08:08:16.2478664] message". UE4SS v4 rules (LoadMap hook disabled, Lua
property sizes) come from the RedDotSightFix author's shipped v4.0.0 log and are hints until the developer's own v4 log exists.
The analyzer handles the two crash blocks (Sentry "Fatal error!" and appError) itself; the rules here name them."""
from loveless_console.core.rules import builder

RULES, rule = builder()

MOD_DIR = r'[\\/]Mods[\\/]([^\\/]+)[\\/]'

# ---------------------------------------------------------------- crashes (raised by the analyzer from whole blocks)
rule('vein.crash.serialize', r'^CRASH\|EXCEPTION_ACCESS_VIOLATION\|serialize', 'fatal', 'crash',
     'Crash while loading game assets (bad data in a pak)',
     explain='The engine crashed reading an asset (SerializeUnversionedProperties / LinkerLoad in the stack). With mod paks '
             'mounted this is almost always a pak cooked for another game build: its assets no longer match the game\'s classes.',
     fix='Remove the mod paks listed under "Mod paks" one at a time (newest or oldest first); the pak-blame table (P) shows '
         'which pak was mounted in every crash.')
rule('vein.crash.alloc', r'^CRASH\|appError\|.*TSizedHeapAllocator', 'fatal', 'crash',
     'Crash: the engine was asked for an impossible array size',
     explain='"Trying to resize TSizedHeapAllocator to an invalid size" means an asset gave a garbage element count. With mod '
             'paks mounted that is a pak built for another game build.',
     fix='Remove the mod paks one at a time; P shows which pak was in every crash.')
rule('vein.crash.appError', r'^CRASH\|appError\|', 'fatal', 'crash', 'Engine fatal error (appError)',
     explain='The engine stopped itself on a failed check. The file and message are in the detail.')
rule('vein.crash.gpu', r'^CRASH\|.*(D3D12|DXGI_ERROR|GPU crashed|device removed)', 'fatal', 'gpu', 'GPU / graphics driver crash',
     fix='Update or roll back the GPU driver; lower settings if it repeats in the same place.')
rule('vein.crash', r'^CRASH\|', 'fatal', 'crash', 'VEIN crashed',
     explain='Sentry wrote a crash callstack into Vein.log; the top game function is in the detail.')

# ---------------------------------------------------------------- UE4SS: problems
rule('ue4ss.fatal', r'^Fatal Error: (.*)', 'error', 'ue4ss', 'UE4SS stopped at a fatal error: mods did not run',
     explain='{0}. UE4SS gave up during start-up but the game kept running, so no Lua mod (and any C++ mod that needed '
             'UE4SS afterwards) did anything this session. A mod manager update that resets UE4SS-settings.ini is a known cause.',
     fix='Check UE4SS-settings.ini (pre-flight k): bForceGUObjectArrayForIteration = true and the engine version override = '
         'the game\'s engine. If it repeats, install the UE4SS build made for VEIN (Nexus 236 "VEINStable").',
     source='ue4ss')
rule('ue4ss.loadmap_off', r'^\[LoadMap\] Tried to install hook but hooking is disabled', 'warn', 'ue4ss',
     'LoadMap hook is off (HookLoadMap = 0)',
     explain='Mods that set themselves up in RegisterLoadMapPostHook never run their setup with this setting.',
     fix='Set HookLoadMap = 1 in UE4SS-settings.ini, or use the mod\'s InitGameState build if it has one.',
     source='ue4ss', collapse='LoadMap hook disabled')
rule('ue4ss.hook_failed', r'Failed to add hook, detour installation likely failed', 'noise', 'ue4ss', source='ue4ss')
rule('ue4ss.lua_error', MOD_DIR + r'Scripts[\\/]([^:\s]+\.lua):(\d+):\s*(.*)', 'error', 'lua', 'Lua error in {0}: {1}:{2}',
     explain='{3}', fix='Check the mod\'s page for an update for this VEIN build; the line number points at the failing call.',
     mod=0, source='ue4ss')
rule('ue4ss.lua_error2', r'([\w .\-]+)[\\/]Scripts[\\/]([^:\s]+\.lua):(\d+):\s*(.*)', 'error', 'lua', 'Lua error in {0}: {1}:{2}',
     explain='{3}', mod=0, source='ue4ss')
rule('ue4ss.lua_generic', r'^\[Lua\] (?:Error|error)[: ]\s*(.*)', 'error', 'lua', 'Lua error', explain='{0}', source='ue4ss')
rule('ue4ss.no_mod', r"Mod '(.+?)' (?:has no|is missing) (?:main\.lua|main\.dll|Scripts|dlls)", 'warn', 'mods',
     'UE4SS found a mod folder with nothing to run: {0}', fix='The folder is one level too deep or too shallow; fix the layout.',
     mod=0, source='ue4ss')
rule('ue4ss.cpp_failed', r"(?:Failed to load|Could not load) (?:C\+\+ )?(?:mod|dll)\W+'?([^'\s]+)", 'error', 'mods',
     'UE4SS could not load C++ mod {0}', explain='The DLL is missing a dependency or was built for another UE4SS.', mod=0,
     source='ue4ss')
rule('ue4ss.traceback', r'^stack traceback:|^\s+\[C\]: in|^\s+.*\.lua:\d+: in ', 'noise', 'lua', source='ue4ss')

# ---------------------------------------------------------------- UE4SS: normal start-up output
rule('ue4ss.offsets', r'^\w[\w:<>]*(?:::\w+)? = 0x[0-9A-F]+$|^\w+ Size: 0x[0-9A-F]+$|^FArchiveState::', 'noise', 'ue4ss', source='ue4ss')
rule('ue4ss.lua_sizes', r'^\[Lua\] (?:Exposing size of|Failed to expose size of)', 'noise', 'ue4ss', source='ue4ss')
rule('ue4ss.hooks', r'Added (?:pre|post)hook with Id|^Unhooking FName constructor|Freed invalid callbacks', 'noise', 'ue4ss',
     source='ue4ss')
rule('ue4ss.disabled', r"^Mod '(.+?)' disabled in mods\.txt", 'noise', 'ue4ss', source='ue4ss')

# ---------------------------------------------------------------- Vein.log: mods and paks
rule('vein.moddetector', r'^LogRamjetModDetector: Warning: Found (\d+) unexpected pak files?\.', 'info', 'paks',
     '{0} mod pak(s) mounted (the game\'s mod detector noticed)',
     explain='VEIN only warns about extra paks; it does not block them.', source='vein')
rule('vein.moddetector_file', r'^LogRamjetModDetector: (?:Warning: Found unexpected pak file|Looking for mods)', 'noise', 'paks',
     source='vein')
rule('vein.skip_package', r'^LogStreaming: Warning: LoadPackage: SkipPackage: (\S+)', 'warn', 'paks',
     'The game skipped a package it could not load: {0}',
     explain='Usually a mod pak that references or replaces an asset this build no longer has.', source='vein',
     collapse='Skipped packages')
rule('vein.oom', r'Ran out of memory|Out of video memory|OutOfMemory', 'fatal', 'memory', 'Out of memory',
     fix='Lower textures / view distance; close other programs.', source='vein')

# ---------------------------------------------------------------- Vein.log: normal on 0.025h3 (seen every launch)
rule('vein.setting_missing', r'^LogVein: Warning: Failed to get setting (\S+)', 'noise', 'game', source='vein')
rule('vein.ui_bound', r'^LogUIActionRouter: Error: Widget \[.*\] is already bound to action', 'noise', 'game', source='vein')
rule('vein.teleport', r'^LogPhysics: Warning: UWorld::FindTeleportSpot', 'noise', 'game', source='vein')
rule('vein.savegame_component', r'^LogVeinSaveGame: Error: Could not resolve dynamic component', 'noise', 'saves', source='vein')
rule('vein.nav', r'^Log(Navigation|CrowdFollowing): Warning', 'noise', 'game', source='vein')
rule('vein.systemnodes', r"^LogSystemNodes: Error: World doesn't have a USystemNodeWorldComponent", 'noise', 'game', source='vein')
rule('vein.steam_appid', r'^LogSteamShared: Warning: (Steam App Id provided|Failed to create steam_appid)', 'noise', 'game',
     source='vein')
rule('vein.sdr', r'^LogRamjet(SteamSocketsAPI|Networking): Warning: (SDR network config|Failed to get connection string)',
     'noise', 'net', source='vein')
rule('vein.misc', r'^Log(RHI|MoviePlayer|Http): Warning|^LogStreaming: Warning: Failed to read file .*SunPosition', 'noise',
     'game', source='vein')
rule('vein.sentry_noise', r'^LogSentrySdk: Error: (\[Callstack\]|Sentry Crash Callstack|$)', 'noise', 'crash', source='vein')
rule('vein.saving', r'^LogVeinSaveGame: (Saving all objects|Finished saving|Saving game to disk|Cloned save game|'
     r'Asynchronously serialized|Loaded save|Applying save|Applied save|Migrating old saves|Successfully migrated)', 'noise',
     'saves', source='vein')
rule('vein.save_failed', r'^LogVeinSaveGame: (?:Error|Warning): (?!Could not resolve dynamic)(.*)', 'warn', 'saves',
     'Save game problem: {0}', source='vein')
