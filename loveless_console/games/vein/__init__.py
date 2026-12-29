# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""VEIN (Steam, Windows) with UE4SS Lua/C++ mods and pak mods.

0.025 hotfix 3 (build 25970224, 2026-10-15), UE 5.6.1, exe Vein\Binaries\Win64\Vein-Win64-Test.exe. The experimental branch
(0.026, UE 5.8) needs the other UE4SS build. Follows two logs:
  Vein\Saved\Logs\Vein.log          the engine's log (UTC stamps; the last ~10 runs kept as Vein-backup-<UTC>.log)
  Vein\Binaries\Win64\ue4ss\UE4SS.log   UE4SS start-up, every mod it starts, Lua errors (local-time stamps)
Saves: %LOCALAPPDATA%\Vein\Saved\SaveGames\*.vns (one slot file plus Autosave_<date>.vns every five minutes, ~35 MB each).
The pre-flight checks UE4SS and its settings against the game's engine, the Mods folder (layout, mods.txt / enabled.txt,
LoadMap-hook users, keys), native helper logs that say the exe changed, mod paks older than UE 5.6, and a pak-blame table
made from the kept Vein logs (which pak was mounted in every crash). Read-only toward the game folder.
"""
import json, os, time

from loveless_console.core.pack import GamePack, Finding, preflight_result
from loveless_console.core.saves import SaveSet
from loveless_console.core import paths as P
from loveless_console.core.util import human_size
from .rules import RULES
from .analyzer import VeinAnalyzer
from . import mods as M

APPID = '1857950'
EXE = 'Vein-Win64-Test.exe'


class Pack(GamePack):
    id = 'vein'
    name = 'VEIN'
    short = 'VEIN'
    version = '2.0.0'
    status = 'beta'             # built 2026-12-12 from the developer's 2026-10-17 logs; waiting for a live session on the curated set
    tied_to = 'UE4SS mods (Nexus) and ~mods paks'
    steam_appid = APPID
    process_names = [EXE, 'Vein.exe']
    keys = {'M': ('mods: UE4SS mods started this run, mod paks mounted', 'mods'),
            'D': ('pre-flight mod check (UE4SS, settings, Mods folder, paks)', 'modcheck'),
            'P': ('pak blame: outcome of the last ~10 launches against the mod paks mounted', 'pakblame')}
    DEFAULT_SETTINGS = {}
    rules = RULES
    Analyzer = VeinAnalyzer
    min_ingame_s = 900
    session_from_process = True     # Vein.log starts with ~1,170 unstamped lines
    reading_on_clean = True         # a clean close can still mean UE4SS stopped and no mod ran

    def __init__(self, ctx):
        super().__init__(ctx)
        self._an = None
        self._scan = None

    # ------------------------------------------------------------------ discovery
    def detect(self):
        o = self.ctx.path_override
        game = o('game_dir') or P.find_steam_game(APPID, ('Vein',)) or ''
        win64 = os.path.join(game, 'Vein', 'Binaries', 'Win64') if game else ''
        if game and not os.path.isfile(os.path.join(win64, EXE)):
            game, win64 = '', ''
        ue4ss = os.path.join(win64, 'ue4ss') if win64 else ''
        self.paths = {'game_dir': game, 'win64': win64, 'ue4ss_dir': ue4ss,
                      'mods_dir': os.path.join(ue4ss, 'Mods') if ue4ss else '',
                      'paks_dir': os.path.join(game, 'Vein', 'Content', 'Paks') if game else '',
                      'log_dir': os.path.join(game, 'Vein', 'Saved', 'Logs') if game else '',
                      'save_root': o('save_root') or P.local_appdata('Vein', 'Saved', 'SaveGames'),
                      'config_dir': P.local_appdata('Vein', 'Saved', 'Config', 'Windows'),
                      'crash_root': os.path.join(game, 'Vein', 'Saved', 'Crashes') if game else ''}
        return bool(game)

    def p(self, key):
        if not self.paths:
            self.detect()
        return self.ctx.path_override(key) or self.paths.get(key)

    def logs(self):
        out = {}
        v = os.path.join(self.p('log_dir') or '', 'Vein.log')
        if os.path.isfile(v):
            out['vein'] = v
        u = os.path.join(self.p('ue4ss_dir') or '', 'UE4SS.log')
        if os.path.isfile(u):
            out['ue4ss'] = u
        return out

    def source_for(self, path):
        return 'ue4ss' if 'ue4ss' in os.path.basename(path).lower() else 'vein'

    def analyzer(self, known=None, ignore=None, expected=None):
        self._an = VeinAnalyzer(self.ruleset(), known=known, ignore=ignore, expected=expected)
        return self._an

    # ------------------------------------------------------------------ mods
    def scan(self):
        if self._scan is None:
            self._scan = M.scan(self.p('game_dir'))
        return self._scan

    def mods_loaded(self, analyzer):
        an = analyzer or self._an
        if an is not None and an.started:
            return len(an.started) + len(an.paks)
        sc = self.scan()
        return (sum(1 for m in sc.get('mods') or [] if m['on']) + len(sc.get('paks') or [])) or None

    def build_id(self):
        return (P.steam_app_manifest(APPID) or {}).get('buildid')

    def game_version(self, analyzer=None):
        an = analyzer or self._an
        eng = getattr(an, 'engine', '') if an is not None else ''
        b = self.build_id()
        parts = [('build %s' % b) if b else '', ('UE %s' % eng.split('-')[0]) if eng else '']
        return ' '.join(x for x in parts if x) or None

    def _engine(self):
        an = self._an
        if an is not None and an.engine:
            return an.engine.split('-')[0]
        txt = ''
        try:
            with open(os.path.join(self.p('log_dir') or '', 'Vein.log'), encoding='utf-8', errors='replace') as fh:
                txt = fh.read(200000)
        except OSError:
            pass
        import re
        m = re.search(r'LogInit: Engine Version: (\d+\.\d+\.\d+)', txt)
        return m.group(1) if m else ''

    # ------------------------------------------------------------------ evidence
    def save_sets(self):
        return [SaveSet('saves', self.p('save_root'), pattern=r'\.vns$', min_bytes=1_000_000, min_interval_s=120)]

    def dump_dirs(self):
        root = self.p('crash_root') or ''
        subs = [os.path.join(root, n) for n in _ls(root)][-10:]
        return [P.crash_dump_dir(), self.p('ue4ss_dir') or '', P.local_appdata('Vein', 'Saved', 'Crashes')] + subs

    def dump_filter(self, filename):
        f = filename.lower()
        return f.endswith('.dmp') and (f.startswith(('crash_', 'uecc-', 'vein')) or f == 'ueminidump.dmp')

    dump_families = [
        ('VEIN-ue4ss', lambda d: (d.get('module') or '').lower().startswith(('ue4ss', 'dwmapi')),
         'Crash inside UE4SS', 'UE4SS (or a C++ mod it loaded) crashed the game.',
         'Check UE4SS-settings.ini with the pre-flight (k); move C++ mods (dlls\\main.dll) out one at a time.'),
        ('VEIN-game', lambda d: (d.get('module') or '').lower().startswith('vein-win64'),
         'Crash inside the game code', 'With mod paks mounted, usually a pak built for another game build.',
         'P lists the paks mounted in every crash; remove the top suspect first.'),
        ('VEIN-gpu', lambda d: (d.get('module') or '').lower().startswith(('nvwgf', 'amdxx', 'd3d12', 'nvlddmkm')),
         'Crash in the graphics driver', 'GPU driver or overclock.', 'Update/roll back the driver; lower settings.'),
    ]
    dump_notes = [(('ue4ss',), 'UE4SS.dll is on the crashing thread.'),
                  (('main.dll',), 'A UE4SS C++ mod (dlls\\main.dll) is on the crashing thread.')]

    def snapshot_files(self):
        out = {}
        for n in ('UE4SS-settings.ini', os.path.join('Mods', 'mods.txt')):
            f = os.path.join(self.p('ue4ss_dir') or '', n)
            if os.path.isfile(f):
                out[os.path.basename(n)] = f
        g = os.path.join(self.p('config_dir') or '', 'GameUserSettings.ini')
        if os.path.isfile(g):
            out['GameUserSettings.ini'] = g
        return out

    def fingerprint(self):
        sc = self.scan()
        if not sc.get('mods') and not sc.get('paks'):
            return None
        items = {'%s (%s)' % (m['name'], m['kind'] or '?'): 'on' if m['on'] else 'off' for m in sc.get('mods') or []}
        for p in sc.get('paks') or []:
            items['pak ' + p['file']] = time.strftime('%Y-%m-%d', time.localtime(p['mtime'])) if p['mtime'] else '?'
        files = {}
        for f in (os.path.join(sc['win64'], EXE), os.path.join(sc['ue4ss_dir'], 'UE4SS.dll')):
            if os.path.isfile(f):
                st = os.stat(f)
                files[os.path.basename(f)] = '%s %s' % (human_size(st.st_size), time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime)))
        ini = sc.get('ini') or {}
        settings = {k: ini[k] for k in ini if k.split('.')[-1] in ('bForceGUObjectArrayForIteration', 'MajorVersion', 'MinorVersion',
                                                                    'HookLoadMap', 'HookInitGameState', 'HookEngineTick')}
        return {'game': 'VEIN %s' % (self.game_version() or '?'), 'items': items, 'order': sorted(items), 'settings': settings,
                'files': files}

    # ------------------------------------------------------------------ pre-flight
    def preflight(self, progress=None):
        t0 = time.time()
        F, exp = [], {}
        game = self.p('game_dir')
        if not game:
            F.append(Finding('error', 'VEIN not found', 'No Steam library has app %s.' % APPID,
                             'Set "game_dir" under "paths" in settings.json.'))
            return preflight_result(F, exp, {'seconds': round(time.time() - t0, 1)})
        self._scan = sc = M.scan(game)
        for f in M.findings(sc, self._engine()):
            F.append(Finding(f[0], f[1], f[2], fix=f[3], items=f[4], id=f[5]))
        for mod, _, _, _ in sc.get('native_logs') or []:
            exp['mod:' + mod.lower()] = 'pre-flight: its native part does not match this game build'
        try:
            with open(self.ctx.file('modscan.json'), 'w', encoding='utf-8') as fh:
                json.dump(sc, fh, indent=1)
        except OSError:
            pass
        return preflight_result(F, exp, {'seconds': round(time.time() - t0, 1),
                                         'mods': sum(1 for m in sc.get('mods') or [] if m['on']), 'paks': len(sc.get('paks') or [])})

    def keybind_clashes(self):
        if not self.p('game_dir'):
            return ['VEIN not found']
        keys = {}
        for m in self.scan().get('mods') or []:
            if m['on']:
                for k in m['keys']:
                    keys.setdefault(k, []).append(m['name'])
        out = []
        for k, v in sorted(keys.items()):
            extra = [M.GAME_KEYS[k]] if k in M.GAME_KEYS else []
            out.append('%s%-12s %s' % ('!' if len(v) + len(extra) > 1 else ' ', k, ', '.join(v + extra)))
        return out or ['No key binds found in the enabled mods\' Lua files']

    # ------------------------------------------------------------------ post-mortem
    def reading(self, pm):
        an = self._an
        out = []
        if an is None:
            return out
        verdict = pm['run']['verdict']
        if an.ue4ss_fatal and not an.ue4ss_up:
            out.append('UE4SS stopped at start-up (%s), so no Lua mod ran this session even though the game played on. '
                       'Run the pre-flight (k): it checks the settings that caused this before.' % an.ue4ss_fatal)
        elif 'ue4ss' not in an.sources and an.lines:
            out.append('No UE4SS.log was written this run: UE4SS is not installed or its dwmapi.dll is missing.')
        if an.crash_info and an.paks:
            names = [p.rsplit('/', 1)[-1] for p in an.paks]
            kind = an.crash_info.get('exception') or ''
            frames = ' '.join(an.crash_info.get('frames') or [])
            if 'TSizedHeap' in (an.crash_info.get('msg') or '') or 'Serialize' in frames or 'LinkerLoad' in frames:
                out.append('The crash came while the engine was reading assets, with these mod paks mounted: %s. A pak cooked for '
                           'another game build is the most likely cause; P shows which one was in every crash.' % ', '.join(names))
            else:
                out.append('Crashed (%s) with mod paks mounted: %s.' % (kind or 'see detail', ', '.join(names)))
        if an.lua_errors:
            top = sorted(an.lua_errors.items(), key=lambda kv: -kv[1])[:3]
            out.append('Lua errors this run: %s.' % ', '.join('%s (%d)' % kv for kv in top))
        if verdict != 'clean' and not an.reached('menu') and an.lines:
            out.append('It ended before the main menu: mod paks and C++ mods load before then; Lua mods mostly after.')
        return out

    def not_good_reason(self, analyzer, run):
        an = analyzer or self._an
        if an is not None and an.ue4ss_fatal and not an.ue4ss_up:
            return 'UE4SS stopped at start-up, so the mods did not run'
        return None

    def info_lines(self):
        rows = [('Game folder', self.p('game_dir')), ('UE4SS', self.p('ue4ss_dir')), ('Mods', self.p('mods_dir')),
                ('Mod paks', os.path.join(self.p('paks_dir') or '', '~mods')), ('Logs', self.p('log_dir')),
                ('Saves', self.p('save_root')), ('Settings', self.p('config_dir'))]
        return ['%-12s %s' % (k, v or '-') for k, v in rows]

    # ------------------------------------------------------------------ pack keys
    def action_mods(self, ui):
        an = ui.mon.an if getattr(ui, 'mon', None) else self._an
        sc = self.scan()
        started = getattr(an, 'started', {}) or {}
        ui.head('UE4SS mods: %d installed, %d on' % (len(sc.get('mods') or []), sum(1 for m in sc.get('mods') or [] if m['on'])))
        for m in sc.get('mods') or []:
            st = ('started' if m['name'] in started else ('not started' if started else '')) if m['on'] else 'off'
            ui.out('  %-30s %-4s %-12s %s' % (m['name'][:30], m['kind'] or '?', st, ' '.join(m['keys'])[:40]))
        ui.head('Mod paks: %d' % len(sc.get('paks') or []))
        for p in sc.get('paks') or []:
            ui.out('  %-40s %s%s' % (p['file'][:40], time.strftime('%Y-%m-%d', time.localtime(p['mtime'])) if p['mtime'] else '?',
                                     '  (older than UE 5.6)' if p['pre_56'] else ''))

    def action_modcheck(self, ui):
        sc = self._scan = M.scan(self.p('game_dir'))
        ui.head('Pre-flight mod check')
        for f in M.findings(sc, self._engine()):
            ui.out('  [%s] %s' % (f[0], f[1]))
            for it in (f[4] or [])[:30]:
                ui.out('       ' + it)

    def action_pakblame(self, ui):
        runs = self.scan().get('runs') or []
        ui.head('Last %d launches (Vein.log + backups)' % len(runs))
        for r in runs:
            when = time.strftime('%m-%d %H:%M', time.localtime(r['start'])) if r['start'] else '?'
            ui.out('  %s  %-8s %s' % (when, r['outcome'] + ('*' if r['dump'] else ''), ', '.join(r['paks']) or '(no mod paks)'))
        table, suspects = M.pak_blame(runs)
        ui.head('Per pak: crash / clean exit / cut off (alone: crash / clean)')
        for p, t in sorted(table.items()):
            ui.out('  %-34s %d / %d / %d   (%d / %d)' % (p[:34], t['crash'], t['exit'], t['cut-off'], t['alone_crash'], t['alone_exit']))
        for p, t, in_all in suspects:
            ui.out('  SUSPECT: %s%s' % (p, ' (in every crash)' if in_all else ''))
        ui.out('  * = log cut off, counted as a crash because UE4SS wrote a crash dump then')


def _ls(d):
    try:
        return sorted(os.listdir(d)) if d else []
    except OSError:
        return []
