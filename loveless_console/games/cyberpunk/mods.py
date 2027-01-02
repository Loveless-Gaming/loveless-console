# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""Read-only look at a Cyberpunk 2077 install: game version, mod frameworks, what each mod folder holds.

Game version, without win32 APIs:
  * the exe's PE version resource (VS_FIXEDFILEINFO, found by its 0xFEEF04BD signature; the resource section is near the end
    of the 87 MB exe, so the file is searched backwards in 8 MB steps: about 5 ms) plus its "ProductVersion" string (the patch,
    e.g. "2.51"; CONFIRMED on the 2026-12-08 exe: file 3.0.88.65183, product "2.51");
  * steamapps\appmanifest_1091500.acf: buildid, TargetBuildID (an update or branch switch in progress) and the BetaKey
    (the branch picked under Properties > Game Versions & Betas)."""
import os, re, struct, time

from loveless_console.core import paths as P

APPID = '1091500'
EXE = os.path.join('bin', 'x64', 'Cyberpunk2077.exe')

# patch -> what the modding frameworks need. Steam build ids are from SteamDB (public branch history); 2.31's was not recorded.
BUILDS = [
    {'patch': '2.31', 'file': '3.0.80.51928', 'build': None, 'note': 'an older patch; its Steam build id is not recorded'},
    {'patch': '2.5', 'file': '3.0.88.46235', 'build': '26161058', 'note': 'Steam branch 2_5_old; current RED4ext/CET/redscript '
                                                                       'releases support it'},
    {'patch': '2.51', 'file': '3.0.88.65183', 'build': '27201887', 'note': 'RED4ext 1.31.1 fails here ("Could not attach the hook '
                                                                        '... Detour error code"); wait for a RED4ext update'},
]
SUPPORTED = ('2.5',)            # the patch the mod list is pinned to (the NCR collection update targets 2.5)
# patch -> (the last RED4ext seen failing on it, as of date). A newer RED4ext may support it: then it is a warning to check
# the release notes, not an error for ever (2026-12-31 audit).
BROKEN_WITH = {'2.51': ('1.31.1', '2026-12-08')}

FRAMEWORKS = [  # (label, relative path, needed for, fix when missing)
    ('RED4ext', r'red4ext\RED4ext.dll', 'ArchiveXL, TweakXL, Codeware and every RED4ext plugin', 'Install RED4ext (Nexus 2380).'),
    ('RED4ext loader (winmm.dll)', r'bin\x64\winmm.dll', 'RED4ext to start with the game', 'Reinstall RED4ext: it ships bin\\x64\\winmm.dll.'),
    ('Cyber Engine Tweaks', r'bin\x64\plugins\cyber_engine_tweaks.asi', 'CET (Lua) mods', 'Install CET (Nexus 107).'),
    ('CET loader (version.dll)', r'bin\x64\version.dll', 'CET to start with the game', 'Reinstall CET: it ships bin\\x64\\version.dll.'),
    ('redscript (scc)', r'engine\tools\scc.exe', 'every r6\\scripts mod', 'Install redscript (Nexus 1511).'),
    ('ArchiveXL', r'red4ext\plugins\ArchiveXL\ArchiveXL.dll', '.xl files in archive\\pc\\mod', 'Install ArchiveXL (Nexus 4198).'),
    ('TweakXL', r'red4ext\plugins\TweakXL\TweakXL.dll', 'r6\\tweaks', 'Install TweakXL (Nexus 4197).'),
    ('Codeware', r'red4ext\plugins\Codeware\Codeware.dll', 'most UI and script mods', 'Install Codeware (Nexus 7780).'),
]


def _ls(d):
    try:
        return sorted(os.listdir(d)) if d else []
    except OSError:
        return []


def _isdir(*p):
    return os.path.isdir(os.path.join(*p))


# ------------------------------------------------------------------ versions
def pe_version(path):
    """-> {'file': 'a.b.c.d', 'product': 'a.b.c.d', 'product_str': '2.51'} from the exe's version resource, or {}."""
    try:
        size = os.path.getsize(path)
        step = 8 << 20
        with open(path, 'rb') as fh:
            pos = max(0, size - step)
            while True:
                fh.seek(pos)
                data = fh.read(step + 64)
                i = data.rfind(b'\xbd\x04\xef\xfe')
                if i >= 0 and i + 24 <= len(data):
                    break
                if pos == 0:
                    return {}
                pos = max(0, pos - step)
    except OSError:
        return {}
    _sig, _sv, fms, fls, pms, pls = struct.unpack_from('<6I', data, i)
    out = {'file': '%d.%d.%d.%d' % (fms >> 16, fms & 0xFFFF, fls >> 16, fls & 0xFFFF),
           'product': '%d.%d.%d.%d' % (pms >> 16, pms & 0xFFFF, pls >> 16, pls & 0xFFFF)}
    key = 'ProductVersion'.encode('utf-16-le') + b'\0\0'
    j = data.find(key, i)
    if j >= 0:
        s = j + len(key)
        while data[s:s + 2] == b'\0\0':
            s += 2
        v = data[s:s + 64].decode('utf-16-le', 'replace').split('\0')[0].strip()
        if re.fullmatch(r'[\w.\- ]{1,24}', v):
            out['product_str'] = v
    return out


def manifest(steam_root=None, acf=None):
    """-> {'build', 'target', 'branch', 'updating'} from appmanifest_1091500.acf ({} when not found)."""
    st = {}
    if acf:
        try:
            with open(acf, encoding='utf-8', errors='replace') as fh:
                st = P.parse_vdf(fh.read()).get('AppState', {})
        except OSError:
            st = {}
    else:
        st = P.steam_app_manifest(APPID, steam_root)
    if not st:
        return {}
    uc = st.get('UserConfig') or {}
    mc = st.get('MountedConfig') or {}
    flags = int(st.get('StateFlags') or 0) if str(st.get('StateFlags') or '0').isdigit() else 0
    build, target = st.get('buildid') or '', st.get('TargetBuildID') or ''
    return {'build': build, 'target': target if target and target != '0' else '',
            'branch': uc.get('BetaKey') or mc.get('BetaKey') or 'public',
            'updating': bool(target and target not in ('0', build)) or bool(flags & (2 | 1024))}   # 2 update required, 1024 running


def identify(file_ver=None, build=None):
    """-> the BUILDS row for a file version or Steam build id (file version wins), or None."""
    for b in BUILDS:
        if file_ver and b['file'] == file_ver:
            return b
    for b in BUILDS:
        if build and b['build'] == str(build):
            return b
    return None


# ------------------------------------------------------------------ scan
def scan(game, cet_dir=None):
    """Everything the pre-flight and the M key show. Read-only; a few thousand stat calls."""
    out = {'game': game, 'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'frameworks': {}, 'plugins': [], 'cet': [], 'scripts': [],
           'tweaks': [], 'archives': 0, 'xl': 0, 'archive_files': [], 'redmods': [], 'exe': {}, 'cache': {}}
    if not game or not os.path.isdir(game):
        return out
    for label, rel, _need, _fix in FRAMEWORKS:
        p = os.path.join(game, rel)
        out['frameworks'][label] = os.path.isfile(p)
    exe = os.path.join(game, EXE)
    if os.path.isfile(exe):
        out['exe'] = dict(pe_version(exe), mtime=os.path.getmtime(exe), path=exe)
    r4 = os.path.join(game, 'red4ext', 'RED4ext.dll')
    if os.path.isfile(r4):
        out['red4ext_version'] = pe_version(r4).get('file')
    pl = os.path.join(game, 'red4ext', 'plugins')
    for n in _ls(pl):
        d = os.path.join(pl, n)
        if not os.path.isdir(d):
            continue
        dlls = [f for f in _ls(d) if f.lower().endswith('.dll')]
        out['plugins'].append({'name': n, 'dlls': dlls})
    cet = cet_dir or os.path.join(game, 'bin', 'x64', 'plugins', 'cyber_engine_tweaks', 'mods')
    for n in _ls(cet):
        d = os.path.join(cet, n)
        if os.path.isdir(d):
            init = os.path.isfile(os.path.join(d, 'init.lua'))
            deep = [] if init else [x for x in _ls(d) if os.path.isfile(os.path.join(d, x, 'init.lua'))]
            out['cet'].append({'name': n, 'init': init, 'deep': deep})
    sd = os.path.join(game, 'r6', 'scripts')
    out['scripts'] = [n for n in _ls(sd) if n != '__folder_managed_by_vortex']
    td = os.path.join(game, 'r6', 'tweaks')
    out['tweaks'] = [n for n in _ls(td) if n != '__folder_managed_by_vortex']
    ad = os.path.join(game, 'archive', 'pc', 'mod')
    for n in _ls(ad):
        lo = n.lower()
        if lo.endswith('.archive'):
            out['archives'] += 1
            out['archive_files'].append(n)
        elif lo.endswith('.xl'):
            out['xl'] += 1
            out['archive_files'].append(n)
    md = os.path.join(game, 'mods')
    for n in _ls(md):
        if os.path.isfile(os.path.join(md, n, 'info.json')):
            out['redmods'].append(n)
    # the compiled mod scripts: r6\cache\final.redscripts.modded (seen 2026-08-16) or, with the REDmod/Vortex deploy layout,
    # files under r6\cache\modded\ (the folder seen 2026-12-12; its contents are INFERRED)
    cache = os.path.join(game, 'r6', 'cache')
    for f in ('final.redscripts', 'final.redscripts.modded', 'tweakdb.bin', 'tweakdb_ep1.bin'):
        p = os.path.join(cache, f)
        if os.path.isfile(p):
            out['cache'][f] = os.path.getmtime(p)
    for f in _ls(os.path.join(cache, 'modded')):
        p = os.path.join(cache, 'modded', f)
        if os.path.isfile(p) and f.lower().startswith('final.redscripts'):
            out['cache']['modded\\' + f] = os.path.getmtime(p)
    return out


def mod_names(sc):
    """Every mod-ish name on disk (folders and loose files), for the find key: [(kind, name)]."""
    rows = [('plugin', p['name']) for p in sc.get('plugins') or []]
    rows += [('cet', c['name']) for c in sc.get('cet') or []]
    rows += [('script', n) for n in sc.get('scripts') or []]
    rows += [('tweak', n) for n in sc.get('tweaks') or []]
    rows += [('archive', n) for n in sc.get('archive_files') or []]
    rows += [('redmod', n) for n in sc.get('redmods') or []]
    return rows


def find(game, needle, cet_dir=None, limit=400):
    """Files under the mod folders whose path contains needle (case-insensitive): [(kind, relative path)]."""
    needle = needle.lower()
    roots = [('plugin', os.path.join('red4ext', 'plugins')), ('script', os.path.join('r6', 'scripts')),
             ('tweak', os.path.join('r6', 'tweaks')), ('archive', os.path.join('archive', 'pc', 'mod')), ('redmod', 'mods'),
             ('cet', os.path.relpath(cet_dir, game) if cet_dir else os.path.join('bin', 'x64', 'plugins', 'cyber_engine_tweaks', 'mods'))]
    hits = []
    for kind, rel in roots:
        base = os.path.join(game, rel)
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith('__')]
            for f in dirs + files:
                full = os.path.join(root, f)
                r = os.path.relpath(full, game)
                if needle in r.lower():
                    hits.append((kind, r))
                    if len(hits) >= limit:
                        return hits
    return hits


# ------------------------------------------------------------------ findings
def _vkey(v):
    try:
        return tuple(int(x) for x in str(v).split('.')[:3])
    except ValueError:
        return None


def findings(sc, mf):
    """-> [(level, title, detail, fix, items, id)] from a scan and the Steam manifest."""
    F = []
    exe = sc.get('exe') or {}
    fv = exe.get('file')
    row = identify(fv, (mf or {}).get('build'))
    patch = (row or {}).get('patch') or exe.get('product_str')
    vtxt = 'Game %s (file %s%s%s)' % (patch or '?', fv or '?', ', Steam build %s' % mf['build'] if mf.get('build') else '',
                                      ', branch %s' % mf['branch'] if mf.get('branch') else '')
    if mf.get('updating'):
        F.append(('warn', 'Steam is still changing the game (build %s -> %s)' % (mf.get('build') or '?', mf.get('target') or '?'),
                  'The files on disk are a mix until Steam finishes; the version below may be the old one.',
                  'Let the download finish in Steam before launching.', None, 'steam-updating'))
    if row and row['patch'] in SUPPORTED:
        F.append(('info', vtxt + ': the patch the mods are pinned to', row['note'], '', None, 'version'))
    elif row:
        lvl, note = 'warn', row['note']
        if row['patch'] in BROKEN_WITH:
            bad, when = BROKEN_WITH[row['patch']]
            have = sc.get('red4ext_version')
            if have and _vkey(have) and _vkey(have) > _vkey(bad):
                note = ('RED4ext %s is installed, newer than %s, which failed on this patch (known %s). Check that its '
                        'release notes name %s before playing.' % ('.'.join(str(x) for x in _vkey(have)), bad, when, row['patch']))
            else:
                lvl, note = 'error', '%s (known %s; RED4ext installed: %s)' % (row['note'], when, have or 'not found')
        F.append((lvl, vtxt + ': not the pinned patch %s' % '/'.join(SUPPORTED), note,
                  'Steam > Cyberpunk 2077 > Properties > Game Versions & Betas: pick 2_5_old, let it download, then clear r6\\cache '
                  '(keep the folder) before launching.', None, 'version'))
    elif fv:
        F.append(('warn', vtxt + ': a build this pack does not know', 'Newer than this pack, or a branch it has no row for.',
                  'Check that RED4ext, CET and redscript name this patch in their release notes before launching.', None, 'version'))
    fw = sc.get('frameworks') or {}
    missing = [(l, need, fix) for l, rel, need, fix in FRAMEWORKS if not fw.get(l)]
    if missing:
        F.append(('error', 'Mod frameworks missing: %s' % ', '.join(m[0] for m in missing),
                  'Needed for: ' + '; '.join('%s -> %s' % (m[0], m[1]) for m in missing), ' '.join(m[2] for m in missing),
                  [m[0] for m in missing], 'frameworks'))
    elif fw:
        F.append(('info', 'Frameworks present: RED4ext, CET, redscript, ArchiveXL, TweakXL, Codeware', '', '', None, 'frameworks'))
    if sc.get('xl') and not fw.get('ArchiveXL'):
        F.append(('error', '%d .xl files but no ArchiveXL' % sc['xl'], 'Those mods do nothing without ArchiveXL.',
                  'Install ArchiveXL.', None, 'xl'))
    if sc.get('tweaks') and not fw.get('TweakXL'):
        F.append(('error', '%d entries in r6\\tweaks but no TweakXL' % len(sc['tweaks']), '', 'Install TweakXL.', None, 'tweaks'))
    # scripts compiled before the exe changed: the curator's rule is to clear r6\cache after every game update
    cache, emt = sc.get('cache') or {}, exe.get('mtime')
    blobs = {k: v for k, v in cache.items() if k.endswith('.modded') or k.startswith('modded')}
    name, mod = max(blobs.items(), key=lambda kv: kv[1]) if blobs else (None, None)
    if mod and emt and mod < emt - 60:
        F.append(('warn', 'r6\\cache is older than the game exe', '%s was written %s; the exe changed %s. '
                  'Scripts compiled for the old build can crash at start-up or leave mods half working.'
                  % (name, time.strftime('%Y-%m-%d %H:%M', time.localtime(mod)), time.strftime('%Y-%m-%d %H:%M', time.localtime(emt))),
                  'With the game closed, delete the files inside r6\\cache (keep the folder; the game rebuilds them), '
                  'or use Vortex/REDmod "deploy" again.', None, 'cache'))
    deep = ['%s\\%s' % (c['name'], c['deep'][0]) for c in sc.get('cet') or [] if c.get('deep')]
    if deep:
        F.append(('warn', '%d CET mod(s) unpacked one folder too deep' % len(deep),
                  'CET only loads mods\\<Name>\\init.lua; these have it one level lower, so they do not load.',
                  'Move the inner folder\'s files up one level (or reinstall the mod with the mod manager).', deep, 'cet-deep'))
    left = [c['name'] for c in sc.get('cet') or [] if not c.get('init') and not c.get('deep')]
    if left:
        F.append(('info', '%d CET mod folder(s) without init.lua (not loaded)' % len(left),
                  'Usually settings or a database a removed mod left behind (db.sqlite3, *.log, settings.json), or a mod '
                  'whose files the mod manager has not deployed yet. Harmless; CET skips them.', '', left, 'cet-init'))
    nodll = [p['name'] for p in sc.get('plugins') or [] if not p.get('dlls')]
    if nodll:
        F.append(('info', '%d red4ext\\plugins folder(s) without a DLL' % len(nodll),
                  'Data-only folders are normal for some mods; an empty plugin folder left after an uninstall is harmless.', '',
                  nodll, 'plugin-nodll'))
    counts = ('RED4ext plugins %d, CET mods %d, r6\\scripts %d, r6\\tweaks %d, archive\\pc\\mod %d .archive + %d .xl, REDmods %d'
              % (len(sc.get('plugins') or []), len(sc.get('cet') or []), len(sc.get('scripts') or []), len(sc.get('tweaks') or []),
                 sc.get('archives') or 0, sc.get('xl') or 0, len(sc.get('redmods') or [])))
    F.append(('info', 'Installed: ' + counts, '', '', None, 'counts'))
    return F
