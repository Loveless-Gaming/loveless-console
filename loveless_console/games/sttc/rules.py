# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""What Terran Command's Player.log lines mean (6.5.0, Unity 6000.3 IL2CPP).

Unity prints a C# call stack under almost every line; the analyzer drops those frames, so a rule only ever sees messages.
Noise rules come from a vanilla run (Battle of Klendathu, 2026-12-25). Rules for lines not yet seen in a real log say so."""
from loveless_console.core.rules import builder

RULES, rule = builder()

# ---------------------------------------------------------------- normal on vanilla
rule('sttc.dev_state', r'^DevUserState should not be used', 'noise', 'game')
rule('sttc.missing_script', r'^The referenced script .*is missing!', 'noise', 'game')
rule('sttc.pylon', r'^territory_point_security is not a valid unit type for this ability', 'noise', 'game')
rule('sttc.audio_time', r'^Attempting to set `time` on an audio source', 'noise', 'game')
rule('sttc.video', r'^(Color primaries \d+ is unknown|Unexpected timestamp values detected)', 'noise', 'game')
rule('sttc.dontdestroy', r'^DontDestroyOnLoad only works for root', 'noise', 'game')
rule('sttc.autopilot', r'BamAutoPilot cannot yet be engaged', 'noise', 'audio')
rule('sttc.late', r'^Bam \S+ > (Late update:|Successfully recovered)', 'noise', 'audio')          # counted by the analyzer
rule('sttc.trigger', r'^(Set trigger|Executing trigger)', 'noise', 'mission')            # trigger names can hold any word
rule('sttc.ach', r'^\[(AchievementsService|SteamUserStatsApiService)\]', 'noise', 'game')
rule('sttc.integrity_ok', r'^\[App integrity\] (files:|expected )', 'noise', 'game')             # compared by the analyzer

# ---------------------------------------------------------------- the ones that matter
rule('sttc.integrity', r'^\[App integrity\] check failed', 'warn', 'mods',
     'The game sees changed Data files: saves from this run are marked as modded',
     explain='At launch the game compares its Data folder with a checksum. A mod that edits a Data table always trips this. The '
             'game still runs. What else the mark changes (achievements, for example) is not known.',
     fix='Expected with a Data mod. Without one: Steam > Properties > Installed Files > Verify integrity of game files.')
rule('sttc.no_scenario', r'Couldnt find scenario: (.+)$', 'error', 'mission', 'Mission not found: {0}',
     explain='The game was asked for a mission folder it does not have.',
     fix='If it is a Workshop mission, unsubscribe and subscribe again. If it is from a launch option, remove the option.')
rule('sttc.no_init', r'^\[FATAL\] Application could not initialize', 'fatal', 'game',
     'The game could not start and closed itself',
     explain='It gave up while loading. The error just before this line is the reason.',
     fix='Undo Data mods first, then verify the game files in Steam.')
rule('sttc.fatal', r'^\[FATAL\] (.+)$', 'fatal', 'game', 'Fatal: {0}')
rule('sttc.native_crash', r'^(Crash!!!|=+ OUTPUTTING STACK TRACE =+)', 'fatal', 'game',      # Unity's own text; not seen here yet
     'The game crashed', explain='Unity wrote a crash report.', fix='Press m for the crash dump.')
rule('sttc.oom', r'Could not allocate memory|Out of memory|E_OUTOFMEMORY', 'error', 'memory', 'Out of memory',
     fix='Close other programs, and lower texture quality if it was video memory.')
rule('sttc.d3d', r'(DXGI_ERROR_DEVICE_(?:REMOVED|HUNG|RESET)|device (?:removed|lost))', 'error', 'graphics',
     'The graphics device was lost ({0})', explain='The driver reset or the card stopped answering.',
     fix='Press h: Windows logs the driver reset. Undo any GPU overclock first.')
rule('sttc.exception', r'^((?:[\w`]+\.)*\w*Exception)\b:?\s*(.*)', 'error', 'game', '{0}: {1}')
