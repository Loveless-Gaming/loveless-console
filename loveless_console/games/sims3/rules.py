# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the lines in The Sims 3's few logs mean: S3SS_LOG.txt (Sims3SettingsSetter), DeviceConfig.log, ErrorTrap's
ScriptError_*.xml. The game's crash files (xcpt) are read whole by the analyzer."""
from loveless_console.core.rules import builder

RULES, rule = builder()

rule('s3ss.version', r'Detected game version: (.+?) \[', 'info', 's3ss', 'Game version: {0}', source='s3ss')
rule('s3ss.unknown', r'(?:Unknown|Unsupported|Unrecogni[sz]ed) game version', 'error', 's3ss', 'S3SS does not know this game build',
     'Its patches look for exact code, so most of them stay off.', 'Use the S3SS build made for your game version.', source='s3ss')
rule('s3ss.pending', r'pendingSavedValues size=(\d+)', 'debug', 's3ss', 'S3SS kept {0} saved settings for later', source='s3ss')
rule('s3ss.error', r'^\[ERROR\]\s*(?:\[([^\]]+)\])?\s*(.*)', 'error', 's3ss', 'S3SS: {1}', 'A patch did not go in ({0}). The game runs without it.',
     'Switch that patch off, or update Sims3SettingsSetter.', source='s3ss')
rule('s3ss.warn', r'^\[WARN(?:ING)?\]\s*(?:\[([^\]]+)\])?\s*(.*)', 'warn', 's3ss', 'S3SS: {1}', '({0})', source='s3ss')
rule('s3ss.line', r'.', 'noise', source='s3ss')

rule('gfx.card', r'Name \(database\):\s*(.*?)\s*\[Found: 0', 'info', 'graphics', 'Your card is not in GraphicsCards.sgr: {0}',
     'The game guesses from the name.', 'See the pre-flight (k).', source='device')
rule('gfx.memory', r'Texture memory:\s+0MB\s*$', 'warn', 'graphics', 'The game sees 0 MB of video memory',
     'It rates the card lowest for memory, which holds back shadows and textures.', 'See the pre-flight (k): one line in GraphicsRules.sgr.',
     source='device')
rule('gfx.line', r'.', 'noise', source='device')

rule('trap.exception', r'^\s*((?:System|Sims3|NRaas|ScriptCore)[\w.]*Exception)\b:?\s*(.*)', 'error', 'script', 'Script error: {0}', '{1}',
     'The first mod named in the lines under it is the lead. Reset the Sim or object with NRaas if it stays stuck.', source='errortrap')
rule('trap.destroyed', r'^Destroyed(?: Object Found)?:\s*(?:Sims3\.Gameplay\.)?(\S+)', 'info', 'cleanup', 'ErrorTrap removed a broken reference: {0}',
     'Leftovers in the save, cleaned while loading.', collapse='Broken references cleaned by ErrorTrap', source='errortrap')
rule('trap.sim', r'^SimDescription Removed:\s*(.+)', 'warn', 'cleanup', 'ErrorTrap removed a broken Sim: {0}',
     'That Sim\'s record in the save was damaged or belonged to nothing, so ErrorTrap took it out.',
     'If it is a Sim you play, go back to an older save. Otherwise nothing to do.', collapse='Broken Sims removed by ErrorTrap', source='errortrap')
rule('trap.outofworld', r'^Out of World Object Found \d*:\s*(?:Sims3\.Gameplay\.)?(\S+)', 'info', 'cleanup', 'Object outside the world: {0}',
     'Normal for inventory items; a very long list means a save that needs a clean-up.', collapse='Objects outside the world', source='errortrap')
rule('trap.line', r'.', 'noise', source='errortrap')
