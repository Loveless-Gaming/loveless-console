# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""Reads Going Medieval's Player.log (LocalLow\Foxy Voxel\Going Medieval; the run before is Player-prev.log).

Built from the developer's vanilla run (2026-12-12 22:10, load Pwllheli, save, quit to OS) and the first modded run (2026-12-13 06:54,
3 mods enabled of 576 deployed, main menu, quit). Facts from those logs:
- "[HH:MM:SS.ms] [INFO|WARN|ERR] [Tag] message"; the milliseconds are an unpadded integer (52.59 is .059, then 52.80, 52.267).
- Order: home scene loads first (Timer home_load_on_app_start ended), then the Mods folder is read ([ModdingUtils] Directory
  exists), then each enabled mod prints one "[ModInstance] Enabling <name> mod and adding repository from file: <file> at path:
  <path>." per Data\Models file, in load order (local folders alphabetically, then Workshop), then [SteamWorkshopManager] Start
  (main menu ready). Every enable re-merges all files registered so far, so the time per mod grows with the list.
- "[IntegrityChecker] HasMods = ..." is logged before mods enable: with mods it can still say False (a snapshot, not a result).
- Loading a colony: [LoadingController] IsSceneTransition = True ... "Loaded save from main menu" / Timer load_sequence_complete.
- Quit: "[GlobalSaveController] Quitting application..." then "[BugReporterManager] Deactivating bug reporting." Between them
  Unity UI teardown throws TMP_SubMeshUI NullReferenceExceptions in vanilla too: exceptions after the quit are counted, not shown.
- Unity exceptions are unstamped: "XException[: message]" then "  at ..." frames (or "Type.Method () (at <...>)" in the bug
  reporter's copy). One is held until its frames end, then grouped once."""
import re

from loveless_console.core.analyzer import Analyzer, SKIP

HEAD = re.compile(r'^\[(\d\d):(\d\d):(\d\d)\.(\d{1,3})\]\s(.*)$')
ENABLING = re.compile(r'\[ModInstance\] Enabling (?P<name>.+?) mod and adding repository from file: (?P<file>\S+) at path: (?P<path>.+?)\.?$')
EXC_HEAD = re.compile(r'^(?:[\w.]+\.)?\w+Exception\b(?::|$)')
FRAME = re.compile(r'^\s+at |\(at <[0-9a-f]+>|^\(wrapper |^[\w.`+<>\[\]]+:[\w<>`]+\s?\(|^Stack Trace:')
MOD_PATH = re.compile(r'[\\/]Mods[\\/](?P<folder>[^\\/]+)[\\/]|[\\/]1029780[\\/](?P<wid>\d+)[\\/]', re.I)
JSON_LINE = re.compile(r'^\s*(?:[{}\[\]],?|"(?:\\.|[^"\\])*"\s*:.*|"(?:\\.|[^"\\])*",?|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?,?|true,?|false,?|null,?)\s*$')
MERGE_RULES = ('gm.obj_missing', 'gm.not_jobject', 'gm.not_array', 'gm.jtoken')
ENGINE_NS = re.compile(r'^\s*at (?:\(wrapper [^)]*\) )?(UnityEngine|System|TMPro|Mono|Newtonsoft|NSEipix|NSMedieval)\b')


def mod_folder(text):
    """('folder', name) or ('workshop', id) for the first mod path in a message, else None."""
    m = MOD_PATH.search(text or '')
    if not m:
        return None
    return ('workshop', m.group('wid')) if m.group('wid') else ('folder', m.group('folder'))


class GmAnalyzer(Analyzer):
    PHASES = [('start', 'Starting'), ('home', 'Home scene'), ('mods', 'Reading and enabling mods'), ('menu', 'Main menu'),
              ('loading', 'Loading colony'), ('ingame', 'In game'), ('closing', 'Quitting')]
    MARKERS = [(r'Timer home_load_on_app_start ended', 'home', None),
               (r'\[ModdingUtils\] Directory (exists|created):', 'mods', None),
               (r'\[SteamWorkshopManager\] SteamWorkshopManager Start', 'menu', None),
               (r'\[LoadingController\] IsSceneTransition = True', 'loading', None),
               (r'Timer load_sequence_complete ended|\[LoadingController\] (Loaded save|Resume) from main menu', 'ingame', None),
               (r'\[GlobalSaveController\] Quitting application', 'closing', None)]
    CLEAN_EXIT = r'\[BugReporterManager\] Deactivating bug reporting'
    WALLCLOCK = False
    NOTE_EVERY = 100

    def __init__(self, rules, known=None, ignore=None, expected=None, owners=None, expected_mods=None):
        self.owners = {k.lower(): v for k, v in (owners or {}).items()}
        self.expected_mods = expected_mods
        super().__init__(rules, known=known, ignore=ignore, expected=expected)

    def reset(self):
        super().reset()
        self._day, self._prev_tod = 0, None
        self.game_ver = ''
        self.unity = ''
        self.has_mods = None          # the logged snapshot (see module doc)
        self.subscribed = None
        self.enabled = {}             # mod name -> {'folder', 'source', 'files': [...], 'n': order}
        self.enable_first = self.enable_last = None
        self.no_data = []             # mods the game said have no Data folder
        self.saves = 0
        self.loaded_save = ''
        self.load_ms = None
        self.exit_exceptions = 0
        self._pend = None
        self._enabling_now = None

    # ------------------------------------------------------------------ time
    def split(self, source, line):
        line = line.rstrip('\r\n')
        m = HEAD.match(line)
        if not m:
            return None, '', line
        h, mi, s, ms = (int(x) for x in m.groups()[:4])
        tod = h * 3600 + mi * 60 + s + ms / 1000.0
        if self._prev_tod is not None and tod < self._prev_tod - 12 * 3600:
            self._day += 86400
        self._prev_tod = tod
        return tod + self._day, '%02d:%02d:%02d.%03d' % (h, mi, s, ms), m.group(5)

    # ------------------------------------------------------------------ lines
    def on_line(self, source, line, body, sec, ts=None):
        stamped = bool(HEAD.match(line))
        evs = []
        if self._pend is not None:
            if not stamped and body.strip() and FRAME.search(body):
                self._pend['frames'].append(body)
                return (SKIP, [])
            evs = self._flush()
        if not stamped:
            if EXC_HEAD.match(body):
                self._pend = {'body': body.strip(), 'ts': ts, 'sec': sec, 'frames': []}
                return (SKIP, evs)
            if not body.strip() or FRAME.search(body) or JSON_LINE.match(body):
                return (SKIP, evs)
            m = re.match(r'Initialize engine version: (\S+)', body)
            if m:
                self.unity = m.group(1)
            return evs
        m = ENABLING.search(body)
        if m:
            return (SKIP, evs + self._enabling(m, sec))
        m = re.search(r'\] Game version is (\S+)', body)
        if m:
            self.game_ver = m.group(1)
        m = re.search(r'\[IntegrityChecker\] HasMods = (\w+)', body)
        if m:
            self.has_mods = m.group(1) == 'True'
        m = re.search(r'\[SteamWorkshopManager\] Subscribed items: (\d+)', body)
        if m:
            self.subscribed = int(m.group(1))
        m = re.search(r'\[ModInstance\] Data directory .+? not found for mod (.+)$', body)
        if m and m.group(1) not in self.no_data:
            self.no_data.append(m.group(1))
        m = re.search(r'Trying to load save (\S+)', body)
        if m:
            self.loaded_save = m.group(1)
        m = re.search(r'Loaded save from main menu\. Duration: ([\d.]+)ms', body)
        if m:
            self.load_ms = float(m.group(1))
        if 'BBT: Game saved' in body:
            self.saves += 1
            evs.append(self.note('Game saved (%d this run)' % self.saves))
        return evs

    def _enabling(self, m, sec):
        name = m.group('name')
        self._enabling_now = name
        evs = []
        e = self.enabled.get(name)
        if e is None:
            where = mod_folder(m.group('path'))
            e = self.enabled[name] = {'folder': where[1] if where else '', 'source': where[0] if where else '',
                                      'files': [], 'n': len(self.enabled) + 1}
            if sec is not None:
                if self.enable_first is None:
                    self.enable_first = sec
                    evs.append(self.note('Enabling mods. With hundreds of mods this takes minutes and the window looks frozen: '
                                         'leave it running.'))
                self.enable_last = sec
            n = len(self.enabled)
            if n % self.NOTE_EVERY == 0:
                evs.append(self.note('%d%s mods enabled so far (%s)%s' % (
                    n, (' of %d' % self.expected_mods) if self.expected_mods else '', name,
                    (', %d s since the first' % (sec - self.enable_first)) if sec is not None and self.enable_first else '')))
        elif sec is not None:
            self.enable_last = sec
        e['files'].append(m.group('file'))
        return evs

    def _flush(self):
        p, self._pend = self._pend, None
        if p is None:
            return []
        if self.phase in ('closing', 'closed'):
            self.exit_exceptions += 1          # UI teardown on quit (vanilla does it too)
            return []
        rule, m = self.rules.classify(p['body'], 'player')
        if rule is None:
            return []
        return self.problem(rule, m, p['body'] + ('\n' + '\n'.join(p['frames']) if p['frames'] else ''), p['ts'], p['sec'],
                            'player')

    def idle(self, idle_s):
        return self._flush() if self._pend is not None and idle_s >= 1 else []

    def finish(self):
        return self._flush()

    def attribute(self, group, match, body):
        if group.mod:
            return
        where = mod_folder(body)
        if not where and group.rule in MERGE_RULES and self._enabling_now and self.phase == 'mods':
            group.mod = self._enabling_now
            group.refs.append('named by the mod being enabled when this first appeared (inferred; it repeats on later re-merges)')
            return
        if where:
            key = where[1].lower()
            group.mod = self.owners.get(key) or self.owners.get(re.sub(r'^\d{4}_', '', key)) or where[1]
            return
        for line in body.split('\n')[1:]:
            if line.strip().startswith('at ') and not ENGINE_NS.match(line):
                group.refs.append('first non-engine frame: ' + line.strip()[:160])
                break

    # ------------------------------------------------------------------ report
    def enable_seconds(self):
        if self.enable_first is None or self.enable_last is None:
            return None
        return max(0, self.enable_last - self.enable_first)

    def sections(self):
        rows = [[str(e['n']), e['folder'], name, str(len(e['files']))]
                for name, e in sorted(self.enabled.items(), key=lambda kv: kv[1]['n'])]
        lines = []
        es = self.enable_seconds()
        if es is not None:
            lines.append('Enabling took %d s (first to last "Enabling" line).' % es)
        if self.expected_mods and self.enabled and len(self.enabled) != self.expected_mods:
            lines.append('global.config (as it is now) enables %d mods; this run printed "Enabling" for %d (a mod with no '
                         'Data\\Models JSON prints nothing).' % (self.expected_mods, len(self.enabled)))
        if self.no_data:
            lines.append('Without a Data folder (code mods the game cannot load): ' + ', '.join(self.no_data))
        if self.exit_exceptions:
            lines.append('%d exception(s) during quit (UI teardown; vanilla does this too).' % self.exit_exceptions)
        return [{'id': 'mods', 'title': 'Mods enabled (load order)', 'head': ['#', 'folder', 'mod', 'files'], 'rows': rows,
                 'lines': lines, 'empty': 'No mod printed "Enabling" this run'}]

    def cards(self):
        es = self.enable_seconds()
        return {'Game': self.game_ver or '?', 'Mods enabled': len(self.enabled),
                'Mod enable time': ('%d s' % es) if es is not None else '-',
                'Workshop subscribed': self.subscribed if self.subscribed is not None else '?'}

    def run_extra(self):
        return {'mods_enabled': len(self.enabled), 'enable_s': self.enable_seconds(), 'game_ver': self.game_ver}
