# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""Read-only scan of Going Medieval's mods: the local Mods folder (Documents\Foxy Voxel\Going Medieval\Mods), the Workshop
folder (steamapps\workshop\content\1029780) and which of them global.config enables.

How 1.2.24 loads mods (decompiled ModManager / ModInstance / MultipleJsonPreprocessors):
- each folder needs ModInfo.json with an "id"; the game lower-cases it. Local and Workshop copies of one id are two mods
  ("<id>_Local" / "<id>_Workshop" in global.config, which stores only on/off).
- only Data\ is read: Data\Models\<Name>.json for the 177 moddable repositories (moddable.FILES), Data\Sprites, Data\
  AddressableAssets. DLLs are never loaded by the game (BepInEx plugins need BepInEx in the game folder).
- load order: local folders alphabetically, then Workshop in Steam's subscription order.
Checks added from research (2026-12-13): 1.2 split SleepGoal (Diplomacy Update), Job.json mods hanging the load (community
notes for 1.2.17-1.2.20), ModInfo tags must be a flat list."""
import glob, json, os, re, time

from .moddable import FILES as MODDABLE

_TOK = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.S)
CODE_EXT = ('.exe', '.bat', '.cmd', '.ps1', '.vbs')


def lenient_json(text):
    """Newtonsoft-like: comments and trailing commas allowed. Raises ValueError."""
    if text.startswith('\ufeff'):
        text = text[1:]
    try:
        return json.loads(text)
    except ValueError:
        pass
    t = _TOK.sub(lambda m: m.group(0) if m.group(0).startswith('"') else '', text)
    return json.loads(re.sub(r',\s*([}\]])', r'\1', t))


def _read(path):
    with open(path, 'rb') as fh:
        return fh.read().decode('utf-8', errors='replace')


def read_mod(folder, source):
    """One mod folder -> dict (never raises)."""
    m = {'folder': os.path.basename(folder), 'path': folder, 'source': source, 'id': '', 'name': '', 'version': '',
         'game_version': '', 'tags': None, 'error': '', 'data': False, 'models': [], 'unknown_files': [], 'malformed': [],
         'dlls': [], 'scripts': [], 'sleepgoal': False, 'job': False}
    info = next((os.path.join(folder, n) for n in ('ModInfo.json', 'modinfo.json', 'Modinfo.json') if os.path.isfile(os.path.join(folder, n))), None)
    if not info:
        m['error'] = 'no ModInfo.json'
    else:
        try:
            j = lenient_json(_read(info))
            m['id'] = str(j.get('id') or '').lower()
            m['name'] = str(j.get('name') or '')
            m['version'] = str(j.get('modVersion') or '')
            m['game_version'] = str(j.get('gameVersion') or '')
            m['tags'] = j.get('tags')
            if not m['id']:
                m['error'] = 'ModInfo.json has no id'
        except (ValueError, AttributeError) as e:
            m['error'] = 'ModInfo.json unreadable: %s' % e
    m['data'] = os.path.isdir(os.path.join(folder, 'Data'))
    models = os.path.join(folder, 'Data', 'Models')
    if os.path.isdir(models):
        for dp, _, fs in os.walk(models):
            for f in fs:
                if not f.lower().endswith('.json'):
                    continue
                m['models'].append(f)
                if f.lower() not in _MODDABLE_LOWER:
                    m['unknown_files'].append(f)
                p = os.path.join(dp, f)
                try:
                    text = _read(p)
                    lenient_json(text)
                except (ValueError, OSError) as e:
                    m['malformed'].append('%s (%s)' % (f, str(e)[:80]))
                    continue
                if f.lower() == 'schedulemodelrepository.json' and '"SleepGoal"' in text:
                    m['sleepgoal'] = True
                if f.lower() == 'job.json':
                    m['job'] = True
    for dp, _, fs in os.walk(folder):
        for f in fs:
            low = f.lower()
            rel = os.path.relpath(os.path.join(dp, f), folder)
            if low.endswith('.dll'):
                m['dlls'].append(rel)
            elif low.endswith(CODE_EXT):
                m['scripts'].append(rel)
    return m


_MODDABLE_LOWER = {f.lower() for f in MODDABLE}


def read_config(path):
    """global.config -> {'<id>_Local' / '<id>_Workshop': enabled bool}, or None when missing/unreadable."""
    try:
        g = json.loads(_read(path))
        return {str(s.get('id', '')).lower(): bool(s.get('enabled')) for s in g['globalSettings'].get('modSaveSettings') or []}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def sandbox_logs():
    """Player.log copies under a packaged app's private LocalLow (an app container redirected the game's writes there).
    Seen 2026-12-12: Steam started from a sandboxed shell ran the game inside the container, so saves and settings went to
    Packages\\<app>\\LocalCache\\LocalLow."""
    base = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Packages')
    return glob.glob(os.path.join(base, '*', 'LocalCache', 'LocalLow', 'Foxy Voxel', 'Going Medieval', 'Player.log'))


def scan(mods_dir, workshop_dir, config_path, game_dir, user_dir=None, progress=None):
    t0 = time.time()
    out = {'mods': [], 'config': None, 'bepinex': False, 'atm': None, 'sandbox': [], 'mods_dir': mods_dir,
           'workshop_dir': workshop_dir}
    for root, source in ((mods_dir, 'Local'), (workshop_dir, 'Workshop')):
        if not root or not os.path.isdir(root):
            continue
        names = sorted(n for n in os.listdir(root) if os.path.isdir(os.path.join(root, n)))
        for i, n in enumerate(names):
            if progress and i % 50 == 0:
                progress('%s mods %d/%d' % (source.lower(), i, len(names)))
            out['mods'].append(read_mod(os.path.join(root, n), source))
    cfg = read_config(config_path) if config_path else None
    out['config'] = cfg
    for m in out['mods']:
        m['system_id'] = '%s_%s' % (m['id'], m['source']) if m['id'] else ''
        k = m['system_id'].lower()
        m['enabled'] = None if cfg is None or k not in cfg else cfg[k]
    if game_dir:
        out['bepinex'] = os.path.isfile(os.path.join(game_dir, 'BepInEx', 'core', 'BepInEx.dll'))
    man = os.path.join(mods_dir or '', '.atm_build_manifest.json')
    if mods_dir and os.path.isfile(man):
        try:
            j = json.loads(_read(man))
            out['atm'] = {'folders': len(j.get('folders') or []), 'enabled': len(j.get('enabled') or []),
                          'fixes': len(j.get('local_fixes') or []), 'when': time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(man)))}
        except (OSError, ValueError):
            out['atm'] = {'error': 'unreadable'}
    real = os.path.join(user_dir or '', 'Player.log')
    real_t = os.path.getmtime(real) if user_dir and os.path.isfile(real) else 0
    for p in sandbox_logs():
        try:
            t = os.path.getmtime(p)
        except OSError:
            continue
        out['sandbox'].append({'path': p, 'mtime': t, 'newer': t > real_t})
    out['seconds'] = round(time.time() - t0, 1)
    return out


def active(sc):
    """Mods the game will enable: enabled in global.config (when there is no config, all of them)."""
    return [m for m in sc['mods'] if m['enabled'] or (sc['config'] is None and m['id'])]


def findings(sc):
    """-> [(level, title, detail, fix, items, id)]"""
    F = []
    mods, act = sc['mods'], active(sc)
    loc = [m for m in mods if m['source'] == 'Local']
    ws = [m for m in mods if m['source'] == 'Workshop']
    if not mods:
        F.append(('info', 'No mods found', 'Neither %s nor the Workshop folder has mod folders.' % (sc['mods_dir'] or 'Mods'), '', None, 'none'))
        return F
    F.append(('info', '%d mods enabled (%d local, %d Workshop) of %d folders' % (
        len(act), sum(m['source'] == 'Local' for m in act), sum(m['source'] == 'Workshop' for m in act), len(mods)),
        'Load order: local folders alphabetically, then Workshop in Steam\'s order.', '', None, 'count'))
    if sc['config'] is None:
        F.append(('warn', 'global.config not read', 'Could not read which mods are enabled; every mod was checked.',
                  'Start the game once so it writes LocalLow\\Foxy Voxel\\Going Medieval\\global.config.', None, 'config'))
    bad = [m for m in mods if m['error']]
    if bad:
        F.append(('error', 'Mods the game will not list (%d)' % len(bad), 'ModInfo.json missing, unreadable or without an id.',
                  'Fix or remove these folders.', ['%s %s: %s' % (m['source'], m['folder'], m['error']) for m in bad], 'modinfo'))
    by = {}
    for m in mods:
        if m['id']:
            by.setdefault((m['id'], m['source']), []).append(m)
    dup = [v for v in by.values() if len(v) > 1]
    if dup:
        F.append(('warn', 'Same id twice in one place (%d)' % len(dup), 'Only the first folder of each id loads ("already exists. Skipping").',
                  'Keep one copy.', ['%s: %s' % (v[0]['id'], ', '.join(x['folder'] for x in v)) for v in dup], 'dup'))
    both = sorted({m['id'] for m in act if m['source'] == 'Local'} & {m['id'] for m in act if m['source'] == 'Workshop'})
    if both:
        F.append(('warn', 'Enabled twice: local copy and Workshop copy (%d)' % len(both),
                  'The game treats them as two mods and applies both, so lists can get duplicate entries.',
                  'Disable one copy in the Mods screen.', both, 'twice'))
    if sc['config']:
        have = {m['system_id'].lower() for m in mods}
        gone = sorted(k for k, v in sc['config'].items() if v and k not in have)
        if gone:
            F.append(('info', '%d enabled entries in global.config have no mod folder' % len(gone),
                      'Removed or unsubscribed mods. The game ignores them.', '', gone, 'gone'))
    nod = [m for m in act if not m['data'] and not m['error']]
    if nod:
        F.append(('warn', 'Enabled mods without a Data folder (%d)' % len(nod),
                  'The game only reads Data\\. These are code mods (BepInEx plugins or installers); the game logs '
                  '"Data directory ... not found" for each at every launch.', 'Remove them or install what they need.',
                  ['%s (%s)' % (m['name'] or m['id'], m['folder']) for m in nod], 'nodata'))
    mal = [(m, f) for m in act for f in m['malformed']]
    if mal:
        F.append(('error', 'Malformed JSON in enabled mods (%d files)' % len(mal), 'The game skips each of these files.',
                  'Fix the JSON or update the mod.', ['%s: %s' % (m['name'] or m['folder'], f) for m, f in mal], 'malformed'))
    sg = [m for m in act if m['sleepgoal']]
    if sg:
        F.append(('error', 'Schedule mods still using SleepGoal (%d)' % len(sg),
                  '1.2 split SleepGoal into SleepGoalWorker / SleepGoalNpc / SleepGoalAnimal. These mods\' schedule changes '
                  'miss or add a goal the game does not have (settlers can stop sleeping).',
                  'Update them, or replace "SleepGoal" with "SleepGoalWorker" in a local copy.',
                  ['%s (%s)' % (m['name'] or m['id'], m['folder']) for m in sg], 'sleepgoal'))
    job = [m for m in act if m['job']]
    if job:
        F.append(('warn', 'Mods that change Job.json (%d)' % len(job),
                  'Community notes for 1.2.17-1.2.20: Job.json mods threw ArgumentException for key "worker" and could hang loading.',
                  'If loading hangs, disable these first.', ['%s (%s)' % (m['name'] or m['id'], m['folder']) for m in job], 'job'))
    unk = [(m, f) for m in act for f in m['unknown_files']]
    if unk:
        F.append(('info', 'Files no repository takes (%d in %d mods)' % (len(unk), len({id(m) for m, _ in unk})),
                  '1.2.24 ignores these Data\\Models files ("No Add action registered"): old names or copies.', '',
                  ['%s: %s' % (m['name'] or m['folder'], f) for m, f in unk], 'unknown_files'))
    tag = [m for m in act if m['tags'] is not None and not (isinstance(m['tags'], list) and all(isinstance(t, str) for t in m['tags']))]
    if tag:
        F.append(('warn', 'ModInfo tags not a flat list (%d)' % len(tag), 'Community notes: such a mod can vanish from the mod list.',
                  'Make "tags" a list of strings, e.g. ["General"].', ['%s: %s' % (m['folder'], json.dumps(m['tags'])[:60]) for m in tag], 'tags'))
    code = [m for m in act if m['dlls']]
    if code:
        if sc['bepinex']:
            F.append(('info', 'BepInEx is installed; %d enabled mods carry DLLs' % len(code),
                      'Only plugins copied into Going Medieval\\BepInEx\\plugins run; the game itself loads the Data part.', '',
                      ['%s: %s' % (m['name'] or m['folder'], ', '.join(m['dlls'][:3])) for m in code], 'code'))
        else:
            F.append(('info', '%d enabled mods carry DLLs the game ignores' % len(code),
                      'BepInEx is not installed, so their code does not run (their Data part, if any, still loads).',
                      'Installing BepInEx puts a loader in the game folder and runs downloaded DLLs: decide that on purpose.',
                      ['%s: %s' % (m['name'] or m['folder'], ', '.join(m['dlls'][:3])) for m in code], 'code'))
    scr = [m for m in mods if m['scripts']]
    if scr:
        F.append(('warn', 'Mod folders with programs or scripts (%d)' % len(scr),
                  'Installers and patchers that change the game folder. Nothing runs them automatically.',
                  'Read what one does before running it.', ['%s: %s' % (m['name'] or m['folder'], ', '.join(m['scripts'][:3])) for m in scr], 'scripts'))
    atm = sc.get('atm')
    if atm:
        if atm.get('error'):
            F.append(('warn', 'ATM build manifest unreadable', '', '', None, 'atm'))
        else:
            n = len(loc)
            F.append(('info' if n == atm['folders'] else 'warn',
                      'ATM build %s: %d folders, %d enabled, %d local fixes' % (atm['when'], atm['folders'], atm['enabled'], atm['fixes']),
                      ('The Mods folder matches the build.' if n == atm['folders'] else
                       'The Mods folder has %d folders, the build wrote %d: redeploy (deploy_mods.ps1).' % (n, atm['folders'])),
                      '', None, 'atm'))
    newer = [s for s in sc.get('sandbox') or [] if s['newer']]
    if newer:
        F.append(('warn', 'The game last ran inside an app container',
                  'A Player.log under %s is newer than the real one: that run\'s saves and settings went to the container, '
                  'not LocalLow.' % newer[0]['path'],
                  'Quit Steam and start it from the Start menu or desktop, not from a tool\'s shell.', [s['path'] for s in newer], 'sandbox'))
    return F
