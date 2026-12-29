# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Terran Command's mods and settings on disk: Data table patches, Workshop missions, own missions, code loaders, options.json,
and what each save says about itself. Read-only."""
import csv, hashlib, io, json, os, re

DATA = os.path.join('Starship Troopers_Data', 'StreamingAssets', 'Data')
PATCH_DIR = '_loveless_terran_command'        # Loveless Terran Command keeps the originals and its state here
LOADERS = {'winhttp.dll': 'BepInEx / Doorstop', 'version.dll': 'MelonLoader', 'dinput8.dll': 'an ASI loader',
           'dxgi.dll': 'ReShade or DXVK', 'd3d11.dll': 'ReShade or DXVK'}


def _ls(d):
    try:
        return sorted(os.listdir(d)) if d else []
    except OSError:
        return []


def _json(p):
    try:
        with open(p, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def sha(p):
    try:
        with open(p, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def patch_state(game):
    """What Loveless Terran Command changed: {'modules', 'files': {name: ok|reverted|other|missing}} or None."""
    st = _json(os.path.join(game or '', PATCH_DIR, 'state.json'))
    if not isinstance(st, dict) or not isinstance(st.get('files'), dict):
        return None
    files = {}
    for f, h in st['files'].items():
        s = sha(os.path.join(game, DATA, f))
        files[f] = 'missing' if s is None else 'ok' if s == h.get('patched') else 'reverted' if s == h.get('original') else 'other'
    return {'modules': list(st.get('modules') or []), 'files': files}


def bad_tables(game):
    """[(file, reason)]: Data tables the game could trip over. Only structure is checked, not balance."""
    out = []
    for f in ('units.csv', 'weapons.csv', 'abilities.csv'):
        p = os.path.join(game or '', DATA, f)
        try:
            with open(p, 'rb') as fh:
                text = fh.read().decode('utf-8-sig')
        except OSError:
            out.append((f, 'missing'))
            continue
        except UnicodeDecodeError:
            out.append((f, 'not saved as UTF-8 text'))
            continue
        rows = [r for r in csv.reader(io.StringIO(text, newline='')) if any(c.strip() for c in r)]
        if len(rows) < 2:
            out.append((f, 'empty'))
            continue
        seen, dup = set(), []
        for r in rows[1:]:
            k = r[0].strip().lower()
            if k.startswith('//'):         # the game's own section headings
                continue
            if k and k in seen and k not in dup:
                dup.append(k)
            seen.add(k)
        if dup:
            out.append((f, 'the same id twice: ' + ', '.join(dup[:5])))
        if len(rows[0]) < 5:
            out.append((f, 'only %d column(s): saved with another separator?' % len(rows[0])))
    return out


def save_info(folder):
    """What a save's metadata.json says."""
    m = _json(os.path.join(folder, 'metadata.json'))
    if not isinstance(m, dict):
        return None
    return {'version': str(m.get('GameVersion') or ''), 'modded': bool(m.get('BattleModded')),
            'mission': str(m.get('BattleOriginalScenarioLocalizedName') or m.get('CampaignScenarioName') or ''),
            'name': str(m.get('CustomSaveGameName') or '')}


def scan(game, user, workshop):
    saves = {}
    root = os.path.join(user or '', 'Saves')
    for n in _ls(root):
        d = os.path.join(root, n)
        if n.lower().startswith('save-') and os.path.isdir(d):
            saves[n] = save_info(d)
    own = [n for n in _ls(os.path.join(user or '', 'Scenarios')) if os.path.isdir(os.path.join(user, 'Scenarios', n))]
    return {'patch': patch_state(game), 'tables': bad_tables(game) if game else [],
            'workshop': [n for n in _ls(workshop) if n.isdigit()], 'own': own,
            'loaders': [(n, what) for n, what in LOADERS.items() if os.path.isfile(os.path.join(game or '', n))],
            'options': _json(os.path.join(user or '', 'Settings', 'options.json')),
            'options_there': os.path.isfile(os.path.join(user or '', 'Settings', 'options.json')), 'saves': saves}


def findings(sc):
    """[(level, title, detail, fix, items, id)]"""
    F = []
    p = sc['patch']
    if p:
        bad = {f: s for f, s in p['files'].items() if s != 'ok'}
        if not bad:
            F.append(('info', 'Loveless Terran Command is applied: ' + ', '.join(p['modules']),
                      'The game will log a failed integrity check and mark new saves as modded. That is expected.', '', [],
                      'patch_ok'))
        else:
            F.append(('warn', 'Loveless Terran Command is only partly in place',
                      'A Data file it changed is different now. A game update or "Verify integrity" puts the original back.',
                      'Run its status command, then apply it again.',
                      ['%s: %s' % (f, {'reverted': 'back to the original', 'other': 'changed by something else',
                                       'missing': 'missing'}[s]) for f, s in sorted(bad.items())], 'patch_partial'))
    if sc['tables']:
        F.append(('error', 'A Data table is damaged', 'The game may stop while loading.',
                  'Undo the last Data mod, or verify the game files in Steam.', ['%s: %s' % t for t in sc['tables']], 'tables'))
    if sc['loaders']:
        F.append(('info', 'Extra DLL next to the game', 'The game does not ship with these files. They load before it does.',
                  'If the game stops starting, rename them first.', ['%s (usually %s)' % x for x in sc['loaders']], 'loaders'))
    o = sc['options']
    if sc['options_there'] and not isinstance(o, dict):
        F.append(('warn', 'options.json cannot be read', 'The game may start with default settings.',
                  'Rename it: the game writes a new one.', [], 'options_bad'))
    elif isinstance(o, dict) and any(isinstance(o.get(k), str) for k in ('fullScreen', 'vsync', 'bloom', 'depthOfField')):
        F.append(('info', 'Another program wrote the graphics settings',
                  'options.json holds an on/off setting as text, which the game does not do. The NVIDIA App does this when it '
                  'optimizes the game, and it can change the graphics quality as well.',
                  'Check Graphics Quality in the game. To stop it, turn off automatic game optimization in the NVIDIA App.', [],
                  'options_other'))
    vers = {}
    for n, s in sc['saves'].items():
        if s is None:
            vers.setdefault('unreadable', []).append(n)
    if vers:
        F.append(('warn', '%d save(s) without readable details' % len(vers['unreadable']),
                  'metadata.json is missing or damaged: the game may not list them.', 'Restore them from the save backups.',
                  vers['unreadable'][:20], 'saves_bad'))
    return F
