# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""The game's own crash files (xcpt <pc> <date> <time>.txt), with the extra tables Sims3SettingsSetter adds."""
import glob, os, re, time

from loveless_console.core.util import read_text
from .known import CRASH_SITES, MEMORY_FIX, S3SS_LATEST, S3SS_SITES

FULL_MB = 300                  # less free address space than this at the crash: it ran out of memory


def parse(txt):
    def g(rx, conv=str):
        m = re.search(rx, txt, re.M)
        return conv(m[1]) if m else None
    x = {'when': '%s %s' % (g(r'^date: (\S+)') or '?', (g(r'^time: (\S+)') or '?').replace('.', ':')),
         'type': g(r'^type: (\w+)') or 'unknown', 'read': g(r'(?:reading from|writing to|address) (?:address )?(0x[0-9a-f]+)'),
         'freed': 'State: MEM_FREE' in txt, 'free': g(r'^Free virtual memory: (\d+)', int), 's3ss': g(r'^S3SSVersion: (\S+)'),
         'app': g(r'^App version: (\S+)'),
         'module': None, 'offset': None}
    a = re.search(r'^address: (0x[0-9a-f]+)(?: "([^"]+)"(?::0x0001:(0x[0-9a-f]+))?)?', txt, re.M)
    if a:
        at = int(a[1], 16)
        x['module'] = os.path.basename(a[2].replace('\\', '/')) if a[2] else None
        # the file gives the place inside the first section, which starts one page into the module. That stays the same from
        # run to run, while a DLL is loaded somewhere else each time
        base = at - int(a[3], 16) - 0x1000 if a[3] else next((int(b, 16) for b, p in re.findall(r'(0x[0-9a-f]{8})[^"\n]*"([^"\n]+)"', txt[txt.find('[Modules]'):])
                     if a[2] and p.lower() == a[2].lower()), 0x400000)
        x['offset'] = at - base
    x['full'] = bool(x['free'] is not None and x['free'] < FULL_MB)
    return x


def history(user_dir):
    out = []
    for p in glob.glob(os.path.join(glob.escape(user_dir or ''), 'xcpt *.txt')):
        try:
            out.append(dict(parse(read_text(p)), file=os.path.basename(p), mtime=os.path.getmtime(p)))
        except OSError:
            pass
    return sorted(out, key=lambda x: x['mtime'])


def ver(v):
    """'1.6.3' -> (1, 6, 3), so versions compare as numbers."""
    return tuple(int(n) for n in re.findall(r'\d+', v or ''))


def key(x):
    return (x.get('app'), x['offset']) if (x['module'] or '').lower() == 'ts3w.exe' else None


def outlived(x, have):
    """True when Sims3SettingsSetter is the suspect and a newer version than the one that crashed is installed now."""
    return bool(key(x) in S3SS_SITES and have and x['s3ss'] and ver(x['s3ss']) < ver(have))


def site(x, have=None):
    """(title, explanation, fix) for one parsed crash. have: the Sims3SettingsSetter version installed now."""
    if x['full']:
        return ('Out of memory (%d MB of address space left)' % x['free'], 'The 32-bit game used up its 4 GB. More RAM does not help.',
                MEMORY_FIX)
    hit = CRASH_SITES.get(key(x))
    if hit:
        title, why, fix = hit
        if outlived(x, have):
            fix = 'This was with Sims3SettingsSetter %s and you have %s now. If it comes back: %s' % (x['s3ss'], have, fix[0].lower() + fix[1:])
        elif key(x) in S3SS_SITES and have and ver(have) < ver(S3SS_LATEST):
            fix = 'Update Sims3SettingsSetter to %s. If it comes back: %s' % (S3SS_LATEST, fix[0].lower() + fix[1:])
        return title, why, fix
    return ('%s in %s' % (x['type'].replace('_', ' ').capitalize(), x['module'] or 'unknown code'),
            'Memory was not full (%s MB free).' % (x['free'] if x['free'] is not None else '?'),
            'Compare with the last good run (u): what changed since then is the lead.')
