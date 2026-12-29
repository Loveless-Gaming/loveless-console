# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""State of Decay 2 session: So2 Mod Loader's events, saves written, and the crash records the crash reporter leaves.

The game itself writes no text log worth reading. A live session starts when StateOfDecay2-Win64-Shipping.exe starts (the pack
sets session_from_process): its span is the game process (rebase() at the process start, touch() while it runs), never So2's
lines. Phases: Starting -> In game (a save was written; inferred: on 2026-12-15 SaveGame_*.sav was written 30-50 s after each
launch, so it may come before a community is loaded) -> Closed / Crashed.
So2's modloader-events.log is appended by every So2 start and deploy. Its lines never set the span, and in a live run lines
from before the launch are kept out of the feed; the last deploy before the launch is remembered either way.
Live: a new unreal-v0-*.dmp is fed in by the pack as one internal line ("DUMP|..."), which the rules name.
Offline (the console opened with the game closed, or --analyze): the newest Saved\<pid>.CrashContext.json is the record of the
last run when no save was written after it (source 'crash'); its uptime and file time give the run's span and its map the place."""
import json, os, re, time

from loveless_console.core.analyzer import Analyzer, SKIP

TS = re.compile(r'^\[(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)\] ?(.*)$')
KV = re.compile(r'(\w+)=([^;]*)')
UPTIME = re.compile(r'^(\d+):(\d\d):(\d\d)')
MENU_MAPS = ('frontend', 'mainmenu', 'entry')


def _ts_sec(line):
    m = TS.match((line or '').rstrip('\r\n'))
    if not m:
        return None, None
    y, mo, d, h, mi, s = (int(x) for x in m.groups()[:6])
    return time.mktime((y, mo, d, h, mi, s, 0, 0, -1)), m


class SoD2Analyzer(Analyzer):
    PHASES = [('start', 'Starting'), ('ingame', 'In game (a save was written)')]
    MARKERS = []
    CLEAN_EXIT = None
    WALLCLOCK = False

    def reset(self):
        super().reset()
        self.since = getattr(self, 'since', None)       # live: when the game process started
        self.ctx_mtime = getattr(self, 'ctx_mtime', None)   # offline: file time of the crash context read as 'crash'
        self.deploys = []           # [{'start': t, 'end': t, 'profile', 'copied', 'updated', 'removed', 'failures', 'report'}]
        self.last_deploy = None     # the last finished deploy read (also from before this run)
        self.so2_version = ''
        self.dumps = []             # [{'file', 'label', 'family', 'mtime'}]
        self.saves = 0
        self.save_names = []
        self.crash_ctx = None       # offline: {'map', 'uptime_s', 'exception', 'save'}
        self.last_run = getattr(self, 'last_run', None)     # offline: {'launch', 'end', 'saved'} from the pack
        self.offline_end = None     # offline: when the last run ended (core analyze_files dates the run by it)
        self._ctx_buf = []
        self._line_sec = None

    # ------------------------------------------------------------------ time
    def rebase(self, game_start):
        """The game process started at game_start (live): the run spans from there."""
        self.since = game_start
        self.touch(game_start)

    def touch(self, sec):
        """Something happened at sec (the game process is still up, a save, a dump): the session spans it."""
        if sec is None:
            return
        self.first_sec = sec if self.first_sec is None else min(self.first_sec, sec)
        self.last_sec = sec if self.last_sec is None else max(self.last_sec, sec)

    def _floor(self):
        if self.not_before:
            return self.not_before
        return self.since - 300 if self.since else None

    def live(self):
        return bool(self.since or self.not_before)

    def split(self, source, line):
        """So2's stamps stay out of the session span (sec None); on_line reads them from _line_sec."""
        line = (line or '').rstrip('\r\n')
        sec, m = _ts_sec(line)
        self._line_sec = sec
        if m:
            return None, '%s:%s:%s' % m.groups()[3:6], m.group(7)
        return None, '', line

    def merge_key(self, source, line):
        return _ts_sec(line)[0]

    # ------------------------------------------------------------------ lines
    def on_line(self, source, line, body, sec, ts=None):
        if source == 'internal':
            return []
        if source == 'crash':
            if not self.live():
                self._ctx_buf.append(body)
            return (SKIP, [])
        sec = self._line_sec
        floor = self._floor()
        old = bool(floor and sec and sec < floor)
        kv = dict((k, v.strip()) for k, v in KV.findall(body))
        evs = []
        if body.startswith('So2ModLoader started'):
            self.so2_version = kv.get('Version', '')
        elif body.startswith('Deploy started'):
            self.deploys.append({'start': sec, 'end': None, 'profile': kv.get('Profile'), 'old': old})
        elif body.startswith('Deploy finished'):
            d = self.deploys[-1] if self.deploys and self.deploys[-1]['end'] is None else {'start': None, 'old': old}
            if d not in self.deploys:
                self.deploys.append(d)
            d.update({'end': sec, 'profile': kv.get('Profile'), 'copied': _int(kv.get('Copied')), 'updated': _int(kv.get('Updated')),
                      'removed': _int(kv.get('RemovedStale')), 'failures': _int(kv.get('Failures')),
                      'report': os.path.basename(kv.get('Report') or '')})
            self.last_deploy = d
            if not old:
                evs.append(self.note('So2 deployed profile %s: %s copied, %s updated, %s removed, %s failure(s)' % (
                    d['profile'], d['copied'], d['updated'], d['removed'], d['failures']),
                    'info' if not d['failures'] else 'error'))
        if old:
            return (SKIP, [])
        return evs

    def finish(self):
        """Offline: date the last run (pack's last_run: the newest UE4CC-Windows-* folder = its launch, the last save or
        crash file after it = its end) and read the crash context collected from source 'crash' (that run's crash)."""
        if self.live():
            return []
        lr = self.last_run or {}
        if lr.get('launch') and not self._ctx_buf:
            self.touch(lr['launch'])
            self.touch(lr.get('end') or lr['launch'])
            self.offline_end = lr.get('end') or lr['launch']
            if lr.get('saved'):
                e = self.set_phase('ingame', lr['saved'])
                return [e] if e else []
            return []
        if not self._ctx_buf:
            return []
        try:
            data = (json.loads('\n'.join(self._ctx_buf)) or {}).get('data') or {}
        except ValueError:
            return []
        finally:
            self._ctx_buf = []
        m = UPTIME.match(data.get('game_uptime') or '')
        up = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) if m else None
        exc = ((data.get('body') or {}).get('trace') or {}).get('exception') or {}
        self.crash_ctx = {'map': data.get('game_map') or '', 'uptime_s': up, 'exception': exc.get('description') or '',
                          'save': (data.get('game_savegame_path') or '').replace('\\', '/').rsplit('/', 1)[-1]}
        evs = []
        if self.ctx_mtime:
            self.touch(self.ctx_mtime - (up or 0))
            self.touch(self.ctx_mtime)
            self.offline_end = self.ctx_mtime
            mp = self.crash_ctx['map'].lower()
            if mp and not any(x in mp for x in MENU_MAPS):
                e = self.set_phase('ingame', self.ctx_mtime - 1)
                if e:
                    evs.append(e)
        evs.append(self.note('Crash report: %s on map %s after %s' % (self.crash_ctx['exception'] or 'crash', self.crash_ctx['map'] or '?',
                                                                    data.get('game_uptime', '?').split('.')[0]), 'error'))
        return evs

    def verdict(self, process_running=None, exit_code=None, dumps=0):
        v = super().verdict(process_running, exit_code, dumps)
        if v[0] == 'unknown' and not self.live() and self.offline_end:
            return 'unknown', ('No crash dump or crash report from the last run (%s). State of Decay 2 writes no log that '
                               'could confirm a normal close.' % time.strftime('%m-%d %H:%M', time.localtime(self.offline_end)))
        return v

    def dump_seen(self, path, info, label):
        """The pack saw a new crash dump: -> events (a fatal problem named by the rules)."""
        self.dumps.append({'file': os.path.basename(path), 'label': label, 'family': info.get('family'),
                           'mtime': info.get('mtime')})
        where = '%s %s+0x%x' % (info.get('code_name', '?'), info.get('module') or '?', info.get('offset') or 0)
        if info.get('av_kind'):
            where += ' %s 0x%x' % (info['av_kind'], info.get('av_addr') or 0)
        sec = info.get('mtime') or time.time()
        self.touch(sec)
        ts = time.strftime('%H:%M:%S', time.localtime(sec))
        body = 'DUMP|%s|%s' % (where, os.path.basename(path))
        rule, m = self.rules.classify(body, 'internal')
        if rule is None:
            return []
        return self.problem(rule, m, body, ts, sec, 'internal')

    def on_save(self, ev):
        name = ev.get('save') or ''
        self.touch(time.time())
        self.saves += 1
        if name not in self.save_names:
            self.save_names.append(name)
        evs = [self.note('Save written: %s' % name)]
        if re.search(r'SaveGame_', name, re.I):
            e = self.set_phase('ingame', time.time())
            if e:
                evs.append(e)
        return evs

    # ------------------------------------------------------------------ report
    def deploy_before_launch(self):
        """The last So2 deploy that finished, and how many seconds before this run's launch it ended (live runs only)."""
        d = self.last_deploy
        if not d or not d.get('end'):
            return None, None
        launch = self.since or ((self.not_before + 300) if self.not_before else None)
        return d, (launch - d['end']) if launch else None

    def sections(self):
        rows = [[time.strftime('%m-%d %H:%M:%S', time.localtime(d['end'])) if d.get('end') else '?', d.get('profile') or '?',
                 d.get('copied'), d.get('updated'), d.get('removed'), d.get('failures')] for d in self.deploys[-10:]]
        drows = [[d['file'], d['label']] for d in self.dumps]
        return [{'id': 'deploys', 'title': 'So2 deploys', 'head': ['finished', 'profile', 'copied', 'updated', 'removed', 'failures'],
                 'rows': rows, 'lines': ['So2ModLoader %s' % self.so2_version] if self.so2_version else [],
                 'empty': 'No So2 deploy in the events log'},
                {'id': 'crashdumps', 'title': 'Crash dumps this run', 'head': ['file', 'crash'], 'rows': drows, 'lines': [],
                 'empty': 'No crash dump this run'}]

    def cards(self):
        d = self.last_deploy
        return {'So2 deploy': time.strftime('%m-%d %H:%M', time.localtime(d['end'])) if d and d.get('end') else '-',
                'Saves': self.saves, 'Crash dumps': len(self.dumps)}


def _int(s):
    try:
        return int(s)
    except (TypeError, ValueError):
        return None
