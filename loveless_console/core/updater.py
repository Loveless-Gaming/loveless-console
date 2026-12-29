# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Automatic updates of the ready-to-run program.

    <home>\\*.bat, README.txt ...        what the player clicks (copies of program\\<version>\\top)
    <home>\\data\\                        the player's settings, sessions and save backups: never part of an update
    <home>\\program\\current.txt          the version the .bat files start (one line, replaced in one step)
    <home>\\program\\<version>\\           one complete program per version, never changed once it is there

An update is a new folder next to the old one, so nothing that runs is ever overwritten and a stop at any point leaves the
old version as it was. The next start runs the new version on trial: only the new version itself, once it works, writes
current.txt. If it doesn't get that far, the old one carries on.

What comes in must be signed (core.signing), be for this program and be newer. Only https to GitHub is used, nothing about the
player or the PC is sent, and nothing is looked up, downloaded or switched while a game runs.
"""
import contextlib, hashlib, http.client, json, os, re, shutil, subprocess, time, urllib.error, urllib.parse, \
    urllib.request, zipfile

from .. import VERSION, SITE
from . import channel, config, signing
from .util import IS_WIN, fmt_time, load_json, save_json

PROGRAM = 'loveless-mod-console'
EXE = PROGRAM + '.exe'
ZIP_ROOT = 'Loveless Mod Console'
TRIAL_ENV, HANDED_ENV = 'LMC_UPDATE_FROM', 'LMC_HANDED_OVER'
VERSION_RX = re.compile(r'\d{1,4}\.\d{1,4}\.\d{1,4}\Z')
NAME_RX = re.compile(r'[\w()+-][\w ()+.-]*(?:/[\w()+-][\w ()+.-]*)*\Z', re.A)
MB = 1024 * 1024
MAX_INFO, MAX_ZIP, MAX_UNPACKED = 64 * 1024, 200 * MB, 600 * MB
TIMEOUT_S, MAX_DOWNLOAD_S = 20, 20 * 60
EVERY_S, AGAIN_S = 6 * 3600, 3600          # after an answer / after no answer (offline, GitHub down)
MAX_TRIALS, MAX_DOWNLOADS = 3, 3
CTRL_C_EXIT = 0xC000013A


class UpdateError(Exception):
    """tell = the player should see it even though they did not ask (never for "offline")."""

    def __init__(self, text, tell=False):
        Exception.__init__(self, text)
        self.tell = tell


class Stopped(Exception):
    """A game was started: leave the rest for later."""


def number(v):
    return tuple(int(x) for x in v.split('.'))


def valid(v):
    return bool(isinstance(v, str) and VERSION_RX.match(v))


def plain(text, n=160):
    """One harmless line: no control characters (they could steer the console window)."""
    return ''.join(c for c in str(text) if c.isprintable())[:n]


@contextlib.contextmanager
def locked(path, wait_s=0):
    """Hold a lock file; yields False when another console has it. Windows lets go of it when a program dies."""
    try:
        fh = open(path, 'a+b')
    except OSError:
        yield False
        return
    got = False
    try:
        import msvcrt
        end = time.time() + wait_s
        while True:
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                got = True
                break
            except OSError:
                if time.time() >= end:
                    break
                time.sleep(0.05)
        yield got
    finally:
        if got:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        fh.close()


def write_line(path, text):
    """Replace a one-line file in one step, on disk before it counts."""
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='ascii', newline='\r\n') as fh:
        fh.write(text + '\n')
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def any_game_running():
    """True when a game any pack knows is running, or when Windows does not say."""
    from ..games import all_packs
    from . import sysinfo
    out = sysinfo.run(['tasklist', '/fo', 'csv', '/nh']).lower()
    if not out:
        return IS_WIN
    for cls in all_packs().values():
        if any('"%s"' % n.lower() in out for n in cls.process_names):
            if not cls.cmdline_match or sysinfo.find_process(cls.process_names, cls.cmdline_match):
                return True
    return False


class Updater:
    def __init__(self, home, version, data_root, base, keys, test_host='', environ=None):
        env = os.environ if environ is None else environ
        self.home, self.version, self.base, self.keys, self.test_host = home, version, base.rstrip('/'), tuple(keys), test_host
        self.program = os.path.join(home, 'program')
        self.settings_path = os.path.join(data_root, 'console.json')
        self.state_path = os.path.join(self.program, 'updates.json')
        # taken out of the environment: a game or a second window started from here must not inherit them
        self.trial_from = env.pop(TRIAL_ENV, None)
        self.handed_over = bool(env.pop(HANDED_ENV, None))
        if self.trial_from:
            _error_boxes(True)                 # switched off for the start only; games started from here inherit it too
        self.confirmed = False
        self.told = set()
        self.next_look = 0                     # the same as updates.json's, for a folder that can't be written to

    # ------------------------------------------------------------------ small files
    def path(self, *parts):
        return os.path.join(self.program, *parts)

    def read(self, name):
        """The version named in current.txt / previous.txt / skip.txt, or None."""
        try:
            with open(self.path(name), encoding='ascii') as fh:
                v = fh.read(64).strip()
        except (OSError, ValueError):
            return None
        return v if valid(v) else None

    def state(self):
        st = load_json(self.state_path, {})
        return st if isinstance(st, dict) else {}

    def change_state(self, fn):
        """Read, change and write updates.json while no other console does the same. Quiet when the folder is read-only."""
        with locked(self.path('state.lock'), 3):
            st = self.state()
            fn(st)
            try:
                save_json(self.state_path, st)
            except OSError:
                pass

    def enabled(self):
        """The player's switch, in data\\console.json. A file we can't read counts as off: never go online against a wish."""
        if not os.path.exists(self.settings_path):
            return True
        d = load_json(self.settings_path, None)
        return isinstance(d, dict) and d.get('auto_update', True) is True

    def switch(self, on):
        d = load_json(self.settings_path, None)
        d = d if isinstance(d, dict) else {}
        d['auto_update'] = bool(on)
        save_json(self.settings_path, d, indent=2)

    def writable(self):
        p = self.path('write-test.tmp')
        try:
            with open(p, 'w'):
                pass
            os.remove(p)
            return True
        except OSError:
            return False

    # ------------------------------------------------------------------ versions on disk
    def versions(self):
        try:
            names = os.listdir(self.program)
        except OSError:
            return []
        return sorted((n for n in names if valid(n) and os.path.isdir(self.path(n))), key=number)

    def exe(self, version):
        return self.path(version, EXE)

    def complete(self, version, folder=None):
        """Every file the version came with is there and unchanged (a virus scanner may have taken one away)."""
        folder = folder or self.path(version)
        d = load_json(os.path.join(folder, 'files.json'), None)
        files = d.get('files') if isinstance(d, dict) and d.get('version') == version else None
        if not isinstance(files, dict) or EXE not in files:
            return False
        for rel, sha in files.items():
            try:
                h = hashlib.sha256()
                with open(os.path.join(folder, *rel.split('/')), 'rb') as fh:
                    for block in iter(lambda: fh.read(MB), b''):
                        h.update(block)
            except OSError:
                return False
            if h.hexdigest() != sha:
                return False
        return True

    def ready(self):
        """The newest version that waits for its first start, or None."""
        tried, skip = self.state().get('trials') or {}, self.read('skip.txt')
        for v in reversed(self.versions()):
            if number(v) <= number(self.version):
                return None
            if v != skip and tried.get(v, 0) < MAX_TRIALS and self.complete(v):
                return v
        return None

    # ------------------------------------------------------------------ at the start of the console
    def start(self, argv, game_running=any_game_running, say=print):
        """Hand this start over to another version when there is a reason to. -> its exit code, or None: carry on here."""
        if self.trial_from or self.handed_over:
            return None
        cur = self.read('current.txt')
        if cur and cur != self.version and self.complete(cur):    # an old .exe started directly, by a shortcut for example
            code = self._run(cur, argv, HANDED_ENV, '1')
            if code is not None:
                return code
        if not self.enabled():
            return None
        new = self.ready()
        if not new or not self.writable():
            return None
        if game_running():
            say('Version %s is ready. A game is running, so it goes in at a later start.' % new)
            return None

        def count(st):
            t = st.setdefault('trials', {})
            t[new] = t.get(new, 0) + 1
        self.change_state(count)
        if new not in (self.state().get('trials') or {}):
            return None                                                # it could not be written down: don't try either
        say('Updating Loveless Mod Console %s to %s ...' % (self.version, new))
        code = self._run(new, argv, TRIAL_ENV, self.version)
        if new not in (self.state().get('trials') or {}) or self.read('current.txt') == new:
            return code                                                # it worked and took over
        if code is not None and code & 0xFFFFFFFF == CTRL_C_EXIT:
            return code                                                # the player stopped it; the next start tries again
        say('Version %s did not start properly. Nothing is lost: %s carries on.' % (new, self.version))
        return None

    def _run(self, version, argv, env_name, env_value):
        try:
            _error_boxes(False)
            p = subprocess.Popen([self.exe(version)] + list(argv), env=dict(os.environ, **{env_name: env_value}))
        except OSError:
            return None
        finally:
            _error_boxes(True)
        while True:                                                    # Ctrl+C is for the console that is running now
            try:
                return p.wait()
            except KeyboardInterrupt:
                continue

    def confirm(self):
        """This version works. The first time after an update that makes it the one the .bat files start."""
        if self.confirmed:
            return
        self.confirmed = True
        try:
            if self.trial_from:
                old = self.trial_from if valid(self.trial_from) else None
                if old and old != self.version:
                    write_line(self.path('previous.txt'), old)
                write_line(self.path('current.txt'), self.version)

                def done(st):
                    (st.get('trials') or {}).pop(self.version, None)
                    st['log'] = (st.get('log') or [])[-19:] + [{'when': int(time.time()), 'from': old, 'to': self.version}]
                self.change_state(done)
            elif not self.read('current.txt'):
                write_line(self.path('current.txt'), self.version)
            self.refresh_top()
            self.clean_up()
        except OSError:
            pass                                                       # a read-only folder: nothing to keep in order

    def refresh_top(self):
        """Bring the files next to program\\ to this version. One the player changed or deleted stays as they left it."""
        if self.read('current.txt') != self.version:
            return
        was = self.state().get('top') or self.trial_from
        if was != self.version and valid(was):
            new, old, all_done = self.path(self.version, 'top'), self.path(was, 'top'), os.path.isdir(self.path(self.version, 'top'))
            for root, _, files in os.walk(new):
                for f in files:
                    rel = os.path.relpath(os.path.join(root, f), new)
                    dest = os.path.join(self.home, rel)
                    fresh, shipped, there = _bytes(os.path.join(new, rel)), _bytes(os.path.join(old, rel)), _bytes(dest)
                    if fresh is None or (there is None and os.path.lexists(dest)):
                        all_done = False                               # locked right now: not the same as deleted
                        continue
                    if there == fresh or (there != shipped):           # already right, or theirs (None = deleted by them)
                        continue
                    try:
                        os.makedirs(os.path.dirname(dest), exist_ok=True)
                        with open(dest + '.new', 'wb') as fh:
                            fh.write(fresh)
                        os.replace(dest + '.new', dest)
                    except OSError:
                        all_done = False                               # in use: the next start tries again
            if not all_done:                                           # remember which version the rest still belongs to
                self.change_state(lambda st: st.__setitem__('top', was))
                return
        if was != self.version:
            self.change_state(lambda st: st.__setitem__('top', self.version))

    def clean_up(self):
        """Remove what no version needs any more: half downloads, and versions older than the one before this."""
        with locked(self.path('update.lock')) as mine:
            if not mine:
                return
            keep = {self.version, self.read('current.txt'), self.read('previous.txt'), self.ready()}
            for n in os.listdir(self.program):
                p = self.path(n)
                if n.startswith('old-') or re.match(r'\d+\.\d+\.\d+\.(new|zip\.part)\Z', n):
                    _remove(p)
                elif valid(n) and n not in keep and os.path.isdir(p):
                    self._discard(n)

    def _discard(self, version):
        """Rename first: Windows refuses that while a console of this version holds its folder (hold_version)."""
        aside = self.path('old-%s-%d' % (version, int(time.time() * 1000)))
        try:
            os.rename(self.path(version), aside)
        except OSError:
            return False
        _remove(aside)
        return True

    # ------------------------------------------------------------------ going online
    def allowed(self, url):
        if self.test_host and url.startswith(self.test_host + '/'):
            return True
        try:
            u = urllib.parse.urlsplit(url)
            host = (u.hostname or '').lower()
            return u.scheme == 'https' and u.port in (None, 443) and u.username is None and \
                (host == 'github.com' or host.endswith('.githubusercontent.com'))
        except ValueError:
            return False

    def _open(self, url):
        check = self.allowed

        class OnlyGitHub(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                if not check(newurl):
                    raise UpdateError('GitHub pointed to an address that is not GitHub')
                return urllib.request.HTTPRedirectHandler.redirect_request(self, req, fp, code, msg, headers, newurl)
        if not check(url):
            raise UpdateError('not a GitHub address')
        op = urllib.request.build_opener(OnlyGitHub)
        op.addheaders = [('User-Agent', 'LovelessModConsole')]         # no version, no id
        return op.open(url, timeout=TIMEOUT_S)

    def _read(self, url, limit, stop, sink):
        """Feed `sink` block by block; never more than `limit` bytes, never longer than MAX_DOWNLOAD_S. -> bytes read"""
        end, n = time.time() + MAX_DOWNLOAD_S, 0
        with self._open(url) as r:
            while True:
                if stop():
                    raise Stopped()
                if time.time() > end:
                    raise UpdateError('the download took too long')
                block = r.read(65536)
                if not block:
                    return n
                n += len(block)
                if n > limit:
                    raise UpdateError('the download is larger than announced')
                sink(block)

    def offer(self, stop=lambda: False):
        """What the latest release says about itself, checked. Any version, newer or not."""
        blocks = []
        self._read(self.base + '/latest/download/update.json', MAX_INFO, stop, blocks.append)
        try:
            d = signing.open_signed(b''.join(blocks), self.keys)
        except ValueError as e:
            raise UpdateError(str(e), tell='not ours' in str(e))
        if d.get('program') != PROGRAM:
            raise UpdateError('it is for another program', tell=True)
        if d.get('format') != 1:
            raise UpdateError('there is a new version this one cannot install by itself. Get it from %s' % SITE, tell=True)
        v = d.get('version')
        if not (valid(v) and d.get('file') == 'Loveless-Mod-Console-%s-win64.zip' % v and type(d.get('size')) is int and
                0 < d['size'] <= MAX_ZIP and re.match(r'[0-9a-f]{64}\Z', str(d.get('sha256')))):
            raise UpdateError('the update information is damaged')
        notes = d.get('notes')
        d['notes'] = [plain(x) for x in notes[:5]] if isinstance(notes, list) else []
        return d

    def fetch(self, d, stop=lambda: False):
        """Download and unpack one version next to the others. All or nothing."""
        v = d['version']
        part, new = self.path(v + '.zip.part'), self.path(v + '.new')
        try:
            if shutil.disk_usage(self.program).free < d['size'] * 6 + 50 * MB:
                raise UpdateError('there is not enough free space for version %s' % v, tell=True)
            h = hashlib.sha256()
            with open(part, 'wb') as fh:
                def sink(block):
                    h.update(block)
                    fh.write(block)
                n = self._read('%s/download/v%s/%s' % (self.base, v, d['file']), d['size'], stop, sink)
            if n != d['size']:
                raise OSError('the download was cut off')
            if h.hexdigest() != d['sha256']:
                raise UpdateError('the download is not the file that was signed', tell=True)
            _remove(new)
            self._unpack(part, new, v, stop)
            if os.path.exists(self.path(v)) and not self._discard(v):
                raise UpdateError('version %s is in use' % v)
            for i in range(40):                                        # a virus scanner may still be reading the new files
                try:
                    os.rename(new, self.path(v))
                    break
                except PermissionError:
                    if i == 39 or stop():
                        raise
                    time.sleep(0.25)
        finally:
            _remove(part)
            _remove(new)

    def _unpack(self, part, new, version, stop):
        prefix, total, seen = '%s/program/%s/' % (ZIP_ROOT, version), 0, set()
        try:
            with zipfile.ZipFile(part) as z:
                for i in z.infolist():
                    if not i.filename.startswith(prefix) or i.is_dir():
                        continue                                       # the rest is for people who unzip it by hand
                    rel = i.filename[len(prefix):]
                    total += i.file_size
                    if not NAME_RX.match(rel) or '..' in rel or total > MAX_UNPACKED or rel.lower() in seen:
                        raise UpdateError('the download holds a file that does not belong there')
                    if stop():
                        raise Stopped()
                    seen.add(rel.lower())
                    dest = os.path.join(new, *rel.split('/'))
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with z.open(i) as src, open(dest, 'wb') as fh:
                        shutil.copyfileobj(src, fh, MB)
                        fh.flush()
                        os.fsync(fh.fileno())                          # on disk before the folder gets its name
        except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, RuntimeError):
            raise UpdateError('the download is damaged')
        if not self.complete(version, new):
            raise UpdateError('the download is not complete')

    def due(self, now=None):
        now = now or time.time()
        t = self.state().get('next', 0)
        if isinstance(t, (int, float)) and t < self.next_look:
            t = self.next_look
        return not isinstance(t, (int, float)) or now >= t or t > now + EVERY_S     # the last one: the clock was set back

    def look(self, stop=lambda: False, by_hand=False):
        """One look for a new version, and its download. -> [(colour, line)] to show; empty when there is nothing to say."""
        with locked(self.path('update.lock')) as mine:
            if not mine:
                if by_hand:
                    return [('yel', 'Another console window is looking for updates already, or this folder cannot be written to.')]
                if self.writable():
                    return []
            try:
                out, wait, error = self._look(stop, by_hand), EVERY_S, None
            except Stopped:
                return [('dim', 'A game was started: the update waits until it is closed.')] if by_hand else []
            except UpdateError as e:
                out, wait, error = [('yel', 'Update not installed: %s.' % str(e).rstrip('.'))] if e.tell or by_hand else [], EVERY_S, str(e)
            except (OSError, http.client.HTTPException) as e:
                missing = isinstance(e, urllib.error.HTTPError) and e.code == 404
                error = 'no update information on the download page' if missing else 'no connection to GitHub (%s)' % plain(
                    getattr(e, 'reason', None) or e, 90)
                out, wait = [('yel', 'Nothing found: %s.' % error)] if by_hand else [], EVERY_S if missing else AGAIN_S
            now = time.time()
            self.next_look = now + wait
            self.change_state(lambda st: st.update({'looked': int(now), 'next': int(now + wait), 'error': error}))
            if by_hand:
                return out
            fresh = [x for x in out if x not in self.told]             # say a thing once per session
            self.told.update(fresh)
            return fresh

    def _look(self, stop, by_hand):
        d = self.offer(stop)
        v = d['version']
        if number(v) <= number(self.version):
            return [('grn', 'This is the newest version (%s).' % self.version)] if by_hand else []
        by_hand_line = 'Version %s is out, but this folder cannot be written to. Get it from %s' % (v, SITE)
        if not self.writable():
            return [('yel', by_hand_line)]
        st = self.state()
        if by_hand:                                                    # asked for: earlier refusals no longer count
            if self.read('skip.txt') == v:
                os.remove(self.path('skip.txt'))
            self.change_state(lambda s: [(s.get(k) or {}).pop(v, None) for k in ('trials', 'downloads')])
        elif self.read('skip.txt') == v or (st.get('trials') or {}).get(v, 0) >= MAX_TRIALS:
            return []
        elif (st.get('downloads') or {}).get(v, 0) >= MAX_DOWNLOADS:
            return [('yel', 'Version %s is out, but its download failed %d times. Get it from %s' % (v, MAX_DOWNLOADS, SITE))]
        if not self.complete(v):
            try:
                self.fetch(d, stop)
            except UpdateError:
                def count(s):
                    t = s.setdefault('downloads', {})
                    t[v] = t.get(v, 0) + 1
                self.change_state(count)
                raise
        self.change_state(lambda s: (s.setdefault('notes', {}).__setitem__(v, d['notes']), (s.get('downloads') or {}).pop(v, None)))
        return [('grn', 'Version %s is here and checked. It goes in the next time you start the console.' % v)] + \
            [('dim', '- ' + x) for x in d['notes']]

    # ------------------------------------------------------------------ what the player sees and can do
    def go_back(self):
        """Make the version before this one the current one again. -> (worked, line)"""
        cur, prev = self.read('current.txt') or self.version, self.read('previous.txt')
        if not prev or number(prev) >= number(cur) or not self.complete(prev):
            return False, 'No earlier version is kept here.'
        try:
            write_line(self.path('skip.txt'), cur)                     # else the next start would bring it straight back
            write_line(self.path('current.txt'), prev)
            write_line(self.path('previous.txt'), cur)
        except OSError as e:
            return False, 'That did not work: %s' % e
        return True, 'Version %s starts from the next time on. %s is not offered again; a later version is.' % (prev, cur)

    def news(self):
        """Lines for the top of the window: what just came in, or once: how updates work."""
        out = []
        if self.trial_from:
            out.append(('grn', 'Updated from %s to %s. Your settings and data are as they were.' % (plain(self.trial_from, 20), self.version)))
            out += [('dim', '- ' + plain(x)) for x in (self.state().get('notes') or {}).get(self.version) or []]
            out.append(('dim', 'Press + to go back to the version before, or to switch updates off.'))
        elif not self.state().get('told') and self.enabled():
            out.append(('dim', 'New versions come in by themselves, from GitHub, and only when no game runs. Press + to switch that off.'))
            self.change_state(lambda st: st.__setitem__('told', True))
        return out

    def status_lines(self):
        st, out = self.state(), []
        out.append('version          %s' % self.version)
        out.append('updates          %s' % ('on: they come in by themselves' if self.enabled() else 'off'))
        out.append('last look        %s%s' % (fmt_time(st.get('looked')), (': ' + st['error']) if st.get('error') else ''))
        new, prev, cur = self.ready(), self.read('previous.txt'), self.read('current.txt')
        if new:
            out.append('waiting          %s, goes in at the next start%s' % (new, '' if self.enabled() else ' once updates are on'))
        if cur and cur != self.version:
            out.append('next start       %s' % cur)
        elif prev and number(prev) < number(self.version):
            out.append('kept             %s, to go back to' % prev)
        if self.read('skip.txt'):
            out.append('left out         %s (you went back from it)' % self.read('skip.txt'))
        for v in self.versions():
            if number(v) > number(self.version) and (st.get('trials') or {}).get(v, 0) >= MAX_TRIALS:
                out.append('left out         %s (started %d times without getting going; n tries it again)' % (v, MAX_TRIALS))
        for e in (st.get('log') or [])[-5:]:
            out.append('updated          %s  %s to %s' % (fmt_time(e.get('when')), e.get('from') or '?', e.get('to')))
        return out


def _error_boxes(on):
    """Windows' own "a DLL was not found" box. It would stop the old version from taking over until someone clicks it away."""
    if IS_WIN:
        import ctypes
        ctypes.windll.kernel32.SetErrorMode(0 if on else 0x0001)       # SEM_FAILCRITICALERRORS, inherited by a new program


def _bytes(path):
    try:
        with open(path, 'rb') as fh:
            return fh.read()
    except OSError:
        return None


def _remove(path):
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.lexists(path):
            os.remove(path)
    except OSError:
        pass


_held = []


def hold_version(folder):
    """Keep one file of a version open as long as this process lives. A running .exe alone does not stop Windows from renaming
    its folder, and parts of the program are loaded only when needed: without this another console could clear them away."""
    try:
        _held.append(open(os.path.join(folder, 'files.json'), 'rb'))
    except OSError:
        pass


def for_this_copy(data_root):
    """The Updater of this program, or None: running from source, a build without updates, or an unknown folder layout."""
    home = config.home_dir()
    if not (IS_WIN and channel.UPDATES and channel.KEYS and channel.BASE) or home == config.app_dir():
        return None
    if os.path.basename(config.app_dir()) != VERSION:
        return None
    hold_version(config.app_dir())
    return Updater(home, VERSION, data_root, channel.BASE, channel.KEYS, channel.TEST_HOST)
