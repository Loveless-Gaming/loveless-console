# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""State of Decay 2 pack.

Everything here is synthetic (no real dumps, saves or paks in the repo): a fake Saved folder with version-3 paks built byte by
byte, a fake So2-ModLoader folder (profile, deploy manifest, generated integration pak, deploy report with the integration
builder's messages in the wording of a real 2026-11-11 report), So2 events-log lines in the real format, minidumps at the
two known exe offsets, and a crash reporter CrashContext.json shaped like the real one (without its machine and account ids)."""
import csv, hashlib, json, os, shutil, struct, sys, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from loveless_console.core.rules import RuleSet
from loveless_console.core.dumps import Dump
from loveless_console.games.sod2.rules import RULES
from loveless_console.games.sod2.analyzer import SoD2Analyzer
from loveless_console.games.sod2 import paks as K, crashes as C
from synth import minidump

EXE_PATH = 'C:\\Steam\\steamapps\\common\\StateOfDecay2\\StateOfDecay2\\Binaries\\Win64\\StateOfDecay2-Win64-Shipping.exe'


def make_pak(path, entries, version=3, mount='../../../'):
    """A pak with the given {path inside: bytes}. Data first, then the index, then the 44-byte footer."""
    data, index = bytearray(), bytearray()

    def fstr(s):
        b = s.encode('latin-1') + b'\0'
        return struct.pack('<i', len(b)) + b
    index += fstr(mount) + struct.pack('<i', len(entries))
    for name, blob in entries.items():
        off = len(data)
        data += blob
        index += fstr(name) + struct.pack('<qqqi', off, len(blob), len(blob), 0) + hashlib.sha1(blob).digest()
        if version >= 3:
            index += b'\0' + struct.pack('<I', 0)
    foot = struct.pack('<I', 0x5A6F12E1) + struct.pack('<IQQ', version, len(data), len(index)) + hashlib.sha1(bytes(index)).digest()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as fh:
        fh.write(bytes(data) + bytes(index) + foot)
    return path


def _w(path, text=''):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(text)
    return path


def _sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


C_ = 'StateOfDecay2/Content/'


def fake_install(tmp):
    saved = os.path.join(tmp, 'Saved')
    paks = os.path.join(saved, 'Paks')
    game = os.path.join(tmp, 'StateOfDecay2')
    so2 = os.path.join(game, 'So2-ModLoader')
    ml = os.path.join(so2, 'ModLoader')
    meta = {'StateOfDecay2/metadata.json': b'{"name": "x"}'}
    a = make_pak(os.path.join(paks, '010-Weapons_P.pak'), dict(meta, **{C_ + 'Items/AK47.uasset': b'ak-v1', C_ + 'Items/AK47.uexp': b'ak-x1',
                                                                      C_ + 'Items/Same.uasset': b'same'}))
    make_pak(os.path.join(paks, '020-ISSA_P.pak'), dict(meta, **{C_ + 'Items/AK47.uasset': b'ak-v2', C_ + 'Items/AK47.uexp': b'ak-x1',
                                                               C_ + 'Items/Same.uasset': b'same'}))
    make_pak(os.path.join(paks, '020-Other_P.pak'), dict(meta, **{C_ + 'Other/Thing.uasset': b't'}))      # prefix used twice
    make_pak(os.path.join(paks, '030-Weapons_P.pak'), {C_ + 'Items/Gun.uasset': b'g'})                    # same mod again
    make_pak(os.path.join(paks, '040-NewEngine_P.pak'), {C_ + 'X/Y.uasset': b'y'}, version=8)
    make_pak(os.path.join(paks, '050-Hand_P.pak'), {C_ + 'H/H.uasset': b'h'})                             # not deployed by So2
    _w(os.path.join(paks, 'broken_P.pak'), 'not a pak')
    make_pak(os.path.join(paks, 'AAB-Old Vortex Mod', 'sub_P.pak'), {C_ + 'S/S.uasset': b's'})
    _w(os.path.join(paks, 'AAA-Leftover', K.VORTEX_MARK), 'x')
    _w(os.path.join(paks, 'ACX-ItemIDs', 'KCD2 Item List.html'), 'x')
    _w(os.path.join(paks, 'Stray.uasset'), 'x')
    _w(os.path.join(paks, 'vortex.deployment.stateofdecay2-uesortablepak.json'), json.dumps({
        'deploymentTime': 1794420658497, 'files': [{'relPath': '010-Weapons_P.pak'}, {'relPath': '999-Gone_P.pak'}]}))
    _w(os.path.join(saved, 'StateOfDecay2', 'Content', 'Loose', 'L.uasset'), 'x')
    _w(os.path.join(saved, 'StateOfDecay2_off', 'a.uasset'), 'x')
    # So2 Mod Loader
    gen = make_pak(os.path.join(ml, 'generated', 'integration', 'active-safe-steam', K.INTEGRATION), {C_ + 'Integ/I.uasset': b'i'})
    files = [{'kind': 'mod', 'sourceFile': 'So2-ModLoader\\ModLoader\\library\\mods\\%s' % f, 'targetName': f,
              'bytes': os.path.getsize(os.path.join(paks, f)), 'targetSha256': _sha(os.path.join(paks, f))}
             for f in ('010-Weapons_P.pak', '020-ISSA_P.pak', '020-Other_P.pak', '030-Weapons_P.pak', '040-NewEngine_P.pak')]
    files[1]['bytes'] += 1                                                                           # changed since deploy
    files.append({'kind': 'mod', 'sourceFile': 'So2-ModLoader\\ModLoader\\library\\mods\\060-Removed_P.pak',
                  'targetName': '060-Removed_P.pak', 'bytes': 5, 'targetSha256': 'x'})                    # deleted by hand
    files.append({'kind': 'integration', 'sourceFile': 'generated:mod-integration', 'targetName': K.INTEGRATION,
                  'bytes': os.path.getsize(gen), 'targetSha256': _sha(gen)})
    _w(os.path.join(ml, 'deploy', 'active-safe-steam-manifest.json'), json.dumps(
        {'profile': 'active-safe', 'platform': 'Steam', 'deployedAt': '2026-11-11T17:46:02', 'files': files}))
    mods = [{'sourceFile': f['sourceFile'], 'enabled': True, 'loadOrder': i} for i, f in enumerate(files) if f['kind'] == 'mod']
    mods.append({'sourceFile': 'So2-ModLoader\\ModLoader\\library\\mods\\070-New_P.pak', 'enabled': True, 'loadOrder': 70})
    mods.append({'sourceFile': 'So2-ModLoader\\ModLoader\\library\\mods\\078-Toilet_Improved_P.pak', 'enabled': False, 'loadOrder': 78})
    _w(os.path.join(ml, 'profiles', 'active-safe.json'), json.dumps(
        {'name': 'active-safe', 'updatedAt': '2026-11-11T17:45:14', 'policy': {'loadOrderWinner': 'highest-number-wins'}, 'mods': mods}))
    _w(os.path.join(ml, 'settings', 'app-settings.json'), json.dumps({'platform': 'Steam', 'enableModIntegration': True}))
    rep = os.path.join(ml, 'Reports', 'deploy', 'active-safe-steam-20261111-174537')
    os.makedirs(rep)
    with open(os.path.join(rep, 'deploy-manifest.csv'), 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.writer(fh, quoting=csv.QUOTE_ALL)
        w.writerow(['Action', 'SourceFile', 'SourcePath', 'TargetName', 'TargetPath', 'Bytes', 'SourceSha256', 'TargetSha256', 'Status', 'Error'])
        w.writerow(['mod', '', '', '010-Weapons_P.pak', '', 1, '', '', 'already-current', ''])
        w.writerow(['mod', '', '', '020-ISSA_P.pak', '', 1, '', '', 'failed', 'access denied'])
        w.writerow(['integration', 'generated:mod-integration', '', K.INTEGRATION, '', 1, '', '', 'copied',
                    '004-AutoArm_P: spawn_actor skipped because the referenced asset is not in active paks: /Game/TheNeruMods/AutoArm/AutoArmA '
                    '028-OutpostOverhaul_P: new_facility metadata target repaired: /Game/DSFiles/A -> /Game/DSFiles/AV1 '
                    '092-BuildableBedFacilitiesMod_P: new_facility skipped because the facility asset is not in active paks: /game/x'])
    _w(os.path.join(so2, 'Logs', 'modloader-events.log'), '[2026-11-11T14:11:04] So2ModLoader started; Version=0.2.57.0; Profile=active-safe; Mode=gui\n')
    os.makedirs(os.path.join(ml, 'library', 'mods'))
    return {'saved': saved, 'paks': paks, 'so2': so2, 'game': game}


def _ids(F):
    return {f[5]: f for f in F}


def test_pak_reader_reads_version_entries_and_hashes():
    tmp = tempfile.mkdtemp()
    try:
        p = make_pak(os.path.join(tmp, '001-A_P.pak'), {C_ + 'A/B.uasset': b'hello', 'StateOfDecay2/info.txt': b'i'})
        assert K.pak_footer(p)[0] == 3
        ver, mount, entries = K.pak_index(p)
        assert ver == 3 and mount == '../../../'
        assert entries[0] == (C_ + 'A/B.uasset', 5, hashlib.sha1(b'hello').hexdigest())
        assert K.asset_key(mount, entries[0][0]) == 'stateofdecay2/content/a/b'
        assert K.asset_key(mount, 'StateOfDecay2/info.txt') is None and K.asset_key(mount, 'StateOfDecay2/metadata.json') is None
        assert K.pak_footer(_w(os.path.join(tmp, 'x.pak'), 'nope')) is None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_integration_messages_split_per_pak():
    rows = [{'Action': 'mod', 'Status': 'copied'},
            {'Action': 'integration', 'Status': 'copied', 'Error': '004-AutoArm_P: spawn_actor skipped because x /Game/A '
                                                                   '146-Default_Military_Outfits_Integrated_Mod_P: spawn_actor skipped: /Game/B'}]
    st, msgs = K.integration_messages(rows)
    assert st == 'copied' and len(msgs) == 2 and msgs[1].startswith('146-Default_Military')


def test_preflight_finds_the_known_problems():
    tmp = tempfile.mkdtemp()
    try:
        f = fake_install(tmp)
        sc = K.scan(f['paks'], f['saved'], f['so2'], hash_cache={})
        assert sc['so2']['profile'] == 'active-safe' and sc['so2']['key'] == 'active-safe-steam' and sc['so2']['generated']
        F = _ids(K.findings(sc, build='16535856', dumps=[('2026-12-15 12:26', 'base-menu crash (exe+0x469ef1)')]))
        want = {'summary', 'notpak', 'version', 'subpaks', 'leftover', 'loose', 'cooked', 'parked', 'integration_missing',
                'prefix_dup', 'name_dup', 'noprefix', 'deploy_missing', 'deploy_extra', 'deploy_changed', 'profile_pending',
                'profile_off', 'deploy_fail', 'integration_msgs', 'vortex', 'dumps'}
        assert want <= set(F), want - set(F)
        assert 'build' not in F
        assert F['integration_missing'][0] == 'error'
        assert F['version'][4] == ['040-NewEngine_P.pak: version 8']
        assert F['subpaks'][4] == [os.path.join('AAB-Old Vortex Mod', 'sub_P.pak')]
        assert [x.split(':')[0] for x in F['leftover'][4]] == ['ACX-ItemIDs']
        assert F['prefix_dup'][4] == ['020: 020-ISSA_P.pak, 020-Other_P.pak']
        assert F['name_dup'][4] == ['010-Weapons_P.pak, 030-Weapons_P.pak']
        assert F['deploy_missing'][4] == ['060-Removed_P.pak']
        assert set(F['deploy_extra'][4]) == {'050-Hand_P.pak', 'broken_P.pak'}
        assert F['deploy_changed'][4] == ['020-ISSA_P.pak']
        assert 'on, not deployed: 070-new_p.pak' in F['profile_pending'][4]
        assert F['profile_off'][4] == ['078-Toilet_Improved_P.pak']
        m = F['integration_msgs']
        assert m[0] == 'warn' and len(m[4]) == 3 and '2 skipped' in m[1]
        assert 'the 2 of its files' not in F['vortex'][2] and '1 of its files are still there' in F['vortex'][2]
        assert 'build' in _ids(K.findings(sc, build='123'))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_preflight_integration_present_but_stale_and_profile_newer():
    tmp = tempfile.mkdtemp()
    try:
        f = fake_install(tmp)
        make_pak(os.path.join(f['paks'], K.INTEGRATION), {C_ + 'Integ/I.uasset': b'old'})
        prof = os.path.join(f['so2'], 'ModLoader', 'profiles', 'active-safe.json')
        j = json.load(open(prof))
        j['updatedAt'] = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(time.time() + 3600))
        _w(prof, json.dumps(j))
        F = _ids(K.findings(K.scan(f['paks'], f['saved'], f['so2'])))
        assert 'integration_missing' not in F and 'integration_stale' in F and 'integration_old' in F
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_overlaps_name_the_winner_and_skip_identical_and_metadata():
    tmp = tempfile.mkdtemp()
    try:
        f = fake_install(tmp)
        lines, d = K.overlaps(K.scan(f['paks']))
        g = d['groups']
        assert ('010-Weapons_P.pak', '020-ISSA_P.pak') in g
        grp = g[('010-Weapons_P.pak', '020-ISSA_P.pak')]
        assert grp['differ'] == ['stateofdecay2/content/items/ak47'] and grp['same'] == 1
        assert d['total'] == 2 and d['differ'] == 1                       # metadata.json in three paks is not counted
        assert any('winner: 020-ISSA_P.pak' in l for l in lines)
        assert set(d['bad']) == {'040-NewEngine_P.pak', 'broken_P.pak'}   # version 8 and not a pak
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_known_crash_signatures_from_dumps():
    tmp = tempfile.mkdtemp()
    try:
        base = 0x7ff75b320000
        logs = os.path.join(tmp, 'Saved', 'Logs')
        os.makedirs(logs)
        p1 = os.path.join(logs, 'unreal-v0-2026.12.15-12.22.24.dmp')
        open(p1, 'wb').write(minidump(0xC0000005, modbase=base, addr=base + 0x469ef1, modname=EXE_PATH, av=(0, 0x129), modsize=0x4bb1000))
        p2 = os.path.join(logs, 'unreal-v0-2026.11.11-10.00.00.dmp')
        open(p2, 'wb').write(minidump(0xC0000005, modbase=base, addr=base + 0x73a37f, modname=EXE_PATH, av=(0, 0x8), modsize=0x4bb1000))
        _w(os.path.join(tmp, 'Saved', '37248.CrashContext.json'), json.dumps({'data': {
            'game_version': '4.13.2-0+UE4', 'code_version': '741435', 'game_uptime': '00:03:48.972',
            'game_map': '/Game/maps/faustite/faustite_persistent',
            'game_savegame_path': 'C:/Users/player/AppData/Local/StateOfDecay2/Saved//SaveGames/Release/v2/SaveGame_Vanilla_2.sav',
            'body': {'trace': {'exception': {'description': 'Unhandled Exception: EXCEPTION_ACCESS_VIOLATION reading address 0x00000129'}}}}}))
        d1 = Dump(p1, C.FAMILIES, C.NOTES, (C.context_reader,)).info
        assert d1['family'] == 'SOD2-basemenu' and d1['av_addr'] == 0x129 and C.label(d1) == 'base-menu crash (exe+0x469ef1)'
        assert any('faustite_persistent' in l and 'SaveGame_Vanilla_2.sav' in l and '00:03:48' in l for l in d1['detail']), d1['detail']
        assert not any('Users' in l for l in d1['detail'])
        d2 = Dump(p2, C.FAMILIES, C.NOTES).info
        assert d2['family'] == 'SOD2-save'
        d3 = Dump(p2, (), ()).info
        assert d3['family'] == 'other'                                    # without the pack's families: just module+offset
        assert C.launch_time(os.path.basename(p1)) == time.mktime((2026, 12, 15, 12, 22, 24, 0, 0, -1))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_dump_watch_reports_a_dump_once_it_stops_growing():
    tmp = tempfile.mkdtemp()
    try:
        _w(os.path.join(tmp, 'unreal-v0-2026.11.11-10.00.00.dmp'), 'old')
        w = C.DumpWatch(tmp)
        assert w.poll() == []
        p = _w(os.path.join(tmp, 'unreal-v0-2026.12.15-12.22.24.dmp'), 'MDMP...')
        assert w.poll() == []               # first sight: size noted
        assert w.poll() == [p]              # same size: done
        assert w.poll() == []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_events_log_deploys_failures_and_the_launch_floor():
    a = SoD2Analyzer(RuleSet(RULES))
    a.not_before = time.mktime((2026, 11, 11, 15, 0, 0, 0, 0, -1))
    evs = []
    for l in ['[2026-11-11T14:53:23] Deploy started; Profile=active-safe; Platform=Steam; Targets=C:\\x\\Saved\\Paks',
              '[2026-11-11T14:53:54] Deploy finished; Profile=active-safe; Platform=Steam; Copied=156; Updated=1; RemovedStale=156; Failures=0; Report=C:\\x\\active-safe-steam-20261111-145323',
              '[2026-11-11T15:49:48] Deploy started; Profile=active-safe; Platform=Steam; Targets=C:\\x\\Saved\\Paks',
              '[2026-11-11T15:50:14] Deploy finished; Profile=active-safe; Platform=Steam; Copied=1; Updated=0; RemovedStale=0; Failures=2; Report=C:\\x\\active-safe-steam-20261111-154948']:
        evs += a.feed(l, 'so2')
    notes = [e[1]['text'] for e in evs if e[0] == 'note']
    assert len(notes) == 1 and 'Copied' not in notes[0] and '1 copied' in notes[0]   # the 14:53 deploy is before the floor
    assert len(a.deploys) == 2 and a.deploys[0]['old'] and a.last_deploy['report'] == 'active-safe-steam-20261111-154948'
    probs = [e[1] for e in evs if e[0] == 'problem']
    assert [g.rule for g in probs] == ['so2.deploy_failed']
    d, gap = a.deploy_before_launch()
    assert d['failures'] == 2 and gap == 300 - (50 * 60 + 14)      # launch = floor + 5 min; deploy ended 50:14 after the floor


def test_dump_seen_is_a_named_fatal_problem_and_save_moves_the_phase():
    a = SoD2Analyzer(RuleSet(RULES))
    evs = a.on_save({'save': 'SaveGame_Vanilla_2.sav'})
    assert a.phase == 'ingame' and any(e[0] == 'phase' for e in evs)
    info = {'code_name': 'ACCESS_VIOLATION', 'module': C.EXE, 'offset': 0x469ef1, 'av_kind': 'read', 'av_addr': 0x129,
            'family': 'SOD2-basemenu', 'mtime': time.time()}
    evs = a.dump_seen('C:\\x\\unreal-v0-2026.12.15-12.22.24.dmp', info, 'base-menu crash (exe+0x469ef1)')
    g = [e[1] for e in evs if e[0] == 'problem'][0]
    assert g.rule == 'sod2.crash.basemenu' and a.phase == 'crashed'
    assert a.verdict(process_running=False)[0] == 'crash'
    b = SoD2Analyzer(RuleSet(RULES))
    b.dump_seen('x.dmp', dict(info, offset=0x123450, family='other'), 'x')
    assert b.fatal['rule'] == 'sod2.crash'


def test_pack_loads_detects_saves_and_rules_are_unique():
    from loveless_console.games import sod2
    from loveless_console.core.config import Ctx
    assert sod2.Pack.id == 'sod2' and sod2.Pack.steam_appid == '495420'
    RuleSet(RULES)
    for k in sod2.Pack.keys:
        assert k.isupper() and hasattr(sod2.Pack, 'action_' + sod2.Pack.keys[k][1])
    for c in sod2.Pack.commands:
        assert hasattr(sod2.Pack, 'cmd_' + c)
    tmp = tempfile.mkdtemp()
    try:
        f = fake_install(tmp)
        _w(os.path.join(f['game'], 'StateOfDecay2', 'Binaries', 'Win64', C.EXE), 'exe')
        v2 = os.path.join(f['saved'], 'Steam', '76561190000000000', '1234', 'Release', 'v2')
        _w(os.path.join(v2, 'SaveGame_Vanilla_0.sav'), 'x' * 2000)
        ctx = Ctx(sod2.Pack, data_root=os.path.join(tmp, 'data'),
                  overrides={'paths': {'game_dir': f['game'], 'saved_dir': f['saved']}})
        pk = sod2.Pack(ctx)
        assert pk.detect() and pk.p('so2_dir') == f['so2']
        assert set(pk.logs()) == {'so2'}
        sets = pk.save_sets()
        assert len(sets) == 1 and list(sets[0].scan()) == ['SaveGame_Vanilla_0.sav']
        assert pk.dump_filter('unreal-v0-2026.12.15-12.22.24.dmp') and not pk.dump_filter('Vein.dmp')
        pf = pk.preflight()
        assert pf['counts']['error'] >= 3 and os.path.isfile(ctx.file('pakscan.json'))
        assert os.path.isfile(ctx.file('pak-hashes.json'))
        lines = pk.cmd_overlaps()
        assert any('winner: 020-ISSA_P.pak' in l for l in lines) and lines[-1].startswith('saved: ')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


OPTS = {'no_gpu': True, 'no_saves': True, 'no_archive': True, 'no_events': True, 'no_preflight': True}


def _live_pack(tmp):
    from loveless_console.games import sod2
    from loveless_console.core.config import Ctx
    f = fake_install(tmp)
    _w(os.path.join(f['game'], 'StateOfDecay2', 'Binaries', 'Win64', C.EXE), 'exe')
    os.makedirs(os.path.join(f['saved'], 'Logs'), exist_ok=True)
    ctx = Ctx(sod2.Pack, data_root=os.path.join(tmp, 'data'),
              overrides={'paths': {'game_dir': f['game'], 'saved_dir': f['saved']}, 'windows_events': False})
    pk = sod2.Pack(ctx)
    pk.detect()
    return pk, f


def test_live_session_crash_dump_is_named_counted_once_and_has_a_length():
    from loveless_console.core.monitor import Monitor
    tmp = tempfile.mkdtemp()
    try:
        pk, f = _live_pack(tmp)
        mon = Monitor(pk, OPTS)
        mon.state = 'running'
        mon.an = mon.new_analyzer()
        t0 = time.time() - 228
        mon.an.rebase(t0)
        proc = {'pid': 4242}
        assert pk.watch_process(proc, 0, mon.an) == []
        mon.an.on_save({'save': 'SaveGame_Vanilla_2.sav'})
        base = 0x7ff75b320000
        dmp = os.path.join(f['saved'], 'Logs', 'unreal-v0-2026.12.15-12.22.24.dmp')
        open(dmp, 'wb').write(minidump(0xC0000005, modbase=base, addr=base + 0x469ef1, modname=EXE_PATH, av=(0, 0x129), modsize=0x4bb1000))
        assert pk.watch_process(proc, 1, mon.an) == []           # first sight
        evs = pk.watch_process(proc, 2, mon.an)
        assert any(e[0] == 'problem' and e[1].rule == 'sod2.crash.basemenu' for e in evs)
        assert pk.watch_process(proc, 3, mon.an) == []            # not twice
        mon.proc = None
        pm = mon.finish_session(reason='the game closed')
        r = pm['run']
        assert r['verdict'] == 'crash', r
        assert [d['family'] for d in pm['dumps']] == ['SOD2-basemenu']
        assert mon.an.elapsed() >= 200, mon.an.elapsed()
        assert any('base-menu crash' in x for x in pm['reading'])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_live_session_clean_exit_without_dump():
    from loveless_console.core.monitor import Monitor
    tmp = tempfile.mkdtemp()
    try:
        pk, f = _live_pack(tmp)
        mon = Monitor(pk, OPTS)
        mon.state = 'running'
        mon.an = mon.new_analyzer()
        mon.an.rebase(time.time() - 1200)
        pk.watch_process({'pid': 1}, 0, mon.an)
        mon.proc, mon.exit_code = None, 0
        pm = mon.finish_session(reason='the game closed')
        assert pm['run']['verdict'] == 'clean' and not pm['dumps']
        assert mon.an.elapsed() >= 1190
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_offline_reads_the_last_crash_context_unless_a_later_save_exists():
    from loveless_console.core.monitor import Monitor
    tmp = tempfile.mkdtemp()
    try:
        pk, f = _live_pack(tmp)
        v2 = os.path.join(f['saved'], 'Steam', '76561190000000000', '1234', 'Release', 'v2')
        sav = _w(os.path.join(v2, 'SaveGame_Vanilla_2.sav'), 'x' * 2000)
        ctxf = _w(os.path.join(f['saved'], '37248.CrashContext.json'), json.dumps({'data': {
            'game_uptime': '00:03:48.972', 'game_map': '/Game/maps/faustite/faustite_persistent',
            'body': {'trace': {'exception': {'description': 'Unhandled Exception: EXCEPTION_ACCESS_VIOLATION reading address 0x00000129'}}}}},
            indent=1))
        now = time.time()
        os.utime(sav, (now - 200, now - 200))
        os.utime(ctxf, (now, now))
        base = 0x7ff75b320000
        dmp = os.path.join(f['saved'], 'Logs', 'unreal-v0-2026.12.15-12.22.24.dmp')
        open(dmp, 'wb').write(minidump(0xC0000005, modbase=base, addr=base + 0x469ef1, modname=EXE_PATH, av=(0, 0x129), modsize=0x4bb1000))
        os.utime(dmp, (now - 4, now - 4))
        assert pk.logs().get('crash') == ctxf
        mon = Monitor(pk, OPTS)
        pm = mon.analyze_files()
        assert pm['run']['verdict'] == 'crash' and [d['family'] for d in pm['dumps']] == ['SOD2-basemenu']
        assert 225 <= mon.an.elapsed() <= 230 and mon.an.reached('ingame')
        assert any('faustite_persistent' in x for x in pm['reading'])
        os.utime(sav, (now + 600, now + 600))                     # a later run saved: the context is old
        assert 'crash' not in pk.logs()
        cc = os.path.join(f['saved'], 'Logs', 'UE4CC-Windows-31DB')
        _w(os.path.join(cc, 'CrashReportClient.ini'), '[CrashReportClient]')
        os.utime(cc, (now + 300, now + 300))                      # that later run's launch (5 min after the crash)
        mon = Monitor(pk, OPTS)
        pm = mon.analyze_files()
        assert pm['run']['verdict'] == 'unknown' and 'No crash dump or crash report' in pm['run']['cause'] and not pm['dumps']
        assert 295 <= mon.an.elapsed() <= 305 and mon.an.reached('ingame')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
