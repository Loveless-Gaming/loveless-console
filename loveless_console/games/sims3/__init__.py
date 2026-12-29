# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""The Sims 3 (patch 1.67 / 1.69) with mods in Documents\Electronic Arts\The Sims 3\Mods and, if used, CC Magic.

Made on 1.67.2.024002 with every expansion, CC Magic 2.0, NRaas mods, Smooth Patch and Sims3SettingsSetter (S3SS). The game
writes no running log, so a session is the TS3W.exe process plus S3SS_LOG.txt, DeviceConfig.log, NRaas ErrorTrap's
ScriptError_*.xml and the crash file (xcpt *.txt). While the game runs the console measures the free address space of the
32-bit process and warns before it runs out. The pre-flight reads package indexes, CC Magic's library and cache, NRaas
versions, the ASI files and the graphics rules. Saves are copied as they are written.
Read-only toward the game, the Mods folder, CC Magic and the saves.
"""
import glob, json, os, re, time

from loveless_console.core.pack import GamePack, Finding, preflight_result
from loveless_console.core.saves import SaveSet
from loveless_console.core import paths as P, sysinfo
from loveless_console.core.util import IS_WIN, human_size, load_json, read_text, save_json
from .rules import RULES
from .analyzer import Sims3Analyzer
from . import dbpf as D, mem, mods as M, xcpt as X
from .known import AS_OF, CRASH_SITES, MEMORY_FIX, NRAAS, S3SS_API, S3SS_LATEST, S3SS_PAGE

APPID = '47890'
MEM_EVERY_S = 20
# words in save names that are not a family's name, so the share zip keeps them
PLAIN_WORDS = {'save', 'saves', 'game', 'games', 'sims', 'town', 'world', 'test', 'backup', 'copy', 'family', 'house', 'home', 'mods', 'file',
               'legacy', 'first', 'last', 'good', 'main', 'back', 'with', 'without', 'story', 'play', 'started', 'start', 'date', 'time'}


class Pack(GamePack):
    id = 'sims3'
    name = 'The Sims 3'
    short = 'Sims 3'
    version = '2.0.0'
    status = 'beta'             # built from six real crash files, a dump, four ErrorTrap reports and one S3SS log; no live run yet
    tied_to = 'CC Magic, NRaas mods and Sims3SettingsSetter (all optional)'
    steam_appid = APPID
    process_names = ['TS3W.exe', 'TS3.exe']
    extra_app_names = ('CCMagic.exe', 'S3Launcher.exe', 'Sims3LauncherW.exe')
    keys = {'M': ('mods: .asi files, NRaas versions (installed, newest), others', 'mods'),
            'D': ('pre-flight check in full (every file it names)', 'modcheck'),
            'F': ('find a package or Sims3Pack by name or resource id', 'findfile'),
            'U': ('overlaps: packages that change the same thing', 'overlaps'),
            'C': ('CC Magic: library, broken packs, merged cache', 'ccmagic'),
            'X': ('past crashes and repeats', 'crashes'),
            'A': ('address space left in the running game', 'memory')}
    DEFAULT_SETTINGS = {'memory_warn_mb': [800, 500, 300]}     # free address space (MB) at which the console speaks up
    rules = RULES
    Analyzer = Sims3Analyzer
    min_ingame_s = 1200
    session_from_process = True
    reading_on_clean = True      # a clean close can still mean the game nearly ran out of memory, or ran without its mods
    dump_notes = [(('sims3settingssetter', 'ts3patch', 'dxwrapper'), 'A native mod (.asi) is on the crashing thread.')]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._an = self._ctx = None
        self._mem_at = 0
        self._pid = self._pid_t = None
        self._looked = False
        self._card = None            # the card and driver in Options.ini at the last pre-flight or run
        self._missing = None         # (what the last pre-flight found missing, the cache files' times then)

    # ------------------------------------------------------------------ discovery
    def detect(self):
        o = self.ctx.path_override
        game = o('game_dir') or _registry_game() or P.find_steam_game(APPID, ('The Sims 3',)) or ''
        bin_dir = os.path.join(game, 'Game', 'Bin') if game else ''
        if game and not M.exe(bin_dir):
            game = bin_dir = ''
        ea = os.path.join(P.documents_dir(), 'Electronic Arts')
        user = o('user_dir') or _user_folder(ea) or ''
        ccm = o('ccmagic_dir') or os.path.join(ea, 'CC Magic')
        self.paths = {'game_dir': game, 'bin_dir': bin_dir, 'user_dir': user, 'mods_dir': os.path.join(user, 'Mods') if user else '',
                      'save_dir': os.path.join(user, 'Saves') if user else '', 'ccmagic_dir': ccm if os.path.isdir(ccm) else ''}
        return bool(game)

    def p(self, key):
        if not self.paths:
            self.detect()
        return self.ctx.path_override(key) or self.paths.get(key)

    def _file(self, *rel):
        u = self.p('user_dir')
        f = os.path.join(u, *rel) if u else ''
        return f if f and os.path.isfile(f) else ''

    def logs(self):
        out = {}
        if not self._looked:         # the console can start after the game: then this run's logs begin when the game did
            self._looked = True
            self._pid_t = self._running_since()
        s3, dev = self._file('S3SS', 'S3SS_LOG.txt'), self._file('DeviceConfig.log')
        start = self._pid_t or _s3ss_start(s3) or (os.path.getmtime(dev) - 60 if dev else None)
        for src, f in (('s3ss', s3), ('device', dev)):
            if f and (start is None or os.path.getmtime(f) >= start - 120):
                out[src] = f
        for src, pat in (('errortrap', 'ScriptError_*.xml'), ('xcpt', 'xcpt *.txt')):
            fs = [f for f in glob.glob(os.path.join(glob.escape(self.p('user_dir') or ''), pat)) if start is None or os.path.getmtime(f) >= start]
            if fs:
                out[src] = max(fs, key=os.path.getmtime)
        return out

    def source_for(self, path):
        n = os.path.basename(path).lower()
        for key, src in (('s3ss_log', 's3ss'), ('deviceconfig', 'device'), ('scripterror', 'errortrap'), ('xcpt', 'xcpt'), ('errortrap', 'errortrap'),
                         ('s3ss__', 's3ss'), ('device__', 'device')):
            if key in n:
                return src
        return 'other'

    def analyzer(self, known=None, ignore=None, expected=None):
        self._an = Sims3Analyzer(self.ruleset(), known=known, ignore=ignore, expected=expected)
        self._mem_at = 0             # a new run is measured at once, not when the last one's 20 seconds are up
        self._an.save_opened = self._save_opened
        self._an.s3ss_have = M.s3ss_version(self.p('bin_dir'))
        steps = [n for n in self.ctx.settings.get('memory_warn_mb') or () if isinstance(n, (int, float)) and 0 < n < 4096]
        if steps:
            self._an.warn_mb = tuple(sorted(steps, reverse=True))
        return self._an

    # ------------------------------------------------------------------ live
    def _running_since(self, pid=None):
        """When the game process was created (Windows' own time), or None: not running, or Windows would not say."""
        if not IS_WIN:
            return None
        if pid is None:
            pid = (sysinfo.find_process(self.process_names) or {}).get('pid')
        if not pid:
            return None
        h = sysinfo.ProcHandle(pid)
        try:
            return h.start_time()
        finally:
            h.close()

    def watch_process(self, proc, age_s, analyzer):
        self._looked = True
        if not proc:
            self._pid = self._pid_t = None
            return []
        now = time.time()
        if proc['pid'] != self._pid:
            self._pid, self._mem_at = proc['pid'], 0
            self._pid_t = self._running_since(proc['pid']) or now - (age_s or 0) - 5
        analyzer.touch(now)
        evs = []
        if not analyzer.reached('ingame') and self._save_opened(self._pid_t + 20):
            e = analyzer.set_phase('ingame', now)
            evs += [e] if e else []
        if now - self._mem_at >= MEM_EVERY_S:
            self._mem_at = now
            m = mem.address_space(proc['pid'])
            if m:
                evs += analyzer.memory(m)
        return evs

    def _save_opened(self, since, until=None):
        """The game unpacks the save it opens into CurrentGame.sims3: when that happened after `since`, or None."""
        cur = os.path.join(self.p('user_dir') or '', 'CurrentGame.sims3')
        t = os.path.getmtime(cur) if os.path.isdir(cur) else 0
        return t if t >= since and (until is None or t <= until) else None

    def mods_loaded(self, analyzer):
        an = analyzer or self._an
        if an is not None and an.assemblies:
            return len([k for k in an.assemblies if not k.startswith(('Sims3', 'System', 'mscorlib', 'ScriptCore', 'SimIFace', 'UI'))])
        return len(M._walk(os.path.join(self.p('mods_dir') or '', 'Packages'), '.package')) or None

    def game_version(self, analyzer=None):
        an = analyzer or self._an
        return (an.game_ver if an is not None else None) or M.game_version(self.p('user_dir'))

    # ------------------------------------------------------------------ evidence
    def save_sets(self):
        d = self.p('save_dir')
        # no minimum time between copies: a save is many files, and a pause while writing them must not leave only a part copied
        return [SaveSet('saves', d, r'\.sims3$', folders_are_saves=True, min_bytes=1 << 20)] if d and os.path.isdir(d) else []

    def dump_dirs(self):
        return super().dump_dirs() + ([self.p('user_dir')] if self.p('user_dir') else [])

    def dump_filter(self, filename):
        f = filename.lower()
        return f.startswith(('ts3w.exe', 'ts3.exe')) or (f.startswith('xcpt ') and f.endswith('.mdmp'))

    def _crash_of(self, info):
        """The game's own crash file for a dump: the same name, or written within a minute of it (a Windows dump)."""
        xs = X.history(self.p('user_dir'))
        name = os.path.splitext(info.get('file') or '')[0].lower()
        return next((x for x in xs if os.path.splitext(x['file'])[0].lower() == name), None) or \
            next((x for x in xs if abs(x['mtime'] - (info.get('mtime') or 0)) <= 60), None)

    @property
    def dump_families(self):
        full = lambda d: (self._crash_of(d) or {}).get('full')
        null = lambda d: (d.get('module') or '').lower().startswith('msvcr80') and d.get('av_kind') == 'write' and (d.get('av_addr') or 0) < 0x10000
        code = lambda d: X.key({'app': d.get('module_version'), 'module': d.get('module'), 'offset': d.get('offset')})
        out = [('memory', full, 'Out of memory (the game\'s 4 GB address space was full)', 'The crash file written with this dump says so.', MEMORY_FIX),
               ('memory', null, 'Write to nowhere in the C runtime: usually out of memory',
                'The game asked for memory, got none, and copied into it anyway.', MEMORY_FIX)]
        out += [('site', lambda d, k=k: code(d) == k, t, why, fix)
                for k, (t, why, fix) in CRASH_SITES.items()]
        if M.dxvk(self.p('bin_dir')):
            out.append(('dxvk', lambda d: (d.get('module') or '').lower() == 'd3d9.dll', 'Crash inside DXVK (d3d9.dll in Game\\Bin)',
                        'DXVK draws the game through Vulkan here, so this is not Windows\' own Direct3D.',
                        'Update DXVK, or rename d3d9.dll to .off for one session to compare.'))
        return out + [('asi', lambda d: (d.get('module') or '').lower().endswith('.asi'), 'Crash inside a native mod (.asi)',
                       'The fault is in the mod\'s own code.', 'Update it, or rename it to .off for one session to compare.')]

    @property
    def dump_readers(self):
        def crash_file(dump):
            x = self._crash_of(dump.info)
            return ['crash file: %s, %s MB of address space free%s' % (x['file'], x['free'], ', S3SS %s' % x['s3ss'] if x['s3ss'] else '')] if x else []
        return (crash_file,)

    def snapshot_files(self):
        b, u = self.p('bin_dir') or '', self.p('user_dir') or ''
        c = {'Options.ini': os.path.join(u, 'Options.ini'), 'S3SS.toml': os.path.join(u, 'S3SS', 'S3SS.toml'),
             'Resource.cfg': os.path.join(u, 'Mods', 'Resource.cfg'), 'GraphicsRules.sgr': os.path.join(b, 'GraphicsRules.sgr'),
             'TS3Patch.txt': os.path.join(b, 'TS3Patch.txt')}
        return {k: v for k, v in c.items() if os.path.isfile(v)}

    def fingerprint(self):
        mods, b = self.p('mods_dir'), self.p('bin_dir')
        if not mods or not os.path.isdir(mods):
            return None
        ver, items, files = self._nraas(), {}, {}
        for p in M._walk(os.path.join(mods, 'Packages'), '.package') + M._walk(os.path.join(mods, 'Overrides'), '.package'):
            f = os.path.basename(p)
            items[f] = ('v%d ' % ver[f] if ver.get(f) else '') + '%d bytes' % os.path.getsize(p)
        for p in M.cache_builds(mods):
            files['CC Magic ' + os.path.basename(p)] = '%d bytes' % os.path.getsize(p)
        for f in M._ls(b, '.asi', '.dll', '.sgr'):
            files[f] = '%d bytes' % os.path.getsize(os.path.join(b, f))
        toml = M.toml_sections(os.path.join(self.p('user_dir'), 'S3SS', 'S3SS.toml'))
        settings = {'S3SS ' + k[8:]: v['enabled'] for k, v in toml.items() if k.startswith('patches.') and 'enabled' in v}
        return {'game': 'The Sims 3 %s' % (self.game_version() or '?'), 'items': items, 'order': [], 'settings': settings, 'files': files}

    def _nraas(self):
        f = self.ctx.file('nraas_versions.json')
        cache = load_json(f, {}) or {}
        n = len(cache)
        out = M.nraas_versions(os.path.join(self.p('mods_dir') or '', 'Packages'), cache)
        if len(cache) != n:
            try:
                save_json(f, cache)
            except OSError:
                pass
        return out

    # ------------------------------------------------------------------ pre-flight
    def _folders(self):
        mods = self.p('mods_dir') or ''
        return {'game': self.p('game_dir'), 'bin': self.p('bin_dir') or '', 'user': self.p('user_dir') or '', 'mods': mods,
                'pkg': os.path.join(mods, 'Packages') if mods else '', 'ccm': self.p('ccmagic_dir') or ''}

    def context(self):
        return dict(self._folders(), nraas=self._nraas(), s3ss=M.s3ss_version(self.p('bin_dir')))

    def preflight(self, progress=None):
        t0, F = time.time(), []
        if not self.p('game_dir'):
            F.append(Finding('error', 'The Sims 3 not found', 'Looked in the registry and the Steam libraries.',
                             'Set "game_dir" under "paths" in settings.json (the folder that holds Game\\Bin).'))
        elif not self.p('user_dir'):
            F.append(Finding('error', 'The Sims 3 user folder not found', 'Documents\\Electronic Arts\\The Sims 3 is made by the first start.',
                             'Start the game once, or set "user_dir" under "paths" in settings.json.'))
        else:
            self._ctx = c = self.context()
            self._card = M.options(self.p('user_dir')).get('lastdevice')
            F += [Finding(l, t, d, f, items=i, id=n) for l, t, d, f, i, n in M.findings(c)]
        gone = [f['title'] for f in F if f['id'] in ('ccm.stale', 'ccm.nocache', 'cfg.missing', 'cfg.gone')]
        self._missing = (gone, self._cache_times()) if gone else None
        c = self._ctx or {}
        return preflight_result(F, {}, {'seconds': round(time.time() - t0, 1), 'packages': c.get('packages'), 'sims3packs': c.get('packs')})

    def _cache_times(self):
        return sorted(os.path.getmtime(p) for p in M.cache_builds(self.p('mods_dir')))

    def keybind_clashes(self):
        if not self.p('game_dir'):
            return ['The Sims 3 not found']
        return M.keybinds(self.p('user_dir'), M.s3ss_version(self.p('bin_dir')))

    def launch_check(self):
        r = [f for f in (self.preflight() or {}).get('findings', []) if f['level'] == 'error' or f['id'] == 'ccm.stale']
        return ' '.join('%s.' % f['title'] for f in r[:3]) or None

    # ------------------------------------------------------------------ launching
    def launch_choices(self):
        e, c = M.exe(self.p('bin_dir') or ''), _ccmagic_exe()
        return [x for x in (('The Sims 3', e), ('CC Magic (rebuild or manage content, then play)', c)) if x[1]]

    def launch_target(self):
        have = [t for _, t in self.launch_choices()]
        last = self.ctx.settings.get('launch')
        return last if last in have else have[0] if have else super().launch_target()

    def remember_launch(self, target):
        self.ctx.remember('launch', target)

    def launch_cwd(self):
        return os.path.dirname(self.launch_target() or '') or None

    # ------------------------------------------------------------------ post-mortem
    def _no_s3ss(self, an):
        """Sims3SettingsSetter is installed but wrote nothing in a run the console watched."""
        return bool(an.mem) and 's3ss' not in an.sources and bool(M.s3ss_version(self.p('bin_dir')))

    def _without(self):
        """What the last pre-flight found missing from the game, unless CC Magic has rebuilt its cache since."""
        gone, then = self._missing or ([], None)
        return gone if gone and then == self._cache_times() else []

    def not_good_reason(self, analyzer, run):
        an = analyzer or self._an
        if an is None:
            return None
        low = an.lowest()
        if low is not None and low < min(an.warn_mb):
            return 'the game nearly ran out of memory (%d MB of address space left)' % low
        if self._no_s3ss(an):
            return 'Sims3SettingsSetter did not start, so its patches were off'
        gone = self._without()
        return 'mods were missing from the game (%s)' % gone[0] if gone else None

    def reading(self, pm):
        an, out = self._an, []
        if an is None:
            return out
        x = an.xcpt
        if x:
            same = [y for y in X.history(self.p('user_dir')) if (y['module'], y['offset']) == (x['module'], x['offset']) and y['when'] != x['when']]
            if same:
                exact = [y for y in same if y['read'] == x['read']]
                out.append('The same spot has crashed %d other time(s): %s.%s' % (len(same), ', '.join(y['when'][:16] for y in same[-4:]),
                           ' The address it touched was identical too, so this is one fixed fault, not random damage.' if exact and x['read'] not in (None, '0x00000000') else ''))
            if x['full']:
                out.append('The game ran out of its 4 GB address space. No single mod "caused" the last allocation that failed; total content did.')
        low = an.lowest()
        if low is not None and low < 500 and not x:
            out.append('Free address space went down to %d MB: this run was close to an out-of-memory crash.' % low)
        if self._no_s3ss(an):
            out.append('Sims3SettingsSetter wrote no log this run: its ASI loader did not work (pre-flight, k).')
        then, now = self._card, M.options(self.p('user_dir')).get('lastdevice')
        if then and now and then != now:
            out.append('The graphics card or driver changed since the run before (%s to %s), so the game set its options back to its own '
                       'choice. Check resolution, sound, lifespan and High Detail Lots.' % (then, now))
        self._card = now
        out += ['The game ran without some of its mods: %s (pre-flight, k).' % t for t in self._without()]
        if an.sims_removed:
            out.append('ErrorTrap removed %d broken Sim record(s) while loading: %s. Check that nobody you play is among them.' % (
                len(an.sims_removed), ', '.join(an.sims_removed[:6])))
        return out

    def info_lines(self):
        rows = [('Game folder', self.p('game_dir')), ('User folder', self.p('user_dir')), ('Mods', self.p('mods_dir')),
                ('CC Magic', self.p('ccmagic_dir')), ('S3SS', M.s3ss_version(self.p('bin_dir')))]
        return ['%-13s %s' % (k, v or '-') for k, v in rows]

    def scrub_words(self):
        """Save names are often family names, and the Sims in them carry that name too; crash files carry the name of their PC."""
        u, d = self.p('user_dir') or '', self.p('save_dir') or ''
        out = [n.rsplit('.sims3', 1)[0] for n in (os.listdir(d) if os.path.isdir(d) else ()) if '.sims3' in n]
        out += [w for n in out for w in re.findall(r'[A-Z]?[a-z]{3,}|[A-Z]{4,}', n) if w.lower() not in PLAIN_WORDS]
        out += [m[1] for f in (os.listdir(u) if os.path.isdir(u) else ()) for m in [re.match(r'(?:xcpt |ScriptError_)(.+?)(?: \d\d-|__\d\d-)', f)] if m]
        out += [w for s in (self._an.sims_removed if self._an else ()) for w in [s] + s.split()[1:]]
        return tuple(dict.fromkeys(out + [os.environ.get('COMPUTERNAME', '')]))

    def online_check(self):
        import urllib.request
        out = []
        have = M.s3ss_version(self.p('bin_dir'))
        try:
            rq = urllib.request.Request(S3SS_API, headers={'User-Agent': 'LovelessModConsole/2.0'})
            with urllib.request.urlopen(rq, timeout=15) as r:
                tag = json.loads(r.read().decode('utf-8')).get('tag_name') or ''
            new = re.sub(r'^\D+', '', tag)
            out.append('Sims3SettingsSetter  installed %s, newest %s  %s' % (have or '-', new or '?', S3SS_PAGE if have and new and have != new else ''))
        except Exception as e:
            out.append('Sims3SettingsSetter: GitHub could not be asked (%s); newest known %s' % (type(e).__name__, S3SS_LATEST))
        old = M.outdated(self._nraas())
        out.append('NRaas: %d behind the list of %s' % (len(old), AS_OF))
        return out + ['  %-46s %d -> %d' % (f, v, n) for f, v, n in old]

    # ------------------------------------------------------------------ pack keys
    def action_mods(self, ui):
        v, b = self._nraas(), self.p('bin_dir') or ''
        asi = M._ls(b, '.asi')
        ui.head('Native mods in Game\\Bin: %d' % len(asi))
        for f in asi:
            ui.out('  %-50s %s' % (f, (M.s3ss_version(b) or '') if f.lower() == 'sims3settingssetter.asi' else ''))
        ui.head('NRaas mods: %d (newest as of %s)' % (len(v), AS_OF))
        for f, n in sorted(v.items()):
            new = NRAAS.get(M.nraas_key(f))
            ui.out('  %-50s %-6s %s' % (os.path.splitext(f)[0], n or 'data', 'UPDATE to %d' % new if n and new and n < new else ''))
        rest = [(w, p) for w, p in M.content(dict(self._folders(), ccm='')) if os.path.basename(p) not in v]
        ui.head('Other packages in Mods: %d' % len(rest))
        for w, p in rest:
            ui.out('  %-50s %s%s' % (os.path.basename(p)[:50], human_size(os.path.getsize(p)), '  (Overrides)' if w.endswith('Overrides') else ''))

    def action_modcheck(self, ui):
        ui.head('Pre-flight mod check')
        fs = self.preflight()['findings']
        for f in fs:
            ui.out('  [%s] %s  %s' % (f['level'], f['title'], f.get('detail') or ''))
            for it in f.get('items') or []:
                ui.out('       ' + str(it))
            if f.get('fix'):
                ui.out('       -> ' + f['fix'])
        if not fs:
            ui.out('  Nothing to report.')

    def action_findfile(self, ui):
        text = ui.keys.line('  part of a file name, or a resource id (0x0123456789ABCDEF): ').strip()
        if not text:
            return
        what, rows = M.find(self._folders(), text)
        ui.head('%s: %d file(s)' % (what[0].upper() + what[1:], len(rows)))
        for w, f, more in rows[:200]:
            ui.out('  %-15s %-60s %s' % (w, f[:60], more))
        if len(rows) > 200:
            ui.out('  ... %d more' % (len(rows) - 200))

    def action_overlaps(self, ui):
        c = self._folders()
        mods = [p for _, p in M.content(dict(c, ccm=''))]
        fights, _ = M.overlaps(mods)
        ui.head('Packages in Mods that change the same thing differently: %d' % len(fights))
        for l in M.overlap_lines(fights) or ['none']:
            ui.out('  ' + l)
        # the merged cache holds what CC Magic installed: the same kind of clash, with the file in Mods on the other side
        mixed = {k: v for k, v in M.overlaps(mods + M.cache_builds(c['mods']))[0].items() if any(n.startswith('ModBUILD') for n in k)
                 and any(not n.startswith('ModBUILD') for n in k)}
        ui.head('Packages in Mods against CC Magic\'s merged cache (ModBUILD): %d' % len(mixed))
        ui.out('  Normal for fixes that replace store or CC objects. The folder with the higher Priority in Mods\\Resource.cfg wins.')
        for l in M.overlap_lines(mixed) or ['none']:
            ui.out('  ' + l)

    def action_ccmagic(self, ui):
        if not self.p('ccmagic_dir'):
            ui.out('  CC Magic\'s data folder was not found (Documents\\Electronic Arts\\CC Magic)')
            return
        c = self.context()
        rows = list(M.check_ccmagic(c))
        ui.head('CC Magic: %d Sims3Packs, %s items in its database' % (c.get('packs', 0), c.get('ccm_rows', '?')))
        for lvl, title, detail, fix, items, _ in rows:
            ui.out('  %-5s %s  %s' % (lvl, title, fix))
            for i in items[:40]:
                ui.out('        %s' % i)
        if not rows:
            ui.out('  Every pack is whole and all of it is in the merged cache.')

    def action_crashes(self, ui):
        xs = X.history(self.p('user_dir'))
        ui.head('Crash files: %d' % len(xs))
        for x in xs:
            ui.out('  %s  %-28s %5s MB free  %s' % (x['when'], '%s+0x%X' % (x['module'] or '?', x['offset'] or 0), x['free'], X.site(x, M.s3ss_version(self.p('bin_dir')))[0]))

    def action_memory(self, ui):
        proc = sysinfo.find_process(self.process_names) if IS_WIN else None
        m = mem.address_space(proc['pid']) if proc else None
        top = 4096 if (D.pe(M.exe(self.p('bin_dir') or '')) or {}).get('laa') else 2048
        ui.out('  %s' % ('%d MB of %d MB free, largest piece %d MB' % (m['free'], top, m['largest']) if m else 'The Sims 3 is not running.'))


def _registry_game():
    for root in ('SOFTWARE\\WOW6432Node\\Sims\\The Sims 3', 'SOFTWARE\\Sims\\The Sims 3', 'SOFTWARE\\WOW6432Node\\Sims(Steam)\\The Sims 3'):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root) as k:
                d = winreg.QueryValueEx(k, 'Install Dir')[0]
            if d and os.path.isdir(d):
                return d
        except (ImportError, OSError):
            pass
    return None


def _ccmagic_exe():
    for d in (os.environ.get('SystemDrive', 'C:') + '\\CC Magic', os.path.join(os.environ.get('ProgramFiles(x86)', ''), 'CC Magic'),
              os.path.join(os.environ.get('ProgramFiles', ''), 'CC Magic')):
        f = os.path.join(d, 'CCMagic.exe')
        if os.path.isfile(f):
            return f
    return ''


def _user_folder(ea):
    """The folder has a translated name in some languages (Die Sims 3, Les Sims 3...): take the one with the game's files."""
    try:
        ds = [os.path.join(ea, d) for d in os.listdir(ea) if '3' in d and 'sims' in d.lower() and not d.startswith('_')]
    except OSError:
        return None
    ds = [d for d in ds if os.path.isfile(os.path.join(d, 'Options.ini')) or os.path.isfile(os.path.join(d, 'Version.tag'))]
    return max(ds, key=os.path.getmtime) if ds else None


def _s3ss_start(path):
    if not path:
        return None
    try:
        m = re.search(r'Started at (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)', read_text(path, 400))
        return time.mktime(time.strptime(m[1], '%Y-%m-%d %H:%M:%S')) if m else None
    except (OSError, ValueError):
        return None
