# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""State of Decay 2 (Steam, Windows): paks owned by So2 Mod Loader, solo play.

Steam app 495420, build 16535856 = Update 38 (the final patch), UE 4.13. Game folder C:\Steam\steamapps\common\StateOfDecay2,
exe StateOfDecay2\Binaries\Win64\StateOfDecay2-Win64-Shipping.exe; user data %LOCALAPPDATA%\StateOfDecay2\Saved.
The game writes no useful text log. The console follows:
  - the crash reporter's minidump Saved\Logs\unreal-v0-<launch time>.dmp (named live the moment it is written, and in the
    post-mortem: the two known crashes of this build by their exe offset; see crashes.py)
  - So2 Mod Loader's Logs\modloader-events.log (deploys) and resolver-events.log
  - the saves Saved\Steam\<steamid>\<save id>\Release\v2\*.sav, copied as each one is written
The pre-flight checks Saved\Paks against So2's last deploy and profile, the integration pak, pak versions, sub-folders, loose
cooked files, number prefixes and Vortex's old deployment (see paks.py). U lists the assets two paks both carry and which pak
wins. Read-only toward the game folder, Saved\Paks, the So2 library and Vortex; writes only to data\sod2\."""
import glob, json, os, time

from loveless_console.core.pack import GamePack, Finding, preflight_result
from loveless_console.core.saves import SaveSet
from loveless_console.core import paths as P
from loveless_console.core.dumps import triage
from .rules import RULES
from .analyzer import SoD2Analyzer
from . import paks as K
from . import crashes as C

APPID = '495420'
EXE = C.EXE


class Pack(GamePack):
    id = 'sod2'
    name = 'State of Decay 2'
    short = 'SoD2'
    version = '2.0.0'
    status = 'beta'            # built 2026-12-15 from the real install; no live session watched yet
    tied_to = 'So2 Mod Loader paks (solo)'
    steam_appid = APPID
    process_names = [EXE, 'StateOfDecay2.exe']
    keys = {'M': ('mods: the live paks, their pak version and So2 deploy state', 'mods'),
            'U': ('pak overlaps: assets two paks both carry, and which pak wins', 'overlaps'),
            'D': ('So2 deploys and the last deploy\'s integration messages', 'deploys')}
    commands = {'overlaps': 'assets two or more live paks both carry (the highest number wins)'}
    DEFAULT_SETTINGS = {'hash_paks': True}
    rules = RULES
    Analyzer = SoD2Analyzer
    dump_families = C.FAMILIES
    dump_notes = C.NOTES
    dump_readers = (C.context_reader,)
    min_ingame_s = 900
    session_from_process = True     # no game log: the process starting is the session start
    reading_on_clean = True

    def __init__(self, ctx):
        super().__init__(ctx)
        self._an = None
        self._scan = None
        self._watch = None
        self._game_seen = None
        self._ctx_mtime = None

    # ------------------------------------------------------------------ discovery
    def detect(self):
        o = self.ctx.path_override
        game = o('game_dir') or P.find_steam_game(APPID, ('StateOfDecay2',)) or ''
        win64 = os.path.join(game, 'StateOfDecay2', 'Binaries', 'Win64') if game else ''
        if game and not os.path.isfile(os.path.join(win64, EXE)):
            game, win64 = '', ''
        saved = o('saved_dir') or P.local_appdata('StateOfDecay2', 'Saved')
        so2 = os.path.join(game, 'So2-ModLoader') if game else ''
        self.paths = {'game_dir': game, 'win64': win64, 'saved_dir': saved,
                      'paks_dir': os.path.join(saved, 'Paks'), 'logs_dir': os.path.join(saved, 'Logs'),
                      'config_dir': os.path.join(saved, 'Config', 'WindowsNoEditor'),
                      'so2_dir': o('so2_dir') or (so2 if so2 and os.path.isdir(so2) else '')}
        return bool(game)

    def p(self, key):
        if not self.paths:
            self.detect()
        return self.ctx.path_override(key) or self.paths.get(key)

    def logs(self):
        out = {}
        for src, name in (('so2', 'modloader-events.log'), ('resolver', 'resolver-events.log')):
            f = os.path.join(self.p('so2_dir') or '', 'Logs', name)
            if os.path.isfile(f):
                out[src] = f
        ctx = self.last_crash_context()
        if ctx:
            out['crash'] = ctx
        return out

    def last_crash_context(self):
        """The newest Saved\\<pid>.CrashContext.json, when no save was written after it (else a later run ended without a
        crash and this file belongs to an older run). The analyzer reads it only offline."""
        saved = self.p('saved_dir') or ''
        ctxs = sorted(glob.glob(os.path.join(saved, '*.CrashContext.json')), key=lambda f: K._mtime(f))
        if not ctxs:
            return None
        t = K._mtime(ctxs[-1])
        last_save = max([K._mtime(f) for f in glob.glob(os.path.join(saved, 'Steam', '*', '*', 'Release', 'v2', '*.sav'))] or [0])
        if last_save > t + 120:
            return None
        self._ctx_mtime = t
        if self._an is not None:
            self._an.ctx_mtime = t
        return ctxs[-1]

    def source_for(self, path):
        n = os.path.basename(path).lower()
        return 'crash' if n.endswith('crashcontext.json') else ('resolver' if 'resolver' in n else 'so2')

    def analyzer(self, known=None, ignore=None, expected=None):
        self._an = SoD2Analyzer(self.ruleset(), known=known, ignore=ignore, expected=expected)
        self._an.ctx_mtime = self._ctx_mtime
        self._an.last_run = self.last_run()
        return self._an

    def last_run(self):
        """The last launch from the files it left (inferred): each launch makes a Saved\\Logs\\UE4CC-Windows-<id> folder (12:22:24
        on 2026-12-15 matched that crash dump's launch stamp); the last save, crash dump or crash context after it is its end.
        -> {'launch', 'end', 'saved'} or None."""
        saved = self.p('saved_dir') or ''
        cc = [d for d in glob.glob(os.path.join(saved, 'Logs', 'UE4CC-Windows-*')) if os.path.isdir(d)]
        if not cc:
            return None
        launch = max(K._mtime(d) for d in cc)
        saves = [(K._mtime(f), os.path.basename(f)) for f in glob.glob(os.path.join(saved, 'Steam', '*', '*', 'Release', 'v2', '*.sav'))]
        after = [t for t, _ in saves if t >= launch]
        after += [K._mtime(f) for f in glob.glob(os.path.join(saved, 'Logs', 'unreal-v0-*.dmp')) + glob.glob(os.path.join(saved, '*.CrashContext.json'))
                  if K._mtime(f) >= launch]
        game_saves = [t for t, n in saves if t >= launch and n.lower().startswith('savegame_')]
        return {'launch': launch, 'end': max(after) if after else launch, 'saved': min(game_saves) if game_saves else None}

    def build_id(self):
        return (P.steam_app_manifest(APPID) or {}).get('buildid')

    def game_version(self, analyzer=None):
        b = self.build_id()
        if not b:
            return None
        return 'build %s%s' % (b, ' (Update 38)' if b == K.FINAL_BUILD else '')

    # ------------------------------------------------------------------ evidence
    def save_sets(self):
        out = []
        for d in sorted(glob.glob(os.path.join(self.p('saved_dir') or '', 'Steam', '*', '*', 'Release', 'v2'))):
            sid = os.path.basename(os.path.dirname(os.path.dirname(d)))
            out.append(SaveSet('saves-%s' % sid, d, pattern=r'\.sav$', group=lambda f: f, min_bytes=1000, min_interval_s=60))
        return out

    def dump_dirs(self):
        return [self.p('logs_dir') or '', P.crash_dump_dir()]

    def dump_filter(self, filename):
        f = filename.lower()
        return f.endswith('.dmp') and (f.startswith('unreal-v0-') or f.startswith(EXE.lower()))

    def snapshot_files(self):
        out = {}
        for n in ('GameUserSettings.ini', 'Engine.ini'):
            f = os.path.join(self.p('config_dir') or '', n)
            if os.path.isfile(f):
                out[n] = f
        st = K.so2_state(self.p('so2_dir'))
        if st.get('manifest'):
            out['so2-deploy-manifest.json'] = st['manifest']['_file']
        for name, pr in (st.get('profiles') or {}).items():
            f = os.path.join(self.p('so2_dir'), 'ModLoader', 'profiles', name + '.json')
            if name == st.get('profile') and os.path.isfile(f):
                out['so2-profile.json'] = f
        return out

    def watch_process(self, proc, age_s, analyzer):
        """Name a new crash dump the moment the crash reporter has written it (the game may still be on screen)."""
        if self._watch is None:
            self._watch = C.DumpWatch(self.p('logs_dir'))
        if proc:
            self._game_seen = time.time()
            if analyzer is not None:
                analyzer.touch(time.time())
        new = self._watch.poll()
        if not new or analyzer is None or not self._game_seen or time.time() - self._game_seen > 600:
            return []
        evs = []
        for p in new:
            info = triage(p, self.dump_families, self.dump_notes, self.dump_readers)
            if info.get('error'):                       # still being written, or unreadable: look again next poll
                self._watch.known.discard(os.path.basename(p))
                continue
            lab = C.label(info)
            evs += analyzer.dump_seen(p, info, lab)
            for line in info.get('detail') or []:
                evs.append(analyzer.note(line))
        return evs

    def fingerprint(self):
        sc = self.scan()
        if not sc['paks']:
            return None
        items = {p['file']: '%d bytes' % p['size'] for p in sc['paks']}
        so2 = sc.get('so2') or {}
        files = {}
        exe = os.path.join(self.p('win64') or '', EXE)
        if os.path.isfile(exe):
            st = os.stat(exe)
            files[EXE] = '%d %s' % (st.st_size, time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime)))
        return {'game': 'State of Decay 2 %s' % (self.game_version() or '?'), 'items': items, 'order': sorted(items),
                'settings': {'so2 profile': so2.get('profile') or '-',
                             'mod integration': str((so2.get('settings') or {}).get('enableModIntegration', '-'))},
                'files': files}

    def mods_loaded(self, analyzer):
        return len(self.scan()['paks']) or None

    # ------------------------------------------------------------------ pre-flight
    def _hash_cache(self):
        if not self.ctx.settings.get('hash_paks', True):
            return None
        try:
            with open(self.ctx.file('pak-hashes.json'), encoding='utf-8') as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def _save_hash_cache(self, cache):
        if cache is None:
            return
        try:
            with open(self.ctx.file('pak-hashes.json'), 'w', encoding='utf-8') as fh:
                json.dump(cache, fh)
        except OSError:
            pass

    def scan(self, fresh=False, hashes=False):
        if self._scan is None or fresh:
            cache = self._hash_cache() if hashes else None
            self._scan = K.scan(self.p('paks_dir'), self.p('saved_dir'), self.p('so2_dir'), cache)
            self._save_hash_cache(cache)
        return self._scan

    def dump_list(self):
        out = []
        logs = self.p('logs_dir') or ''
        for f in sorted(glob.glob(os.path.join(logs, 'unreal-v0-*.dmp')), key=os.path.getmtime)[-6:]:
            info = triage(f, self.dump_families, self.dump_notes)
            out.append((time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(f))), C.label(info)))
        return out

    def preflight(self, progress=None):
        t0 = time.time()
        F = []
        if not self.p('game_dir'):
            F.append(Finding('error', 'State of Decay 2 not found', 'No Steam library has app %s with %s.' % (APPID, EXE),
                             'Set "game_dir" under "paths" in settings.json.'))
            return preflight_result(F, {}, {'seconds': round(time.time() - t0, 1)})
        if progress:
            progress('reading Saved\\Paks and So2 Mod Loader')
        sc = self.scan(fresh=True, hashes=True)
        for f in K.findings(sc, self.build_id(), self.dump_list()):
            F.append(Finding(f[0], f[1], f[2], fix=f[3], items=f[4], id=f[5]))
        if not self.p('so2_dir'):
            F.append(Finding('info', 'So2 Mod Loader not found', 'No So2-ModLoader folder in the game folder; the deploy checks are off.'))
        try:
            light = dict(sc, so2={k: v for k, v in (sc.get('so2') or {}).items() if k not in ('report_rows',)})
            with open(self.ctx.file('pakscan.json'), 'w', encoding='utf-8') as fh:
                json.dump(light, fh, indent=1, default=str)
        except OSError:
            pass
        return preflight_result(F, {}, {'seconds': round(time.time() - t0, 1), 'paks': len(sc['paks'])})

    # ------------------------------------------------------------------ post-mortem
    def reading(self, pm):
        out = []
        an = self._an
        fams = [d.get('family') for d in pm.get('dumps') or []]
        if 'SOD2-basemenu' in fams:
            out.append('This is the known base-menu crash (exe+0x469ef1, null read at 0x129). It is under investigation; '
                       'the SoD2 handoff has the current test (the integration pak is the first suspect).')
        if 'SOD2-save' in fams:
            out.append('This is the known save-data crash (exe+0x73a37f): it happens with no mods at all, so no pak change fixes it.')
        if an is not None:
            d, gap = an.deploy_before_launch()
            if d and gap is not None and 0 <= gap < 3600:
                out.append('So2 deployed profile %s %d min before this launch (%s copied, %s updated, %s removed).' % (
                    d.get('profile'), gap // 60, d.get('copied'), d.get('updated'), d.get('removed')))
            if an.crash_ctx and an.crash_ctx.get('map'):
                out.append('The crash reporter says the game was on map %s, %s min after start.' % (
                    an.crash_ctx['map'], (an.crash_ctx.get('uptime_s') or 0) // 60))
            elif pm['run']['verdict'] == 'crash' and not an.reached('ingame'):
                out.append('No save was written before the crash: it most likely ended at the menus or while loading.')
        sc = self.scan(fresh=True)
        if not any(p['file'].lower() == K.INTEGRATION.lower() for p in sc['paks']) and (sc.get('so2') or {}).get('present'):
            out.append('%s is not in Saved\\Paks now (So2 has mod integration on).' % K.INTEGRATION)
        return out

    def info_lines(self):
        rows = [('Game folder', self.p('game_dir')), ('Saved', self.p('saved_dir')), ('Paks', self.p('paks_dir')),
                ('Crash dumps', self.p('logs_dir')), ('So2', self.p('so2_dir')), ('Settings', self.p('config_dir'))]
        return ['%-12s %s' % (k, v or '-') for k, v in rows]

    # ------------------------------------------------------------------ pack keys
    def action_mods(self, ui):
        sc = self.scan(fresh=True)
        man = (sc.get('so2') or {}).get('manifest') or {}
        want = {f.get('targetName', '').lower(): f for f in man.get('files') or []}
        ui.head('Saved\\Paks: %d paks (So2 profile %s)' % (len(sc['paks']), (sc.get('so2') or {}).get('profile') or '-'))
        for p in sc['paks']:
            f = want.get(p['file'].lower())
            st = 'not deployed by So2' if man and not f else ('size differs from deploy' if f and f.get('bytes') != p['size'] else '')
            ui.out('  %-60s v%-2s %9s  %s' % (p['file'][:60], p['version'] if p['version'] is not None else '?',
                                             format(p['size'], ','), st))
        gone = [f['targetName'] for k, f in want.items() if k not in {p['file'].lower() for p in sc['paks']}]
        for g in gone:
            ui.out('  %-60s     (deployed by So2, missing now)' % g[:60])

    def cmd_overlaps(self):
        if not self.p('paks_dir') or not os.path.isdir(self.p('paks_dir')):
            return ['no Saved\\Paks folder found']
        lines, _ = K.overlaps(self.scan(fresh=True))
        rep = os.path.join(self.ctx.sub('reports'), 'overlaps-%s.txt' % time.strftime('%Y%m%d-%H%M%S'))
        try:
            with open(rep, 'w', encoding='utf-8') as fh:
                fh.write('\n'.join(lines) + '\n')
            lines.append('saved: ' + rep)
        except OSError:
            pass
        return lines

    def action_overlaps(self, ui):
        ui.head('Pak overlaps: assets in more than one pak (the highest number wins)')
        ui.out('  reading the pak indexes...')
        for l in self.cmd_overlaps():
            ui.out('  ' + l)

    def action_deploys(self, ui):
        an = ui.mon.an if getattr(ui, 'mon', None) else self._an
        sec = an.section('deploys') if an is not None else None
        ui.head('So2 deploys (modloader-events.log)')
        for r in (sec or {}).get('rows') or []:
            ui.out('  %s  %-14s copied %s, updated %s, removed %s, failures %s' % tuple(r))
        if not (sec or {}).get('rows'):
            ui.out('  ' + ((sec or {}).get('empty') or 'no events log read'))
        st = K.so2_state(self.p('so2_dir'))
        status, msgs = K.integration_messages(st.get('report_rows') or [])
        ui.head('Last deploy report: %s' % (os.path.basename(st['report']) if st.get('report') else '-'))
        if status is not None:
            ui.out('  integration pak: %s, %d message(s)' % (status or '?', len(msgs)))
            for m in msgs:
                ui.out('    ' + m)
