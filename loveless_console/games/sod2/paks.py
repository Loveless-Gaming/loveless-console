# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""State of Decay 2 pak folder, So2 Mod Loader state, the pre-flight checks and pak overlaps. Read-only; standard library only.

Layout on the developer's PC (Steam build 16535856 = Update 38, the final patch; UE 4.13 per the crash reporter; checked 2026-12-15):
  %LOCALAPPDATA%\StateOfDecay2\Saved\Paks\NNN-Name_P.pak     live mod paks, flat, pak version 3. The game also mounts paks
                                                             in sub-folders (UE4 searches Paks recursively).
  Saved\Paks\000-0ModIntegration_P.pak                       So2's generated integration pak (facility, outfit, actor hooks)
  Saved\Paks\vortex.deployment.stateofdecay2-uesortablepak.json   Vortex's old pak deployment (168 files, stale since 2026-11-11)
  Saved\Paks\AAA-<Vortex mod>\__folder_managed_by_vortex     empty Vortex leftovers (some hold other games' files)
  Saved\StateOfDecay2\Content\                               where Vortex's "cooked" mod type puts loose files
  <game>\So2-ModLoader\                                      So2 Mod Loader toolkit v1.7 (Nexus 1574)
      Logs\modloader-events.log                              one line per start / deploy
      ModLoader\profiles\<profile>.json                      mods: sourceFile, enabled, loadOrder; policy.loadOrderWinner
      ModLoader\deploy\<profile>-<platform>-manifest.json    what the last deploy put in Saved\Paks (targetName, bytes, sha256)
      ModLoader\generated\integration\<profile>-<platform>\000-0ModIntegration_P.pak
      ModLoader\Reports\deploy\<profile>-<platform>-<yyyymmdd-hhmmss>\deploy-manifest.csv   per-file actions; the
                                                             'integration' row's Error column holds the builder's messages
      ModLoader\library\mods\*.pak                           the library (164 paks)
      ModLoader\scan\out\assets.csv (File,Asset,Bytes,SHA256) + summary.json (LibrarySignature "name|bytes|ticks" lines)
      ModLoader\settings\app-settings.json                   enableModIntegration...
Pak format (v3, as SoD2 writes it): footer = magic E1 12 6F 5A, version u32, index offset u64, index size u64, SHA1 (44 bytes
at the end). Index = mount point FString, entry count, then per entry FString name + offset, size, raw size (i64), compression
u32, SHA1 of the data (20), [block count + 16-byte blocks if compressed], encrypted u8, block size u32."""
import csv, glob, hashlib, io, json, os, re, struct, time

MAGIC = struct.pack('<I', 0x5A6F12E1)
FINAL_BUILD = '16535856'
INTEGRATION = '000-0ModIntegration_P.pak'
PREFIX = re.compile(r'^(\d{3})-(.+?)\.pak$', re.I)
COOKED_EXT = ('.uasset', '.uexp', '.ubulk', '.umap', '.uptnl')
ASSET_EXT = re.compile(r'\.(uasset|uexp|ubulk|uptnl|umap)$', re.I)
VORTEX_MARK = '__folder_managed_by_vortex'
OK_STATUS = ('already-current', 'copied', 'updated', 'removed-unknown', 'removed-stale', 'removed-inactive', 'skipped')


# ---------------------------------------------------------------------------------------------------- small readers
def _ls(d):
    try:
        return sorted(os.listdir(d)) if d else []
    except OSError:
        return []


def _json(path):
    try:
        with open(path, encoding='utf-8-sig') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0


def _iso(s):
    """'2026-11-11T17:46:02' (local time) -> epoch seconds, or 0."""
    try:
        return time.mktime(time.strptime((s or '')[:19], '%Y-%m-%dT%H:%M:%S'))
    except (ValueError, OverflowError):
        return 0


def sha256(path, cache=None):
    """SHA-256 of a file; cache = {path: [size, mtime, hash]} kept between runs (pak hashing is the slow part)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = os.path.normcase(path)
    if cache is not None:
        c = cache.get(key)
        if c and c[0] == st.st_size and abs(c[1] - st.st_mtime) < 1:
            return c[2]
    h = hashlib.sha256()
    try:
        with open(path, 'rb') as fh:
            for b in iter(lambda: fh.read(1 << 20), b''):
                h.update(b)
    except OSError:
        return None
    if cache is not None:
        cache[key] = [st.st_size, st.st_mtime, h.hexdigest()]
    return h.hexdigest()


# ---------------------------------------------------------------------------------------------------- pak files
def pak_footer(path):
    """-> (version, index_offset, index_size) or None when there is no pak footer."""
    try:
        with open(path, 'rb') as fh:
            fh.seek(0, 2)
            n = fh.tell()
            fh.seek(max(0, n - 300))
            tail = fh.read()
    except OSError:
        return None
    i = tail.rfind(MAGIC)
    if i < 0 or i + 24 > len(tail):
        return None
    return struct.unpack_from('<IQQ', tail, i + 4)


def _fstr(b, o):
    n = struct.unpack_from('<i', b, o)[0]
    o += 4
    if abs(n) > len(b) - o + 2:
        raise struct.error('string length %d past the end' % n)
    if n < 0:
        s = b[o:o - 2 * n].decode('utf-16-le', 'replace')
        o += -2 * n
    else:
        s = b[o:o + n].decode('latin-1')
        o += n
    return s.rstrip('\0'), o


def pak_index(path):
    """-> (version, mount point, [(path inside the pak, size, sha1 hex)]). Raises ValueError on anything it can't read."""
    ft = pak_footer(path)
    if not ft:
        raise ValueError('no pak footer')
    ver, off, size = ft
    if ver > 4:
        raise ValueError('pak version %d (this reader knows 1-4)' % ver)
    with open(path, 'rb') as fh:
        fh.seek(off)
        b = fh.read(size)
    if len(b) != size:
        raise ValueError('index cut short')
    try:
        mount, o = _fstr(b, 0)
        cnt = struct.unpack_from('<i', b, o)[0]
        o += 4
        # an entry takes at least 53 bytes; a crafted index must not make the reader loop or fill memory
        if cnt < 0 or cnt > (len(b) - o) // 53 + 1:
            raise ValueError('index claims %d entries in %d bytes' % (cnt, len(b)))
        out = []
        for _ in range(cnt):
            start = o
            name, o = _fstr(b, o)
            _, esz, _, meth = struct.unpack_from('<qqqi', b, o)
            o += 28
            h = b[o:o + 20]
            o += 20
            if ver >= 3:
                if meth != 0:
                    nb = struct.unpack_from('<i', b, o)[0]
                    if nb < 0 or 16 * nb > len(b) - o:
                        raise ValueError('bad block count %d' % nb)
                    o += 4 + 16 * nb
                o += 5
            if o <= start or o > len(b):
                raise ValueError('index entry out of bounds')
            out.append((name, esz, h.hex()))
    except struct.error as e:
        raise ValueError('index unreadable (%s)' % e)
    return ver, mount, out


def asset_key(mount, name):
    """'../../../' + 'StateOfDecay2/Content/X.uasset' -> 'stateofdecay2/content/x' (the .uasset/.uexp/.ubulk of one asset
    together). Files outside a Content folder (each pak's own metadata.json and info.txt) -> None."""
    p = (mount + name).replace('\\', '/')
    while p.startswith('../'):
        p = p[3:]
    p = p.lstrip('/').lower()
    if '/content/' not in '/' + p:
        return None
    return ASSET_EXT.sub('', p)


# ---------------------------------------------------------------------------------------------------- So2 Mod Loader
def so2_state(so2_dir):
    """Everything the pre-flight needs from So2 Mod Loader's folder. Missing parts are None / empty."""
    ml = os.path.join(so2_dir or '', 'ModLoader')
    st = {'dir': so2_dir, 'present': bool(so2_dir) and os.path.isdir(ml), 'profiles': {}, 'manifest': None, 'key': None,
          'profile': None, 'generated': None, 'report': None, 'report_rows': [], 'settings': None, 'library': [],
          'events_profile': None, 'scan': None}
    if not st['present']:
        return st
    for f in glob.glob(os.path.join(ml, 'profiles', '*.json')):
        j = _json(f)
        if isinstance(j, dict):
            st['profiles'][j.get('name') or os.path.splitext(os.path.basename(f))[0]] = j
    mans = []
    for f in glob.glob(os.path.join(ml, 'deploy', '*-manifest.json')):
        j = _json(f)
        if isinstance(j, dict):
            mans.append((_iso(j.get('deployedAt')) or _mtime(f), f, j))
    if mans:
        _, f, j = max(mans)
        st['manifest'] = dict(j, _file=f)
        st['key'] = os.path.basename(f)[:-len('-manifest.json')]
        st['profile'] = j.get('profile')
    ev = os.path.join(so2_dir, 'Logs', 'modloader-events.log')
    try:
        with open(ev, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                m = re.search(r'Profile=([^;\r\n]+)', line)
                if m:
                    st['events_profile'] = m.group(1).strip()
    except OSError:
        pass
    if not st['profile']:
        st['profile'] = st['events_profile']
    if st['key'] is None and st['profile']:
        st['key'] = st['profile']
    gens = [d for d in glob.glob(os.path.join(ml, 'generated', 'integration', '*')) if os.path.isdir(d)]
    want = [d for d in gens if os.path.basename(d) == st['key']] or \
           [d for d in gens if st['profile'] and os.path.basename(d).startswith(st['profile'] + '-')]
    for d in want[:1]:
        p = os.path.join(d, INTEGRATION)
        if os.path.isfile(p):
            st['generated'] = p
    reps = [d for d in glob.glob(os.path.join(ml, 'Reports', 'deploy', '*')) if os.path.isdir(d)]
    if st['key']:
        reps = [d for d in reps if os.path.basename(d).startswith(st['key'] + '-')] or reps
    if reps:
        st['report'] = max(reps, key=lambda d: (os.path.basename(d)[-15:], _mtime(d)))
        try:
            with open(os.path.join(st['report'], 'deploy-manifest.csv'), encoding='utf-8-sig', newline='') as fh:
                st['report_rows'] = list(csv.DictReader(fh))
        except (OSError, csv.Error):
            pass
    st['settings'] = _json(os.path.join(ml, 'settings', 'app-settings.json'))
    lib = os.path.join(ml, 'library', 'mods')
    st['library'] = [(f, os.path.getsize(os.path.join(lib, f))) for f in _ls(lib) if f.lower().endswith('.pak')]
    summ = _json(os.path.join(ml, 'scan', 'out', 'summary.json'))
    if isinstance(summ, dict):
        sig = sorted(tuple(l.split('|')[:2]) for l in (summ.get('LibrarySignature') or '').split('\n') if '|' in l)
        now = sorted((f, str(n)) for f, n in st['library'])
        st['scan'] = {'when': summ.get('GeneratedAt'), 'current': bool(sig) and sig == now, 'assets': summ.get('Assets'),
                      'csv': os.path.join(ml, 'scan', 'out', 'assets.csv')}
    return st


def integration_messages(rows):
    """The 'integration' row of a deploy report: (status, [messages]). The builder joins its messages with spaces, each one
    starting '<NNN-Pak_P>: '."""
    for r in rows:
        if (r.get('Action') or '').lower() == 'integration':
            err = (r.get('Error') or '').strip()
            msgs = [m.strip() for m in re.split(r'\s(?=\d{3}-[^:]{1,80}: )', err) if m.strip()] if err else []
            return r.get('Status') or '', msgs
    return None, []


# ---------------------------------------------------------------------------------------------------- the live folder
def scan(paks_dir, saved_dir=None, so2_dir=None, hash_cache=None):
    """The live Saved\\Paks folder plus So2's state. hash_cache: see sha256() (None = don't hash the mod paks)."""
    sc = {'paks_dir': paks_dir, 'saved': saved_dir, 'paks': [], 'subpaks': [], 'folders': [], 'loose': [], 'cooked': [],
          'parked': [], 'vortex': None, 'vortex_cooked': None, 'exists': bool(paks_dir) and os.path.isdir(paks_dir)}
    for f in _ls(paks_dir):
        p = os.path.join(paks_dir, f)
        if os.path.isdir(p):
            files = []
            for root, _, fs in os.walk(p):
                for x in fs:
                    files.append(os.path.relpath(os.path.join(root, x), paks_dir))
            paks = [x for x in files if x.lower().endswith('.pak')]
            sc['subpaks'] += paks
            sc['loose'] += [x for x in files if x.lower().endswith(COOKED_EXT)]
            other = [x for x in files if os.path.basename(x) != VORTEX_MARK and not x.lower().endswith('.pak')
                     and not x.lower().endswith(COOKED_EXT)]
            sc['folders'].append({'name': f, 'files': len(files), 'paks': len(paks), 'other': other,
                                  'vortex': any(os.path.basename(x) == VORTEX_MARK for x in files)})
            continue
        low = f.lower()
        if low.startswith('vortex.deployment') and low.endswith('.json'):
            j = _json(p) or {}
            files = [x.get('relPath') for x in j.get('files') or [] if isinstance(x, dict)]
            sc['vortex'] = {'file': f, 'count': len(files), 'present': sum(1 for x in files if x and os.path.isfile(os.path.join(paks_dir, x))),
                            'when': (j.get('deploymentTime') or 0) / 1000.0}
            continue
        if low.endswith(COOKED_EXT):
            sc['loose'].append(f)
            continue
        if not low.endswith('.pak'):
            continue
        try:
            stt = os.stat(p)
        except OSError:
            continue
        ft = pak_footer(p)
        m = PREFIX.match(f)
        sc['paks'].append({'file': f, 'size': stt.st_size, 'mtime': stt.st_mtime, 'version': ft[0] if ft else None,
                           'prefix': m.group(1) if m else None, 'name': _norm_name(m.group(2) if m else f[:-4]),
                           'sha256': sha256(p, hash_cache) if hash_cache is not None else None})
    if saved_dir:
        content = os.path.join(saved_dir, 'StateOfDecay2', 'Content')
        for root, _, fs in os.walk(content):
            sc['cooked'] += [os.path.relpath(os.path.join(root, x), saved_dir) for x in fs]
        for name in ('StateOfDecay2_off', 'Cooked'):
            n = sum(len(fs) for _, _, fs in os.walk(os.path.join(saved_dir, name)))
            if n:
                sc['parked'].append('%s (%d files)' % (name, n))
        vc = os.path.join(saved_dir, 'vortex.deployment.stateofdecay2-cooked.json')
        if os.path.isfile(vc):
            j = _json(vc) or {}
            sc['vortex_cooked'] = len(j.get('files') or [])
    sc['so2'] = so2_state(so2_dir)
    return sc


def _norm_name(s):
    """'Brian's No Mission Timers_P' / '500-KnowledgeModsPack_P_P' -> a name to spot one mod under two prefixes."""
    s = re.sub(r'(_P)+$', '', s, flags=re.I)
    s = re.sub(r'^\d{3}-', '', s)
    return re.sub(r'[\W_]+', '', s).lower()


# ---------------------------------------------------------------------------------------------------- pre-flight
def findings(sc, build=None, dumps=None):
    """-> [(level, title, detail, fix, items, id)]. dumps: [(file, label)] of the crash dumps in Saved\\Logs, newest last."""
    F = []
    add = lambda *a: F.append(a)
    so2 = sc.get('so2') or {}
    man = so2.get('manifest') or {}
    paks = sc['paks']
    live = {p['file'].lower(): p for p in paks}
    if not sc['exists']:
        add('error', 'No Saved\\Paks folder', sc.get('paks_dir') or '?', 'Start the game once, or deploy with So2 Mod Loader.', [], 'nopaks')
        return F
    total = sum(p['size'] for p in paks)
    add('info', '%d pak(s) in Saved\\Paks (%.0f MB)%s' % (len(paks), total / 1048576.0,
                                                     ('; So2 profile %s, last deploy %s' % (so2.get('profile'), (man.get('deployedAt') or '?').replace('T', ' ')))
                                                     if so2.get('profile') else ''), '', '', [], 'summary')
    if build and build != FINAL_BUILD:
        add('warn', 'Game build %s is not %s (Update 38, the final patch)' % (build, FINAL_BUILD),
            'SoD2 gets no more patches; a different build means Steam changed the game (a beta branch?). Paks made for '
            'Update 38 may not match.', 'Check the Betas tab in Steam: it should be "None".', [], 'build')
    # pak versions
    bad = [p for p in paks if p['version'] is None]
    if bad:
        add('error', '%d file(s) named .pak are not readable paks' % len(bad), 'No pak footer: cut short, or not a pak.',
            'Re-download or remove them.', [p['file'] for p in bad], 'notpak')
    odd = [p for p in paks if p['version'] not in (None, 3)]
    if odd:
        add('warn', '%d pak(s) are not pak version 3' % len(odd),
            'Every working SoD2 mod pak seen is version 3 (UE 4.13). A pak packed for a newer engine most likely does not '
            'mount (inferred, not tested in the game).',
            'Repack with repak for version 3, or remove.', ['%s: version %s' % (p['file'], p['version']) for p in odd], 'version')
    # sub-folders
    if sc['subpaks']:
        add('warn', '%d pak(s) in sub-folders of Saved\\Paks' % len(sc['subpaks']),
            'UE4 searches the Paks folder recursively, so the game most likely mounts these too (inferred), but So2 Mod '
            'Loader neither deploys nor orders them: they load outside the numbered order.', 'Move them into the So2 library and deploy, or out of Paks.',
            sc['subpaks'], 'subpaks')
    left = [f for f in sc['folders'] if not f['paks']]
    if left:
        stray = [f for f in left if f['other']]
        add('info', '%d leftover folder(s) in Saved\\Paks with no paks%s' % (
            len(left), ('; %d hold other files' % len(stray)) if stray else ''),
            'Vortex leftovers (%d have Vortex\'s %s marker). The game ignores them.' % (sum(1 for f in left if f['vortex']), VORTEX_MARK),
            'Harmless; delete them by hand if you want a clean folder (never with Vortex Purge).',
            ['%s: %s' % (f['name'], ', '.join(os.path.basename(x) for x in f['other'][:4])) for f in stray], 'leftover')
    if sc['loose']:
        add('warn', '%d loose cooked file(s) in Saved\\Paks' % len(sc['loose']),
            'Loose .uasset/.uexp files belong inside a pak; the game is not known to read them from the Paks folder.',
            'Pack them or remove them.', sc['loose'][:40], 'loose')
    if sc['cooked']:
        add('warn', '%d loose cooked file(s) in Saved\\StateOfDecay2\\Content' % len(sc['cooked']),
            'Vortex\'s "cooked" mod type deploys here; loose files replace the game\'s own assets outside So2\'s order and '
            'its overlap checks.', 'Know which mod they belong to; move the folder aside (as StateOfDecay2_off) to test without them.',
            sc['cooked'][:40], 'cooked')
    if sc['parked']:
        add('info', 'Parked folders in Saved: %s' % ', '.join(sc['parked']), 'Kept aside by hand; not a folder Vortex deploys to.',
            '', [], 'parked')
    # integration pak
    integ = live.get(INTEGRATION.lower())
    settings = so2.get('settings') or {}
    wants = settings.get('enableModIntegration', True) and so2.get('present')
    in_man = any((f.get('kind') == 'integration') for f in man.get('files') or [])
    if wants and not integ:
        add('error', '%s is missing from Saved\\Paks' % INTEGRATION,
            'So2 Mod Loader has mod integration on%s. Without it the facility, outfit and actor hooks it generates are not '
            'in the game.' % (' and its last deploy put this pak there' if in_man else ''),
            'Deploy the profile again in So2 Mod Loader (it rebuilds and copies the pak).', [], 'integration_missing')
    elif integ and so2.get('generated'):
        gen = so2['generated']
        live_h = sha256(os.path.join(sc['paks_dir'], integ['file']))
        gen_h = sha256(gen)
        if live_h and gen_h and live_h != gen_h:
            add('warn', '%s differs from the one So2 generated last' % INTEGRATION,
                'Live copy %s, generated %s.' % (time.strftime('%Y-%m-%d %H:%M', time.localtime(integ['mtime'])),
                                                 time.strftime('%Y-%m-%d %H:%M', time.localtime(_mtime(gen)))),
                'Deploy the profile again in So2 Mod Loader.', [], 'integration_stale')
    prof = (so2.get('profiles') or {}).get(so2.get('profile') or '') or {}
    if integ and prof and _iso(prof.get('updatedAt')) > integ['mtime'] + 60:
        add('warn', 'The So2 profile changed after the integration pak was built',
            'Profile %s updated %s; integration pak from %s.' % (so2['profile'], (prof.get('updatedAt') or '').replace('T', ' '),
                                                                 time.strftime('%Y-%m-%d %H:%M', time.localtime(integ['mtime']))),
            'Deploy the profile again so the integration matches the enabled mods.', [], 'integration_old')
    # prefixes
    by_pre, by_name = {}, {}
    for p in paks:
        if p['prefix']:
            by_pre.setdefault(p['prefix'], []).append(p['file'])
        by_name.setdefault(p['name'], []).append(p['file'])
    dup = ['%s: %s' % (k, ', '.join(v)) for k, v in sorted(by_pre.items()) if len(v) > 1]
    if dup:
        add('warn', '%d number prefix(es) used by more than one pak' % len(dup),
            'Two paks with one prefix load in name order; So2 gives every mod its own number.', 'Renumber in So2 Mod Loader.',
            dup, 'prefix_dup')
    twice = ['%s' % ', '.join(v) for k, v in sorted(by_name.items()) if len(v) > 1 and k]
    if twice:
        add('warn', '%d mod(s) deployed twice under different numbers' % len(twice),
            'The higher number wins; the other copy only costs load time, unless they are different versions.',
            'Keep one copy.', twice, 'name_dup')
    nopre = [p['file'] for p in paks if not p['prefix']]
    if nopre:
        add('info', '%d pak(s) without a NNN- number prefix' % len(nopre), 'They sort by name among the numbered paks.', '',
            nopre, 'noprefix')
    # live folder against So2's last deploy
    if man:
        want = {f.get('targetName', '').lower(): f for f in man.get('files') or [] if f.get('targetName')}
        missing = sorted(f['targetName'] for k, f in want.items() if k not in live and f.get('kind') != 'integration')
        extra = sorted(p['file'] for k, p in live.items() if k not in want)
        changed = sorted(f['targetName'] for k, f in want.items() if k in live and f.get('kind') != 'integration' and
                         f.get('bytes') is not None and
                         (live[k]['size'] != f['bytes'] or (live[k]['sha256'] and f.get('targetSha256') and
                                                           live[k]['sha256'] != f['targetSha256'])))
        if missing:
            add('error', '%d pak(s) of the last So2 deploy are missing from Saved\\Paks' % len(missing),
                'Deploy of %s (%s) put them there; something removed them since.' % (man.get('profile'), (man.get('deployedAt') or '').replace('T', ' ')),
                'Deploy the profile again, or disable those mods in So2.', missing, 'deploy_missing')
        if extra:
            add('warn', '%d pak(s) in Saved\\Paks that So2 did not deploy' % len(extra),
                'Copied by hand or by another tool. So2\'s next deploy removes unknown .pak files unless they were imported into the profile.',
                'Add them to the So2 library and profile, or move them out.', extra, 'deploy_extra')
        if changed:
            add('warn', '%d pak(s) differ from what So2 deployed' % len(changed),
                'Same name, different size%s.' % (' or SHA-256' if any(p['sha256'] for p in paks) else ''),
                'Deploy the profile again (So2 overwrites them from its library).', changed, 'deploy_changed')
        if prof:
            enabled = {os.path.basename(m.get('sourceFile') or '').lower() for m in prof.get('mods') or [] if m.get('enabled')}
            deployed = {os.path.basename(f.get('sourceFile') or '').lower() for f in man.get('files') or [] if f.get('kind') == 'mod'}
            pend_on, pend_off = sorted(enabled - deployed), sorted(deployed - enabled)
            if pend_on or pend_off:
                add('warn', 'So2 profile %s differs from its last deploy' % so2.get('profile'),
                    '%d enabled but not deployed, %d deployed but now disabled.' % (len(pend_on), len(pend_off)),
                    'Deploy the profile in So2 Mod Loader.', ['on, not deployed: ' + x for x in pend_on] + ['deployed, now off: ' + x for x in pend_off],
                    'profile_pending')
            off = [os.path.basename(m.get('sourceFile') or '') for m in prof.get('mods') or [] if not m.get('enabled')]
            if off:
                add('info', '%d mod(s) off in So2 profile %s' % (len(off), so2.get('profile')), '', '', off, 'profile_off')
            pol = (prof.get('policy') or {}).get('loadOrderWinner')
            if pol and pol != 'highest-number-wins':
                add('info', 'So2 load-order policy is %s' % pol, 'The overlap report (U) assumes the highest number wins.', '', [], 'policy')
    elif so2.get('present'):
        add('warn', 'So2 Mod Loader is installed but has no deploy manifest', 'Saved\\Paks was not deployed by So2.',
            'Deploy a profile in So2 Mod Loader, or ignore if you manage paks by hand.', [], 'no_manifest')
    # last deploy report
    status, msgs = integration_messages(so2.get('report_rows') or [])
    if so2.get('report'):
        fails = [r for r in so2['report_rows'] if (r.get('Action') or '').lower() != 'integration' and
                 ((r.get('Status') or '').lower() not in OK_STATUS or (r.get('Error') or '').strip())]
        if fails:
            add('error', 'The last So2 deploy reported %d failure(s)' % len(fails), os.path.basename(so2['report']),
                'Read the deploy report in So2 Mod Loader.', ['%s: %s %s' % (r.get('TargetName'), r.get('Status'), r.get('Error') or '')
                                                          for r in fails[:30]], 'deploy_fail')
        if status is not None:
            skipped = [m for m in msgs if 'skipped' in m.lower()]
            add('info' if not skipped else 'warn',
                'Last deploy\'s integration: %s, %d message(s)%s' % (status or '?', len(msgs), (', %d skipped' % len(skipped)) if skipped else ''),
                'From %s. A skipped hook means a mod points at an asset no active pak has (that part of the mod is not wired in).'
                % os.path.basename(so2['report']), '', msgs, 'integration_msgs')
    # Vortex
    vx = sc.get('vortex')
    if vx:
        add('warn', 'Vortex still holds a SoD2 pak deployment (%d files)' % vx['count'],
            '%s in Saved\\Paks, from %s; %d of its files are still there. So2 Mod Loader owns this folder now: a Vortex Deploy '
            'or Purge of the pak mod type would add or delete paks behind So2\'s back.' % (
                vx['file'], time.strftime('%Y-%m-%d', time.localtime(vx['when'])) if vx['when'] else '?', vx['present']),
            'Never Deploy or Purge SoD2 paks in Vortex; better, stop managing SoD2 in Vortex.', [], 'vortex')
    if sc.get('vortex_cooked'):
        add('info', 'Vortex cooked-files deployment lists %d file(s)' % sc['vortex_cooked'], 'Saved\\vortex.deployment.stateofdecay2-cooked.json.',
            '', [], 'vortex_cooked')
    scn = so2.get('scan')
    if scn and not scn['current']:
        add('info', 'So2\'s asset scan (%s) is older than its library' % (scn['when'] or '?').replace('T', ' '),
            'The overlap report (U) reads the live paks itself, so this only matters inside So2\'s Conflict Resolver.',
            'Re-scan in So2\'s Conflict Resolver before using its conflict view.', [], 'scan_stale')
    if dumps:
        add('info', '%d crash dump(s) in Saved\\Logs' % len(dumps), 'Newest last. m lists them in full.', '',
            ['%s  %s' % d for d in dumps[-6:]], 'dumps')
    return F


# ---------------------------------------------------------------------------------------------------- overlaps
def read_indexes(paks_dir, files):
    """-> ({pak file: [(asset key, sha1)]}, {pak file: error})."""
    idx, bad = {}, {}
    for f in files:
        try:
            _, mount, entries = pak_index(os.path.join(paks_dir, f))
        except (OSError, ValueError) as e:
            bad[f] = str(e)
            continue
        rows = []
        for name, _, h in entries:
            k = asset_key(mount, name)
            if k:
                rows.append((k, name.rsplit('.', 1)[-1].lower(), h))
        idx[f] = rows
    return idx, bad


def so2_rows(csv_path, manifest, wanted):
    """Fallback for paks this reader could not open: So2's scan rows, mapped from library file to live target name."""
    to_live = {(f.get('sourceFile') or '').lower(): f.get('targetName') for f in (manifest or {}).get('files') or []}
    out = {}
    try:
        with open(csv_path, encoding='utf-8-sig', newline='') as fh:
            for r in csv.DictReader(fh):
                live = to_live.get((r.get('File') or '').lower())
                if live in wanted:
                    k = asset_key('', r.get('Asset') or '')
                    if k:
                        out.setdefault(live, []).append((k, (r.get('Asset') or '').rsplit('.', 1)[-1].lower(), r.get('SHA256') or ''))
    except (OSError, csv.Error):
        pass
    return out


def overlaps(sc):
    """Assets two or more live paks both contain. -> (lines, data). The winner is the pak that sorts last (highest number):
    So2's policy 'highest-number-wins' and the SoD2 modding convention (later name loads on top); not checked inside the engine."""
    files = sorted(p['file'] for p in sc['paks'])
    idx, bad = read_indexes(sc['paks_dir'], files)
    so2 = sc.get('so2') or {}
    scn = so2.get('scan')
    used_csv = []
    if bad and scn and scn['current']:
        extra = so2_rows(scn['csv'], so2.get('manifest'), set(bad))
        for f, rows in extra.items():
            idx[f] = rows
            used_csv.append(f)
            bad.pop(f, None)
    assets = {}
    for f in files:
        per = {}
        for k, ext, h in idx.get(f) or []:
            per.setdefault(k, []).append('%s:%s' % (ext, h))
        for k, hs in per.items():
            assets.setdefault(k, []).append((f, '|'.join(sorted(hs))))
    groups, total, same = {}, 0, 0
    for k, prov in assets.items():
        if len(prov) < 2:
            continue
        total += 1
        ident = len({h for _, h in prov}) == 1
        same += ident
        key = tuple(f for f, _ in prov)
        g = groups.setdefault(key, {'differ': [], 'same': 0})
        if ident:
            g['same'] += 1
        else:
            g['differ'].append(k)
    out = ['read %d of %d pak(s): %s assets%s%s' % (len(idx), len(files), format(len(assets), ','),
                                                 ('; read from So2\'s scan: %s' % ', '.join(used_csv)) if used_csv else '',
                                                 ('; unreadable: %s' % ', '.join('%s (%s)' % kv for kv in sorted(bad.items()))) if bad else '')]
    differ = total - same
    if not total:
        return out + ['No asset is in more than one pak.'], {'groups': groups, 'total': 0, 'differ': 0}
    out.append('%s asset(s) in more than one pak: %s differ (the winner\'s copy is used), %s identical (harmless).' % (
        format(total, ','), format(differ, ','), format(same, ',')))
    out.append('Winner = the pak with the highest number (So2 policy highest-number-wins).')
    for key, g in sorted(groups.items(), key=lambda kv: (-len(kv[1]['differ']), kv[0])):
        if not g['differ']:
            continue
        out.append('')
        out.append('%s     winner: %s' % ('  <  '.join(key), key[-1]))
        out.append('  %d differ%s' % (len(g['differ']), (', %d identical' % g['same']) if g['same'] else ''))
        out += ['    ' + a for a in sorted(g['differ'])[:8]]
        if len(g['differ']) > 8:
            out.append('    ... and %d more' % (len(g['differ']) - 8))
    ident_only = sum(1 for g in groups.values() if not g['differ'])
    if ident_only:
        out.append('')
        out.append('%d more pak group(s) share only identical assets.' % ident_only)
    return out, {'groups': groups, 'total': total, 'differ': differ, 'bad': bad, 'csv': used_csv}
