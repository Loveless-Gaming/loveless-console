# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""Reads Terran Command's Player.log (LocalLow\The Artistocrats\Starship Troopers; one file, overwritten at each launch).

Facts from the logs of 6.5.0 (2026-12-25: a vanilla session, a failed start and three modded launches):
- No line carries a timestamp. Three kinds of line hold a clock: "Initialize App: <UTC date>", the music engine's
  "Late update" entries (dt = HH:MM:SS.mmm, local) and save names (Save-YYYYMMDDHHMMSSmmm, local). Phase times are therefore
  the last clock seen, a few seconds to a minute or two early.
- Unity prints a call stack under nearly every message. Those lines are dropped.
- "BAM STATE - A -> B" (the music state) is the best phase marker: KlendathuIntroMenu / MainMenu, BattleLoading, Battle.
- "[App integrity] expected X vs Y": different strings = the Data folder was changed. A "check failed" line follows.
- A "Late update" entry is the music engine noticing the game stood still for 0.1 s or more: a hitch counter. One entry can
  be printed again in a later line, so entries are counted by their UC number.
- Exceptions are "Type: message" and then "  at ..." frames."""
import calendar, re, time

from loveless_console.core.analyzer import Analyzer, SKIP

FRAME = re.compile(r'^\s+at |^\s*\[ line -?\d+\]\s*$|^\(Filename:|^[^\s:][^:]*:[^\s:(]+\s?\([^)]*\)\s*$|^\S+:\S*\s?\(.*\)$|^\(wrapper ')
INIT = re.compile(r'^Initialize App: \w+, (\d+ \w+ \d+ [\d:]+) GMT')
SAVE = re.compile(r'Saving active game: Save-\d{8}(\d\d)(\d\d)(\d\d)(\d{3})')
LATE = re.compile(r'\] UC(\d+); ([\d.]+) ms; dsp = [\d.]+; dt = (\d\d):(\d\d):(\d\d)\.(\d{3})')
STATE = re.compile(r'^BAM STATE - (\w+) -> (\w+)$')
FREEZE = re.compile(r'Will try to recover: ([\d.]+) sec freeze')
START = re.compile(r'^GameStateService - StartScenario: (.+?) - (\d+) - (\w+)$')
FOLDER = re.compile(r'Loading from scenario folder: (.+)$')
EXC = re.compile(r'^(?:[\w`]+\.)*\w*Exception\b\s*(?::|$)')
WORKSHOP = re.compile(r'[\\/]workshop[\\/]content[\\/]1202130[\\/](\d+)', re.I)
STATES = {'KlendathuIntroMenu': 'menu', 'MainMenu': 'menu', 'BattleLoading': 'loading', 'Battle': 'ingame',
          'MainMenuLoading': 'leaving'}
DAY = 86400


def tod(h, m, s, ms=0):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def clock(line):
    """The local time of day a line mentions (seconds), or None."""
    if line.startswith('Bam '):
        late = LATE.findall(line)
        return tod(*late[-1][2:]) if late else None
    m = SAVE.search(line)
    if m:
        return tod(*m.groups())
    m = INIT.match(line)
    if m:
        try:
            t = time.localtime(calendar.timegm(time.strptime(m.group(1), '%d %b %Y %H:%M:%S')))
            return tod(t.tm_hour, t.tm_min, t.tm_sec)
        except (ValueError, OverflowError, OSError):
            return None
    return None


class SttcAnalyzer(Analyzer):
    PHASES = [('start', 'Starting'), ('init', 'Loading game data'), ('menu', 'Main menu'), ('loading', 'Loading a mission'),
              ('ingame', 'In a mission'), ('leaving', 'Back to the menu')]
    MARKERS = [(r'^Initialize App: ', 'init', None)]
    CLEAN_EXIT = r'^Input System module state changed to: Shutdown\.'
    WALLCLOCK = False

    def reset(self):
        super().reset()
        self._day, self._prev = 0, None
        self._pend = None
        self.version = self.unity = self.persona = ''
        self.dlcs = []
        self.workshop = None
        self.modded = None            # None = the check was not reached
        self.missions = []            # {'name', 'difficulty', 'source', 'saved_in', 'result', 'hitches', 'saves'}
        self._start = None
        self.late = {}                # UC number -> (ms, phase)
        self.freezes = []             # seconds
        self.saves = 0

    # ------------------------------------------------------------------ time
    def split(self, source, line):
        line = line.rstrip('\r\n')
        t = clock(line)
        if t is None:
            return None, '', line
        if self._prev is not None and t < self._prev - DAY / 2:
            self._day += DAY
        self._prev = t
        return t + self._day, '%02d:%02d:%02d' % (t // 3600, t % 3600 // 60, t % 60), line

    # ------------------------------------------------------------------ lines
    def on_line(self, source, line, body, sec, ts=None):
        if self._pend is not None:
            if body.startswith('  at ') or body.startswith('Rethrow as'):
                self._pend['frames'].append(body)
                return (SKIP, [])
            evs = self._flush()
        else:
            evs = []
        if not body.strip() or FRAME.match(body):
            return (SKIP, evs)
        if EXC.match(body):
            self._pend = {'body': body.strip(), 'ts': ts, 'sec': sec, 'frames': []}
            return (SKIP, evs)
        if body.startswith('Bam '):
            return evs + self._music(body)
        m = STATE.match(body)
        if m:
            ph = STATES.get(m.group(2))
            if m.group(1) == 'Battle' and self.missions and not self.missions[-1]['result']:
                self.missions[-1]['result'] = 'left'
            e = self.set_phase(ph, sec) if ph else None
            return (SKIP, evs + ([e] if e else []))
        self._facts(body, evs)
        return evs

    def _facts(self, body, evs):
        if body.startswith('GameStateService - '):
            m = START.match(body)
            if m:
                self._start = (m.group(1), int(m.group(2)))
            elif body.startswith('GameStateService - Saving active game'):
                self.saves += 1
                if self.missions:
                    self.missions[-1]['saves'] += 1
                evs.append(self.note('Game saved (%d this run)' % self.saves))
            elif body == 'GameStateService - OnBattleWon' and self.missions:
                self.missions[-1]['result'] = 'won'
                evs.append(self.note('Mission won: %s' % self.missions[-1]['name']))
        elif body.startswith('ScenarioStateService - '):
            m = FOLDER.search(body)
            if m:
                folder = m.group(1).rstrip('\\/')
                w = WORKSHOP.search(folder)
                name = re.split(r'[\\/]', folder)[-1]
                self.missions.append({
                    'name': 'Workshop item %s' % w.group(1) if w else name,
                    'source': 'Workshop' if w else 'game' if 'StreamingAssets' in folder else 'own',
                    'difficulty': self._start[1] if self._start and self._start[0] == name else None,
                    'saved_in': '', 'result': '', 'saves': 0, 'hitches': 0})
                evs.append(self.note('Loading mission: %s' % self.missions[-1]['name']))
            m = re.search(r'memento saved in version: ([\d.]+)', body)
            if m and self.missions:
                self.missions[-1]['saved_in'] = m.group(1)
        elif body.startswith('[App integrity] expected '):
            m = re.match(r'\[App integrity\] expected (\S+) vs (\S+)', body)
            if m:
                self.modded = m.group(1) != m.group(2)
        elif body.startswith('Version: '):
            m = re.match(r'Version: (\S+)', body)
            self.version = m.group(1) if m else ''
        elif body.startswith('Initialize engine version: '):
            self.unity = body.split()[3]
        elif body.startswith('Running app with following DLCs enabled: '):
            self.dlcs = [x.strip() for x in body.split(': ', 1)[1].split(',') if x.strip()]
        elif body.startswith('Active steam user: '):
            self.persona = body[len('Active steam user: '):].rsplit(' - ', 1)[0].strip()      # only so "share" can remove it
        elif 'subscribed workshop items update for ' in body:
            m = re.search(r'update for (\d+) items', body)
            if m:
                self.workshop = int(m.group(1))

    def _music(self, body):
        for uc, ms, *_ in LATE.findall(body):
            if uc not in self.late:
                self.late[uc] = (float(ms), self.phase)
                if self.phase == 'ingame' and self.missions:
                    self.missions[-1]['hitches'] += 1
        m = FREEZE.search(body)
        if m:
            s = float(m.group(1))
            self.freezes.append(s)
            return [self.note('The game stood still for %.1f s' % s, 'info')]
        return []

    # ------------------------------------------------------------------ exceptions (held until their frames end)
    def _flush(self):
        p, self._pend = self._pend, None
        if p is None:
            return []
        rule, m = self.rules.classify(p['body'], 'player')
        if rule is None:
            return []
        evs = self.problem(rule, m, p['body'], p['ts'], p['sec'], 'player')
        g = self.last_group
        if g is not None and p['frames'] and not g.trace:
            g.trace = p['frames'][:40]
        return evs

    def idle(self, idle_s):
        return self._flush() if self._pend is not None and idle_s >= 1 else []

    def finish(self):
        return self._flush()

    # ------------------------------------------------------------------ report
    def hitches(self, phase='ingame'):
        """(count, longest ms) of the pauses the music engine noticed in one phase."""
        ms = [v for v, ph in self.late.values() if ph == phase]
        return len(ms), max(ms or [0])

    def sections(self):
        rows = [[m['name'], m['source'], '' if m['difficulty'] is None else str(m['difficulty']), m['saved_in'],
                 m['result'] or '-', str(m['saves']), str(m['hitches'])] for m in self.missions]
        lines = []
        n, worst = self.hitches()
        if n:
            lines.append('Pauses of 0.1 s or more in missions: %d, the longest %.1f s (from the music engine; saving and mission '
                         'starts cause some).' % (n, worst / 1000.0))
        if self.missions:
            lines.append('The log has no clock of its own: times come from the nearest music or save line, so they can be a minute '
                         'or two short.')
        if self.modded is not None:
            lines.append('Data folder: %s.' % ('changed (saves from this run are marked as modded)' if self.modded else 'original'))
        return [{'id': 'missions', 'title': 'Missions this run',
                 'head': ['mission', 'from', 'difficulty', 'made in', 'result', 'saves', 'pauses'], 'rows': rows, 'lines': lines,
                 'empty': 'No mission was loaded this run'}]

    def cards(self):
        n, worst = self.hitches()
        return {'Game': self.version or '?', 'Data files': {None: '?', True: 'modded', False: 'original'}[self.modded],
                'Missions': len(self.missions), 'Pauses in missions': '%d (longest %.1f s)' % (n, worst / 1000.0) if n else '0',
                'DLC': ', '.join(d for d in self.dlcs if d != 'Base') or '-'}

    def run_extra(self):
        n, worst = self.hitches()
        return {'game_ver': self.version, 'modded': self.modded, 'missions': len(self.missions), 'pauses': n,
                'longest_pause_ms': round(worst)}
