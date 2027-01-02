# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run history: one line per play session."""
from .util import load_json, load_json_kept, save_json, fmt_dur


class History:
    def __init__(self, path, keep=500):
        self.path = path
        self.keep = keep

    def runs(self):
        """As shown: each row read with today's rules (ended, regrade) and one run recorded twice shown once. The file
        itself is left as it is."""
        out = []
        for r in load_json(self.path, []) or []:
            r = regrade(ended(r))
            if out and same_run(out[-1], r):
                out[-1] = r                          # the later row is the finished one
            else:
                out.append(r)
        return out

    def add(self, run):
        runs = load_json_kept(self.path, []) or []       # as recorded, not as shown; a failed read raises
        runs.append(run)
        save_json(self.path, runs[-self.keep:])

    def lines(self, n=15):
        """Newest first. A crash the pack knows is harmless (it comes after the save, on the way out) shows as
        crash(ok); a run that became the known-good setup is marked with a '+'."""
        out = []
        runs = self.runs()[-n:]
        for r in reversed(runs):
            label = verdict_label(r).lower() if r.get('verdict') else '?'
            cause = r.get('cause') or ''
            if r.get('harmless_crash'):
                cause = 'harmless: %s' % r['harmless_crash']
            elif r.get('not_blessed'):
                cause = '%s [not used as known-good: %s]' % (cause, r['not_blessed'])
            out.append('%s %s %-9s %-9s reached %-16s load %-8s errors %-4s new %-3s %s' % (
                (r.get('start') or '?')[:16], '+' if r.get('blessed') else ' ', label, fmt_dur(r.get('duration')),
                (r.get('phase_label') or '?')[:16], fmt_dur(r.get('load_s')), r.get('errors', 0), r.get('new', 0),
                cause[:90]))
        if any(r.get('blessed') for r in runs):
            out.append('(+ = became the known-good setup that "changes since last good" compares against)')
        return out


def ended(run):
    """A row in the history is a run that is over. Before 2.0 one could be stored as "running" (the game had been started
    again by the time the row was written): show what its log said instead. The file itself is left as it is."""
    if run.get('verdict') != 'running':
        return run
    clean = 'closed' in (run.get('phases') or []) or run.get('exit_code') == 0
    return dict(run, verdict='clean' if clean else 'unknown',
                cause='Closed normally.' if clean else 'How this run ended was not recorded.')


def regrade(run):
    """A row written before the core knew that exit code -1 (0xFFFFFFFF) after a logged clean shutdown is a normal quit
    (Sons of the Forest ends every run that way): with the log's close, no dump and that code, it reads clean now."""
    code = run.get('exit_code')
    if run.get('verdict') != 'crash' or code is None or (code & 0xFFFFFFFF) != 0xFFFFFFFF or run.get('dumps') \
            or 'closed' not in (run.get('phases') or []) or run.get('hang') or run.get('fatal'):
        return run
    return dict(run, verdict='clean', regraded=True,
                cause='Closed normally. The exit code was -1 (0xFFFFFFFF) after a normal shutdown in the log: not a crash.')


def same_run(a, b):
    """Two rows that are one run written twice: the same length and time in game to the millisecond, and the second row
    starts while the first run was still going (Going Medieval 2026-12-20: 18:09:36 and 18:16:58, both 2093.383 s)."""
    import datetime
    da, db = a.get('duration'), b.get('duration')
    if da is None or db is None or da <= 0 or round(da, 3) != round(db, 3) \
            or round(a.get('ingame_s') or 0, 3) != round(b.get('ingame_s') or 0, 3):
        return False
    try:
        t = [datetime.datetime.strptime(str(x.get('start')), '%Y-%m-%d %H:%M:%S') for x in (a, b)]
    except ValueError:
        return False
    return 0 <= (t[1] - t[0]).total_seconds() < da


def verdict_label(run):
    """What a run's result is called on screen: a hang has verdict "crash" (it failed) but is shown as HANG; a crash the
    pack knows is harmless (on the way out, after the save) is CRASH(OK). The verdict itself is not changed."""
    if run.get('hang'):
        return 'HANG'
    if run.get('verdict') == 'crash' and run.get('harmless_crash'):
        return 'CRASH(OK)'
    return (run.get('verdict') or 'unknown').upper()


def is_good_run(run, min_ingame_s=600):
    """Good = reached the game and closed cleanly, or played 10+ minutes without a crash."""
    if (run.get('verdict') == 'crash' and not run.get('harmless_crash')) or run.get('hang'):
        return False
    if 'ingame' in (run.get('phases') or []):
        return run.get('verdict') == 'clean' or bool(run.get('harmless_crash')) or (run.get('ingame_s') or 0) > min_ingame_s
    return False


def cause_text(run):
    """The run's cause, with the pack's reason when the crash is a known harmless one."""
    cause = run.get('cause') or ''
    if verdict_label(run) == 'CRASH(OK)':
        cause = '%s Harmless: %s.' % (cause, run['harmless_crash'].rstrip('.'))
    return cause.strip()
