# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end checks of the core with the demo pack. Run: python -m pytest tests (or python tests/test_core.py)."""
import os, re, sys, io, json, time, shutil, tempfile, zipfile, contextlib
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from loveless_console.core.config import Ctx
from loveless_console.core import monitor as monitor_mod, util as util_mod
from loveless_console.core.monitor import Monitor, postmortem_text, one_crash_dumps, events_since
from loveless_console.core.history import is_good_run
from loveless_console.core import ui as uimod, keymap
from loveless_console.core.scrub import Scrubber
import demo_pack

LOG = """[10:00:00] Game start v1.2.3.4
[10:00:01] Loading mods
[10:00:02] Loaded asset rock
[10:00:03] LUA ERROR in mods/CoolTrucks/main.lua: attempt to index nil value 'x' (player C:\\Users\\player\\Documents)
[10:00:04] Missing texture trees/oak_12.dds
[10:00:05] Missing texture trees/oak_13.dds
[10:00:10] Main menu
[10:00:30] Save loaded
[10:05:00] FATAL: out of memory in mods/BigMap
"""


def setup():
    root = tempfile.mkdtemp(prefix='lmc-test-')
    os.makedirs(os.path.join(root, 'user', 'saves'))
    os.makedirs(os.path.join(root, 'mods'))
    open(os.path.join(root, 'mods', 'CoolTrucks.zip'), 'w').write('x')
    open(os.path.join(root, 'user', 'game.log'), 'w').write(LOG)
    os.environ['DEMO_ROOT'] = root
    ctx = Ctx(demo_pack.Pack, os.path.join(root, 'data'))
    pack = demo_pack.Pack(ctx)
    pack.detect()
    return root, pack


def test_analyze_files():
    root, pack = setup()
    mon = Monitor(pack, {'no_gpu': True, 'no_saves': True, 'no_archive': True, 'no_events': True})
    pm = mon.analyze_files()
    r = pm['run']
    assert r['verdict'] == 'crash', r
    assert 'out of memory' in r['cause']
    assert r['phase_label'] == 'In game'
    assert r['load_s'] == 30
    titles = [g['title'] for g in pm['analysis']['groups']]
    assert 'Script error in CoolTrucks' in titles
    assert sum(1 for t in titles if t == 'Missing texture') == 1      # collapsed into one group
    assert r['top_mods'] == ['CoolTrucks']
    txt = '\n'.join(postmortem_text(pack, pm))
    assert 'POST-MORTEM' in txt and 'Reading of the evidence' in txt
    shutil.rmtree(root)


def test_live_session_and_share():
    root, pack = setup()
    log = os.path.join(root, 'user', 'game.log')
    open(log, 'w').write('')
    mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True})
    events = []
    mon.listeners.append(lambda k, p: events.append(k))
    mon.started = time.time() - 5
    monitor_mod.IS_WIN = False      # the path without process info (a fresh log counts as a running game), on any OS
    try:
        _live_session_and_share(root, log, mon, events)
    finally:
        monitor_mod.IS_WIN = util_mod.IS_WIN
        shutil.rmtree(root)


def _live_session_and_share(root, log, mon, events):
    assert mon.attach_existing() == 'running'
    with open(log, 'a') as fh:
        fh.write(LOG.replace('FATAL: out of memory in mods/BigMap\n', 'Shutdown complete\n'))
    out = mon.tick()
    assert any(evs for _, _, evs in out)
    save = os.path.join(root, 'user', 'saves', 'slot1.sav')
    open(save, 'wb').write(b'x' * 1000)
    os.utime(save, (time.time() - 10, time.time() - 10))
    mon.saves.poll(settle_s=3)
    # pretend the log went quiet for a while
    for f in mon.tail.files.values():
        f.last_growth = time.time() - 10
    mon._check_end()
    pm = mon.postmortem
    assert pm is not None, 'session should end on a clean shutdown line'
    assert pm['run']['verdict'] == 'clean', pm['run']
    assert os.path.isfile(os.path.join(pm['run']['session_dir'], 'report.html'))
    assert 'postmortem' in events
    # share bundle is scrubbed
    z = uimod.make_share_bundle(mon, pm, logs={'game': log})
    with zipfile.ZipFile(z) as zz:
        blob = ''.join(zz.read(n).decode('utf-8') for n in zz.namelist())
    assert 'CoolTrucks' in blob and not re.search(r'Users\\+player', blob), 'user name leaked into the share bundle'
    assert 'v1.2.3.4' in blob, 'version numbers must survive scrubbing'


def test_old_lines_in_an_appended_log_do_not_stretch_the_run():
    """2026-12-04: a Kenshi mod's appended log still held the previous run's lines, and a 13-minute run was recorded as
    1h 53m. Lines stamped before the run's floor are still read, but do not count towards its length; and a live run is
    never longer than the clock says."""
    root, pack = setup()
    try:
        midnight = time.mktime(time.strptime('2026-12-04', '%Y-%m-%d'))
        base = type(pack.analyzer())

        class EpochClock(base):                         # like Kenshi or FS25: lines stamped in epoch seconds
            def split(self, source, line):
                sec, ts, body = base.split(self, source, line)
                return (midnight + sec if sec is not None else None), ts, body

        old = ['[08:30:00] LUA ERROR in mods/Old/main.lua: left over from the run before\n'] + LOG.splitlines(True)
        an = EpochClock(pack.ruleset())
        an.not_before = midnight + 10 * 3600             # the game process started at 10:00:00
        for l in old:
            an.feed(l, 'game')
        assert an.first_sec == midnight + 10 * 3600 and an.elapsed() == 300
        assert any('mods/Old/' in str(g.to_dict()) for g in an.groups.values())      # the old line is still read for problems
        demo = pack.analyzer()                          # a clock that is not epoch seconds is left alone
        demo.not_before = midnight + 10 * 3600
        for l in old:
            demo.feed(l, 'game')
        assert demo.first_sec == 8.5 * 3600
        mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True})
        an.not_before = None
        an2 = pack.analyzer()
        for l in ['[01:00:00] Game start v1\n', '[03:00:00] Main menu\n']:
            an2.feed(l, 'game')
        assert an2.elapsed() == 7200
        run, _ = mon.build_run(an2, time.time() - 30, [], 'clean', 'Closed normally.', wall_t0=time.time() - 30)
        assert 29 <= run['duration'] <= 32, run['duration']       # clamped to the clock
        run, _ = mon.build_run(an2, time.time() - 30, [], 'clean', 'Closed normally.')
        assert run['duration'] == 7200                             # offline analysis: no clock to compare with
    finally:
        shutil.rmtree(root)


def test_monitor_arms_the_time_floor_from_the_real_process_start():
    """The floor and the length clamp come from Windows' start time of the game process, whichever comes first: the
    process being found or the session starting."""
    if not util_mod.IS_WIN:
        pytest.skip('Windows only')
    import subprocess
    from loveless_console.core import sysinfo
    root, pack = setup()
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(20)'])
    real_find = sysinfo.find_process
    try:
        t_spawn = time.time()
        sysinfo.find_process = lambda names, cm=None: {'pid': child.pid, 'name': 'game.exe', 'mem_mb': 10, 'responding': True}
        for order in ('process first', 'session first'):
            mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_archive': True})
            if order == 'process first':
                mon.poll_process()
                mon.begin_session()
            else:
                mon.begin_session()
                assert mon.run_t0() is None                      # nothing known yet: old behaviour
                mon.poll_process()
            t0 = mon.run_t0()
            assert t0 is not None and abs(t0 - t_spawn) < 5, (order, t0, t_spawn)
            assert mon.an.not_before == t0 - mon.FLOOR_SLACK_S, order
            if mon.proc_handle:
                mon.proc_handle.close()
        # a new session after that game exited does not inherit its start time
        mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_archive': True})
        sysinfo.find_process = lambda names, cm=None: None
        mon.begin_session()
        assert mon.run_t0() is None and mon.an.not_before is None
    finally:
        sysinfo.find_process = real_find
        child.kill()
        child.wait()
        shutil.rmtree(root)


def test_history_marks_harmless_crashes_and_known_good_runs():
    from loveless_console.core.history import History
    root = tempfile.mkdtemp(prefix='lmc-hist-')
    try:
        h = History(os.path.join(root, 'history.json'))
        base = {'phase_label': 'Closed', 'duration': 600, 'load_s': 30, 'errors': 0, 'new': 0}
        h.add(dict(base, start='2026-12-04 19:36:36', verdict='crash', cause='Dump: exit crash.',
                   harmless_crash='the known exit crash after a normal shutdown', blessed=True))
        h.add(dict(base, start='2026-12-04 20:10:59', verdict='crash', cause='The game crashed (while: In game)'))
        h.add(dict(base, start='2026-12-05 08:00:00', verdict='clean', cause='Closed normally.', not_blessed='a limit was hit'))
        lines = h.lines()
        assert lines[0].startswith('2026-12-05 08:00   clean') and 'not used as known-good: a limit was hit' in lines[0]
        assert lines[1].startswith('2026-12-04 20:10   crash ')
        assert lines[2].startswith('2026-12-04 19:36 + crash(ok)') and 'harmless: the known exit crash' in lines[2]
        assert lines[-1].startswith('(+ = became the known-good setup')
    finally:
        shutil.rmtree(root)


def test_ui_screens_render():
    root, pack = setup()
    mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_saves': True})
    mon.analyze_files()
    ui = uimod.ConsoleUI(mon, {'nocolor': True})
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        for action in ('help', 'summary', 'timeline', 'recent', 'recent_new', 'by_mod', 'changes', 'bless', 'changes',
                       'history', 'dumps', 'hardware', 'info', 'toggle_view', 'summary', 'cycle_level'):
            getattr(ui, 'do_' + action)()
        assert ui.key('P') is True        # pack key dispatches to the pack
        assert ui.key('j') is True        # unavailable key explains itself
    s = buf.getvalue()
    assert 'demo plan: step 1 of 3' in s
    assert 'not available for Demo Game' in s
    assert 'Script error in CoolTrucks' in s
    assert 'Dev view' in s
    shutil.rmtree(root)


def test_keymap_rules():
    try:
        keymap.merge({'s': ('x', 'y')})
        assert False
    except ValueError:
        pass
    try:
        keymap.merge({'pp': ('x', 'y')})
        assert False
    except ValueError:
        pass
    assert keymap.merge({'P': ('plan', 'plan')})['P'] == ('plan', 'plan')


def test_scrubber():
    sc = Scrubber(user='player', pc='GAMEPC', steam_ids=['76561198000000001'])
    t = sc.scrub(r'C:\Users\player\x xray_player.log GAMEPC 76561198000000001 [U:1:39734273] a@b.com 192.168.1.20 v1.25.1.0')
    assert 'player' not in t and 'GAMEPC' not in t and '76561198000000001' not in t and 'a@b.com' not in t
    assert '192.168.1.20' not in t and '1.25.1.0' in t


def test_hang_is_not_called_a_crash():
    """Windows closed the hung game (exit 0xCFFFFFFF, no dump): the verdict says hang and the advice fits a hang."""
    root, pack = setup()
    log = os.path.join(root, 'user', 'game.log')
    open(log, 'w').write(LOG.replace('[10:05:00] FATAL: out of memory in mods/BigMap\n', ''))
    mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True, 'no_archive': True})
    try:
        mon.begin_session()
        mon.tick()
        mon.proc, mon.exit_code, mon.not_responding_since = None, 0xCFFFFFFF, time.time() - 66
        pm = mon.finish_session(reason='the game closed')
        r = pm['run']
        assert r.get('hang') and r['verdict'] == 'crash' and 'stopped responding for 6' in r['cause'], r
        txt = '\n'.join(postmortem_text(pack, pm))
        assert 'Result: HANG' in txt and 'a hang' in txt and 'Enable-CrashDumps.bat once so' not in txt, txt
        assert not is_good_run(r)
    finally:
        shutil.rmtree(root)


def test_one_crash_leaves_one_dump_line():
    root = tempfile.mkdtemp(prefix='lmc-test-')
    try:
        paths = []
        for i, t in enumerate((1000, 1004, 1006, 5000)):
            p = os.path.join(root, '%d.dmp' % i)
            open(p, 'wb').write(b'x')
            os.utime(p, (t, t))
            paths.append(p)
        infos = [{'family': 'other'}, {'family': 'quit'}, {'family': 'quit'}, {'family': 'other'}]
        kept, dropped = one_crash_dumps(paths, infos)
        assert [d['family'] for d in kept] == ['quit', 'other'] and dropped == 2, kept
    finally:
        shutil.rmtree(root)


def test_windows_events_of_this_run_only():
    start = time.mktime((2026, 11, 24, 16, 56, 34, 0, 0, -1))
    evs = [{'time': '2026-11-24T16:44:41.0800000Z', 'title': 'Application hang'},
           {'time': '2026-11-24T17:23:25.1000000Z', 'title': 'Application crash'},
           {'time': '', 'title': 'no date'}]
    assert [e['title'] for e in events_since(evs, start)] == ['Application crash', 'no date']


def test_compiled_program_finds_itself():
    """The compiled program must start itself, not the python.exe it was built with (which is not shipped), and keep its
    data next to itself, not in the folder above."""
    import sys
    from unittest import mock
    from loveless_console.core import config
    from loveless_console.games import fs25, kenshi
    assert config.self_command() == [sys.executable, '-m', 'loveless_console']
    if not util_mod.IS_WIN:
        pytest.skip('Windows only')
    with mock.patch.dict(vars(config), {'__compiled__': mock.Mock(containing_dir='X:\\above')}):
        me = config.self_command()
        here = os.path.dirname(me[0])
        assert config.app_dir() == here and config.default_data_root() == os.path.join(here, 'data')
        assert len(me) == 1 and os.path.isfile(me[0]) and '-m' not in me
        with mock.patch('subprocess.Popen') as run, mock.patch('shutil.which', return_value=None):
            fs25.open_log_window()
            kenshi.Pack.open_side_window(mock.Mock(id='kenshi', side_logs=lambda: []))
        for call, last in zip(run.call_args_list, ('--dev', '--sidelog')):
            assert call.args[0][0] == me[0] and call.args[0][1] == '--game' and call.args[0][-1] == last
            assert call.kwargs['cwd'] == here
        assert run.call_count == 2


def test_hang_dump_of_a_running_process():
    """write_minidump on a small process of our own (Windows only)."""
    if not util_mod.IS_WIN:
        pytest.skip('Windows only')
    import subprocess
    from loveless_console.core import sysinfo
    from loveless_console.core.dumps import Dump
    root = tempfile.mkdtemp(prefix='lmc-test-')
    pr = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
    try:
        p = os.path.join(root, 'dumps', 'hang_python.dmp')
        ok, err = sysinfo.write_minidump(pr.pid, p)
        assert ok, err
        assert os.path.getsize(p) > 1000 and open(p, 'rb').read(4) == b'MDMP'
        Dump(p)                                   # the dump reader takes a dump with no exception in it
    finally:
        pr.kill()
        pr.wait()
        shutil.rmtree(root, ignore_errors=True)


def _ended(exit_code, nr_s, ingame_s=None):
    root, pack = setup()
    log = os.path.join(root, 'user', 'game.log')
    open(log, 'w').write(LOG.replace('[10:05:00] FATAL: out of memory in mods/BigMap\n', ''))
    mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True, 'no_archive': True})
    try:
        mon.begin_session()
        mon.tick()
        mon.proc, mon.exit_code = None, exit_code
        mon.not_responding_since = (time.time() - nr_s) if nr_s else None
        r = mon.finish_session(reason='the game closed')['run']
        if ingame_s:
            r = dict(r, ingame_s=ingame_s)
        return r
    finally:
        shutil.rmtree(root)


def test_hang_closed_by_the_player_and_a_crash_after_a_freeze():
    r = _ended(1, 45, ingame_s=3600)              # frozen, then ended with Task Manager / the X: exit code 1
    assert r.get('hang') and 'closed while hung' in r['cause'] and not is_good_run(r), r
    r = _ended(0xC0000005, 25)                    # froze, then crashed: a crash
    assert r['verdict'] == 'crash' and not r.get('hang'), r
    r = _ended(0, 0)                              # a normal exit is never a hang
    assert r['verdict'] == 'clean' and not r.get('hang'), r


def test_phase_order_late_lines_and_midnight():
    from loveless_console.core.analyzer import Analyzer
    from loveless_console.core.rules import RuleSet
    an = Analyzer(RuleSet([]))
    an.set_phase('loading', 1000)
    an.set_phase('ingame', 1010)
    assert an.set_phase('menu', 1003) is None and an.phase == 'ingame'      # a late line from another log
    an.set_phase('closed', 1005)
    assert an.phase == 'closed' and an.timeline()[-1]['start'] == 1010         # the end still counts, not back in time
    an = Analyzer(RuleSet([]))
    an.set_phase('loading', 86340)                                             # 23:59 on a time-of-day clock
    an.set_phase('ingame', 60)                                                 # 00:01
    assert an.phase == 'ingame'


def test_hang_dump_is_off_by_default_and_written_once_when_on():
    if not util_mod.IS_WIN:
        pytest.skip('Windows only')
    import subprocess
    root, pack = setup()
    pr = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
    try:
        mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True})
        mon.begin_session()
        p = {'pid': pr.pid, 'name': 'python.exe'}
        assert not mon.ctx.settings.get('hang_dump')
        mon._maybe_dump_hang(p, 45)
        assert not mon._hang_dumped
        mon.ctx.settings['hang_dump'] = True
        mon._maybe_dump_hang(p, 10)                       # not long enough yet
        assert not mon._hang_dumped
        mon._maybe_dump_hang(p, 45)
        for _ in range(100):
            if mon.hang_dump:
                break
            time.sleep(0.1)
        assert mon.hang_dump and os.path.isfile(mon.hang_dump) and mon.hang_dump.startswith(mon.session.dir)
        assert open(mon.hang_dump, 'rb').read(4) == b'MDMP'
        mon._maybe_dump_hang(p, 90)                       # one dump per hang
        assert len(os.listdir(os.path.dirname(mon.hang_dump))) == 1
    finally:
        pr.kill()
        pr.wait()
        shutil.rmtree(root, ignore_errors=True)


def test_remembered_toggles_do_not_save_this_runs_paths():
    root, pack = setup()
    try:
        ctx = Ctx(demo_pack.Pack, os.path.join(root, 'data'), {'paths': {'game_dir': 'X:\\only-this-run'}})
        ctx.remember('raw', True)
        saved = json.load(open(ctx.settings_path))
        assert saved['raw'] is True and 'only-this-run' not in json.dumps(saved)
        mon = Monitor(demo_pack.Pack(ctx), {'no_gpu': True, 'no_events': True, 'no_saves': True})
        ui = uimod.ConsoleUI(mon, {'nocolor': True})
        assert ui.raw is True                                      # r is remembered between runs
        with contextlib.redirect_stdout(io.StringIO()):
            ui.do_toggle_raw()
        assert json.load(open(ctx.settings_path))['raw'] is False
    finally:
        shutil.rmtree(root)


def test_video_memory_alert_once_per_step_up():
    from loveless_console.core import vram
    root, pack = setup()
    try:
        mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_saves': True})
        mon.thresholds = vram.Thresholds({}, 10.0)                 # 10 GB: yellow 7.7, red 8.7
        mon.proc = {'pid': 1, 'name': 'game.exe'}

        class S:
            last = None
        mon.sampler = S()
        events = []
        mon.listeners.append(lambda k, p: events.append((k, p)))
        g = 1024 ** 3
        for used in (5, 8, 8.1, 9, 9.2, 6, 9.5):
            S.last = (time.time(), used * g, None)
            mon.check_vram()
        alerts = [p['zone'] for k, p in events if k == 'vram']
        assert alerts == ['yellow', 'red'], alerts                 # no repeats, no alert for coming back down
        buf = io.StringIO()
        ui = uimod.ConsoleUI(mon, {'nocolor': True})
        with contextlib.redirect_stdout(buf):
            ui.on_event('vram', events[-1][1])
        assert 'near the card' in buf.getvalue()
        mon.begin_session()
        assert mon.vram_alerted == 'green'                         # a new run starts over
    finally:
        shutil.rmtree(root)


def test_ledger_skips_runs_that_never_reached_the_game():
    root, pack = setup()
    log = os.path.join(root, 'user', 'game.log')
    try:
        for text, expect in (('[10:00:00] Game start v1.2.3.4\n[10:00:10] Main menu\nShutdown complete\n', 0),
                             (LOG.replace('[10:05:00] FATAL: out of memory in mods/BigMap\n', 'Shutdown complete\n'), 1)):
            open(log, 'w').write(text)
            mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True, 'no_archive': True})

            class S:
                @staticmethod
                def stats():
                    return {'samples': 3, 'proc_peak': 4 * 1024 ** 3, 'total_peak': 5 * 1024 ** 3, 'source': 'test'}
                @staticmethod
                def stop():
                    pass
            mon.sampler = S()
            mon.begin_session()
            mon.tick()
            mon.finish_session(reason='the log says the game closed')
            assert len(mon.ledger.rows()) == expect, (text[:40], mon.ledger.rows())
    finally:
        shutil.rmtree(root)


def test_exit_codes():
    """0-2 are --check's results (the .bat closes on them); every failure must exit 3 so the .bat window stays open."""
    import subprocess
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data = tempfile.mkdtemp(prefix='lmc-exit-')
    try:
        def code(*args):
            r = subprocess.run([sys.executable, '-m', 'loveless_console', '--data-dir', data] + list(args),
                               cwd=here, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
            return r.returncode, r.stderr
        rc, err = code('--game', 'no-such-game')
        assert rc == 3 and 'Unknown or ambiguous game' in err, (rc, err)
        rc, err = code('--game', 'gamma', '--no-such-option')
        assert rc == 3 and 'unrecognized arguments' in err, (rc, err)
        rc, err = code('--no-such-option')           # no --game: the menu meets an empty stdin
        assert rc == 3 and 'Traceback' not in err, (rc, err)
        rc, err = code('--game')                     # option without its value, caught by the first parser
        assert rc == 3, (rc, err)
        rc, err = code('--game', 'gamma', '--path', 'novalue')
        assert rc == 3 and 'KEY=DIR' in err, (rc, err)
        assert code('--version')[0] == 0
    finally:
        shutil.rmtree(data, ignore_errors=True)


def test_run_turns_crashes_into_exit_3():
    from loveless_console import cli
    real = cli.main
    try:
        def boom(argv=None):
            raise RuntimeError('pack exploded')
        cli.main = boom
        with contextlib.redirect_stderr(io.StringIO()) as err:
            assert cli.run([]) == 3
        assert 'pack exploded' in err.getvalue()
        cli.main = lambda argv=None: 2               # --check's "problems" passes through unchanged
        assert cli.run([]) == 2
    finally:
        cli.main = real



def test_live_events_stop_at_this_runs_start():
    """2026-12-05 Hellgate: a run started 17:24:49 listed the previous run's 17:24:13 crash event."""
    start = time.mktime((2026, 12, 5, 17, 24, 49, 0, 0, -1))
    evs = [{'time': '2026-12-05T17:24:13', 'title': 'previous run'}, {'time': '2026-12-05T18:22:27', 'title': 'this run'}]
    assert [e['title'] for e in events_since(evs, start, slack_s=monitor_mod.LIVE_EVENT_SLACK_S)] == ['this run']


def test_harmless_crash_label_and_cause():
    from loveless_console.core.history import verdict_label, cause_text
    run = {'verdict': 'crash', 'cause': 'The game crashed.', 'harmless_crash': 'the known quit crash after the save'}
    assert verdict_label(run) == 'CRASH(OK)' and cause_text(run).endswith('Harmless: the known quit crash after the save.')
    assert verdict_label(dict(run, hang=True)) == 'HANG'
    assert verdict_label({'verdict': 'crash', 'cause': 'x'}) == 'CRASH' and cause_text({'verdict': 'crash', 'cause': 'x'}) == 'x'
    pm = {'run': dict(run, start='2026-12-05 17:24:49', phase_label='Leaving', duration=60), 'analysis': {'timeline': []},
          'dumps': [], 'events': [], 'reading': []}
    assert postmortem_text(type('P', (), {'name': 'Demo'}), pm)[1].startswith(
        'Result: CRASH(OK) - The game crashed. Harmless:')


def test_clean_run_with_new_problems_names_the_mods():
    """2026-12-11 FS25: a clean close with 10 new error kinds, 5 from a mod added that day, read 'Nothing to chase'."""
    pm = {'run': {'verdict': 'clean', 'new': 8, 'changes_since_good': ['added/enabled: FS25_Ford5000', 'added/enabled: FS25_Ford']},
          'analysis': {'by_mod': [['(unattributed)', {'new': 2}], ['FS25_Tanco', {'new': 3}], ['FS25_Ford5000', {'new': 2}],
                                  ['Ford', {'new': 1}], ['QuietMod', {'new': 0}]]}}
    line = monitor_mod.clean_reading(pm)[0]
    assert line.startswith('Closed normally, but 8 problem kind(s) are new'), line
    assert line.index('FS25_Ford5000 (2, changed since the last good run)') < line.index('FS25_Tanco (3)'), line
    assert 'Ford (1)' in line and 'Ford (1, changed' not in line and 'QuietMod' not in line and 'and 2 more kind(s)' in line, line
    pm['run']['new'] = 0
    assert monitor_mod.clean_reading(pm) == ['Closed normally. Nothing to chase.']


def test_vram_line_says_whose_memory():
    from loveless_console.core.vram import Thresholds
    th = Thresholds({}, 10.0)
    other = monitor_mod.vram_line(7.4, 9.61, th)
    assert "game's own peak was 7.4 GB, so about 2.2 GB was other programs" in other, other
    assert 'the game itself used 9.0 GB' in monitor_mod.vram_line(9.0, 9.7, th)


if __name__ == '__main__':
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith('test_') and callable(fn):
            try:
                fn()
                print('ok  ', name)
            except pytest.skip.Exception as e:
                print('skip', name, '(%s)' % e)
            except Exception:
                fails += 1
                import traceback
                print('FAIL', name)
                traceback.print_exc()
    sys.exit(1 if fails else 0)


def test_log_rotated_right_after_launch():
    """tModLoader moves client.log aside a few seconds after it starts: the old log read at launch must not become a run."""
    root, pack = setup()
    log = os.path.join(root, 'user', 'game.log')
    mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True, 'no_archive': True})
    mon.begin_session()
    mon.tick()
    assert mon.an.lines >= 9                       # the previous run's log, read at launch
    open(log, 'w').write('[11:00:00] Game start v1.2.3.5\n')
    mon.tick()
    assert mon.postmortem is None and mon.state == 'running'
    assert mon.an.lines == 1 and mon.history.runs() == []
    # later than 90 s in, a restart without a game process still ends the run
    mon.session_t0 = time.time() - 200
    open(log, 'w').write('x\n')
    mon.tick()
    assert [r['reason'] for r in mon.history.runs()] == ['log restarted'] and mon.state == 'running'
    shutil.rmtree(root)


def test_exit_minus_one_after_a_clean_log_is_not_a_crash():
    """Sons of the Forest returns -1 (0xFFFFFFFF) from every normal quit: with the log's own clean shutdown that is a clean
    run (it was 17 'crashes' in its history); without one it still counts as a crash, and real crash codes always do."""
    from loveless_console.core.analyzer import Analyzer
    pack = demo_pack.Pack(Ctx(demo_pack.Pack, tempfile.mkdtemp(prefix='lmc-ec-')))
    an = pack.analyzer()
    for line in ['[10:00:00] Game start v1.2.3.4', '[10:00:10] Main menu', '[10:20:00] Shutdown complete']:
        an.feed(line, 'game')
    assert an.clean
    v, cause = an.verdict(process_running=False, exit_code=0xFFFFFFFF)
    assert v == 'clean' and 'not a crash' in cause, (v, cause)
    assert an.verdict(process_running=False, exit_code=-1)[0] == 'clean'            # the same code, signed
    assert an.verdict(process_running=False, exit_code=0xC0000005)[0] == 'crash'
    an2 = pack.analyzer()
    for line in ['[10:00:00] Game start v1.2.3.4', '[10:00:10] Main menu']:
        an2.feed(line, 'game')
    assert an2.verdict(process_running=False, exit_code=0xFFFFFFFF)[0] == 'crash'



def test_clean_quit_with_exit_minus_one_becomes_the_known_good_run():
    """End to end through finish_session: the game closed (exit -1) after the log's own clean shutdown, in game: a clean,
    blessed run (Sons of the Forest had 0 blessed runs of 24 before)."""
    root, pack = setup()
    log = os.path.join(root, 'user', 'game.log')
    open(log, 'w').write(LOG.replace('[10:05:00] FATAL: out of memory in mods/BigMap\n', '[10:30:00] Shutdown complete\n'))
    mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True, 'no_archive': True})
    old, real_sleep = monitor_mod.IS_WIN, monitor_mod.time.sleep
    monitor_mod.IS_WIN, monitor_mod.time.sleep = True, (lambda s: None)
    try:
        mon.begin_session()
        mon.tick()
        mon.proc, mon.exit_code = None, 0xFFFFFFFF
        r = mon.finish_session(reason='the game closed')['run']
        assert r['verdict'] == 'clean' and r.get('blessed') and 'not a crash' in r['cause'], r
    finally:
        monitor_mod.IS_WIN, monitor_mod.time.sleep = old, real_sleep
        shutil.rmtree(root)


# ---------------------------------------------------------------- 2026-12-31 audit, P0-2: a finished run is never lost
def _finish_with_a_failure(patch_target, patch_name, boom):
    """The game closed; one step of the post-mortem raises. The run must still get exactly one history row, the monitor
    must go back to waiting, and calling finish again (the monitor retries every tick) must not add a second row."""
    from loveless_console.core import analyzer as analyzer_mod
    root, pack = setup()
    log = os.path.join(root, 'user', 'game.log')
    open(log, 'w').write(LOG.replace('[10:05:00] FATAL: out of memory in mods/BigMap\n', '[10:30:00] Shutdown complete\n'))
    mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True})
    events = []
    mon.listeners.append(lambda k, p: events.append(k))
    target = {'analyzer': analyzer_mod.Analyzer, 'archive': monitor_mod.archive}[patch_target]
    real, real_sleep = getattr(target, patch_name), monitor_mod.time.sleep
    monitor_mod.time.sleep = lambda s: None
    try:
        mon.begin_session()
        mon.tick()
        mon.proc, mon.exit_code = None, 0
        setattr(target, patch_name, boom)
        try:
            pm = mon.finish_session(reason='the game closed')
            again = mon.finish_session(reason='the game closed')
            mon._check_end()
        finally:
            setattr(target, patch_name, real)
        rows = mon.history.runs()
        assert len(rows) == 1, rows
        assert mon.state == 'waiting'
        assert pm is not None and again is pm
        assert 'POST-MORTEM' in '\n'.join(postmortem_text(pack, pm))       # the fallback still renders
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            uimod.ConsoleUI(mon, {'nocolor': True}).show_postmortem(pm)
        assert 'error' in events
        return rows[0]
    finally:
        monitor_mod.time.sleep = real_sleep
        shutil.rmtree(root, ignore_errors=True)


def test_run_is_recorded_when_the_analysis_fails():
    def boom(self):
        raise RuntimeError('sections broke')
    r = _finish_with_a_failure('analyzer', 'sections', boom)
    assert r['verdict'] == 'unknown' and 'sections broke' in r['cause'], r
    assert not r.get('blessed')


def test_run_is_recorded_when_session_rotation_fails():
    def boom(*a, **k):
        raise PermissionError('the folder is in use')
    r = _finish_with_a_failure('archive', 'rotate', boom)
    assert r['verdict'] == 'clean', r                                  # the post-mortem itself was fine


def test_quit_during_the_wait_after_the_game_closed_warns():
    """The game has exited but the run is still open (the 8 s / 75 s hand-over wait): quitting would lose it, so ask."""
    root, pack = setup()
    mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True, 'no_archive': True})
    try:
        ui = uimod.ConsoleUI(mon, {'nocolor': True})
        mon.state, mon.proc = 'running', None
        asked = []

        class FakeKeys:
            def wait(self, timeout=None):
                asked.append(1)
                return 'n'
        ui.keys = FakeKeys()
        q = next(k for k, (_, a) in ui.keys_map.items() if a == 'quit')
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert ui.key(q) is True          # 'n': keep running
        assert asked and 'Quit anyway' in buf.getvalue()
    finally:
        shutil.rmtree(root, ignore_errors=True)


# ---------------------------------------------------------------- 2026-12-31 audit, whole-Hub P0-1: save backups
def _guard(root, keep=1):
    from loveless_console.core.saves import SaveGuard, SaveSet
    d = os.path.join(root, 'saves')
    os.makedirs(d, exist_ok=True)
    return d, SaveGuard([SaveSet('slots', d, r'\.sav$')], os.path.join(root, 'backups'), keep=keep)


def _write_save(d, data, age_s):
    p = os.path.join(d, 'slot1.sav')
    open(p, 'wb').write(data)
    t = time.time() - age_s
    os.utime(p, (t, t))
    return p


def test_failed_save_copy_is_not_a_backup_and_keeps_the_good_ones():
    from loveless_console.core import saves as saves_mod
    root = tempfile.mkdtemp(prefix='lmc-sv-')
    real = saves_mod.copy
    try:
        d, sg = _guard(root, keep=1)
        _write_save(d, b'a' * 1000, 100)
        first = sg.poll(settle_s=3)
        assert first and first[0]['backup'] and os.path.isfile(os.path.join(first[0]['backup'], 'slot1.sav'))
        good = first[0]['backup']

        def locked(src, dst):               # the folder is made, then the copy fails (save locked, disk full)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            return False
        saves_mod.copy = locked
        _write_save(d, b'b' * 1000, 50)
        ev = sg.poll(settle_s=3)[0]
        assert ev['backup'] is None, ev
        assert ev['warning'] and 'not backed up' in ev['warning'], ev
        assert os.path.isfile(os.path.join(good, 'slot1.sav')), 'rotation deleted the good backup'
        base = os.path.dirname(good)
        assert sorted(os.listdir(base)) == [os.path.basename(good)], os.listdir(base)     # no empty or .part folder left
        # the same save, now readable: it is backed up (an empty folder from before is not taken as a finished backup)
        saves_mod.copy = real
        name, g = next(iter(sg.sets[0].scan().items()))
        dst = sg.backup(sg.sets[0], name, g)
        assert dst and os.path.isfile(os.path.join(dst, 'slot1.sav'))
        assert not os.path.exists(good)                                  # keep=1: the older one goes only now
    finally:
        saves_mod.copy = real
        shutil.rmtree(root, ignore_errors=True)


def test_empty_leftover_backup_folder_is_redone():
    root = tempfile.mkdtemp(prefix='lmc-sv-')
    try:
        d, sg = _guard(root, keep=3)
        _write_save(d, b'a' * 1000, 100)
        name, g = next(iter(sg.sets[0].scan().items()))
        dst = os.path.join(sg.backup_dir, 'slots', name, time.strftime('%Y-%m-%d_%H%M%S', time.localtime(g['mtime'])))
        os.makedirs(dst)                     # what a failed copy left behind before 2.1
        assert sg.backup(sg.sets[0], name, g) == dst
        assert os.path.isfile(os.path.join(dst, 'slot1.sav'))
    finally:
        shutil.rmtree(root, ignore_errors=True)


# ---------------------------------------------------------------- 2026-12-31 audit, console P0-1: per-game LocalDumps
def test_per_game_localdumps_folder_is_searched(monkeypatch):
    from loveless_console.core import paths
    root, pack = setup()
    try:
        own = os.path.join(root, 'own-dumps')
        os.makedirs(own)
        exe = pack.process_names[0]
        open(os.path.join(own, '%s.4242.dmp' % exe), 'wb').write(b'MDMP')
        monkeypatch.setattr(paths, '_localdumps_value',
                            lambda e, name: own if (e or '').lower() == exe.lower() and name == 'DumpFolder' else None)
        assert own in pack.all_dump_dirs()
        mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True, 'no_archive': True})
        assert [os.path.basename(p) for p in mon.new_dumps(time.time() - 60)] == ['%s.4242.dmp' % exe]
        # a folder given twice (a pack that already lists it) is read once
        monkeypatch.setattr(type(pack), 'dump_dirs', lambda self: [own.upper() + os.sep])
        assert len(pack.all_dump_dirs()) == 1
        assert 'own-dumps' in pack.no_dump_hint()                       # the hint names where Windows sends them
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_session_folders_left_without_a_row_are_recorded_once_at_start():
    """2026-12-31 audit P0-2, third part: a console closed mid-run (or a PC that restarted) leaves a session folder with
    logs but no post-mortem and no history row. At the next start each such folder newer than the last row gets one
    "unknown" row, in time order; older ones, finished ones and one still being written are left alone; a second start
    adds nothing; nothing is blessed."""
    root, pack = setup()
    try:
        mon = Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True})
        mon.history.add({'start': '2026-12-01 10:00:00', 'ended': '2026-12-01 10:30:00', 'verdict': 'clean', 'phases': []})
        old = time.time() - 3600

        def folder(name, files, mtime=old):
            d = os.path.join(pack.ctx.sessions_dir, name)
            for rel in files:
                p = os.path.join(d, rel)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                open(p, 'w').write('x')
                os.utime(p, (mtime, mtime))
            return d
        folder('2026-11-30_100000', ['logs/game.log'])                           # before the last row: left alone
        lost = folder('2026-12-02_100000', ['logs/game.log'])                    # lost: recorded
        lost2 = folder('2026-12-02_120000_demo', ['logs/game.log'])              # lost, with a label: recorded
        folder('2026-12-03_100000', ['logs/game.log', 'postmortem.json'])        # finished: it has its row already
        folder('2026-12-04_100000', ['logs/game.log'], mtime=time.time())        # still being written (another window)
        mon.attach_existing()
        rows = mon.history.runs()
        assert [r['start'] for r in rows] == ['2026-12-01 10:00:00', '2026-12-02 10:00:00', '2026-12-02 12:00:00'], rows
        assert all(r['verdict'] == 'unknown' and not r.get('blessed') for r in rows[1:]), rows
        assert rows[1]['session_dir'] == lost and rows[2]['session_dir'] == lost2
        assert 'closed' in rows[1]['cause']
        Monitor(pack, {'no_gpu': True, 'no_events': True, 'no_preflight': True, 'no_saves': True}).attach_existing()
        assert len(mon.history.runs()) == 3                                      # a second start adds nothing
    finally:
        shutil.rmtree(root, ignore_errors=True)
