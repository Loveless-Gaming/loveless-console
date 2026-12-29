# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the State of Decay 2 console's lines mean.

The game writes no text log worth reading, so there are two sources:
  so2       <game>\\So2-ModLoader\\Logs\\modloader-events.log   "[2026-11-11T17:46:02] Deploy finished; Profile=active-safe; ...
                                                                Copied=1; Updated=0; RemovedStale=0; Failures=0; Report=..."
  resolver  <game>\\So2-ModLoader\\Logs\\resolver-events.log    "[...] So2ConflictResolver started; Version=0.3.62.0; ..."
and the crash dumps, which the pack turns into one internal line each when the crash reporter has written them:
  internal  "DUMP|<exception> <module>+0x<offset>[ read 0x<addr>]|<file>"
Wording of the So2 lines is from the developer's events log of 2026-11-11 (So2ModLoader 0.2.57, Conflict Resolver 0.3.62)."""
from loveless_console.core.rules import builder

RULES, rule = builder()

# ---------------------------------------------------------------- crash dumps (one internal line per new dump)
rule('sod2.crash.save', r'^DUMP\|.*StateOfDecay2-Win64-Shipping\.exe\+0x73a37f\b', 'fatal', 'crash',
     'Known save-data crash (exe+0x73a37f)',
     explain='The crash that comes when hovering certain survivors. It reproduces with every mod pak removed: '
             'it is in the save, not in a mod.',
     fix='Avoid those survivors in that community or play another save; the save copies are in data\\sod2\\saves.',
     source='internal')
rule('sod2.crash.basemenu', r'^DUMP\|.*StateOfDecay2-Win64-Shipping\.exe\+0x469ef1\b', 'fatal', 'crash',
     'Known base-menu crash (exe+0x469ef1, null read)',
     explain='A read from a missing object (address 0x129) the moment the base menu opens. Known with So2 '
             'Mod Loader\'s integration pak installed; the exact cause is not known yet.',
     fix='The main suspect is So2 Mod Loader\'s generated 000-0ModIntegration_P.pak.', source='internal')
rule('sod2.crash.gpu', r'^DUMP\|.*(nvwgf2umx|nvlddmkm|amdxx64|atidxx64|d3d11|dxgi)', 'fatal', 'gpu',
     'Crash in the graphics driver', fix='Update or roll back the GPU driver; lower settings if it repeats in one place.',
     source='internal')
rule('sod2.crash', r'^DUMP\|([^|]*)', 'fatal', 'crash', 'State of Decay 2 crashed: {0}',
     explain='A new crash dump in Saved\\Logs. Not one of the two known signatures: m shows the modules on the stack.',
     fix='Note what you were doing; if the same address repeats, it is a pattern worth chasing.', source='internal')

# ---------------------------------------------------------------- So2 Mod Loader
rule('so2.deploy_failed', r'^Deploy finished;.*\bFailures=([1-9]\d*)', 'error', 'so2', 'So2 deploy finished with {0} failure(s)',
     explain='Some paks did not reach Saved\\Paks; the game loads an incomplete set.',
     fix='Open the deploy report named on the line (Reports\\deploy\\...) and fix the failed files before playing.', source='so2')
rule('so2.routine', r'^(So2ModLoader started|So2ConflictResolver started|Deploy started|Deploy finished)', 'noise', 'so2')
rule('so2.error', r'\b(?:Error|Exception|failed)\b(.*)', 'warn', 'so2', 'So2 Mod Loader: {0}', source='so2')
rule('so2.resolver_error', r'\b(?:Error|Exception|failed)\b(.*)', 'warn', 'so2', 'So2 Conflict Resolver: {0}', source='resolver')
