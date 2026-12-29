# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""Starship Troopers: Terran Command (Steam, Windows), vanilla or with Data mods and Workshop missions.

6.5.0, Unity 6000.3 (IL2CPP). Follows one log: LocalLow\The Artistocrats\Starship Troopers\Player.log (overwritten each launch).
Shows the phases, every mission with its result (M), whether the game saw changed Data files, and the pauses of 0.1 s or more
the music engine noticed. Copies each save folder as the game writes it. The pre-flight (D) checks a Loveless Terran Command
patch against the files on disk, damaged Data tables, extra DLLs, settings another program wrote, and unreadable saves.
Read-only toward the game and its settings."""
import os, time

from loveless_console.core.pack import GamePack, Finding, preflight_result
from loveless_console.core.saves import SaveSet
from loveless_console.core import paths as P
from .rules import RULES
from .analyzer import SttcAnalyzer
from . import mods as M

APPID = '1202130'
EXE = 'Starship Troopers.exe'
FOLDER = 'Starship Troopers - Terran Command'


class Pack(GamePack):
    id = 'sttc'
    name = 'Starship Troopers: Terran Command'
    short = 'Terran Command'
    version = '2.0.0'
    status = 'beta'
    tied_to = 'Data table mods and Steam Workshop missions'
    steam_appid = APPID
    process_names = [EXE]
    keys = {'M': ('missions this run, Workshop items, saves', 'missions'),
            'D': ('pre-flight details (patch, tables, settings)', 'modcheck')}
    rules = RULES
    Analyzer = SttcAnalyzer

    def __init__(self, ctx):
        super().__init__(ctx)
        self._an = None

    # ------------------------------------------------------------------ discovery
    def detect(self):
        o = self.ctx.path_override
        game = o('game_dir') or P.find_steam_game(APPID, (FOLDER,)) or ''
        if game and not os.path.isfile(os.path.join(game, EXE)):
            game = ''
        user = o('user_dir') or P.my_games_dir('Starship Troopers')
        self.paths = {'game_dir': game, 'user_dir': user,
                      'log_dir': o('log_dir') or P.locallow('The Artistocrats', 'Starship Troopers'),
                      'workshop_dir': o('workshop_dir') or P.workshop_dir(APPID) or '',
                      'crash_root': P.temp_dir('The Artistocrats', 'Starship Troopers', 'Crashes')}
        return bool(game)

    def p(self, key):
        if not self.paths:
            self.detect()
        return super().p(key)

    def logs(self):
        pl = os.path.join(self.p('log_dir') or '', 'Player.log')
        return {'player': pl} if os.path.isfile(pl) else {}

    def source_for(self, path):
        return 'player'

    def analyzer(self, known=None, ignore=None, expected=None):
        self._an = SttcAnalyzer(self.ruleset(), known=known, ignore=ignore, expected=expected)
        return self._an

    def game_version(self, analyzer=None):
        v = getattr(analyzer or self._an, 'version', '')
        b = P.steam_app_manifest(APPID).get('buildid', '')
        return ' '.join(x for x in (v, ('build %s' % b) if b else '') if x) or None

    def scan(self):
        return M.scan(self.p('game_dir'), self.p('user_dir'), self.p('workshop_dir'))

    # ------------------------------------------------------------------ evidence
    def save_sets(self):
        d = os.path.join(self.p('user_dir') or '', 'Saves')
        return [SaveSet('saves', d, pattern=r'^Save-', folders_are_saves=True, is_auto=lambda n: False)] if os.path.isdir(d) else []

    def dump_dirs(self):
        root = self.p('crash_root')
        return [P.crash_dump_dir()] + [os.path.join(root, n) for n in M._ls(root)][-10:]

    def dump_filter(self, filename):
        f = filename.lower()
        return f.endswith('.dmp') and (f.startswith('starship troopers') or f == 'crash.dmp')

    dump_families = [
        ('STTC-unity', lambda d: (d.get('module') or '').lower().startswith('unityplayer'),
         'Crash inside the Unity engine', 'Graphics, memory or the GPU driver.',
         'Check the video memory line, and lower Graphics Quality if it repeats in the same mission.'),
        ('STTC-game', lambda d: (d.get('module') or '').lower().startswith('gameassembly'),
         'Crash inside the game code', 'The game itself, or a Data table value it cannot handle.',
         'Undo Data mods for one run. If it still crashes in a Workshop mission, try another mission.'),
    ]

    def snapshot_files(self):
        out = {'options.json': os.path.join(self.p('user_dir') or '', 'Settings', 'options.json'),
               'patch-state.json': os.path.join(self.p('game_dir') or '', M.PATCH_DIR, 'state.json')}
        return {k: v for k, v in out.items() if os.path.isfile(v)}

    def fingerprint(self):
        game = self.p('game_dir')
        if not game:
            return None
        sc = self.scan()
        items = {'workshop %s' % w: '' for w in sc['workshop']}
        items.update({'patch %s' % m: '' for m in (sc['patch'] or {}).get('modules', [])})
        files = {f: (M.sha(os.path.join(game, M.DATA, f)) or 'missing')[:12]
                 for f in ('variables.txt', 'units.csv', 'weapons.csv', 'abilities.csv')}
        o = sc['options'] if isinstance(sc['options'], dict) else {}
        keep = ('renderQuality', 'resolutionWidth', 'resolutionHeight', 'vsync', 'bloom', 'depthOfField', 'waterReflection',
                'forceExclusiveFullscreen', 'corpseStayDurationOverride')
        return {'game': 'Terran Command %s' % (self.game_version() or '?'), 'items': items, 'order': [],
                'settings': {k: str(o[k]) for k in keep if k in o}, 'files': files}

    # ------------------------------------------------------------------ pre-flight
    def preflight(self, progress=None):
        t0 = time.time()
        if not self.p('game_dir'):
            return preflight_result([Finding('error', 'Terran Command not found', 'No Steam library has app %s.' % APPID,
                                             'Set "game_dir" under "paths" in settings.json.', id='no_game')], {},
                                    {'seconds': round(time.time() - t0, 1)})
        sc = self.scan()
        exp = {}
        if sc['patch'] and any(s == 'ok' for s in sc['patch']['files'].values()):
            exp['sttc.integrity'] = 'Loveless Terran Command is applied'
        return preflight_result([Finding(f[0], f[1], f[2], fix=f[3], items=f[4], id=f[5]) for f in M.findings(sc)], exp,
                                {'seconds': round(time.time() - t0, 1), 'workshop items': len(sc['workshop']),
                                 'saves': len(sc['saves'])})

    # ------------------------------------------------------------------ post-mortem
    def reading(self, pm):
        an, out = self._an, []
        if an is None:
            return out
        if pm['run']['verdict'] == 'clean':
            return out
        m = an.missions[-1] if an.missions else None
        if m and (an.phase in ('loading', 'ingame') or an.crash_phase in ('loading', 'ingame')):
            out.append('The last mission was %s%s.' % (m['name'], ', from the Workshop: try the game\'s own missions to tell '
                                                                  'the two apart' if m['source'] == 'Workshop' else ''))
        if an.modded:
            out.append('The Data folder was changed. Undo Data mods for one run to rule them out.')
        return out

    def scrub_words(self):
        """The Steam name is in the log; options.json holds a player name and an id."""
        o = M._json(os.path.join(self.p('user_dir') or '', 'Settings', 'options.json'))
        o = o if isinstance(o, dict) else {}
        return tuple(str(x) for x in (getattr(self._an, 'persona', ''), o.get('playerName'), o.get('uniquePlayerId')) if x)

    def info_lines(self):
        rows = [('Game folder', self.p('game_dir')), ('Player.log', os.path.join(self.p('log_dir') or '', 'Player.log')),
                ('Settings', os.path.join(self.p('user_dir') or '', 'Settings', 'options.json')),
                ('Saves', os.path.join(self.p('user_dir') or '', 'Saves')), ('Workshop', self.p('workshop_dir'))]
        return ['%-12s %s' % (k, v or '-') for k, v in rows]

    # ------------------------------------------------------------------ pack keys
    def action_missions(self, ui):
        an = ui.mon.an if getattr(ui, 'mon', None) else self._an
        sec = an.section('missions') if an is not None else None
        ui.head('Missions this run')
        for r in (sec['rows'] if sec else []):
            ui.out('  %-34s from %-9s made in %-8s result %-5s saves %s, pauses %s' % (r[0][:34], r[1], r[3] or '?', r[4], r[5], r[6]))
        if not sec or not sec['rows']:
            ui.out('  none yet')
        for l in (sec['lines'] if sec else []):
            ui.out('  ' + l)
        sc = self.scan()
        ui.out('  Workshop items on disk: %d. Own missions: %d.' % (len(sc['workshop']), len(sc['own'])))
        good = {n: s for n, s in sc['saves'].items() if s}
        ui.head('Saves: %d (%d marked as modded)' % (len(sc['saves']), sum(1 for s in good.values() if s['modded'])))
        for n, s in sorted(good.items(), reverse=True)[:15]:
            ui.out('  %-24s %-8s %s%s' % (n, s['version'], s['name'] or s['mission'], ' [modded]' if s['modded'] else ''))

    def action_modcheck(self, ui):
        fs = M.findings(self.scan())
        ui.head('Pre-flight details')
        for f in fs:
            ui.out('  [%s] %s' % (f[0], f[1]))
            for x in [f[2], f[3]] + list(f[4]):
                if x:
                    ui.out('       ' + x)
        if not fs:
            ui.out('  Nothing to report: original Data files, readable settings and saves.')
