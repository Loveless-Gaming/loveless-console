# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the console knows by name. Versions as listed by their authors on 2026-12-22 (stable builds for patch 1.67-1.70)."""
AS_OF = '2026-12-22'
S3SS_LATEST = '1.6.3'
S3SS_API = 'https://api.github.com/repos/sims3fiend/Sims3SettingsSetter/releases/latest'
S3SS_PAGE = 'https://github.com/sims3fiend/Sims3SettingsSetter/releases/latest'
NRAAS_PAGE = 'https://www.nraas.net/community/Mods-List'

# package name (no underscores, lower case) -> newest stable version
NRAAS = {'traveler': 90, 'saver': 22, 'mastercontroller': 135, 'mastercontrollerintegration': 135, 'gohere': 46, 'hybrid': 11,
         'overwatch': 123, 'portraitpanel': 34, 'relationshippanel': 21, 'selector': 14, 'storyprogression': 269,
         'storyprogressioncareer': 269, 'storyprogressionmoney': 269, 'storyprogressionpopulation': 269,
         'storyprogressionskill': 269, 'woohooer': 130, 'woohooerkamasimtra': 130, 'errortrap': 100, 'register': 81,
         'career': 87, 'mastercontrollercheats': 134, 'mastercontrollerprogression': 134, 'storyprogressionextra': 266,
         'storyprogressionrelationship': 267, 'cupcake': 6, 'tagger': 4}

# file names an ASI loader uses to get itself loaded by the game
LOADERS = ('wininet.dll', 'ddraw.dll', 'dinput8.dll', 'dsound.dll', 'winmm.dll', 'version.dll', 'winhttp.dll', 'd3d9.dll',
           'msacm32.dll', 'dxwrapper.dll')

MEMORY_FIX = ('Save and restart every hour or two; fewer big CAS and lot packs; keep the memory-saving S3SS patches on. '
              'DXVK (32-bit d3d9.dll) keeps most textures out of the game\'s memory.')

# crash sites seen more than once: (App version in the crash file, address in TS3W.exe minus its base) -> (title, explanation,
# what to try). 0.2.0.209 is the 1.67.2 retail build; other builds have other code at the same address
CRASH_SITES = {
    ('0.2.0.209', 0x2E73AC): ('Crash in the game\'s live-settings reader',
               'The game was polling its list of live settings and one of them pointed at memory that was already freed. '
               'Memory was not full. Settings tools that hook this list (Sims3SettingsSetter) are the first suspect; '
               'that is a deduction from the code at this address, not proven.',
               'Rename Sims3SettingsSetter.asi to .off for one long session. If the crash then stays away, report it to its author.'),
}
S3SS_SITES = {('0.2.0.209', 0x2E73AC)}         # sites where Sims3SettingsSetter is the suspect: a newer version may have fixed them

# the game's own keys on Windows, from EA's PC manual (key code -> name, action). They cannot be changed in the game.
GAME_KEYS = {0x70: ('F1', 'Live Mode'), 0x71: ('F2', 'Buy Mode'), 0x72: ('F3', 'Build Mode'), 0x74: ('F5', 'Options'),
             0x79: ('F10', 'hide or show the UI'), 0x20: ('Space', 'next Sim'), 0x0D: ('Enter', 'centre on the active Sim'),
             0x1B: ('Esc', 'cancel'), 0x09: ('Tab', 'cameraman mode'), 0x08: ('Backspace', 'delete object'), 0x2E: ('Del', 'delete object'),
             0x21: ('Page Up', 'next floor'), 0x22: ('Page Down', 'previous floor'), 0x24: ('Home', 'next wall mode'),
             0x23: ('End', 'previous wall mode'), 0x25: ('Left', 'move the camera'), 0x26: ('Up', 'move the camera'),
             0x27: ('Right', 'move the camera'), 0x28: ('Down', 'move the camera'), 0xBC: (',', 'rotate'), 0xBE: ('.', 'rotate'),
             0xBB: ('=', 'zoom in'), 0xBD: ('-', 'zoom out'), 0x6B: ('Num +', 'zoom in'), 0x6D: ('Num -', 'zoom out'),
             0xC0: ('`', 'pause'), 0x30: ('0', 'pause'), 0x31: ('1', 'normal speed'), 0x32: ('2', 'fast'), 0x33: ('3', 'ultra fast'),
             0x34: ('4', 'fast until the action ends'), 0x61: ('Num 1', 'normal speed'), 0x62: ('Num 2', 'fast'), 0x63: ('Num 3', 'ultra fast'),
             0x50: ('P', 'pause'), 0x4A: ('J', 'skill journal'), 0x49: ('I', 'inventory'), 0x4D: ('M', 'map view'), 0x5A: ('Z', 'zoom'),
             0x58: ('X', 'zoom'), 0x41: ('A', 'move the camera'), 0x44: ('D', 'move the camera'), 0x53: ('S', 'move the camera'),
             0x57: ('W', 'move the camera')}
GAME_KEYS.update({0x35 + i: (str(5 + i), 'saved camera position %d' % (i + 1)) for i in range(5)})
OTHER_KEYS = {0x2D: 'Insert', 0x2C: 'Print Screen', 0x91: 'Scroll Lock', 0x13: 'Pause', 0x73: 'F4', 0x75: 'F6', 0x76: 'F7', 0x77: 'F8',
              0x78: 'F9', 0x7A: 'F11', 0x7B: 'F12'}
