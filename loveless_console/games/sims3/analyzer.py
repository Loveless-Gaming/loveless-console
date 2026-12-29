# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Sims 3 writes no running log. A session is put together from Sims3SettingsSetter's start-up log, DeviceConfig.log,
NRaas ErrorTrap's script reports, the crash file (xcpt), the process itself and the address space it has left."""
import re, time

from loveless_console.core.analyzer import Analyzer, SKIP
from . import xcpt as X

WARN_MB = (800, 500, 300)
# one line of the game's own stack trace, or of a .NET one -> the class that was running
FRAME = re.compile(r'^\s*(?:#\d+:\s*0x\w+\s+(?:\S+\s+)?in|at)\s+([A-Za-z_]\w*)\.(\w+)')
GAME_CODE = ('sims3', 'system', 'mono', 'microsoft', 'scriptcore', 'simiface')


def _epoch(text, fmt):
    try:
        return time.mktime(time.strptime(text, fmt))
    except ValueError:
        return None


class Sims3Analyzer(Analyzer):
    PHASES = [('start', 'Starting'), ('window', 'Loading / main menu'), ('ingame', 'A save is open')]
    MARKERS = [(r'\[EndScene\] ImGui initialized|Starting message loop', 'window', 's3ss')]
    WALLCLOCK = False
    FATAL_FROM_RULES = False

    def reset(self):
        super().reset()
        self.game_ver = self.s3ss_ver = None
        self.patches, self.assemblies, self.xcpt, self.mem = [], {}, None, []
        self.save_opened = None          # set by the pack: when a save was opened between two times
        self.warn_mb, self.s3ss_have = WARN_MB, None        # set by the pack: warning steps, installed S3SS version
        self.saves, self.sims_removed, self._trap = {}, [], None
        self._x, self._warned, self._names, self.past, self.offline_end = [], set(), False, [], None

    def touch(self, sec):
        if sec is not None:
            self.first_sec = sec if self.first_sec is None else min(self.first_sec, sec)
            self.last_sec = sec if self.last_sec is None else max(self.last_sec, sec)

    # ------------------------------------------------------------------ lines
    def on_line(self, source, line, body, sec, ts=None):
        if source == 'xcpt':
            self._x.append(line)
            return SKIP, []
        if source == 's3ss':
            m = re.match(r'S3SS Log - Started at (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)', line)
            if m:
                self.touch(_epoch(m[1], '%Y-%m-%d %H:%M:%S'))
            m = re.search(r'Detected game version: (.+?) \[', line)
            if m:
                self.game_ver = m[1]
            m = re.match(r'\[INFO\] \[(\w+)\] Successfully installed', line)
            if m and m[1] not in self.patches:
                self.patches.append(m[1])
        elif source == 'errortrap':
            m = re.match(r'SimDescription Removed:\s*(.+?)\s*$', line)
            if m:
                self.sims_removed.append(m[1])
            m = FRAME.match(line) if self._trap else None
            if m:
                if m[1].lower() not in GAME_CODE:       # the first mod under the error is the lead
                    self._trap.mod = 'NRaas ' + re.sub(r'Space$', '', m[2]) if m[1] == 'NRaas' else m[1]
                    self._trap = None
                return SKIP, []
            if line.startswith('Loaded Assemblies'):
                self._names = True
            elif self._names:
                m = re.match(r' ([\w.\-]+)(?:: Version (\d+))?\s*$', line)
                if m:
                    self.assemblies[m[1]] = int(m[2]) if m[2] else None
                    return SKIP, []
                self._names = False
        return []

    def after_group(self, g, is_new):
        self._trap = g if g.rule == 'trap.exception' and not g.mod else None if g.rule == 'trap.exception' else self._trap

    def idle(self, idle_s):
        return self._crash_file() if self._x and idle_s >= 2 else []

    def finish(self):
        return self._crash_file()

    def _crash_file(self):
        if not self._x:
            return []
        x, self._x = X.parse('\n'.join(self._x)), []
        if x['type'] == 'unknown' and not x['module']:
            return []
        self.xcpt, self.s3ss_ver = x, x['s3ss'] or self.s3ss_ver
        t = _epoch(x['when'], '%Y-%m-%d %H:%M:%S')
        opened = self.save_opened(self.first_sec, t) if self.save_opened and self.first_sec and t and not self.reached('ingame') else None
        if opened:
            self.set_phase('ingame', opened)
        self.touch(t)
        self.offline_end = t
        title, why, fix = X.site(x, self.s3ss_have)
        from loveless_console.core.rules import Rule
        r = Rule('crash.memory' if x['full'] else 'crash.xcpt', r'.*', 'fatal', 'crash', title, why, fix)
        body = '%s at %s+0x%X' % (x['type'], x['module'] or '?', x['offset'] or 0)
        evs = self.problem(r, r.re.search(body), body, None, t, 'xcpt')
        return evs + self.crash(self.last_group, body, t)

    # ------------------------------------------------------------------ live: the process
    def memory(self, m):
        """One reading {'free': MB, 'largest': MB} of the running game's address space -> notes when it gets low."""
        self.mem.append((time.time(), m['free'], m['largest']))
        steps = sorted(self.warn_mb, reverse=True)
        low = min((x for x in steps if m['free'] < x), default=None)
        if low is None or low in self._warned:
            return []
        self._warned.update(x for x in steps if x >= low)
        text = '%d MB of the game\'s 4 GB is left (largest piece %d MB).' % (m['free'], m['largest'])
        what = ' Save under a new name and restart the game now.' if low == steps[-1] else ' Save soon and plan a restart.' if low in steps[-2:-1] else ''
        return [self.note(text + what, 'error' if low == steps[-1] else 'warn', always=True)]

    def lowest(self):
        """The least free address space seen in this run (MB), or None when it was not measured."""
        return min((f for _, f, _ in self.mem), default=None)

    def on_save(self, ev):
        """A save was written: so a household is being played, and a save made with the memory full deserves a warning."""
        name, now, evs = ev.get('save') or '', time.time(), []
        self.saves[name] = self.saves.get(name, 0) + 1
        self.touch(now)
        if not self.reached('ingame'):
            e = self.set_phase('ingame', now)
            evs += [e] if e else []
        if self.mem and self.mem[-1][1] < min(self.warn_mb):
            evs.append(self.note('%s was saved with %d MB of the game\'s 4 GB left. A save made then can be incomplete: restart, load it, and '
                                 'keep the older one until you have seen it open.' % (name, self.mem[-1][1]), 'error', always=True))
        return evs

    # ------------------------------------------------------------------ results
    def cards(self):
        out = {}
        if self.game_ver:
            out['Game'] = self.game_ver
        if self.mem:
            out['Lowest free address space'] = '%d MB' % min(f for _, f, _ in self.mem)
        elif self.xcpt and self.xcpt['free'] is not None:
            out['Free address space at the crash'] = '%d MB' % self.xcpt['free']
        if self.patches:
            out['S3SS patches'] = str(len(self.patches))
        if self.saves:
            out['Saves written'] = str(sum(self.saves.values()))
        return out

    def run_extra(self):
        out = {}
        if self.mem:
            out['min_free_mb'] = int(min(f for _, f, _ in self.mem))
        if self.xcpt:
            out['crash_site'] = '%s+0x%X' % (self.xcpt['module'] or '?', self.xcpt['offset'] or 0)
        return out

    def sections(self):
        out = []
        if self.xcpt:
            x = self.xcpt
            rows = [['When', x['when']], ['What', x['type'].replace('_', ' ').lower()], ['Where', '%s+0x%X' % (x['module'] or '?', x['offset'] or 0)],
                    ['Address touched', '%s%s' % (x['read'] or '?', ' (already freed)' if x['freed'] else '')],
                    ['Free address space', '%s MB' % x['free']], ['S3SS', x['s3ss'] or '-']]
            out.append({'id': 'crash', 'title': 'Crash file', 'head': ['', ''], 'rows': rows})
        if self.patches:
            out.append({'id': 's3ss', 'title': 'Sims3SettingsSetter patches in this run', 'lines': [', '.join(self.patches)]})
        ver = sorted((k, v) for k, v in self.assemblies.items() if v)
        if ver:
            out.append({'id': 'scripts', 'title': 'Script mods ErrorTrap listed (%d, %d with a version)' % (len(self.assemblies), len(ver)),
                        'head': ['Mod', 'Version'], 'rows': [[k, str(v)] for k, v in ver]})
        if len(self.mem) > 1:
            step = max(1, len(self.mem) // 24)
            low = min(range(len(self.mem)), key=lambda i: self.mem[i][1])
            shown = [self.mem[i] for i in sorted({*range(0, len(self.mem), step), low, len(self.mem) - 1})]   # the worst and the last always
            out.append({'id': 'memory', 'title': 'Free address space (MB)', 'head': ['Time', 'Free', 'Largest piece'],
                        'rows': [[time.strftime('%H:%M', time.localtime(t)), '%d' % f, '%d' % g] for t, f, g in shown]})
        return out
