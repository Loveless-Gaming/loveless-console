# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""Reads VEIN's Vein\Saved\Logs\Vein.log and UE4SS's Win64\ue4ss\UE4SS.log.

Built from the developer's eleven launches of 2026-10-17 (0.025h3, UE 5.6.1, UE4SS 3.0.1-1176).
Clocks: Vein.log stamps "[2026.10.17-15.08.26:785][frame]" are UTC; UE4SS.log stamps "[2026-10-17 08:08:16.2478664]" are the
PC's local time. Both are turned into epoch seconds so the two logs merge in time order (merge_key). The first ~1,170 lines of
Vein.log (pak mounts, engine version, the mod detector) have no stamp at all: they get no time (WALLCLOCK is off).
Phases: Starting -> UE4SS starting mods -> Main menu (MainMenu world up) -> Loading a world (LoadMap of a game map) ->
In world (the game map's world up). Going back to the menu is a phase change like any other.
Crashes: Sentry writes "LogSentrySdk: Error: Fatal error!" then "Unhandled Exception: ..." and "[Callstack] 0x... Module!Func()"
lines; appError writes "LogWindows: Error: appError called: Fatal error: [File:...] [Line: N]" with the message on the next
(unstamped) line. Both blocks are held and grouped once complete, as "CRASH|kind|detail" so the rules can name them.
UE4SS "Fatal Error:" is NOT a game crash: on 10/17 08:08 UE4SS stopped, the game loaded a save, autosaved and quit normally.
"Starting C++ mod" printed before such a stop does not mean the mod ran, so the mod list keeps both facts."""
import calendar, re, time

from loveless_console.core.analyzer import Analyzer, SKIP

VEIN_TS = re.compile(r'^\[(\d{4})\.(\d\d)\.(\d\d)-(\d\d)\.(\d\d)\.(\d\d):(\d{3})\]\[\s*(\d+)\](.*)$')
UE4SS_TS = re.compile(r'^\[(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)\.(\d+)\] ?(.*)$')
MOD_PAK = re.compile(r"(?:Mounted Pak file|Found unexpected pak file:?) '?(?:\.\./)*Vein/Content/Paks/(~mods|LogicMods)/(.+?\.pak)'?(?:,|$)",
                     re.I)
STARTING = re.compile(r"^Starting (Lua|C\+\+) mod '(.+)'$")
CALLSTACK = re.compile(r'\[Callstack\] 0x[0-9a-f]+ ([\w.\-]+)!([\w:~<>`\' -]+?)\(')
MAP = re.compile(r'/Game/[\w/]*/Maps/(\w+)')
SERIALIZE_FUNCS = ('SerializeUnversionedProperties', 'SerializeTaggedProperties', 'FLinkerLoad', 'LoadPackage', 'AsyncPackage')


class VeinAnalyzer(Analyzer):
    PHASES = [('start', 'Starting'), ('loading', 'UE4SS starting mods'), ('menu', 'Main menu'),
              ('worldload', 'Loading a world'), ('ingame', 'In world')]
    MARKERS = [(r'^Starting mods \(from', 'loading', 'ue4ss'),
               (r'^LogWorld: Bringing World /Game/Vein/Maps/MainMenu\.', 'menu', 'vein'),
               (r'^LogLoad: LoadMap: /Game/[\w/]*Maps/(?!MainMenu)', 'worldload', 'vein'),
               (r'^LogWorld: Bringing World /Game/[\w/]*Maps/(?!MainMenu)', 'ingame', 'vein')]
    CLEAN_EXIT = r'^LogExit: Exiting\.$|^Log file closed'
    WALLCLOCK = False
    FATAL_FROM_RULES = True

    def reset(self):
        super().reset()
        self.engine = ''            # "5.6.1-0+UE5" from Vein.log
        self.ue4ss_ver = ''         # "3.0.1 Beta #0 - Git SHA #1ba38db4"
        self.ue4ss_engine = ''      # engine version UE4SS decided on
        self.ue4ss_fatal = None     # message of UE4SS's own fatal error
        self.ue4ss_up = False       # "Event loop start" (v4) or a Lua mod started (v3)
        self.started = {}           # mod -> 'Lua' | 'C++' (in start order)
        self.disabled = []          # mods.txt entries set to 0
        self.paks = []              # mod paks mounted (~mods / LogicMods), "folder/file.pak"
        self.detector_count = None
        self.maps = []              # game maps loaded this run
        self.saves = 0              # "Finished saving." lines
        self.save_slot = ''
        self.crash_info = None      # dict(kind, exception, frames, file, msg)
        self._blk = None            # crash block being collected
        self.lua_errors = {}        # mod -> count

    # ------------------------------------------------------------------ time
    @staticmethod
    def _vein_sec(m):
        y, mo, d, h, mi, s, ms = (int(x) for x in m.groups()[:7])
        return calendar.timegm((y, mo, d, h, mi, s, 0, 0, 0)) + ms / 1000.0

    @staticmethod
    def _ue4ss_sec(m):
        y, mo, d, h, mi, s = (int(x) for x in m.groups()[:6])
        frac = float('0.' + m.group(7))
        return time.mktime((y, mo, d, h, mi, s, 0, 0, -1)) + frac

    def split(self, source, line):
        line = (line or '').rstrip('\r\n')
        if source == 'ue4ss':
            m = UE4SS_TS.match(line)
            if m:
                sec = self._ue4ss_sec(m)
                return sec, time.strftime('%H:%M:%S', time.localtime(sec)), m.group(8)
            return None, '', line
        m = VEIN_TS.match(line)
        if m:
            sec = self._vein_sec(m)
            return sec, time.strftime('%H:%M:%S', time.localtime(sec)), m.group(9)
        return None, '', line

    def merge_key(self, source, line):
        if source == 'ue4ss':
            m = UE4SS_TS.match(line or '')
            return self._ue4ss_sec(m) if m else None
        m = VEIN_TS.match(line or '')
        return self._vein_sec(m) if m else None

    # ------------------------------------------------------------------ lines
    def on_line(self, source, line, body, sec, ts=None):
        if source == 'ue4ss':
            return self._ue4ss_line(body, sec, ts)
        evs = []
        stamped = bool(VEIN_TS.match((line or '').rstrip('\r\n')))
        if self._blk is not None:
            if self._blk['kind'] == 'appError' and not stamped:
                if body.strip() and not self._blk['msg']:
                    self._blk['msg'] = body.strip()
                return (SKIP, [])
            if self._blk['kind'] == 'sentry' and body.startswith('LogSentrySdk: Error:'):
                rest = body[len('LogSentrySdk: Error:'):].strip()
                m = re.match(r'Unhandled Exception: (.*)', rest)
                if m:
                    self._blk['exception'] = m.group(1)
                c = CALLSTACK.search(rest)
                if c and len(self._blk['frames']) < 40:
                    self._blk['frames'].append('%s!%s' % (c.group(1), c.group(2)))
                return (SKIP, [])
            evs = self._flush()
        if body.startswith('LogSentrySdk: Error: Fatal error!'):
            self._blk = {'kind': 'sentry', 'sec': sec, 'ts': ts, 'exception': '', 'frames': [], 'msg': ''}
            return (SKIP, evs)
        m = re.match(r'LogWindows: Error: appError called: Fatal error: (?:\[File:[^\]]*?([^\\/\]]+)\])?\s*(?:\[Line: (\d+)\])?\s*(.*)', body)
        if m:
            self._blk = {'kind': 'appError', 'sec': sec, 'ts': ts, 'file': '%s:%s' % (m.group(1) or '?', m.group(2) or '?'),
                         'exception': '', 'frames': [], 'msg': m.group(3).strip()}
            return (SKIP, evs)
        p = MOD_PAK.search(body)
        if p:
            name = p.group(2)
            if name not in self.paks:
                self.paks.append(name)
            return (SKIP, evs) if 'Mounted Pak file' in body else evs
        m = re.match(r'LogInit: Engine Version: (\S+)', body)
        if m:
            self.engine = m.group(1)
        m = re.match(r'LogRamjetModDetector: Warning: Found (\d+) unexpected pak', body)
        if m:
            self.detector_count = int(m.group(1))
        m = re.match(r'LogLoad: LoadMap: (\S+)', body)
        if m:
            mm = MAP.search(m.group(1))
            if mm and mm.group(1) != 'MainMenu':
                self.maps.append(mm.group(1))
        m = re.match(r'LogVeinSaveGame: Loaded save from slot (\S+?)\.?$', body)
        if m:
            self.save_slot = m.group(1)
        if body.startswith('LogVeinSaveGame: Finished saving.'):
            self.saves += 1
            evs.append(self.note('Game saved (%d this run)' % self.saves))
        return evs

    def _ue4ss_line(self, body, sec, ts):
        m = re.match(r'UE4SS - v(.+)$', body)
        if m:
            self.ue4ss_ver = m.group(1).strip()
            return []
        m = re.match(r'Using engine version: (\S+)', body)
        if m:
            self.ue4ss_engine = m.group(1)
            return []
        m = STARTING.match(body)
        if m:
            self.started.setdefault(m.group(2), m.group(1))
            if m.group(1) == 'Lua':
                self.ue4ss_up = True
            return []
        m = re.match(r"Mod '(.+?)' has enabled\.txt, starting mod", body)     # UE4SS 4: mods switched on by enabled.txt
        if m:
            self.started.setdefault(m.group(1), 'Lua')
            return []
        m = re.match(r"Mod '(.+?)' disabled in mods\.txt", body)
        if m and m.group(1) not in self.disabled:
            self.disabled.append(m.group(1))
        if body.startswith('Event loop start'):
            self.ue4ss_up = True
        m = re.match(r'Fatal Error: (.*)', body)
        if m and self.ue4ss_fatal is None:
            self.ue4ss_fatal = m.group(1).strip()
        return []

    def _flush(self):
        b, self._blk = self._blk, None
        if b is None:
            return []
        frames = b['frames']
        if b['kind'] == 'sentry':
            exc = b['exception'] or 'unknown exception'
            kind = 'serialize' if any(f.split('!', 1)[-1].startswith(SERIALIZE_FUNCS) or
                                      any(s in f for s in SERIALIZE_FUNCS) for f in frames[:12]) else 'other'
            top = next((f for f in frames if 'KERNEL' not in f.upper()), '')
            key = 'CRASH|%s|%s|%s' % (exc.split()[0], kind, top)
            detail = '%s\n%s' % (exc, '\n'.join(frames[:12]))
        else:
            exc = 'appError'
            key = 'CRASH|appError|%s %s' % (b['file'], b['msg'])
            detail = '%s: %s' % (b['file'], b['msg'])
        self.crash_info = {'kind': b['kind'], 'exception': exc, 'frames': frames, 'file': b.get('file', ''),
                           'msg': b.get('msg', ''), 'paks': list(self.paks), 'phase': self.phase}
        rule, m = self.rules.classify(key, 'vein')
        if rule is None:
            return []
        return self.problem(rule, m, key + '\n' + detail, b['ts'], b['sec'], 'vein')

    def idle(self, idle_s):
        return self._flush() if self._blk is not None and idle_s >= 1 else []

    def finish(self):
        return self._flush()

    def attribute(self, group, match, body):
        if group.rule.startswith('vein.crash') and self.paks:
            group.refs.append('Mod paks mounted this run: %s' % ', '.join(p.rsplit('/', 1)[-1] for p in self.paks))

    def after_group(self, group, is_new):
        if group.cat == 'lua' and group.mod:
            self.lua_errors[group.mod] = self.lua_errors.get(group.mod, 0) + 1

    # ------------------------------------------------------------------ report
    def mods_state(self):
        """[(mod, kind, state)]: state is 'ran' or 'started, then UE4SS stopped'."""
        out = []
        for mod, kind in self.started.items():
            out.append((mod, kind, 'started, then UE4SS stopped' if self.ue4ss_fatal and not self.ue4ss_up else 'ran'))
        return out

    def sections(self):
        rows = [[m, k, st] for m, k, st in self.mods_state()]
        lines = []
        if self.ue4ss_ver:
            lines.append('UE4SS %s, engine %s (game: %s)' % (self.ue4ss_ver, self.ue4ss_engine or '?', self.engine or '?'))
        if self.ue4ss_fatal:
            lines.append('UE4SS stopped: %s' % self.ue4ss_fatal)
        if self.disabled:
            lines.append('Off in mods.txt: %s' % ', '.join(self.disabled))
        paks = [[p.rsplit('/', 1)[-1], p.rsplit('/', 1)[0] if '/' in p else ''] for p in self.paks]
        return [{'id': 'mods', 'title': 'UE4SS mods', 'head': ['mod', 'kind', 'state'], 'rows': rows, 'lines': lines,
                 'empty': 'UE4SS did not start any mod this run' if self.ue4ss_ver else 'No UE4SS.log this run'},
                {'id': 'paks', 'title': 'Mod paks', 'head': ['pak', 'folder'], 'rows': paks, 'lines': [],
                 'empty': 'No mod paks mounted'}]

    def cards(self):
        lua = sum(1 for k in self.started.values() if k == 'Lua')
        cpp = sum(1 for k in self.started.values() if k != 'Lua')
        st = 'stopped' if self.ue4ss_fatal and not self.ue4ss_up else ('up' if self.ue4ss_up else ('?' if self.ue4ss_ver else '-'))
        return {'UE4SS': '%s (%s)' % ((self.ue4ss_ver.split()[0] if self.ue4ss_ver else '-'), st),
                'Mods': '%d Lua, %d C++' % (lua, cpp), 'Mod paks': len(self.paks), 'Saves': self.saves,
                'Engine': self.engine.split('-')[0] if self.engine else '?'}
