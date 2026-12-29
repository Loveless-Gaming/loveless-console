# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks on the install, Mods folder, CC Magic library, settings, saves and crash files. Read-only. Each check yields
(level, title, detail, fix, items, id); findings() runs them all and never lets one failure hide the others."""
import collections, glob, hashlib, os, re, shutil, sqlite3, struct, time

from loveless_console.core.util import read_text, human_size
from . import dbpf as D
from . import xcpt as X
from .known import AS_OF, GAME_KEYS, LOADERS, NRAAS, NRAAS_PAGE, OTHER_KEYS, S3SS_LATEST, S3SS_PAGE

EXES = ('TS3W.exe', 'TS3.exe')
# CC Magic's Rebuild button skips every set not marked as changed, and each start clears the mark of a set that has a cache.
# So the mark must be made in the running program, and one in its database is worth nothing
REBUILD = ('CC Magic\'s Rebuild button skips a set that is not marked as changed. On the Sets tab, untick one item and tick it again, '
           'then press Rebuild before closing CC Magic. A real rebuild takes minutes, not a second.')
NOT_CC = (0x0668F628, 0xD063545B, 0x04F88964)      # world, lot and Sim files: CC Magic installs these outside its cache


def _ls(d, *ext):
    try:
        return sorted(f for f in os.listdir(d) if f.lower().endswith(ext))
    except OSError:
        return []


def _walk(d, *ext):
    return sorted(os.path.join(r, f) for r, _, fs in os.walk(d or '') for f in fs if f.lower().endswith(ext))


def exe(bin_dir):
    return next((os.path.join(bin_dir, e) for e in EXES if os.path.isfile(os.path.join(bin_dir or '', e))), '')


def game_version(user_dir):
    try:
        m = re.search(r'GameVersion\s*=\s*([\d.]+)', read_text(os.path.join(user_dir or '', 'Version.tag')))
    except OSError:
        return None
    return m[1] if m else None


def nraas_key(name):
    return re.sub(r'[^a-z0-9]', '', os.path.splitext(os.path.basename(name))[0].lower().replace('nraas', '', 1))


def nraas_versions(pkg_dir, cache=None):
    """{file: version or None}. The version is inside a scrambled script, so results are kept per file size and time."""
    cache = {} if cache is None else cache
    out = {}
    for p in _walk(pkg_dir, '.package'):
        f = os.path.basename(p)
        if not f.lower().startswith('nraas'):
            continue
        st = os.stat(p)
        key = '%s|%d|%d' % (f, st.st_size, st.st_mtime)
        if key not in cache:
            v = None
            try:
                for e in D.index(p):
                    if e[0] == D.S3SA:
                        v = D.nraas_version(D.script(D.read(p, e))) or v
            except (D.Bad, OSError):
                pass
            cache[key] = v
        out[f] = cache[key]
    return out


def outdated(versions, latest=None):
    latest = latest or NRAAS
    return [(f, v, latest[nraas_key(f)]) for f, v in sorted(versions.items()) if v and v < latest.get(nraas_key(f), 0)]


def s3ss_version(bin_dir):
    """Version in Sims3SettingsSetter.asi (it has no version resource: its window title carries it), or None."""
    try:
        with open(os.path.join(bin_dir or '', 'Sims3SettingsSetter.asi'), 'rb') as f:
            m = re.search(rb'Sims 3 Settings \(v(\d+(?:\.\d+)+)', f.read())
    except OSError:
        return None
    return m[1].decode() if m else None


def not_in_cache(packs, packages, builds):
    """Content CC Magic should have merged into its cache but has not (compared by content: file dates lie after a copy).
    Worlds, lots and Sims are installed elsewhere and left out; a file counts when more than 1 in 20 of its resources is absent."""
    cache = set()
    for p in builds:
        cache.update(e[:3] for e in D.index(p))
    out = []
    for p in packs + packages:
        keys = set()
        try:
            parts = D.pack_parts(p) if p.lower().endswith('.sims3pack') else [('', 0, None)]
            for kind, at, n in parts:
                if kind in ('world', 'lot', 'sim', 'household'):
                    continue
                es = D.index(p, at, n)
                if not any(e[0] in NOT_CC for e in es):
                    keys.update(e[:3] for e in es if e[0] not in D.MANIFEST)
        except (D.Bad, OSError):
            continue
        if len(keys - cache) * 20 > len(keys):
            out.append(os.path.basename(p))
    return out


def content(c):
    """Every package the game or CC Magic reads: (where, path). A .Sims3Pack holds one or more packages."""
    lib = os.path.join(c['ccm'], 'Content') if c['ccm'] else ''
    return ([('Mods\\Packages', p) for p in _walk(c['pkg'], '.package')] +
            [('Mods\\Overrides', p) for p in _walk(os.path.join(c['mods'], 'Overrides'), '.package')] +
            [('CC Magic', p) for p in _walk(lib, '.package', '.sims3pack')])


def find(c, text):
    """Files whose name holds `text`, or, for a hex id or a type-group-instance key, the files that hold that resource.
    -> (what was looked for, [(where, file name, detail)]). A resource id is the last number of a key (S3PE's names work)."""
    ids = re.findall(r'(?:0x|\b|_)([0-9a-f]{16}|[0-9a-f]{8})(?![0-9a-f])', text.strip(), re.I)
    if not ids or re.search(r'\.(?:package|sims3pack)$', text.strip(), re.I):
        t = text.strip().lower()
        return 'names with "%s"' % text.strip(), [(w, os.path.basename(p), human_size(os.path.getsize(p))) for w, p in content(c)
                                                  if t in os.path.basename(p).lower()]
    inst, kind, out = int(ids[-1], 16), int(ids[0], 16) if len(ids) > 2 else None, []
    for where, p in content(c):
        n = 0
        try:
            for _, at, size in D.pack_parts(p) if p.lower().endswith('.sims3pack') else [('', 0, None)]:
                n += sum(1 for e in D.index(p, at, size) if e[2] == inst and kind in (None, e[0]) and e[0] not in D.MANIFEST)
        except (D.Bad, OSError):
            continue
        if n:
            out.append((where, os.path.basename(p), '%d resource%s' % (n, '' if n == 1 else 's')))
    return 'resource 0x%016X' % inst, out


def overlaps(files):
    """Packages that hold different versions of the same tuning, script or object: {(file names): Counter of kinds}, and the files
    that could not be read."""
    keys, bad, fights = collections.defaultdict(list), [], collections.defaultdict(collections.Counter)
    for p in files:
        try:
            for e in D.index(p):
                if e[0] in D.TUNING:
                    keys[e[:3]].append((p, e))
        except (D.Bad, OSError) as x:
            bad.append('%s: %s' % (os.path.basename(p), x))
    for k, users in keys.items():
        if len({p for p, _ in users}) < 2:
            continue
        seen = {}
        for p, e in users:
            try:
                seen.setdefault(hashlib.sha1(D.read(p, e)).digest(), p)
            except (D.Bad, OSError):
                pass
        if len(seen) > 1:
            fights[tuple(sorted(os.path.basename(p) for p in seen.values()))][D.TUNING[k[0]]] += 1
    return fights, bad


def overlap_lines(fights):
    return ['%s: %s' % (' / '.join(p), ', '.join('%d %s' % (n, t) for t, n in x.items())) for p, x in fights.items()]


def cache_builds(mods_dir):
    return glob.glob(os.path.join(glob.escape(mods_dir or ''), 'Cache', 'Sets', '*', 'ModBUILD*.package'))


def keybinds(user_dir, s3ss):
    """Lines for j: the one key a mod takes (the Sims3SettingsSetter overlay) against the game's own."""
    if not s3ss:
        return ['No installed mod takes a key: Sims3SettingsSetter, the only one with a hotkey, is not here.']
    try:
        k = int(toml_sections(os.path.join(user_dir or '', 'S3SS', 'S3SS.toml')).get('qol.ui', {}).get('toggle_key', '45'), 0)
    except ValueError:
        return ['toggle_key in S3SS.toml is not a number']
    if k in GAME_KEYS:
        name, does = GAME_KEYS[k]
        return ['!%-12s Sims3SettingsSetter overlay  AND  game: %s' % (name, does), 'Give toggle_key in S3SS.toml another key code (45 = Insert).']
    name = OTHER_KEYS.get(k) or (chr(k) if 0x30 <= k <= 0x5A else 'key code %d' % k)
    return [' %-12s Sims3SettingsSetter overlay' % name, 'Not in the key list of EA\'s PC manual, so the game should not use it.']


def toml_sections(path):
    """{section: {key: text}}: enough of TOML for S3SS.toml (also reads configs newer than the console)."""
    out, cur = {}, None
    try:
        lines = read_text(path).splitlines()
    except OSError:
        return out
    for l in lines:
        l = l.strip()
        if l.startswith('['):
            cur = out.setdefault(l.strip('[]'), {})
        elif cur is not None and '=' in l:
            k, v = l.split('=', 1)
            cur[k.strip().strip('\'"')] = v.strip()
    return out


# ------------------------------------------------------------------ checks: the install
def check_exe(c):
    e = exe(c['bin'])
    if not e:
        yield 'error', 'No TS3W.exe or TS3.exe in Game\\Bin', c['bin'], 'Repair the game install.', [], 'exe.missing'
        return
    i = D.pe(e)
    if i and i['bits'] == 32 and not i['laa']:
        yield ('error', 'The game can only use 2 GB of memory', '%s has no large-address flag, so a modded game runs out early.'
               % os.path.basename(e), 'Set the flag with a "4GB patch" tool (it keeps a backup of the exe).', [], 'exe.laa')


def check_loaders(c):
    found, wrong = [], []
    for f in _ls(c['bin'], '.dll', '.asi'):
        p = os.path.join(c['bin'], f)
        i = D.pe(p)
        if i and i['bits'] == 64:
            wrong.append(f)
            continue
        if f.lower() in LOADERS and f.lower() != 'dxwrapper.dll':
            with open(p, 'rb') as fh:
                d = fh.read()
            if b'ASI-Loader' in d or b'ASI Loader' in d or 'ASI Loader'.encode('utf-16-le') in d or b'dxwrapper' in d:
                found.append(f)
    asi = _ls(c['bin'], '.asi')
    if wrong:
        yield ('warn', '%d 64-bit file(s) in Game\\Bin the game can never load' % len(wrong), 'The Sims 3 is a 32-bit game.',
               'Move them out; take the Win32 build of the tool instead.', wrong, 'bin.64bit')
    if len(found) > 1:
        yield ('warn', '%d ASI loaders at once' % len(found), 'Each one hooks the game to load the same .asi files.',
               'Keep one (wininet.dll is the usual one) and move the others out.', found, 'bin.loaders')
    if asi and not found and not os.path.isfile(os.path.join(c['bin'], 'dxwrapper.dll')):
        yield ('warn', '%d .asi mod(s) but no loader' % len(asi), 'Nothing loads them.',
               'Add the 32-bit Ultimate ASI Loader as wininet.dll.', asi, 'bin.noloader')


def dxvk(folder):
    """Is the d3d9.dll in Game\\Bin DXVK (Direct3D 9 on Vulkan)?"""
    try:
        with open(os.path.join(folder or '', 'd3d9.dll'), 'rb') as f:
            return b'dxvk' in f.read()
    except OSError:
        return False


def check_smooth(c):
    t = os.path.join(c['bin'], 'TS3Patch.asi')
    toml = toml_sections(os.path.join(c['user'], 'S3SS', 'S3SS.toml'))
    on = [k for k in ('SmoothPatchClassic', 'SmoothPatchPrecise') if toml.get('patches.' + k, {}).get('enabled') == 'true']
    s3 = os.path.isfile(os.path.join(c['bin'], 'Sims3SettingsSetter.asi'))
    tps = None
    if os.path.isfile(t):
        try:
            m = re.search(r'^\s*TPS\s*=\s*(-?\d+)', read_text(t[:-4] + '.txt'), re.M)
            tps = int(m[1]) if m else 500
        except OSError:
            tps = 500
    active = (['TS3Patch.asi (TPS %d)' % tps] if tps not in (None, -2) else []) + (['S3SS ' + k for k in on] if s3 else [])
    if len(active) > 1:
        yield ('warn', '%d Smooth Patch engines at once' % len(active), 'Both rewrite the same game timer.',
               'Keep the S3SS one and move TS3Patch.asi out (keep ld_SmoothPatch.package).', active, 'smooth.double')
    if active and c['pkg'] and not any('smoothpatch' in f.lower() for f in map(os.path.basename, _walk(c['pkg'], '.package'))):
        yield ('info', 'Smooth Patch without its .package', 'The engine runs, its tuning half is missing.',
               'Put ld_SmoothPatch.package in Mods\\Packages.', [], 'smooth.package')


def check_s3ss(c):
    v = c.get('s3ss')
    if v and tuple(map(int, v.split('.'))) < tuple(map(int, S3SS_LATEST.split('.'))):
        yield ('warn', 'Sims3SettingsSetter %s is behind %s' % (v, S3SS_LATEST), 'As of %s.' % AS_OF, S3SS_PAGE, [], 's3ss.old')
    toml = toml_sections(os.path.join(c['user'], 'S3SS', 'S3SS.toml'))
    pins = [k for k in toml if k.startswith('settings.')]
    if v and len(pins) >= 50:
        yield ('info', 'Sims3SettingsSetter forces %d engine values' % len(pins), 'Its Save Settings button stored every value of one session, so '
               'they replace the game\'s own values each time it starts.',
               'Unless you chose them, delete the [settings...] tables from S3SS.toml (keep a copy).', [], 's3ss.pins')
    lot = toml.get('patches.LotStreamingOptimizations', {})
    if v and lot.get('enabled') == 'true' and lot.get('streamingSettings', 'true') == 'true' and tuple(map(int, v.split('.'))) <= (1, 6, 3):
        yield ('warn', 'Lot Streaming Optimizations can crash the game after travel', 'Up to 1.6.3 its streaming settings are written to '
               'memory the game has already freed (bug report 84 on its page).', 'Set streamingSettings = false under '
               '[patches.LotStreamingOptimizations] in S3SS.toml; the rest of that patch can stay on.', [], 's3ss.lotstreaming')


def options(user_dir):
    """Options.ini as {key: text}."""
    try:
        return dict(re.findall(r'(?m)^(\w+) = ([^\r\n]*)', read_text(os.path.join(user_dir or '', 'Options.ini'))))
    except OSError:
        return {}


def check_lots(c):
    n = options(c['user']).get('maxactivelots', '')
    if n.isdigit() and int(n) > 2:
        yield ('warn', 'High Detail Lots is at %s' % n, 'Each lot kept in full detail costs memory, and the game has 4 GB in all. It raises '
               'this by itself when it resets its options after a graphics driver or card change.',
               'Options > Graphics > High Detail Lots: 1.', [], 'opt.lots')


def check_graphics(c):
    try:
        log = read_text(os.path.join(c['user'], 'DeviceConfig.log'))
        rules = read_text(os.path.join(c['bin'], 'GraphicsRules.sgr'))
        cards = read_text(os.path.join(c['bin'], 'GraphicsCards.sgr'))
    except OSError:
        return
    dev = re.search(r'Device:\s*([0-9a-f]{4})', log, re.I)
    if dev and not re.search(r'card\s+0x%s\b' % dev[1], cards, re.I):
        n = re.search(r'Name \(driver\):\s*(.+)', log)
        yield ('info', 'The game\'s card list does not have your graphics card', '%s (device 0x%s)' % (n[1].strip() if n else '?', dev[1]),
               'Add  card 0x%s "<name>"  under its vendor in GraphicsCards.sgr (keep a copy).' % dev[1], [], 'gfx.card')
    first = re.search(r'if \(\$textureMemory == (\d+)\)\s*\r?\n\s*seti textureMemory\s+(\d+)', rules)
    if re.search(r'Texture memory:\s+0MB\s*$', log, re.M) and first and (first[1] != '0' or int(first[2]) < 512):
        yield ('warn', 'The game thinks your card has no video memory', 'It reads 0 MB on modern cards and rates the card lowest, '
               'which holds back shadows and textures.', 'In GraphicsRules.sgr make the first test  if ($textureMemory == 0)  and '
               'the value under it 3072 (keep a copy).', [], 'gfx.memory')


# ------------------------------------------------------------------ checks: Mods
def check_cfg(c):
    p = os.path.join(c['mods'], 'Resource.cfg')
    if not os.path.isfile(p):
        yield 'error', 'Mods\\Resource.cfg is missing', 'Without it the game loads no mods.', 'Restore it (CC Magic writes one).', [], 'cfg.missing'
        return
    txt = read_text(p)
    gone = [m for m in re.findall(r'^\s*Scan\s+"([^"]+)"', txt, re.M) if not os.path.isdir(m)]
    if gone:
        yield 'error', 'Resource.cfg points at a folder that is gone', '', 'Start CC Magic once: it rewrites the file.', gone, 'cfg.gone'
    if _walk(os.path.join(c['mods'], 'Overrides'), '.package') and 'overrides/' not in txt.lower().replace('\\', '/'):
        yield ('warn', 'Mods\\Overrides is not loaded', 'Resource.cfg has no line for it.', 'Add the Overrides lines at priority 1000.',
               [], 'cfg.overrides')


def check_packages(c):
    files = _walk(c['pkg'], '.package') + _walk(os.path.join(c['mods'], 'Overrides'), '.package')
    sizes = collections.defaultdict(list)
    for p in files:
        sizes[os.path.getsize(p)].append(p)
    fights, bad = overlaps(files)
    c['packages'] = len(files)
    if bad:
        yield 'error', '%d damaged package(s) in Mods' % len(bad), '', 'Download them again.', bad, 'mods.damaged'
    lost = [os.path.basename(p) for p in _walk(c['mods'], '.sims3pack')]
    if lost:
        yield ('warn', '%d .Sims3Pack file(s) in Mods' % len(lost), 'The game never loads this type from there.',
               'Install them with CC Magic or the launcher, then move them out.', lost, 'mods.sims3pack')
    dup = []
    for same in sizes.values():
        if len(same) > 1:
            by = collections.defaultdict(list)
            for p in same:
                with open(p, 'rb') as f:
                    by[hashlib.sha1(f.read()).digest()].append(os.path.basename(p))
            dup += [' = '.join(v) for v in by.values() if len(v) > 1]
    if dup:
        yield 'warn', '%d mod(s) installed twice' % len(dup), 'Identical files.', 'Keep one of each.', dup, 'mods.twice'
    if fights:
        yield ('warn', '%d set(s) of mods change the same thing differently' % len(fights), 'Only one of each set wins.',
               'Keep one, take a compatibility version, or merge them.',
               overlap_lines(fights), 'mods.conflict')


def check_nraas(c):
    old = outdated(c.get('nraas') or {})
    if old:
        yield ('warn', '%d NRaas mod(s) are behind' % len(old), 'Newest stable versions as of %s.' % AS_OF, NRAAS_PAGE,
               ['%s: %d -> %d' % (os.path.splitext(f)[0], v, n) for f, v, n in old], 'nraas.old')
    have = {nraas_key(f) for f in c.get('nraas') or {}}
    if have and 'errortrap' not in have:
        yield 'info', 'NRaas ErrorTrap is not installed', 'It catches script errors that would corrupt a save.', NRAAS_PAGE, [], 'nraas.errortrap'
    parents = [(k, p) for k in have for p in ('storyprogression', 'mastercontroller', 'woohooer', 'career')
               if k.startswith(p) and k != p and p not in have]
    if parents:
        yield ('error', 'NRaas add-on(s) without their main mod', 'They crash or do nothing alone.', 'Install the main mod.',
               ['%s needs %s' % x for x in parents], 'nraas.parent')


# ------------------------------------------------------------------ checks: CC Magic
def check_ccmagic(c):
    root = c['ccm']
    if not root or not os.path.isdir(root):
        return
    packs = _walk(os.path.join(root, 'Content', 'Sims3Packs'), '.sims3pack')
    state = collections.defaultdict(list)
    for p in packs:
        try:
            state[D.sims3pack(p)].append(os.path.basename(p))
        except OSError:
            state['unreadable'].append(os.path.basename(p))
    c['packs'] = len(packs)
    broken = sorted('%s: %s' % (f, k) for k, v in state.items() if k not in ('ok', 'protected') for f in v)
    if broken:
        yield ('error', '%d broken Sims3Pack(s) in CC Magic' % len(broken), 'CC Magic skips these without a word, so their content '
               'is missing from the game.', 'Replace them from a backup or a new download, then rebuild in CC Magic.', broken, 'ccm.broken')
    unread = _walk(os.path.join(root, 'Content', 'Sims3Packs'), '.package')
    if unread:
        yield ('info', '%d .package file(s) in CC Magic\'s Sims3Packs folder' % len(unread), 'CC Magic only reads .Sims3Pack files there.',
               'Move them to Content\\Packages if they are not there already.', [os.path.basename(p) for p in unread], 'ccm.unread')
    if state.get('protected'):
        yield ('warn', '%d protected Sims3Pack(s)' % len(state['protected']), 'CC Magic cannot read encrypted Store packs.',
               'Install these with the game\'s launcher.', state['protected'], 'ccm.protected')
    off = set()
    db = os.path.join(root, 'Settings', 'Launcher2.db')
    if os.path.isfile(db):
        try:
            con = sqlite3.connect('file:%s?mode=ro&immutable=1' % db.replace('\\', '/').replace('#', '%23').replace('?', '%3f'), uri=True)
            try:
                rows = con.execute('select FileName, Enabled from MetaEntities').fetchall()
            finally:
                con.close()
            off = {r[0] for r in rows if not r[1]}
            c['ccm_rows'] = len(rows)
            if off:
                yield 'info', '%d item(s) are switched off in CC Magic' % len(off), '', '', sorted(off), 'ccm.off'
        except sqlite3.Error as x:
            yield 'warn', 'CC Magic\'s database could not be read', str(x), 'Open CC Magic; restore Launcher2.db if it complains.', [], 'ccm.db'
    builds = cache_builds(c['mods'])
    if builds:
        bad = []
        for p in builds:
            try:
                D.index(p)
            except (D.Bad, OSError) as x:
                bad.append('%s: %s' % (os.path.basename(p), x))
        if bad:
            yield 'error', 'CC Magic\'s merged cache is damaged', '', 'Rebuild in CC Magic.', bad, 'ccm.cache'
        built = min(map(os.path.getmtime, builds))
        new = [] if bad else not_in_cache(packs, _walk(os.path.join(root, 'Content', 'Packages'), '.package'), builds)
        new = [f for f in new if f not in off]
        if new:
            yield ('warn', '%d file(s) are not in CC Magic\'s merged cache' % len(new), 'Built %s. The game does not see these yet.'
                   % time.strftime('%Y-%m-%d %H:%M', time.localtime(built)),
                   REBUILD, new, 'ccm.stale')
    elif packs:
        yield 'warn', 'CC Magic has no merged cache', 'None of its content reaches the game.', 'Rebuild in CC Magic.', [], 'ccm.nocache'


# ------------------------------------------------------------------ checks: user folder
def check_user(c):
    copies = [os.path.basename(p) for p in _walk(os.path.join(c['user'], 'Collections'), '.package') if ' - copy' in p.lower()]
    if copies:
        yield 'info', '%d "- Copy" collection(s)' % len(copies), 'CC Magic logs a warning for each at every start.', 'Move them out.', copies, 'user.copies'
    big = [(f, os.path.getsize(os.path.join(c['user'], f))) for f in ('CASPartCache.package', 'compositorCache.package',
           'scriptCache.package', 'simCompositorCache.package', 'socialCache.package') if os.path.isfile(os.path.join(c['user'], f))]
    big = [x for x in big if x[1] > 500 << 20]
    if big:
        yield ('info', 'Large game caches', 'The game rebuilds these.', 'Delete them while the game is closed.',
               ['%s %s' % (f, human_size(n)) for f, n in big], 'user.caches')
    saves = os.path.join(c['user'], 'Saves')
    try:
        names = os.listdir(saves)
    except OSError:
        names = []
    alone = [n for n in names if n.lower().endswith('.sims3') and n + '.backup' not in names]
    if alone:
        yield ('info', '%d save(s) have no .backup beside them' % len(alone), 'The console keeps its own copies while it runs.',
               'Use Save As now and then.', alone, 'save.single')
    empty = [n for n in names if n.lower().endswith('.sims3') and not any(f.lower().endswith('.nhd') and
             os.path.getsize(os.path.join(saves, n, f)) for f in (os.listdir(os.path.join(saves, n)) if os.path.isdir(os.path.join(saves, n)) else ()))]
    if empty:
        yield 'error', '%d save(s) without world data' % len(empty), 'An unfinished save.', 'Go back to its .backup.', empty, 'save.empty'
    try:
        free = shutil.disk_usage(c['user']).free
        if free < 10 << 30:
            yield 'warn', 'Only %s free on the save drive' % human_size(free), 'A save that cannot finish is a lost save.', 'Free some space.', [], 'disk'
    except OSError:
        pass


def check_crashes(c):
    c['crashes'] = all_ = X.history(c['user'])
    same = collections.defaultdict(list)
    for x in all_:
        if x['module'] and not x['full']:
            same[x['module'], x['offset']].append(x)
    for (m, off), xs in same.items():
        if len(xs) > 1:
            title, why, fix = X.site(xs[-1], c.get('s3ss'))
            yield ('info' if X.outlived(xs[-1], c.get('s3ss')) else 'warn', 'The same crash %d times: %s+0x%X' % (len(xs), m, off), why, fix,
                   ['%s (%d MB free)' % (x['when'], x['free'] or 0) for x in xs], 'crash.repeat.%s.%X' % (m.lower(), off))
    full = [x for x in all_ if x['full']]
    if full:
        yield ('info', '%d past crash(es) ran out of memory' % len(full), 'The 32-bit game has 4 GB of address space in all.',
               'Shorter sessions, fewer big CAS and lot packs, restart after heavy CAS or travel.',
               ['%s (%d MB free)' % (x['when'], x['free']) for x in full], 'crash.memory')


CHECKS = (check_exe, check_loaders, check_smooth, check_s3ss, check_lots, check_graphics, check_cfg, check_packages, check_nraas, check_ccmagic,
          check_user, check_crashes)


def findings(c):
    out = []
    for fn in CHECKS:
        try:
            out += list(fn(c))
        except Exception as x:
            out.append(('info', 'Check skipped: %s' % fn.__name__[6:], '%s: %s' % (type(x).__name__, x), '', [], 'skipped.' + fn.__name__))
    return out
