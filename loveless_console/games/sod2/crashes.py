# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""State of Decay 2 crash records. The game writes no useful text log: the crash reporter's minidump is the record.

  Saved\Logs\unreal-v0-<launch time>.dmp      one per crash. The name carries the LAUNCH time (2026.12.15-12.22.24); the
                                              crash time is the file's mtime / the dump header (12:26:09, uptime 3:48).
  Saved\Logs\UE4CC-Windows-<id>\              crash reporter folders (only CrashReportClient.ini on the developer's PC)
  Saved\<pid>.CrashContext.json               the crash reporter's context: map, uptime, save file, exception text
Known signatures on build 16535856 (Update 38), from the developer's dumps of 2026-11-11 and 2026-12-15:
  exe+0x73a37f   save data: crashes when hovering certain survivors; reproduced with every mod pak removed (2026-11-11).
  exe+0x469ef1   ACCESS_VIOLATION read at 0x129 (a null object + 0x129) the moment the base menu opens; six times on
                 2026-11-11 after So2 Mod Loader went in, and again in the 2026-12-15 baseline test. Under investigation."""
import glob, json, os, re, time

EXE = 'StateOfDecay2-Win64-Shipping.exe'
SAVE_OFF = 0x73a37f
BASEMENU_OFF = 0x469ef1


def _exe(d):
    return (d.get('module') or '').lower() == EXE.lower()


FAMILIES = [
    ('SOD2-save', lambda d: _exe(d) and d.get('offset') == SAVE_OFF,
     'Known save-data crash (exe+0x73a37f)',
     'The game crashed reading a save\'s survivor data, the crash that comes when hovering certain survivors. It '
     'reproduces with every mod pak removed, so it lives in the save, not in a mod.',
     'Not a mod problem: avoid hovering those survivors in that community, or play another save. The console keeps copies of '
     'every save it sees written (data\\sod2\\saves).'),
    ('SOD2-basemenu', lambda d: _exe(d) and d.get('offset') == BASEMENU_OFF,
     'Known base-menu crash (exe+0x469ef1, null read)',
     'The game read from a missing object (address 0x129) the moment the base menu opened. Known with '
     'So2 Mod Loader\'s integration pak installed; the exact cause is not known yet.',
     'The main suspect is So2\'s generated 000-0ModIntegration_P.pak, which wires facilities into that menu; '
     'disabling single facility mods does not change it.'),
]

NOTES = [(('crashreportclient',), 'The crash reporter itself is on the stack.')]


def label(info):
    """One short label for a dump info dict: the known signature's name, or module+offset."""
    if info.get('family') == 'SOD2-save':
        return 'save-data crash (exe+0x73a37f)'
    if info.get('family') == 'SOD2-basemenu':
        return 'base-menu crash (exe+0x469ef1)'
    if info.get('module'):
        av = (' %s 0x%x' % (info['av_kind'], info['av_addr'])) if info.get('av_kind') else ''
        return '%s %s+0x%x%s' % (info.get('code_name', '?'), info['module'], info.get('offset', 0), av)
    return info.get('family_title') or info.get('error') or '?'


def context_for(saved_dir, t, window_s=300):
    """The crash reporter's <pid>.CrashContext.json written closest to time t (within window_s) -> dict, or None."""
    best = None
    for f in glob.glob(os.path.join(saved_dir or '', '*.CrashContext.json')):
        try:
            mt = os.path.getmtime(f)
        except OSError:
            continue
        if abs(mt - t) <= window_s and (best is None or abs(mt - t) < abs(best[0] - t)):
            best = (mt, f)
    if not best:
        return None
    try:
        with open(best[1], encoding='utf-8-sig', errors='replace') as fh:
            data = (json.load(fh) or {}).get('data') or {}
    except (OSError, ValueError):
        return None
    exc = ((data.get('body') or {}).get('trace') or {}).get('exception') or {}
    save = (data.get('game_savegame_path') or '').replace('\\', '/').rsplit('/', 1)[-1]
    return {'file': os.path.basename(best[1]), 'map': data.get('game_map') or '', 'uptime': data.get('game_uptime') or '',
            'save': save, 'exception': exc.get('description') or '', 'version': data.get('game_version') or '',
            'code_version': data.get('code_version') or ''}


def context_reader(dump):
    """Dump reader for core.dumps: adds the crash reporter's map, uptime and save (no machine or account ids)."""
    saved = os.path.dirname(os.path.dirname(dump.path))
    c = context_for(saved, dump.info.get('mtime') or 0)
    if not c:
        return []
    out = ['crash report %s: map %s, game up %s%s' % (c['file'], c['map'] or '?', (c['uptime'] or '?').split('.')[0],
                                                    (', save %s' % c['save']) if c['save'] else '')]
    if c['version']:
        out.append('engine %s, code version %s' % (c['version'], c['code_version'] or '?'))
    return out


def launch_time(filename):
    """'unreal-v0-2026.12.15-12.22.24.dmp' -> epoch seconds of the launch, or None."""
    m = re.search(r'(\d{4})\.(\d\d)\.(\d\d)-(\d\d)\.(\d\d)\.(\d\d)', filename or '')
    if not m:
        return None
    y, mo, d, h, mi, s = (int(x) for x in m.groups())
    return time.mktime((y, mo, d, h, mi, s, 0, 0, -1))


class DumpWatch:
    """Notices a new unreal-v0-*.dmp while the console runs (the crash reporter writes it over a few seconds while the game
    is still up). poll() -> [path] once each file has stopped growing."""

    def __init__(self, folder, pattern='unreal-v0-*.dmp'):
        self.folder, self.pattern = folder, pattern
        self.known = set(self._list())
        self.sizes = {}

    def _list(self):
        return [os.path.basename(p) for p in glob.glob(os.path.join(self.folder or '', self.pattern))]

    def poll(self):
        out = []
        for f in self._list():
            if f in self.known:
                continue
            p = os.path.join(self.folder, f)
            try:
                n = os.path.getsize(p)
            except OSError:
                continue
            if n and self.sizes.get(f) == n:
                self.known.add(f)
                self.sizes.pop(f, None)
                out.append(p)
            else:
                self.sizes[f] = n
        return out
