# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""Cyberpunk 2077 (Steam, Windows) with RED4ext, Cyber Engine Tweaks, redscript, ArchiveXL, TweakXL and Codeware mods
(the NCR collection, deployed by Vortex).

Built 2026-12-12 from the developer's 2026-08-16 session on patch 2.31 (the last play session before 2.5/2.51); the setup is now pinned
to patch 2.5 (Steam branch 2_5_old) because RED4ext 1.31.1 cannot hook 2.51. Follows, newest file of each kind (by mtime):
  red4ext\logs\red4ext-<start>.log                       RED4ext start-up, plugins loaded, scc, shutdown (clean-exit marker)
  red4ext\plugins\ArchiveXL\ArchiveXL-<start>.log         per run; rotated at 100 MB into <name>.1.log (the .1 part is the
                                                          older half and is not followed; nearly all of it is [info])
  red4ext\plugins\TweakXL\TweakXL-<start>.log, Codeware\Codeware-<start>.log, PhotoModeEx\PhotoModeEx-<start>.log
  r6\logs\redscript_rCURRENT.log                          the script compile of this launch
  bin\x64\plugins\cyber_engine_tweaks\cyber_engine_tweaks.log and scripting.log   appended across launches: lines older than
                                                          this launch are skipped
  red4ext\logs\mod_settings-<start>.log, input_loader.log (optional)
  red4ext\logs\redrequire-<start>.log and red4ext\plugins\RedRequire\report.txt   RedRequire (NCR 2.5) writes these only when
                                                          the script compile fails, and the report stays on disk after later clean
                                                          runs: both are read only when they belong to this launch
Saves: Saved Games\CD Projekt Red\Cyberpunk 2077\<save folder> (one folder per save). Read-only toward the game folder.
"""
import json, os, re, time

from loveless_console.core.pack import GamePack, Finding, preflight_result
from loveless_console.core.saves import SaveSet
from loveless_console.core import paths as P
from loveless_console.core.util import human_size
from .rules import RULES
from .analyzer import CyberpunkAnalyzer
from . import mods as M

APPID = M.APPID
EXE = 'Cyberpunk2077.exe'
STAMP = re.compile(r'-(\d{4})-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d\d)(?:\.log)?$')


def newest_log(folder, prefix):
    """Newest '<prefix>-<date>.log' in folder by mtime, skipping spdlog's rotated parts (<name>.1.log) and the plain
    '<prefix>.log' link ArchiveXL/TweakXL keep pointing at the current file."""
    best, bt = None, -1
    for f in _ls(folder):
        lo = f.lower()
        if not (lo.startswith(prefix.lower() + '-') and lo.endswith('.log')) or re.search(r'\.\d+\.log$', lo):
            continue
        p = os.path.join(folder, f)
        try:
            t = os.path.getmtime(p)
        except OSError:
            continue
        if t > bt:
            best, bt = p, t
    return best


def start_of(path):
    """Epoch seconds from a 'name-YYYY-MM-DD-HH-MM-SS.log' file name (the launch time), or None."""
    m = STAMP.search(os.path.basename(path or ''))
    if not m:
        return None
    try:
        return time.mktime(tuple(int(x) for x in m.groups()) + (0, 0, -1))
    except (OverflowError, ValueError):
        return None


class Pack(GamePack):
    id = 'cyberpunk'
    name = 'Cyberpunk 2077'
    short = 'Cyberpunk'
    version = '2.0.0'
    status = 'beta'             # built 2026-12-12 from the 2026-08-16 (patch 2.31) logs; waiting for a 2.5 play session
    tied_to = 'RED4ext / CET / redscript mod lists (NCR collection via Vortex)'
    steam_appid = APPID
    process_names = [EXE]
    keys = {'M': ('mods: frameworks, RED4ext plugins this run, CET/script/tweak/archive counts, errors by mod', 'mods'),
            'F': ('find: which mod folders hold a file or name (Enter = the mods named in this run\'s errors)', 'find')}
    DEFAULT_SETTINGS = {}
    rules = RULES
    Analyzer = CyberpunkAnalyzer
    min_ingame_s = 900
    dump_families = [
        ('CP-red4ext', lambda d: (d.get('module') or '').lower().startswith('red4ext'),
         'Crash inside RED4ext', 'RED4ext or one of its plugins broke; after a game patch usually a RED4ext/game mismatch.',
         'Check the game patch against the RED4ext release notes (pre-flight shows the patch).'),
        ('CP-plugin', lambda d: (d.get('module') or '').lower().startswith(('archivexl', 'tweakxl', 'codeware', 'audioware',
                                                                              'mod_settings', 'input_loader')),
         'Crash inside a RED4ext plugin', 'A plugin built for another patch, or a mod feeding it bad data.',
         'Update that plugin; its own log in red4ext\\plugins\\<name>\\ has the last thing it did.'),
        ('CP-cet', lambda d: (d.get('module') or '').lower().startswith('cyber_engine_tweaks'),
         'Crash inside Cyber Engine Tweaks', 'CET or a Lua mod (scripting.log has the last mod messages).',
         'Update CET; if it repeats, move the newest CET mods out of mods\\ and try again.'),
        ('CP-game', lambda d: (d.get('module') or '').lower().startswith('cyberpunk2077'),
         'Crash inside the game code', 'With mods, often a script or tweak changing game data the game did not expect.',
         'Clear r6\\cache (keep the folder) and launch again; then look at the last errors in the console by mod.'),
    ]
    dump_notes = [(('red4ext',), 'RED4ext.dll is on the crashing thread.'),
                  (('archivexl',), 'ArchiveXL is on the crashing thread.'),
                  (('tweakxl',), 'TweakXL is on the crashing thread.'),
                  (('codeware',), 'Codeware is on the crashing thread.')]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._an = None
        self._scan = None

    # ------------------------------------------------------------------ discovery
    def detect(self):
        o = self.ctx.path_override
        game = o('game_dir') or P.find_steam_game(APPID, ('Cyberpunk 2077',)) or ''
        if game and not os.path.isfile(os.path.join(game, 'bin', 'x64', EXE)):
            game = ''
        g = lambda *a: os.path.join(game, *a) if game else ''
        home = os.path.expanduser('~')
        self.paths = {'game_dir': game,
                      'red4ext_logs': g('red4ext', 'logs'), 'plugins_dir': g('red4ext', 'plugins'),
                      'cet_dir': g('bin', 'x64', 'plugins', 'cyber_engine_tweaks'),
                      'redscript_log': g('r6', 'logs', 'redscript_rCURRENT.log'),
                      'cache_dir': g('r6', 'cache'),
                      'save_root': o('save_root') or os.path.join(home, 'Saved Games', 'CD Projekt Red', 'Cyberpunk 2077'),
                      'settings_dir': P.local_appdata('CD Projekt Red', 'Cyberpunk 2077'),
                      'crash_root': P.local_appdata('REDEngine', 'ReportQueue')}
        return bool(game)

    def p(self, key):
        if not self.paths:
            self.detect()
        return self.ctx.path_override(key) or self.paths.get(key)

    def logs(self):
        out = {}
        r4 = self.p('red4ext_logs') or ''
        pl = self.p('plugins_dir') or ''
        cet = self.p('cet_dir') or ''
        cands = [('red4ext', newest_log(r4, 'red4ext')),
                 ('archivexl', newest_log(os.path.join(pl, 'ArchiveXL'), 'ArchiveXL')),
                 ('tweakxl', newest_log(os.path.join(pl, 'TweakXL'), 'TweakXL')),
                 ('codeware', newest_log(os.path.join(pl, 'Codeware'), 'Codeware')),
                 ('photomodeex', newest_log(os.path.join(pl, 'PhotoModeEx'), 'PhotoModeEx')),
                 ('modsettings', newest_log(r4, 'mod_settings')),
                 ('inputloader', os.path.join(r4, 'input_loader.log')),
                 ('redscript', self.p('redscript_log')),
                 ('cet', os.path.join(cet, 'cyber_engine_tweaks.log')),
                 ('scripting', os.path.join(cet, 'scripting.log'))]
        for src, p in cands:
            if p and os.path.isfile(p):
                out[src] = p
        out.update(self._redrequire(r4, pl))
        return out

    @staticmethod
    def _redrequire(r4, pl):
        """RedRequire's log and report, only when they belong to the newest launch (RED4ext's log name). CONFIRMED 2026-12-12:
        a failed compile wrote redrequire-<start>.log + report.txt; the clean launch after it wrote neither and left the old
        report in place. RedRequire writes after RED4ext starts, so anything older than that start (2 s of clock
        slack) is an earlier launch: on 2026-12-12 a relaunch came 85 s after the failed one."""
        out = {}
        t0 = start_of(newest_log(r4, 'red4ext'))
        if not t0:
            return out
        rr = newest_log(r4, 'redrequire')
        if rr and (start_of(rr) or 0) >= t0 - 2:
            out['redrequire'] = rr
        rep = os.path.join(pl, 'RedRequire', 'report.txt') if pl else ''
        try:
            if rep and os.path.getmtime(rep) >= t0 - 2:
                out['rrreport'] = rep
        except OSError:
            pass
        return out

    def source_for(self, path):
        n = os.path.basename(path).lower()
        if n == 'report.txt':
            return 'rrreport'
        for pre, src in (('redrequire', 'redrequire'), ('rrreport', 'rrreport'), ('red4ext', 'red4ext'), ('archivexl', 'archivexl'), ('tweakxl', 'tweakxl'), ('codeware', 'codeware'),
                         ('photomodeex', 'photomodeex'), ('mod_settings', 'modsettings'), ('input_loader', 'inputloader'),
                         ('redscript', 'redscript'), ('cyber_engine_tweaks', 'cet'), ('scripting', 'scripting')):
            if n.startswith(pre) or ('__' + pre) in n:
                return src
        return 'log'

    def run_floor(self):
        """Launch time of this run (from the newest red4ext log's name): older lines of the appended CET logs are skipped."""
        r = newest_log(self.p('red4ext_logs') or '', 'red4ext')
        t = start_of(r)
        return (t - 120) if t else None

    def analyzer(self, known=None, ignore=None, expected=None):
        self._an = CyberpunkAnalyzer(self.ruleset(), known=known, ignore=ignore, expected=expected, run_floor=self.run_floor())
        return self._an

    # ------------------------------------------------------------------ mods and versions
    def scan(self):
        if self._scan is None:
            self._scan = M.scan(self.p('game_dir'), os.path.join(self.p('cet_dir') or '', 'mods') if self.p('cet_dir') else None)
        return self._scan

    def manifest(self):
        acf = self.ctx.path_override('appmanifest')
        return M.manifest(acf=acf) if acf else M.manifest()

    def mods_loaded(self, analyzer):
        an = analyzer or self._an
        n = len(getattr(an, 'plugins', {}) or {}) + len(getattr(an, 'cet_mods', []) or []) if an is not None else 0
        return n or None

    def game_version(self, analyzer=None):
        an = analyzer or self._an
        v = (getattr(an, 'product_ver', None) or '') if an is not None else ''
        fv = (getattr(an, 'file_ver', None) or getattr(an, 'cet_game', None) or '') if an is not None else ''
        if not v:
            exe = self.scan().get('exe') or {}
            v, fv = exe.get('product_str') or '', exe.get('file') or fv
        b = self.manifest().get('build')
        parts = [x for x in (v, ('(%s)' % fv) if fv else '', ('build %s' % b) if b else '') if x]
        return ' '.join(parts) or None

    # ------------------------------------------------------------------ launch
    def launch_target(self):
        """The exe itself, as Vortex starts it: steam://rungameid opens CD Projekt's REDlauncher first (seen 2026-12-12).
        RED4ext and CET still load (they hook through bin\\x64\\winmm.dll / version.dll); Steam starts with the game if
        it is not running. Falls back to Steam when the exe is not found."""
        game = self.p('game_dir')
        exe = os.path.join(game, 'bin', 'x64', EXE) if game else ''
        return exe if exe and os.path.isfile(exe) else super().launch_target()

    def launch_cwd(self):
        game = self.p('game_dir')
        return os.path.join(game, 'bin', 'x64') if game else None

    # ------------------------------------------------------------------ evidence
    def save_sets(self):
        root = self.p('save_root')
        if not root or not os.path.isdir(root):
            return []
        auto = lambda n: n.lower().startswith(('autosave', 'quicksave'))      # AutoSave-0..9, QuickSave-0..2; ManualSave-N kept
        return [SaveSet('saves', root, is_auto=auto, folders_are_saves=True, min_interval_s=30)]

    def dump_dirs(self):
        out = [P.crash_dump_dir()]
        cr = self.p('crash_root')
        if cr and os.path.isdir(cr):
            out += [os.path.join(cr, n) for n in _ls(cr)][-10:]
        return out

    def dump_filter(self, filename):
        f = filename.lower()
        return f.endswith('.dmp') and (f.startswith('cyberpunk2077') or f in ('crash.dmp', 'minidump.dmp'))

    def snapshot_files(self):
        out = {}
        sd = self.p('settings_dir') or ''
        for f in ('UserSettings.json',):
            p = os.path.join(sd, f)
            if os.path.isfile(p):
                out[f] = p
        game = self.p('game_dir') or ''
        for label, rel in (('red4ext config.ini', ('red4ext', 'config.ini')),
                           ('CET config.json', ('bin', 'x64', 'plugins', 'cyber_engine_tweaks', 'config.json'))):
            p = os.path.join(game, *rel) if game else ''
            if p and os.path.isfile(p):
                out[label] = p
        return out

    def fingerprint(self):
        sc = self.scan()
        if not sc.get('plugins') and not sc.get('cet'):
            return None
        items = {'plugin %s' % p['name']: ','.join(p['dlls']) for p in sc.get('plugins') or []}
        items.update({'cet %s' % c['name']: '' for c in sc.get('cet') or [] if c.get('init')})
        items.update({'script %s' % n: '' for n in sc.get('scripts') or []})
        items.update({'tweak %s' % n: '' for n in sc.get('tweaks') or []})
        files = {}
        game = self.p('game_dir') or ''
        for rel in (('bin', 'x64', EXE), ('red4ext', 'RED4ext.dll'), ('bin', 'x64', 'plugins', 'cyber_engine_tweaks.asi'),
                    ('engine', 'tools', 'scc.exe')):
            p = os.path.join(game, *rel)
            if os.path.isfile(p):
                st = os.stat(p)
                files[rel[-1]] = '%s %s' % (human_size(st.st_size), time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime)))
        return {'game': 'Cyberpunk 2077 %s' % (self.game_version() or '?'), 'items': items, 'order': sorted(items),
                'settings': {'archives': str(sc.get('archives') or 0), 'xl': str(sc.get('xl') or 0)}, 'files': files}

    # ------------------------------------------------------------------ pre-flight
    def preflight(self, progress=None):
        t0 = time.time()
        F, exp = [], {}
        game = self.p('game_dir')
        if not game:
            F.append(Finding('error', 'Cyberpunk 2077 not found', 'No Steam library has app %s.' % APPID,
                             'Set "game_dir" under "paths" in settings.json.'))
            return preflight_result(F, exp, {'seconds': round(time.time() - t0, 1)})
        self._scan = None
        sc = self.scan()
        mf = self.manifest()
        for f in M.findings(sc, mf):
            F.append(Finding(f[0], f[1], f[2], fix=f[3], items=f[4], id=f[5]))
        try:
            with open(self.ctx.file('modscan.json'), 'w', encoding='utf-8') as fh:
                json.dump(dict(sc, manifest=mf), fh, indent=1)
        except OSError:
            pass
        return preflight_result(F, exp, {'seconds': round(time.time() - t0, 1), 'plugins': len(sc.get('plugins') or []),
                                         'cet_mods': len(sc.get('cet') or []), 'scripts': len(sc.get('scripts') or []),
                                         'tweaks': len(sc.get('tweaks') or []), 'archives': sc.get('archives') or 0})

    # ------------------------------------------------------------------ post-mortem
    def reading(self, pm):
        an = self._an
        out = []
        if an is None or not an.lines:
            return out
        if an.fatal and (an.fatal.get('rule') or '').startswith('r4.'):
            out.append('RED4ext stopped at start-up, so ArchiveXL, TweakXL, Codeware and all redscript mods were off this run. '
                       'The game patch is newer than RED4ext: pin Steam to 2_5_old or wait for a RED4ext release that names it.')
        if 'red4ext' not in an.sources and an.cet_ver:
            out.append('No RED4ext log this run: RED4ext did not start (bin\\x64\\winmm.dll missing or blocked).')
        if an.rs_ok is False:
            if an.rr_mods:
                out.append('redscript did not compile, so no r6\\scripts mod ran. RedRequire names %s. Update or disable %s in '
                           'Vortex, then launch again.' % ('; '.join('%s (%s)' % (m, r) for m, r in an.rr_mods.items()),
                                                           'it' if len(an.rr_mods) == 1 else 'them'))
            else:
                out.append('redscript did not compile: no r6\\scripts mod ran. The first script error in the list names the mod.')
        if an.mod_errors:
            top = sorted(an.mod_errors.items(), key=lambda kv: -kv[1])[:3]
            out.append('Errors by mod this run: %s.' % ', '.join('%s (%d)' % kv for kv in top))
        if not an.reached('ingame') and pm['run']['verdict'] != 'clean':
            out.append('It ended before a world loaded. If it was not closed by hand: clear r6\\cache (keep the folder) and '
                       'launch again; if it repeats, the last plugin or script error above is the first suspect.')
        return out

    def info_lines(self):
        rows = [('Game folder', self.p('game_dir')), ('RED4ext logs', self.p('red4ext_logs')), ('Plugins', self.p('plugins_dir')),
                ('RedRequire', os.path.join(self.p('plugins_dir'), 'RedRequire', 'report.txt') if self.p('plugins_dir') else None),
                ('CET', self.p('cet_dir')), ('redscript', self.p('redscript_log')), ('r6\\cache', self.p('cache_dir')),
                ('Saves', self.p('save_root')), ('Settings', self.p('settings_dir'))]
        return ['%-12s %s' % (k, v or '-') for k, v in rows]

    # ------------------------------------------------------------------ pack keys
    def action_mods(self, ui):
        an = ui.mon.an if getattr(ui, 'mon', None) else self._an
        sc = self.scan()
        ui.head('Mods: %d RED4ext plugins, %d CET mods, %d scripts, %d tweaks, %d archives + %d .xl, %d REDmods'
                % (len(sc['plugins']), len(sc['cet']), len(sc['scripts']), len(sc['tweaks']), sc['archives'], sc['xl'],
                   len(sc['redmods'])))
        fw = sc.get('frameworks') or {}
        ui.out('  frameworks: ' + ', '.join('%s %s' % (k, 'ok' if v else 'MISSING') for k, v in fw.items()))
        loaded = getattr(an, 'plugins', {}) or {}
        for p in sc['plugins']:
            hit = next((v for k, v in loaded.items() if k.lower().replace(' ', '') in p['name'].lower().replace('_', '')
                        or p['name'].lower().replace('_', '') in k.lower().replace(' ', '')), None)
            ui.out('  %-28s %-14s %s' % (p['name'][:28], hit or ('-' if loaded else ''), ', '.join(p['dlls'])[:60]))
        errs = getattr(an, 'mod_errors', {}) or {}
        if errs:
            ui.out('  errors by mod this run: ' + ', '.join('%s %d' % kv for kv in sorted(errs.items(), key=lambda kv: -kv[1])[:12]))

    def action_find(self, ui):
        an = ui.mon.an if getattr(ui, 'mon', None) else self._an
        keys = getattr(ui, 'keys', None)
        typed = keys.line('  file or name to find in the mod folders (Enter = mods named in this run\'s errors): ').strip() \
            if keys is not None else ''
        game = self.p('game_dir')
        if not game:
            ui.out('  Cyberpunk 2077 not found')
            return
        cet = os.path.join(self.p('cet_dir') or '', 'mods')
        needles = [typed] if typed else sorted((getattr(an, 'mod_errors', {}) or {}).keys())
        if not needles:
            ui.head('Find')
            ui.out('  no mod named in an error yet; type a name instead')
            return
        t0 = time.time()
        for n in needles[:20]:
            hits = M.find(game, n, cet)
            ui.head('Find "%s": %d hit(s)' % (n, len(hits)))
            for kind, rel in hits[:40]:
                ui.out('  %-8s %s' % (kind, rel))
            if len(hits) > 40:
                ui.out('  ... %d more' % (len(hits) - 40))
        ui.out('  took %.1f s' % (time.time() - t0))


def _ls(d):
    try:
        return sorted(os.listdir(d)) if d else []
    except OSError:
        return []
