# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Automatic updates against a made-up GitHub on this PC: what must come in, what must stay out, and that an old version always
keeps working. The "program" here is a small .bat-like stand-in; the built program is tested by releases/test-update-build.py."""
import base64, hashlib, http.server, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, time, zipfile
from unittest import mock

import pytest

from loveless_console import cli
from loveless_console.core import channel, config, signing, updater as U

if os.name != 'nt':
    pytest.skip('Windows only', allow_module_level=True)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import signkit                                                                                    # noqa: E402
# the release signing tool lives beside the master copy only; the public source runs every test but its own
_TOOL = os.path.join(HERE, '..', '..', 'releases', 'sign-update.py')
S = None
if os.path.isfile(_TOOL):
    _spec = importlib.util.spec_from_file_location('sign_update', _TOOL)
    S = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(S)
KEY, OTHER = signkit.new_key(), signkit.new_key()
PUB = KEY[:64].hex()


# ------------------------------------------------------------------ a fake release server and a fake installed program
class GitHub:
    """Serves /releases/... like GitHub does (latest/download/x redirects to download/v<version>/x)."""

    def __init__(self):
        self.files, self.latest, self.asked, self.cut, self.redirect, self.pause = {}, None, [], None, None, 0
        gh = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                gh.asked.append((self.path, dict(self.headers)))
                p = self.path
                if gh.redirect:
                    return self.go(gh.redirect)
                if p.startswith('/releases/latest/download/') and gh.latest:
                    return self.go('%s/releases/download/v%s/%s' % (gh.host, gh.latest, p.rsplit('/', 1)[1]))
                data = gh.files.get(p)
                if data is None:
                    return self.send_error(404)
                self.send_response(200)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                if gh.cut and p.endswith('.zip'):
                    self.wfile.write(data[:gh.cut])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                for i in range(0, len(data), 65536):
                    self.wfile.write(data[i:i + 65536])
                    if gh.pause and p.endswith('.zip'):
                        time.sleep(gh.pause)

            def go(self, where):
                self.send_response(302)
                self.send_header('Location', where)
                self.send_header('Content-Length', '0')
                self.end_headers()

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.srv.handle_error = lambda *a: None                    # the client hangs up on purpose in some tests
        self.host = 'http://127.0.0.1:%d' % self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()

    def release(self, v, key=KEY, notes=('Better.',), change=None, zip_change=None, **kw):
        name = 'Loveless-Mod-Console-%s-win64.zip' % v
        raw = make_zip(v, **kw)
        body = {'format': 1, 'program': 'loveless-mod-console', 'version': v, 'file': name, 'size': len(raw),
                'sha256': hashlib.sha256(raw).hexdigest(), 'released': '2027-01-01', 'notes': list(notes)}
        body.update(change or {})
        self.files['/releases/download/v%s/%s' % (v, name)] = zip_change(raw) if zip_change else raw
        self.info(v, body, key)
        self.latest = v

    def info(self, v, body, key=KEY):
        text = json.dumps(body)
        sig = base64.b64encode(signkit.sign_bytes(key, signing.PREFIX + text.encode())).decode()
        self.files['/releases/download/v%s/update.json' % v] = json.dumps({'signed': text, 'signature': sig}).encode()


# the stand-in for the program: a copy of cmd.exe can't read our options, so the .exe is Python's own launcher-free copy
def program_files(v, extra=None, bats=('Kenshi',)):
    files = {U.EXE: b'MZ program ' + v.encode() + os.urandom(200000), 'python.dll': b'dll ' + v.encode(),
             'loveless_console/core/logo.svg': b'<svg/>', 'top/README.txt': b'readme ' + v.encode()}
    for b in bats:
        files['top/%s Console.bat' % b] = b'@echo ' + v.encode()
    files.update(extra or {})
    return files


def put(folder, v, files):
    for rel, data in files.items():
        p = os.path.join(folder, *rel.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'wb').write(data)
    json.dump({'version': v, 'files': {r: hashlib.sha256(d).hexdigest() for r, d in files.items()}},
              open(os.path.join(folder, 'files.json'), 'w'))


def make_zip(v, files=None, extra_members=None, leave_out=()):
    d = tempfile.mkdtemp(prefix='lmc-zip-')
    try:
        root = os.path.join(d, 'Loveless Mod Console')
        put(os.path.join(root, 'program', v), v, files or program_files(v))
        open(os.path.join(root, 'README.txt'), 'w').write('outside the program folder')
        open(os.path.join(root, 'program', 'current.txt'), 'w').write(v)
        with zipfile.ZipFile(os.path.join(d, 'z.zip'), 'w') as z:
            for r, _, fs in os.walk(root):
                for f in fs:
                    rel = os.path.relpath(os.path.join(r, f), d)
                    if f not in leave_out:
                        z.write(os.path.join(r, f), rel)
            for name, data in (extra_members or {}).items():
                z.writestr(name, data)
        return open(os.path.join(d, 'z.zip'), 'rb').read()
    finally:
        shutil.rmtree(d)


def tree(folder):
    return {os.path.relpath(os.path.join(r, f), folder): open(os.path.join(r, f), 'rb').read()
            for r, _, fs in os.walk(folder) for f in fs}


class Home:
    """An unzipped 2.1.0 with a data folder a player has used."""

    def __init__(self, v='2.1.0'):
        self.dir = tempfile.mkdtemp(prefix='lmc-home-')
        files = program_files(v)
        put(self.path('program', v), v, files)
        for rel, data in files.items():
            if rel.startswith('top/'):
                open(self.path(rel[4:]), 'wb').write(data)
        open(self.path('program', 'current.txt'), 'w').write(v + '\n')
        for rel in ('kenshi/settings.json', 'kenshi/sessions/one/report.html', 'kenshi/save-backups/save.zip', 'launcher.json'):
            os.makedirs(os.path.dirname(self.path('data', rel)), exist_ok=True)
            open(self.path('data', rel), 'w').write('the player\'s ' + rel)
        self.data = tree(self.path('data'))
        self.program = {k: v for k, v in tree(self.path('program')).items() if k[0].isdigit()}

    def path(self, *p):
        return os.path.join(self.dir, *p)

    def updater(self, gh, v='2.1.0', env=None):
        return U.Updater(self.dir, v, self.path('data'), gh.host + '/releases', [PUB], gh.host, environ={} if env is None else env)

    def untouched(self, *new):
        """Data and the version that runs are byte for byte as they were, and nothing half-done lies around."""
        now = tree(self.path('data'))
        now.pop('console.json', None)
        assert now == self.data
        prog = tree(self.path('program'))
        assert all(prog.get(k) == v for k, v in self.program.items())
        left = {n for n in os.listdir(self.path('program')) if n not in ('2.1.0', 'current.txt', 'previous.txt', 'skip.txt', 'updates.json',
                                                                        'state.lock', 'update.lock')}
        assert left == set(new), left


@pytest.fixture
def gh():
    g = GitHub()
    yield g
    g.close()


@pytest.fixture
def home():
    h = Home()
    yield h
    shutil.rmtree(h.dir, ignore_errors=True)


def works(u):
    """Popen for a new version that starts and confirms itself, as the built program does."""
    def run(cmd, env=None, **kw):
        v = os.path.basename(os.path.dirname(cmd[0]))
        u.child = U.Updater(u.home, v, os.path.join(u.home, 'data'), u.base, u.keys, u.test_host, environ=env)
        u.child_args = cmd[1:]
        u.child_news = u.child.news()
        u.child.confirm()
        return mock.Mock(wait=lambda: 0)
    return run


def breaks(code=3):
    return lambda cmd, env=None, **kw: mock.Mock(wait=lambda: code)


def start(u, popen, args=('--game', 'kenshi'), running=False):
    said = []
    with mock.patch.object(U.subprocess, 'Popen', side_effect=popen) as p:
        code = u.start(list(args), lambda: running, said.append)
    return code, said, p.call_count


def text(lines):
    return ' | '.join(x for _, x in lines)


# ------------------------------------------------------------------ the normal way
def test_an_update_comes_in_and_the_next_start_switches(gh, home):
    gh.release('2.2.0', notes=['Kenshi: finds more.', 'bad \x1b[2J line'])
    u = home.updater(gh)
    out = u.look()
    assert 'Version 2.2.0 is here and checked' in text(out) and '\x1b' not in text(out)
    home.untouched('2.2.0')
    assert u.read('current.txt') == '2.1.0'                      # the running console changes nothing for itself
    code, said, n = start(home.updater(gh), works(u2 := home.updater(gh)))
    assert (code, n) == (0, 1) and 'Updating' in said[0]
    assert u2.child_args == ['--game', 'kenshi']
    assert 'Updated from 2.1.0 to 2.2.0' in text(u2.child_news) and 'Kenshi: finds more.' in text(u2.child_news)
    assert u.read('current.txt') == '2.2.0' and u.read('previous.txt') == '2.1.0'
    assert open(home.path('README.txt')).read() == 'readme 2.2.0'       # the files next to program\ come along
    home.untouched('2.2.0')
    code, said, n = start(home.updater(gh, '2.2.0'), works(u2))
    assert (code, said, n) == (None, [], 0)                              # and it is not done twice


def test_what_is_sent_says_nothing_about_the_player(gh, home):
    gh.release('2.2.0')
    home.updater(gh).look()
    assert [p for p, _ in gh.asked] == ['/releases/latest/download/update.json', '/releases/download/v2.2.0/update.json',
                                        '/releases/download/v2.2.0/Loveless-Mod-Console-2.2.0-win64.zip']
    for _, h in gh.asked:
        assert set(h) <= {'Host', 'User-Agent', 'Accept-Encoding', 'Connection'} and h['User-Agent'] == 'LovelessModConsole'


def test_same_or_older_version_is_not_downloaded(gh, home):
    for v in ('2.1.0', '2.0.9'):
        gh.release(v)
        u = home.updater(gh)
        assert u.look() == [] and 'newest version' in text(u.look(by_hand=True))
    assert not [p for p, _ in gh.asked if p.endswith('.zip')]
    home.untouched()


def test_looks_only_now_and_then(gh, home):
    gh.release('2.1.0')
    u = home.updater(gh)
    assert u.due()
    u.look()
    now = time.time()
    assert not u.due(now + 3600) and u.due(now + U.EVERY_S + 5)
    assert home.updater(gh).due(now - 40 * 86400)                # the clock was set back: not stuck for weeks


# ------------------------------------------------------------------ what must stay out
@pytest.mark.parametrize('name, kw, shown', [
    ('another key', {'key': OTHER}, 'signature is not ours'),
    ('zip swapped after signing', {'zip_change': lambda b: b[:-30] + b'X' * 30}, 'not the file that was signed'),
    ('checksum wrong', {'change': {'sha256': '0' * 64}}, 'not the file that was signed'),
    ('for the VEIN Manager', {'change': {'program': 'loveless-vein-manager'}}, 'another program'),
    ('a later format', {'change': {'format': 2}}, 'Get it from'),
    ('larger than announced', {'change': {'size': 1000}}, ''),
    ('smaller than announced', {'change': {'size': 9999999}}, ''),
    ('path in the file name', {'change': {'file': '../../x.zip'}}, ''),
    ('huge', {'change': {'size': 10 ** 12}}, ''),
    ('a file outside its folder', {'extra_members': {'Loveless Mod Console/program/2.2.0/../../data/kenshi/settings.json': 'x'}}, ''),
    ('a file with a drive', {'extra_members': {'Loveless Mod Console/program/2.2.0/C:/x.txt': 'x'}}, ''),
    ('a file missing', {'leave_out': ('python.dll',)}, ''),
])
def test_refused(gh, home, name, kw, shown):
    gh.release('2.2.0', **kw)
    u = home.updater(gh)
    out = text(u.look())
    assert 'here and checked' not in out and (shown in out if shown else True)
    assert u.ready() is None
    assert text(home.updater(gh).look(by_hand=True))             # asked by hand it always says why
    home.untouched()


def test_text_changed_after_signing_and_old_signature_on_new_text(gh, home):
    gh.release('2.0.5')
    gh.release('2.2.0', key=OTHER)
    old = json.loads(gh.files['/releases/download/v2.0.5/update.json'])
    new = json.loads(gh.files['/releases/download/v2.2.0/update.json'])
    for d in ({'signed': new['signed'], 'signature': old['signature']}, {'signed': old['signed'].replace('2.0.5', '2.2.0'), 'signature': old['signature']}):
        gh.files['/releases/download/v2.2.0/update.json'] = json.dumps(d).encode()
        assert 'not ours' in text(home.updater(gh).look())
    for junk in (b'', b'<html>sign in to the hotel wifi</html>', b'[]', b'{"signed": 1, "signature": 2}', b'x' * 100000):
        gh.files['/releases/download/v2.2.0/update.json'] = junk
        assert home.updater(gh).look() == []                     # quiet: it is nothing the player can act on
    home.untouched()


def test_an_old_release_offered_again_never_replaces_a_newer_one(gh, home):
    """A signed 2.0.5 stays signed for ever; it must not be used to bring an old bug back."""
    gh.release('2.0.5')
    assert home.updater(gh).look() == []
    home.untouched()


def test_signature_check_agrees_with_openssl():
    exe = next((p for p in (shutil.which('openssl'), r'C:\Program Files\Git\mingw64\bin\openssl.exe', r'C:\Program Files\Git\usr\bin\openssl.exe')
                if p and os.path.exists(p)), None)
    if not exe:
        pytest.skip('no openssl here')
    d = tempfile.mkdtemp(prefix='lmc-ossl-')
    try:
        run = lambda *a: subprocess.run([exe] + list(a), cwd=d, check=True, capture_output=True).stdout
        run('ecparam', '-name', 'prime256v1', '-genkey', '-noout', '-out', 'k.pem')
        open(os.path.join(d, 'm'), 'wb').write(b'made elsewhere')
        der = run('dgst', '-sha256', '-sign', 'k.pem', 'm')
        pub = run('ec', '-in', 'k.pem', '-pubout', '-outform', 'DER')[-64:].hex()
        i, parts = 2, []
        for _ in 'rs':
            n = der[i + 1]
            parts.append(int.from_bytes(der[i + 2:i + 2 + n], 'big').to_bytes(32, 'big'))
            i += 2 + n
        sig = b''.join(parts)
        assert signing.check(pub, b'made elsewhere', sig)
        assert not signing.check(pub, b'made elsewhere!', sig) and not signing.check(PUB, b'made elsewhere', sig)
        assert not signing.check(pub, b'made elsewhere', b'\0' * 64) and not signing.check('zz', b'', sig) and not signing.check(pub, b'', b'')
    finally:
        shutil.rmtree(d)


def test_only_https_to_github(gh, home):
    u = U.Updater(home.dir, '2.1.0', home.path('data'), 'https://github.com/x/y/releases', [PUB])
    good = ['https://github.com/a/b', 'https://release-assets.githubusercontent.com/x?y=1', 'https://github.com:443/a']
    bad = ['http://github.com/a', 'https://github.com.evil.example/a', 'https://evilgithubusercontent.com/a', 'https://me@github.com/a',
           'https://github.com:8443/a', 'file:///C:/x', 'ftp://github.com/a', gh.host + '/x', 'https://github.com@evil.example/', '']
    assert all(map(u.allowed, good)) and not any(map(u.allowed, bad))
    gh.redirect = 'http://example.com/update.json'
    assert 'not GitHub' in text(home.updater(gh).look(by_hand=True))
    home.untouched()


# ------------------------------------------------------------------ interrupted, offline, in use, read-only
def test_offline_and_no_release_are_silent(gh, home):
    u = home.updater(gh)
    assert u.look() == [] and 'no update information' in u.state()['error']          # 404: like release 2.0.0
    dead = U.Updater(home.dir, '2.1.0', home.path('data'), 'http://127.0.0.1:9/releases', [PUB], 'http://127.0.0.1:9', environ={})
    assert dead.look() == [] and 'no connection' in dead.state()['error']
    assert dead.due(time.time() + U.AGAIN_S + 5)
    assert 'Nothing found' in text(dead.look(by_hand=True))
    home.untouched()


def test_download_cut_off_leaves_nothing_and_works_later(gh, home):
    gh.release('2.2.0')
    gh.cut = 70000
    u = home.updater(gh)
    for _ in range(5):
        assert u.look() == []
    home.untouched()
    gh.cut = None
    assert 'here and checked' in text(u.look())                  # a bad line is never held against a version


def test_download_stops_when_a_game_starts(gh, home):
    gh.release('2.2.0')
    gh.pause = 0.05
    u, t0 = home.updater(gh), time.time()
    assert u.look(stop=lambda: time.time() - t0 > 0.15) == []
    home.untouched()
    assert u.due()                                               # it goes on as soon as the game is closed
    gh.pause = 0
    assert 'here and checked' in text(u.look())


def test_program_killed_during_the_download(gh, home):
    """Power cut or End task: the next start is the old version, and the rest is cleared away."""
    gh.release('2.2.0')
    gh.pause = 0.3
    code = ('import sys; sys.path.insert(0, %r); from loveless_console.core import updater as U; '
            'U.Updater(%r, "2.1.0", %r, %r, [%r], %r).look()' % (os.path.dirname(HERE), home.dir, home.path('data'), gh.host + '/releases', PUB, gh.host))
    p = subprocess.Popen([sys.executable, '-c', code])
    part = home.path('program', '2.2.0.zip.part')
    end = time.time() + 20
    while not (os.path.exists(part) and os.path.getsize(part)) and time.time() < end:
        time.sleep(0.02)
    p.kill()
    p.wait()
    assert os.path.exists(part)
    os.makedirs(home.path('program', '2.2.0.new', 'top'))        # and one killed while unpacking
    u = home.updater(gh)
    assert start(u, works(u)) == (None, [], 0)
    u.confirm()
    home.untouched()
    gh.pause = 0
    assert 'here and checked' in text(u.look())


def test_a_version_that_lost_a_file_is_not_started_but_fetched_again(gh, home):
    gh.release('2.2.0')
    u = home.updater(gh)
    u.look()
    os.remove(home.path('program', '2.2.0', 'python.dll'))       # a virus scanner took it
    assert u.ready() is None and start(home.updater(gh), works(u)) == (None, [], 0)
    assert 'here and checked' in text(u.look(by_hand=True)) and u.ready() == '2.2.0'


def test_folder_without_write_access(gh, home):
    gh.release('2.2.0')
    me = subprocess.run(['whoami'], capture_output=True, text=True).stdout.strip()
    prog = home.path('program')
    subprocess.run(['icacls', prog, '/deny', me + ':(OI)(CI)(WD,AD,DC)'], check=True, capture_output=True)
    try:
        u = home.updater(gh)
        assert not u.writable()
        out = text(u.look())
        assert 'cannot be written to' in out and 'lovelessgaming.com' in out
        assert not u.due() and u.look() == []                    # said once, and not asked again every few seconds
        u.confirm()
        assert start(home.updater(gh), works(u)) == (None, [], 0)
    finally:
        subprocess.run(['icacls', prog, '/remove:d', me], check=True, capture_output=True)
    home.untouched()


def test_two_consoles_do_not_download_at_once(gh, home):
    gh.release('2.2.0')
    u = home.updater(gh)
    with U.locked(u.path('update.lock')) as mine:
        assert mine
        assert home.updater(gh).look() == [] and 'Another console' in text(home.updater(gh).look(by_hand=True))
    assert not gh.asked
    assert 'here and checked' in text(u.look())


def test_a_version_in_use_is_never_removed(gh, home):
    """An open console keeps all its files, also the ones it has not loaded yet."""
    u = home.updater(gh)
    old = home.path('program', '1.9.0')
    os.makedirs(old)
    for f in ('files.json', 'later.pyd'):
        open(os.path.join(old, f), 'w').write('{}')
    code = ('import sys, time; sys.path.insert(0, %r); from loveless_console.core import updater as U; '
            'U.hold_version(%r); print("held", flush=True); time.sleep(60)' % (os.path.dirname(HERE), old))
    p = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.PIPE)
    try:
        assert p.stdout.readline().strip() == b'held'
        u.clean_up()
        assert sorted(os.listdir(old)) == ['files.json', 'later.pyd']
    finally:
        p.kill()
        p.communicate()
    end = time.time() + 5
    while os.path.exists(old) and time.time() < end:
        u.clean_up()
        time.sleep(0.1)
    home.untouched()


# ------------------------------------------------------------------ a new version that does not work, and going back
@pytest.mark.parametrize('popen', [breaks(3), breaks(0xC0000135), OSError('blocked by a virus scanner')])
def test_a_new_version_that_does_not_start_leaves_the_old_one(gh, home, popen):
    gh.release('2.2.0')
    home.updater(gh).look()
    for i in range(U.MAX_TRIALS):
        code, said, n = start(home.updater(gh), popen)
        assert code is None and n == 1 and '2.1.0 carries on' in said[-1]
        assert home.updater(gh).read('current.txt') == '2.1.0'
    assert start(home.updater(gh), popen) == (None, [], 0)       # no fourth try
    assert 'left out         2.2.0' in '\n'.join(home.updater(gh).status_lines())
    assert home.updater(gh).look() == []
    home.untouched('2.2.0')
    gh.release('2.2.1')                                          # the repaired version comes in as usual
    assert 'Version 2.2.1' in text(home.updater(gh).look())
    u = home.updater(gh)
    assert start(u, works(u))[0] == 0 and u.read('current.txt') == '2.2.1'


def test_window_closed_during_the_trial_changes_nothing(gh, home):
    gh.release('2.2.0')
    home.updater(gh).look()
    assert start(home.updater(gh), breaks(U.CTRL_C_EXIT))[0] == U.CTRL_C_EXIT       # no second console after Ctrl+C
    u = home.updater(gh)
    assert u.read('current.txt') == '2.1.0' and u.ready() == '2.2.0'


def test_not_while_a_game_runs(gh, home):
    gh.release('2.2.0')
    home.updater(gh).look()
    code, said, n = start(home.updater(gh), works(home.updater(gh)), running=True)
    assert code is None and n == 0 and 'A game is running' in said[0]
    assert home.updater(gh).read('current.txt') == '2.1.0'


def updated(gh, home):
    gh.release('2.2.0')
    home.updater(gh).look()
    u = home.updater(gh)
    assert start(u, works(u))[0] == 0
    return u.child


def test_going_back_and_forward(gh, home):
    u = updated(gh, home)
    ok, line = u.go_back()
    assert ok and '2.1.0 starts' in line
    old = home.updater(gh)
    assert old.read('current.txt') == '2.1.0' and start(old, works(old)) == (None, [], 0)     # not straight back in
    old.confirm()
    assert open(home.path('README.txt')).read() == 'readme 2.1.0'
    assert old.look() == [] and not old.go_back()[0]
    assert 'here and checked' in text(old.look(by_hand=True))    # asking for it by hand brings it back
    again = home.updater(gh)
    assert start(again, works(again))[0] == 0 and again.read('current.txt') == '2.2.0'
    home.untouched('2.2.0')


def test_only_the_version_before_is_kept(gh, home):
    updated(gh, home)
    gh.release('2.3.0')
    u = home.updater(gh, '2.2.0')
    u.look()
    assert start(u, works(u))[0] == 0
    assert u.versions() == ['2.2.0', '2.3.0'] and u.read('previous.txt') == '2.2.0'


def test_an_old_exe_started_directly_hands_over(gh, home):
    u = updated(gh, home)
    old = home.updater(gh)
    assert start(old, works(old)) == (0, [], 1) and old.child.version == '2.2.0' and old.child.handed_over
    os.remove(home.path('program', '2.2.0', U.EXE))              # the current one is broken: the old one just runs
    assert start(home.updater(gh), works(old)) == (None, [], 0)
    assert u.version == '2.2.0'


def test_files_the_player_changed_or_deleted_stay_so(gh, home):
    bats = {'files': program_files('2.2.0', bats=('Kenshi', 'New Game'))}
    open(home.path('README.txt'), 'w').write('my own notes')
    os.remove(home.path('Kenshi Console.bat'))                   # they don't play Kenshi
    gh.release('2.2.0', **bats)
    home.updater(gh).look()
    u = home.updater(gh)
    u.change_state(lambda st: st.__setitem__('top', '2.1.0'))
    start(u, works(u))
    assert open(home.path('README.txt')).read() == 'my own notes' and not os.path.exists(home.path('Kenshi Console.bat'))
    assert os.path.exists(home.path('New Game Console.bat'))     # a game that is new in this version


@pytest.mark.parametrize('share', [0, 1])                        # 0: nobody else may even read it, 1: read but not replace
def test_a_locked_file_is_brought_up_to_date_later(gh, home, share):
    """An editor or a virus scanner holds a .bat while the update goes in: not an error, and not "deleted by the player"."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL('kernel32')
    k.CreateFileW.restype, k.CloseHandle.argtypes = wintypes.HANDLE, [wintypes.HANDLE]
    bat = home.path('Kenshi Console.bat')
    h = k.CreateFileW(bat, 0x80000000, share, None, 3, 0, None)
    try:
        u = updated(gh, home)
        assert u.read('current.txt') == '2.2.0' and open(home.path('README.txt')).read() == 'readme 2.2.0'
    finally:
        k.CloseHandle(h)
    assert open(bat).read() == '@echo 2.1.0'
    home.updater(gh, '2.2.0').confirm()                          # the next start
    assert open(bat).read() == '@echo 2.2.0'
    assert not [n for n in os.listdir(home.dir) if n.endswith('.new')]


# ------------------------------------------------------------------ the switch and the command line
def test_off_means_off(gh, home):
    gh.release('2.2.0')
    u = home.updater(gh)
    assert u.enabled()
    u.look()
    u.switch(False)
    assert not u.enabled() and start(home.updater(gh), works(u)) == (None, [], 0)
    for broken in ('{"auto_update": "yes"}', '{"auto_update": fals', '[]'):
        open(home.path('data', 'console.json'), 'w').write(broken)
        assert not home.updater(gh).enabled()
    json.dump({'auto_update': False, 'other': 1}, open(home.path('data', 'console.json'), 'w'))
    u.switch(True)
    assert json.load(open(home.path('data', 'console.json'))) == {'auto_update': True, 'other': 1}


def test_a_copy_from_source_or_without_the_updater_has_none():
    assert channel.UPDATES is False and not channel.KEYS and cli.find_updater('x') is None
    with mock.patch.object(channel, 'UPDATES', True), mock.patch.dict(sys.modules, {'loveless_console.core.updater': None}):
        assert cli.find_updater('x') is None
    # (2026-12-31 audit: without --data-dir this created data/<game>/settings.json for every pack in the source folder,
    # and it passed only because the game picker exited 3; the message below never ran)
    d = tempfile.mkdtemp(prefix='lmc-noup-')
    try:
        r = subprocess.run([sys.executable, '-m', 'loveless_console', '--updates', '--data-dir', d], cwd=os.path.dirname(HERE),
                           capture_output=True, stdin=subprocess.DEVNULL)
        assert r.returncode == 0 and b'does not update itself' in r.stdout, r
        assert os.listdir(d) == [], os.listdir(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_home_is_two_folders_above_the_built_program():
    for exe, home in ((r'X:\LMC\program\2.1.0\a.exe', r'X:\LMC'), (r'X:\LMC\a.exe', r'X:\LMC'), (r'X:\program\mine\a.exe', r'X:\program\mine')):
        with mock.patch.object(config, '_compiled_exe', return_value=exe):
            assert config.home_dir() == home and config.default_data_root() == os.path.join(home, 'data')
            assert config.self_command() == [exe]


def test_only_the_live_console_switches():
    live = cli.opens_live
    assert live([]) and live(['--game', 'kenshi', '--launch', '--dev']) and live(['--game=kenshi', '--path', r'game_dir=D:\X'])
    for x in ('--check', '--analyze', '--list', '--tail', '--json', '--sidelog', '-h', '--updates', '--chec'):
        assert not live(['--game', 'kenshi', x])


def test_updates_commands(gh, home, capsys):
    gh.release('2.2.0')
    u = home.updater(gh)
    with mock.patch.object(U, 'any_game_running', return_value=True), pytest.raises(SystemExit):
        cli.updates_mode(u, 'now')
    with mock.patch.object(U, 'any_game_running', return_value=False):
        assert cli.updates_mode(u, 'now') == 0
    assert cli.updates_mode(u, 'off') == 0 and not u.enabled()
    assert cli.updates_mode(u, 'back') == 3
    out = capsys.readouterr().out
    assert 'here and checked' in out and 'waiting          2.2.0' in out and 'No earlier version' in out


def test_a_console_that_crashes_itself_looks_for_a_fix(gh, home):
    gh.release('2.2.0')
    u = home.updater(gh)
    with mock.patch.object(cli, 'find_updater', return_value=u), mock.patch.object(cli, 'start_game', side_effect=ValueError('bug')), \
            mock.patch.object(U, 'any_game_running', return_value=False), mock.patch.object(u, 'start', return_value=None):
        assert cli.run(['--data-dir', home.path('data')]) == 3
    assert u.ready() == '2.2.0'


# ------------------------------------------------------------------ the signing tool
@pytest.mark.skipif(S is None, reason='the release signing tool is not part of the public source')
def test_signing_tool(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(S, 'KEY', str(tmp_path / 'keys' / 'k.dpapi'))
    monkeypatch.setattr(S, 'PUBLIC', str(tmp_path / 'pub.txt'))
    rel, stick, repo = tmp_path / 'rel', tmp_path / 'stick', tmp_path / 'repo'
    for d in (rel, stick, repo / '.git'):
        d.mkdir(parents=True)

    def tool(*a):
        monkeypatch.setattr(sys, 'argv', ['sign-update.py'] + [str(x) for x in a])
        S.main()
    with pytest.raises(SystemExit):
        tool('sign', rel, '--note', 'x')                         # no zip, no key
    tool('make-key')
    pub = S.public_keys()
    key = S.load()
    assert len(pub) == 1 and key[:64].hex() == pub[0] and key[64:] not in open(S.KEY, 'rb').read()
    with pytest.raises(SystemExit):
        tool('make-key')                                         # never over an existing key
    with pytest.raises(SystemExit):
        tool('backup', stick)                                    # a folder on this PC is no USB stick
    assert not os.listdir(stick)
    monkeypatch.setattr(S, 'bus_type', lambda folder: 7)
    tool('backup', stick)
    with pytest.raises(SystemExit):
        tool('backup', repo)                                     # not into Git
    name = 'Loveless-Mod-Console-2.2.0-win64.zip'

    gpl = 'GNU GENERAL PUBLIC LICENSE\n                       Version 3, 29 June 2007\n'
    exe = 'GPL-3.0-or-later'.encode('utf-16-le')

    def build(lic=gpl, exe_bytes=exe, **info):
        with zipfile.ZipFile(rel / name, 'w') as z:
            z.writestr('Loveless Mod Console/program/2.2.0/files.json', json.dumps(dict({'version': '2.2.0', 'updates': 'yes', 'keys': pub}, **info)))
            if lic is not None:
                z.writestr('Loveless Mod Console/LICENSE.txt', lic)
            z.writestr('Loveless Mod Console/program/2.2.0/loveless-mod-console.exe', b'MZ' + exe_bytes)
    for bad in ({'updates': 'no'}, {'updates': 'test'}, {'keys': [PUB]}, {'version': '2.1.0'},
                # the licence (2026-12-31 audit R3): the zip must carry the GPL, and the exe no older closed licence
                {'lic': None}, {'lic': 'Loveless Gaming Free-Use License'},   # test data: old licence
                {'exe_bytes': exe + 'All rights reserved'.encode('utf-16-le')}, {'exe_bytes': b'Free-Use License'}):   # test data: old licence
        build(**bad)
        with pytest.raises(SystemExit):
            tool('sign', rel, '--note', 'x')
    build()
    tool('sign', rel, '--note', 'Kenshi: finds more.')
    tool('verify', rel)
    assert signing.open_signed((rel / 'update.json').read_bytes(), pub)['notes'] == ['Kenshi: finds more.']
    os.remove(S.KEY)
    tool('restore', stick / 'loveless-signing-key-BACKUP.txt')
    assert S.load() == key
    open(rel / name, 'ab').write(b'x')
    with pytest.raises(SystemExit):
        tool('verify', rel)
    shown = capsys.readouterr().out
    assert key[64:].hex() not in shown and key.hex() not in shown
