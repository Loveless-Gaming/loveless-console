# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""Going Medieval (Steam, Windows) with data mods (local Mods folder and Steam Workshop).

1.2.24, Unity 2022.3.62f2 (Mono). Follows one log: LocalLow\Foxy Voxel\Going Medieval\Player.log (overwritten each launch; the
run before is Player-prev.log). Lists every mod the game enabled, in load order, with its files (M), names the mod folder behind
loader errors from the path in the message, keeps the UI teardown exceptions of a normal quit out of the problems, and copies
each settlement's saves (VillageSaves\<settlement>\*.sav) as the game writes them.
The pre-flight (D) reads every ModInfo.json in the Mods and Workshop folders plus global.config's on/off list: unreadable
ModInfo, duplicate ids, a mod enabled from both places, enabled mods without Data\, malformed JSON, schedule mods still using
SleepGoal (split in 1.2), Job.json mods, file names no repository takes, non-flat tags, DLL mods without BepInEx, programs in mod
folders, the All The Mods build marker, and a game run that went into an app container's private LocalLow.
Read-only toward the game, the Mods folder and global.config."""
import os, time

from loveless_console.core.pack import GamePack, Finding, preflight_result
from loveless_console.core.saves import SaveSet
from loveless_console.core import paths as P
from loveless_console.core.util import human_size
from .rules import RULES
from .analyzer import GmAnalyzer
from . import mods as M

APPID = '1029780'
EXE = 'Going Medieval.exe'
USER_SUB = ('Foxy Voxel', 'Going Medieval')


class Pack(GamePack):
    id = 'goingmedieval'
    name = 'Going Medieval'
    short = 'Medieval'
    version = '2.0.0'
    status = 'beta'             # built 2026-12-13 from the developer's vanilla run and the first 3-mod run; waiting for the full set
    tied_to = 'data mods (Documents\\...\\Mods and Steam Workshop)'
    steam_appid = APPID
    process_names = [EXE]
    keys = {'M': ('mods: what the game enabled, in load order', 'mods'),
            'D': ('pre-flight mod check (ModInfo, Data, SleepGoal, duplicates)', 'modcheck')}
    rules = RULES
    Analyzer = GmAnalyzer
    min_ingame_s = 900

    def __init__(self, ctx):
        super().__init__(ctx)
        self._an = None
        self._scan = None

    # ------------------------------------------------------------------ discovery
    def detect(self):
        o = self.ctx.path_override
        game = o('game_dir') or P.find_steam_game(APPID, ('Going Medieval',)) or ''
        if game and not os.path.isfile(os.path.join(game, EXE)):
            game = ''
        user = o('user_dir') or P.locallow(*USER_SUB)
        self.paths = {'game_dir': game, 'user_dir': user,
                      'mods_dir': o('mods_dir') or os.path.join(P.documents_dir(), 'Foxy Voxel', 'Going Medieval', 'Mods'),
                      'workshop_dir': o('workshop_dir') or P.workshop_dir(APPID) or '',
                      'save_root': os.path.join(user, 'VillageSaves'),
                      'config': os.path.join(user, 'global.config'),
                      'crash_root': P.temp_dir('Foxy Voxel', 'Going Medieval', 'Crashes')}
        return bool(game)

    def p(self, key):
        if not self.paths:
            self.detect()
        return self.ctx.path_override(key) or self.paths.get(key)

    def logs(self):
        pl = os.path.join(self.p('user_dir') or '', 'Player.log')
        return {'player': pl} if os.path.isfile(pl) else {}

    def source_for(self, path):
        return 'player'

    def analyzer(self, known=None, ignore=None, expected=None):
        self._an = GmAnalyzer(self.ruleset(), known=known, ignore=ignore, expected=expected, owners=self.owners(),
                              expected_mods=self.expected_mods())
        return self._an

    # ------------------------------------------------------------------ mods
    def scan(self, progress=None):
        if self._scan is None:
            self._scan = M.scan(self.p('mods_dir'), self.p('workshop_dir'), self.p('config'), self.p('game_dir'),
                                self.p('user_dir'), progress=progress)
        return self._scan

    def owners(self):
        """{folder name lower: mod name}, plus Workshop ids, so a path in a log line names the mod."""
        try:
            sc = self.scan()
        except Exception:
            return {}
        return {m['folder'].lower(): (m['name'] or m['id'] or m['folder']) for m in sc['mods']}

    def expected_mods(self):
        try:
            return len(M.active(self.scan())) or None
        except Exception:
            return None

    def mods_loaded(self, analyzer):
        an = analyzer or self._an
        if an is not None and an.enabled:
            return len(an.enabled)
        return self.expected_mods()

    def game_version(self, analyzer=None):
        an = analyzer or self._an
        v = getattr(an, 'game_ver', '') if an is not None else ''
        b = P.steam_app_manifest(APPID).get('buildid', '')
        return ' '.join(x for x in (v, ('build %s' % b) if b else '') if x) or None

    # ------------------------------------------------------------------ evidence
    def save_sets(self):
        root = self.p('save_root')
        out = []
        for n in _ls(root):
            d = os.path.join(root, n)
            if os.path.isdir(d):
                out.append(SaveSet('village-%s' % n, d, pattern=r'\.sav$', min_bytes=100000, min_interval_s=60,
                                   is_auto=lambda s: s.lower().startswith('autosave')))
        return out

    def dump_dirs(self):
        return [P.crash_dump_dir()] + [os.path.join(self.p('crash_root'), n) for n in _ls(self.p('crash_root'))][-10:]

    def dump_filter(self, filename):
        f = filename.lower()
        return f.endswith('.dmp') and (f.startswith('going medieval') or f == 'crash.dmp')

    dump_families = [
        ('GM-unity', lambda d: (d.get('module') or '').lower().startswith('unityplayer'),
         'Crash inside the Unity engine', 'Graphics, memory or the GPU driver.',
         'Check the VRAM line; lower texture and shadow quality if it repeats in the same place.'),
        ('GM-mono', lambda d: (d.get('module') or '').lower().startswith('mono-2.0'),
         'Crash inside Mono (the game\'s .NET runtime)', 'Game code (or a BepInEx plugin, if installed) broke the runtime.',
         'Launch with fewer mods enabled; if BepInEx is installed, rename its plugins folder for one run.'),
    ]

    def snapshot_files(self):
        c = self.p('config')
        return {'global.config': c} if c and os.path.isfile(c) else {}

    def fingerprint(self):
        sc = self.scan()
        act = M.active(sc)
        if not act:
            return None
        items = {'%s %s' % (m['system_id'], m['version'] or '?'): m['folder'] for m in act}
        files = {}
        for f in ('Assembly-CSharp.dll',):
            p = os.path.join(self.p('game_dir') or '', 'Going Medieval_Data', 'Managed', f)
            if os.path.isfile(p):
                st = os.stat(p)
                files[f] = '%s %s' % (human_size(st.st_size), time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime)))
        order = [m['system_id'] for m in act if m['source'] == 'Local'] + [m['system_id'] for m in act if m['source'] == 'Workshop']
        return {'game': 'Going Medieval %s' % (self.game_version() or '?'), 'items': items, 'order': order,
                'settings': {}, 'files': files}

    # ------------------------------------------------------------------ pre-flight
    def preflight(self, progress=None):
        t0 = time.time()
        F, exp = [], {}
        if not self.p('game_dir'):
            F.append(Finding('error', 'Going Medieval not found', 'No Steam library has app %s.' % APPID,
                             'Set "game_dir" under "paths" in settings.json.'))
            return preflight_result(F, exp, {'seconds': round(time.time() - t0, 1)})
        self._scan = None
        sc = self.scan(progress=progress)
        for f in M.findings(sc):
            F.append(Finding(f[0], f[1], f[2], fix=f[3], items=f[4], id=f[5]))
        for m in M.active(sc):
            if not m['data'] and not m['error']:
                exp['mod:' + (m['name'] or m['id']).lower()] = 'pre-flight: no Data folder (code mod)'
        return preflight_result(F, exp, {'seconds': round(time.time() - t0, 1), 'mods': len(M.active(sc)),
                                         'folders': len(sc['mods'])})

    # ------------------------------------------------------------------ post-mortem
    def reading(self, pm):
        an = self._an
        out = []
        if an is None:
            return out
        verdict = pm['run']['verdict']
        exp = self.expected_mods()
        if an.reached('mods') and not an.reached('menu') and verdict != 'clean':
            out.append('It ended while mods were being enabled (%d%s done, last: %s). With a big list this step takes minutes; '
                       'if it was closed by hand, give it longer next time.' % (
                           len(an.enabled), (' of %d' % exp) if exp else '',
                           max(an.enabled, key=lambda k: an.enabled[k]['n']) if an.enabled else '-'))
        es = an.enable_seconds()
        if es and es > 60:
            out.append('Enabling %d mods took %d s from the first to the last (that includes reading the mod folders in '
                       'between). The game re-merges every registered file per mod, so it grows faster than the mod count.'
                       % (len(an.enabled), es))
        if an.no_data:
            out.append('%d mod(s) have no Data folder (code mods the game cannot load): %s.' % (len(an.no_data), ', '.join(an.no_data[:5])))
        if an.has_mods is False and an.enabled:
            out.append('"HasMods = False" in the log is checked before mods enable; it does not mean the mods failed.')
        return out

    def info_lines(self):
        rows = [('Game folder', self.p('game_dir')), ('Mods', self.p('mods_dir')), ('Workshop', self.p('workshop_dir')),
                ('Player.log', os.path.join(self.p('user_dir') or '', 'Player.log')), ('Config', self.p('config')),
                ('Saves', self.p('save_root'))]
        return ['%-12s %s' % (k, v or '-') for k, v in rows]

    # ------------------------------------------------------------------ pack keys
    def action_mods(self, ui):
        an = ui.mon.an if getattr(ui, 'mon', None) else self._an
        sc = self.scan()
        act = M.active(sc)
        enabled = getattr(an, 'enabled', {}) or {}
        if enabled:
            ui.head('Mods enabled this run: %d (of %d set in global.config)' % (len(enabled), len(act)))
            for name, e in sorted(enabled.items(), key=lambda kv: kv[1]['n']):
                ui.out('  %4d %-22s %-40s %d file(s)' % (e['n'], e['folder'][:22], name[:40], len(e['files'])))
            return
        ui.head('Mods enabled in global.config: %d of %d folders (load order)' % (len(act), len(sc['mods'])))
        order = [m for m in act if m['source'] == 'Local'] + [m for m in act if m['source'] == 'Workshop']
        for i, m in enumerate(order, 1):
            ui.out('  %4d %-8s %-22s %-40s %d file(s)' % (i, m['source'], m['folder'][:22], (m['name'] or m['id'])[:40], len(m['models'])))

    def action_modcheck(self, ui):
        self._scan = None
        sc = self.scan()
        ui.head('Pre-flight mod check (%d folders, %.1f s)' % (len(sc['mods']), sc.get('seconds') or 0))
        for f in M.findings(sc):
            ui.out('  [%s] %s' % (f[0], f[1]))
            for it in (f[4] or [])[:30]:
                ui.out('       ' + it)
            if f[4] and len(f[4]) > 30:
                ui.out('       ... and %d more' % (len(f[4]) - 30))


def _ls(d):
    try:
        return sorted(os.listdir(d)) if d else []
    except OSError:
        return []
