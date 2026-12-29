# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""One play session is one row in the run history: restarts, launchers and a process list that comes back empty.
Built from three real cases (a game that restarted itself 4 s after launch, a launcher that hands over to the game, and a
27-minute-old game Windows' process list missed for one look under heavy load)."""
import os, shutil, sys, time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from loveless_console.core import monitor as monitor_mod, sysinfo
from loveless_console.core.history import History
from loveless_console.core.monitor import Monitor
from test_core import setup

OPTS = {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True, 'no_archive': True}
START = '[10:00:00] Game start v1.2.3.4\n'
PLAYED = START + '[10:00:10] Main menu\n[10:00:30] Save loaded\n'
QUIT = '[10:30:00] Shutdown complete\n'


class World:
    """Made-up processes and a clock the test moves by hand."""

    def __init__(self, monkeypatch):
        self.now = time.time()
        self.procs = {}                    # pid -> dict(name, start, code or None while alive)
        self.hidden = False                # the process list comes back empty although the game runs
        world = self

        class Handle:
            def __init__(self, pid):
                self.pid = pid

            def start_time(self):
                return world.procs[self.pid]['start']

            def exit_code(self):
                return world.procs[self.pid]['code']

            def alive(self):
                return world.procs[self.pid]['code'] is None

            def close(self):
                pass

        def find(names, cmdline_match=None):
            for n in names:
                for pid, p in self.procs.items():
                    if p['name'] == n and p['code'] is None and not self.hidden:
                        return {'pid': pid, 'name': n, 'mem_mb': 100, 'responding': True}
            return None
        monkeypatch.setattr(monitor_mod, 'IS_WIN', True)
        monkeypatch.setattr(sysinfo, 'ProcHandle', Handle)
        monkeypatch.setattr(sysinfo, 'find_process', find)
        monkeypatch.setattr(monitor_mod.time, 'time', lambda: self.now)
        monkeypatch.setattr(monitor_mod.time, 'sleep', self.sleep)
        self.during_sleep = None

    def sleep(self, s):
        self.now += s
        if self.during_sleep and s >= 2:   # the background poller keeps running while the post-mortem waits for a dump
            fn, self.during_sleep = self.during_sleep, None
            fn()

    def run(self, pid, name='DemoGame.exe'):
        self.procs[pid] = {'name': name, 'start': self.now, 'code': None}

    def end(self, pid, code=0):
        self.procs[pid]['code'] = code


@pytest.fixture
def demo(monkeypatch):
    root, pack = setup()
    log = os.path.join(root, 'user', 'game.log')
    w = World(monkeypatch)

    def write(text, mode='w'):
        with open(log, mode) as f:
            f.write(text)
        os.utime(log, (w.now, w.now))
    write('')
    yield w, Monitor(pack, dict(OPTS)), write, pack
    shutil.rmtree(root, ignore_errors=True)


def step(w, mon, s=1.0):
    w.now += s
    mon.poll_process()
    mon.tick()


def rows(mon):
    return [(r['verdict'], r['reason']) for r in mon.history.runs()]


def test_game_that_restarts_itself_is_one_run(demo):
    w, mon, write, _ = demo
    w.run(1); write(START); step(w, mon)
    assert mon.state == 'running'
    w.now += 3
    w.end(1); step(w, mon)                              # gone for a moment, then back as a new process with a new log
    assert mon.state == 'running' and rows(mon) == []
    w.run(2); write(PLAYED); step(w, mon); step(w, mon)
    w.now += 1800
    write(QUIT, 'a'); step(w, mon); w.end(2); step(w, mon)
    assert rows(mon) == [('clean', 'the game closed')]
    r = mon.history.runs()[0]
    assert r['exit_code'] == 0 and r['duration'] > 1700 and r.get('blessed')


def test_launcher_and_game_are_one_run(demo):
    w, mon, write, pack = demo
    pack.process_names = ['DemoGame.exe', 'DemoLauncher.exe']
    w.run(1, 'DemoLauncher.exe'); write(START); step(w, mon)
    w.now += 45                                          # a slow launcher that stays open beside the game
    w.run(2); step(w, mon)
    write(PLAYED); step(w, mon)
    w.now += 1800
    write(QUIT, 'a'); step(w, mon); w.end(2, 0); step(w, mon)
    assert rows(mon) == [('clean', 'the game closed')]
    for _ in range(5):                                   # the launcher is still open: that is not another run
        step(w, mon)
    w.end(1); step(w, mon); step(w, mon)
    assert len(rows(mon)) == 1


def test_game_missing_from_the_process_list_once_is_still_running(demo):
    w, mon, write, _ = demo
    w.run(1); write(PLAYED); step(w, mon)
    w.now += 1600
    w.hidden = True; step(w, mon)
    assert mon.state == 'running' and mon.proc and rows(mon) == []
    w.hidden = False; step(w, mon)
    write(QUIT, 'a'); step(w, mon); w.end(1); step(w, mon); step(w, mon)
    assert rows(mon) == [('clean', 'the game closed')]


def test_a_new_launch_during_the_post_mortem_does_not_mark_the_old_run_running(demo):
    w, mon, write, _ = demo
    w.run(1); write(PLAYED); step(w, mon)
    w.now += 1800
    write(QUIT, 'a'); step(w, mon); w.end(1)

    def relaunch():
        w.run(2); write(START); mon.poll_process()
    w.during_sleep = relaunch
    step(w, mon)
    assert rows(mon)[0][0] == 'clean' and mon.history.runs()[0]['duration'] > 1700
    write(PLAYED); step(w, mon); step(w, mon)            # the second launch is its own run and ends with its own process
    assert mon.state == 'running'
    w.now += 900
    write(QUIT, 'a'); step(w, mon)
    assert mon.state == 'running'                        # the process is still closing
    w.end(2); step(w, mon)
    assert [v for v, _ in rows(mon)] == ['clean', 'clean']


def test_a_quick_relaunch_between_two_looks_is_a_new_run(demo):
    w, mon, write, _ = demo
    w.run(1); write(PLAYED); step(w, mon)
    w.now += 1800
    write(QUIT, 'a'); step(w, mon)
    w.end(1); w.run(2); write(START)                     # no look at the process list saw the gap
    step(w, mon); step(w, mon)
    assert [v for v, _ in rows(mon)] == ['clean'] and mon.state == 'running'
    assert mon.history.runs()[0]['exit_code'] == 0
    assert mon.an.lines == 1                             # the new run did not inherit the old one's lines


def test_a_crash_right_after_launch_is_not_a_handover(demo):
    w, mon, write, _ = demo
    w.run(1); write(START); step(w, mon)
    w.end(1, 0xC0000005); step(w, mon)
    assert [v for v, _ in rows(mon)] == ['crash']


def test_closing_right_after_launch_still_ends_the_run(demo):
    w, mon, write, _ = demo
    w.run(1); write(START); step(w, mon)
    w.end(1)
    for _ in range(12):
        step(w, mon)
    assert [reason for _, reason in rows(mon)] == ['the game closed'] and rows(mon)[0][0] != 'running'


def test_a_few_seconds_long_run_on_an_old_log_is_never_the_known_good_setup(demo):
    """The old log says "in game, closed normally"; the process lived 5 seconds. Blessing it would hide a broken setup."""
    w, mon, write, _ = demo
    write(PLAYED + QUIT); w.now += 1
    w.run(1); w.now += 1
    write(PLAYED + QUIT); step(w, mon)
    w.now += 3
    w.end(1)
    for _ in range(12):
        step(w, mon)
    r = mon.history.runs()[-1]
    assert not r.get('blessed') and 'older' in r['not_blessed'] and mon.baseline.last_good() is None


def test_old_rows_stuck_on_running_read_as_what_the_log_said(tmp_path):
    h = History(str(tmp_path / 'history.json'))
    h.add({'start': '2026-12-13 09:06:42', 'verdict': 'running', 'cause': 'The game is still running.', 'phases': ['ingame', 'closed']})
    h.add({'start': '2026-12-13 08:41:58', 'verdict': 'running', 'cause': 'The game is still running.', 'phases': ['start']})
    before = open(h.path, encoding='utf-8').read()
    assert [r['verdict'] for r in h.runs()] == ['clean', 'unknown'] and 'running' not in '\n'.join(h.lines())
    assert open(h.path, encoding='utf-8').read() == before                       # the file keeps what was recorded
    h.add({'start': '2026-12-26 10:00:00', 'verdict': 'clean'})
    assert '"running"' in open(h.path, encoding='utf-8').read()


def test_a_store_start_the_player_confirms_late_is_one_run(demo):
    """KCD2, 2026-12-26: the exe quits after 9 s, Steam asks about the arguments, the game comes 14 s later."""
    w, mon, write, pack = demo
    pack.handed_over = lambda an, code: code == 0
    w.run(1); write(START + QUIT); step(w, mon)
    w.now += 8
    w.end(1)
    for _ in range(40):
        step(w, mon)
    assert mon.state == 'running' and rows(mon) == []
    w.run(2); write(PLAYED); step(w, mon); step(w, mon)
    assert not mon.an.reached('closed'), 'the first process said it closed; that is not this run'
    w.now += 1800
    write(QUIT, 'a'); step(w, mon); w.end(2); step(w, mon)
    assert rows(mon) == [('clean', 'the game closed')] and mon.history.runs()[0]['duration'] > 1700


def test_a_store_start_the_player_cancels_ends_the_run(demo):
    w, mon, write, pack = demo
    pack.handed_over = lambda an, code: code == 0
    w.run(1); write(START); step(w, mon)
    w.end(1)
    for _ in range(int(mon.STORE_WAIT_S) + 10):
        step(w, mon)
    assert mon.state != 'running' and len(rows(mon)) == 1


def test_a_store_start_that_crashes_is_reported_at_once(demo):
    w, mon, write, pack = demo
    pack.handed_over = lambda an, code: code == 0
    w.run(1); write(START); step(w, mon)
    w.end(1, 0xC0000005); step(w, mon)
    assert [v for v, _ in rows(mon)] == ['crash']
