# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""VEIN mod scan for the pre-flight: UE4SS, its settings, the mods folder, mod paks, native helper logs, and a pak-blame table
built from the game's own rotated logs. Read-only; standard library only.

Layout (VEIN 0.025, UE4SS 3.x/4.x):
  Vein\Binaries\Win64\dwmapi.dll                  UE4SS proxy
  Vein\Binaries\Win64\ue4ss\UE4SS.dll, UE4SS-settings.ini, UE4SS.log, crash_*.dmp
  Vein\Binaries\Win64\ue4ss\Mods\<Mod>\Scripts\main.lua | dlls\main.dll, enabled.txt; Mods\mods.txt; Mods\shared\
  Vein\Content\Paks\~mods\**\*.pak, Vein\Content\Paks\LogicMods\*.pak
  Vein\Saved\Logs\Vein.log + Vein-backup-<UTC stamp>.log (the engine keeps the last ~10 runs)
Facts from the developer's PC (2026-10/12): native helper DLLs (Lighter Backpack, Quick Stash) log "Safety check failed: unsupported
VEIN build (timestamp=0x.., image-size=0x..). Expected ..." when the exe changed; MapMarkerIcons logs "MISSING SYMBOLS: n of m
resolved" and one "<symbol> YOK" line per missing one. Paks cooked before 0.024 (2026-05-29, UE 5.4 -> 5.6) don't match."""
import calendar, glob, os, re, struct, time

UE56_SWITCH = calendar.timegm((2026, 5, 29, 0, 0, 0, 0, 0, 0))     # 0.024: UE 5.4 -> 5.6
GAME_KEYS = {'F5': 'VEIN quicksave', 'F8': 'VEIN quickload'}        # as the CureQuest, ModKit and Homestead authors note
NOT_MODS = {'shared'}
VEIN_TS = re.compile(r'^\[(\d{4})\.(\d\d)\.(\d\d)-(\d\d)\.(\d\d)\.(\d\d):\d{3}\]')
PAK_IN_LOG = re.compile(r"Found unexpected pak file: (?:\.\./)*Vein/Content/Paks/(?:~mods|LogicMods)/(?:.*/)?([^/\r\n]+\.pak)", re.I)


def _read(path, limit=None):
    try:
        with open(path, 'rb') as fh:
            b = fh.read(limit) if limit else fh.read()
    except OSError:
        return ''
    for enc in ('utf-8-sig', 'utf-16', 'latin-1'):
        try:
            t = b.decode(enc)
            if enc == 'utf-16' and not b.startswith((b'\xff\xfe', b'\xfe\xff')):
                continue
            return t
        except UnicodeDecodeError:
            continue
    return b.decode('latin-1', 'replace')


def pe_stamp(path):
    """-> (TimeDateStamp, SizeOfImage) of a PE file, or (None, None)."""
    try:
        with open(path, 'rb') as fh:
            h = fh.read(4096)
        off = struct.unpack_from('<I', h, 0x3C)[0]
        if h[off:off + 4] != b'PE\0\0':
            return None, None
        stamp = struct.unpack_from('<I', h, off + 8)[0]
        size = struct.unpack_from('<I', h, off + 24 + 56)[0]
        return stamp, size
    except (OSError, struct.error, IndexError):
        return None, None


def parse_ini(text):
    out, sec = {}, ''
    for line in text.splitlines():
        line = line.split(';', 1)[0].strip()
        if line.startswith('[') and line.endswith(']'):
            sec = line[1:-1].strip()
        elif '=' in line:
            k, v = line.split('=', 1)
            out['%s.%s' % (sec, k.strip())] = v.strip()
    return out


def parse_mods_txt(text):
    out = {}
    for line in text.splitlines():
        line = line.split(';', 1)[0].strip()
        m = re.match(r'(.+?)\s*:\s*([01])$', line)
        if m:
            out[m.group(1).strip()] = m.group(2) == '1'
    return out


NAV_KEYS = {'UP_ARROW', 'DOWN_ARROW', 'LEFT_ARROW', 'RIGHT_ARROW', 'RETURN', 'ENTER', 'BACKSPACE', 'ESCAPE', 'TAB', 'SPACE'}
KEYSPEC = r'((?:(?:CTRL|CONTROL|ALT|SHIFT)\+)*[A-Z0-9_]{1,16})'


def _norm_key(v):
    v = v.upper().replace('CONTROL', 'CTRL')
    if v in ('NONE', 'NIL', 'OFF', 'FALSE', 'TRUE') or v.split('+')[-1] in NAV_KEYS:
        return None
    return v if re.fullmatch(r'((CTRL|ALT|SHIFT)\+)*[A-Z0-9_]+', v) else None


def _keys_in(text):
    """Key binds a Lua mod declares, as UE4SS key names ("F7", "CTRL+F9"). Forms seen in VEIN mods (2026-12):
    RegisterKeyBind(Key.F7, {ModifierKey.CONTROL}, fn)   claim(Key.F5, fn) (GPSMinimap)   local KEY = Key.F9 (DayCounter)
    C.QUICKSTACK_KEY = "F7" / KEY_TOGGLE = "CTRL+F10" (Homestead, VeinCompass, ModKit)   C.KEYS = { ACTION = "F2" } (CureQuest).
    Menu navigation keys are left out; keys a mod builds at runtime or reads from its own menu are not seen."""
    keys = set()
    for m in re.finditer(r'RegisterKeyBind\(\s*Key\.(\w+)\s*(?:,\s*\{([^}]*)\})?', text):
        mods = sorted(x.upper().replace('CONTROL', 'CTRL') for x in re.findall(r'ModifierKey\.(\w+)', m.group(2) or ''))
        keys.add('+'.join(mods + [m.group(1).upper()]))
    for m in re.finditer(r'\b(?!RegisterKeyBind\b)[A-Za-z_]\w*\(\s*Key\.([A-Z0-9_]+)\s*,', text):
        keys.add(m.group(1))
    for m in re.finditer(r'\b\w*KEY\w*\s*=\s*Key\.([A-Z0-9_]+)', text, re.I):
        keys.add(m.group(1))
    for m in re.finditer(r'^\s*(?:local\s+)?[\w.]*KEY\w*\s*=\s*["\']' + KEYSPEC + r'["\']', text, re.M | re.I):
        keys.add(m.group(1))
    for blk in re.finditer(r'\bKEYS\s*=\s*\{(.*?)^\s*\}', text, re.S | re.M):
        for m in re.finditer(r'^\s*\w+\s*=\s*["\']' + KEYSPEC + r'["\']', blk.group(1), re.M | re.I):
            keys.add(m.group(1))
    return {k for k in (_norm_key(x) for x in keys) if k}


def _mod_keys(script, config):
    """-> (keys in use, single, unread) of a mod with a config.lua next to its scripts.
    A script may hold a default for a key it reads from config.lua (Visible Sprinkler Range: keyName = "F7", then
    keyName = config.ToggleKey). That default is in use only when the mod can't use the configured key.
    single: the mod looks its key up by name (Key[name]) and knows no modifiers, so "ALT+F3" means nothing to it.
    unread: {name in config.lua: the default used instead}."""
    single = bool(re.search(r'(?<![\w.])Key\[', script)) and 'ModifierKey' not in script
    wanted = {m.group(1): _norm_key(m.group(2)) for m in re.finditer(
        r'^\s*(?:local\s+)?(?:\w+\.)*(\w+)\s*=\s*["\']' + KEYSPEC + r'["\']', config, re.M | re.I)}
    unread, keys = {}, set()
    for m in re.finditer(r'\b(\w+)\s*=\s*\w+\.(\w+)', script):
        var, name = m.groups()
        if not wanted.get(name):
            continue
        default = re.compile(r'^(\s*(?:local\s+)?' + re.escape(var) + r'\s*=\s*)["\']' + KEYSPEC + r'["\']', re.M | re.I)
        found = [k for k in (_norm_key(x.group(2)) for x in default.finditer(script)) if k]
        if not found:
            continue
        script = default.sub(r'\1nil', script)
        if single and '+' in wanted[name]:
            unread[name] = found[-1]
            keys.add(found[-1])
    keys |= _keys_in(script) | (_keys_in(config) - {wanted[n] for n in unread})
    return keys, single, unread


def scan(game):
    win64 = os.path.join(game or '', 'Vein', 'Binaries', 'Win64')
    ue4ss = os.path.join(win64, 'ue4ss')
    if not os.path.isfile(os.path.join(ue4ss, 'UE4SS.dll')) and os.path.isfile(os.path.join(win64, 'UE4SS.dll')):
        ue4ss = win64                                                   # pre-3.0 flat layout
    mods_dir = os.path.join(ue4ss, 'Mods')
    exe = os.path.join(win64, 'Vein-Win64-Test.exe')
    sc = {'game': game, 'win64': win64, 'ue4ss_dir': ue4ss, 'mods_dir': mods_dir, 'exe': exe}
    sc['exe_stamp'], sc['exe_size'] = pe_stamp(exe)
    sc['proxy'] = [f for f in ('dwmapi.dll', 'xinput1_3.dll', 'dxgi.dll', 'version.dll') if os.path.isfile(os.path.join(win64, f))]
    sc['has_ue4ss'] = os.path.isfile(os.path.join(ue4ss, 'UE4SS.dll'))
    log = _read(os.path.join(ue4ss, 'UE4SS.log'), 4096)
    m = re.search(r'UE4SS - v([^\r\n]+)', log)
    sc['ue4ss_ver'] = m.group(1).strip() if m else ''
    sc['ini'] = parse_ini(_read(os.path.join(ue4ss, 'UE4SS-settings.ini')))
    mt_path = os.path.join(mods_dir, 'mods.txt')
    sc['mods_txt'] = parse_mods_txt(_read(mt_path)) if os.path.isfile(mt_path) else {}
    sc['vortex'] = bool(glob.glob(os.path.join(mods_dir, 'vortex.deployment*.json')) or
                        glob.glob(os.path.join(game or '', 'Vein', 'Content', 'Paks', '~mods', 'vortex.deployment*.json')))
    mods = []
    for name in sorted(os.listdir(mods_dir)) if os.path.isdir(mods_dir) else []:
        d = os.path.join(mods_dir, name)
        if not os.path.isdir(d) or name.lower() in NOT_MODS:
            continue
        lua = os.path.isfile(os.path.join(d, 'Scripts', 'main.lua'))
        cpp = os.path.isfile(os.path.join(d, 'dlls', 'main.dll'))
        enabled_txt = os.path.isfile(os.path.join(d, 'enabled.txt'))
        mt = sc['mods_txt'].get(name)
        on = bool(mt) or enabled_txt
        text = config = ''
        if lua:
            for f in glob.glob(os.path.join(d, 'Scripts', '**', '*.lua'), recursive=True)[:200]:
                if os.path.basename(f).lower() == 'config.lua':
                    config += _read(f) + '\n'
                else:
                    text += _read(f) + '\n'
        keys, single, unread = _mod_keys(text, config)
        text += config
        nested = [x for x in os.listdir(d) if os.path.isfile(os.path.join(d, x, 'Scripts', 'main.lua'))] if not (lua or cpp) else []
        files_any = bool(glob.glob(os.path.join(d, '**', '*.lua'), recursive=True) or glob.glob(os.path.join(d, '**', '*.dll'), recursive=True))
        mods.append({'name': name, 'kind': 'Lua' if lua else ('C++' if cpp else ''), 'on': on, 'mods_txt': mt,
                     'enabled_txt': enabled_txt, 'loadmap': 'RegisterLoadMapPostHook' in text,
                     'initgs': 'RegisterInitGameStatePostHook' in text, 'empty': not files_any, 'keys': sorted(keys), 'nested': nested,
                     'single_keys': single, 'unread_keys': unread,
                     'native': sorted(glob.glob(os.path.join(d, 'native', '*.dll')) + glob.glob(os.path.join(d, 'dlls', '*.dll')))})
    sc['mods'] = mods
    sc['native_logs'] = native_logs(mods_dir)
    sc['paks'] = mod_paks(game)
    sc['runs'] = run_outcomes(os.path.join(game or '', 'Vein', 'Saved', 'Logs'), [ue4ss])
    return sc


def native_logs(mods_dir):
    """[(mod, file, verdict, detail)] from the newest block of each native helper log."""
    out = []
    for f in sorted(glob.glob(os.path.join(mods_dir, '*', 'native', '*.log')) + glob.glob(os.path.join(mods_dir, '*', 'dlls', '*.log'))):
        mod = os.path.basename(os.path.dirname(os.path.dirname(f)))
        lines = [l for l in _read(f).splitlines() if l.strip()]
        tail = lines[-60:]
        last = tail[-1] if tail else ''
        m = re.search(r'Safety check failed: unsupported VEIN build \(timestamp=(0x[0-9A-F]+), image-size=(0x[0-9A-F]+)\)\.'
                      r'(?: Expected timestamp=(0x[0-9A-F]+))?', last, re.I)
        if m:
            want = ('built for exe stamp %s, ' % m.group(3)) if m.group(3) else ''
            out.append((mod, f, 'build', '%sthis exe is %s: its safety check refused it, the hook is not installed (last run %s)'
                        % (want, m.group(1), last[1:20] if last.startswith('[') else '?')))
            continue
        m = next((re.search(r'MISSING SYMBOLS: (\d+) of (\d+) resolved', l) for l in reversed(tail) if 'MISSING SYMBOLS' in l), None)
        if m:
            missing = []
            for l in reversed(tail):
                x = re.match(r'^\[[\d:.]+\]\s+(\S.*?)\s+(?:YOK|NOT FOUND|MISSING)\b', l)
                if x:
                    missing.append(x.group(1))
                if 'HEDEF' in l or 'TARGET' in l.upper() and 'RESOL' in l.upper():
                    break
            out.append((mod, f, 'symbols', '%s of %s game functions found%s: the mod does nothing'
                        % (m.group(1), m.group(2), (' (missing: %s)' % ', '.join(reversed(missing))) if missing else '')))
    return out


def mod_paks(game):
    out = []
    base = os.path.join(game or '', 'Vein', 'Content', 'Paks')
    for sub in ('~mods', 'LogicMods'):
        for f in sorted(glob.glob(os.path.join(base, sub, '**', '*.pak'), recursive=True)):
            try:
                mt = os.path.getmtime(f)
            except OSError:
                mt = None
            out.append({'file': os.path.basename(f), 'rel': os.path.relpath(f, base), 'mtime': mt, 'logicmod': sub == 'LogicMods',
                        'pre_56': mt is not None and mt < UE56_SWITCH})
    return out


def _log_outcome(text):
    if 'LogSentrySdk: Error: Fatal error!' in text or 'appError called' in text:
        return 'crash'
    if re.search(r'\]LogExit: Exiting\.|\]Log file closed', text):
        return 'exit'
    return 'cut-off'


def run_outcomes(log_dir, dump_dirs=()):
    """Each kept Vein log -> {'log', 'start', 'end', 'outcome', 'paks'}; a cut-off log with a UE4SS crash dump within two
    minutes of its last line counts as a crash."""
    dumps = []
    for d in dump_dirs:
        for f in glob.glob(os.path.join(d, 'crash_*.dmp')):
            m = re.search(r'crash_(\d{4})_(\d\d)_(\d\d)_(\d\d)_(\d\d)_(\d\d)', os.path.basename(f))
            if m:
                dumps.append(time.mktime(tuple(int(x) for x in m.groups()) + (0, 0, -1)))
    runs = []
    for f in sorted(glob.glob(os.path.join(log_dir, 'Vein*.log'))):
        text = _read(f)
        if not text:
            continue
        stamps = [VEIN_TS.match(l) for l in text.splitlines()[-400:]]
        stamps = [s for s in stamps if s]
        first = next((x for x in (VEIN_TS.match(l) for l in text.splitlines()) if x), None)
        conv = lambda s: calendar.timegm(tuple(int(x) for x in s.groups()) + (0, 0, 0))
        end = conv(stamps[-1]) if stamps else None
        outcome = _log_outcome(text)
        dump = False
        if outcome == 'cut-off' and end is not None and any(abs(t - end) < 120 for t in dumps):
            outcome, dump = 'crash', True
        paks = sorted(set(PAK_IN_LOG.findall(text)))
        runs.append({'log': os.path.basename(f), 'start': conv(first) if first else None, 'end': end, 'outcome': outcome,
                     'dump': dump, 'paks': paks})
    runs.sort(key=lambda r: r['start'] or 0)
    return runs


def pak_blame(runs):
    """{pak: {'crash': n, 'exit': n, 'cut-off': n, 'alone_crash': n, 'alone_exit': n}} and a suspects list."""
    table = {}
    for r in runs:
        for p in r['paks']:
            t = table.setdefault(p, {'crash': 0, 'exit': 0, 'cut-off': 0, 'alone_crash': 0, 'alone_exit': 0})
            t[r['outcome']] += 1
            if len(r['paks']) == 1 and r['outcome'] in ('crash', 'exit'):
                t['alone_' + r['outcome']] += 1
    crashes = [r for r in runs if r['outcome'] == 'crash' and r['paks']]
    suspects = []
    for p, t in table.items():
        if t['crash'] >= 2 and t['exit'] == 0:
            in_all = all(p in r['paks'] for r in crashes)
            suspects.append((p, t, in_all))
    suspects.sort(key=lambda s: (-s[2], -s[1]['alone_crash'], -s[1]['crash']))
    return table, suspects


def findings(sc, engine=''):
    """-> [(level, title, detail, fix, items, id)]."""
    F = []
    ini = sc.get('ini') or {}
    if not sc.get('has_ue4ss'):
        F.append(('warn', 'UE4SS is not installed', 'No Vein\\Binaries\\Win64\\ue4ss\\UE4SS.dll: Lua and C++ mods cannot run '
                  '(pak mods still load).', 'Install the VEIN build of UE4SS (Nexus 236 "VEINStable").', None, 'ue4ss'))
    else:
        if not sc.get('proxy'):
            F.append(('error', 'UE4SS proxy DLL missing', 'UE4SS.dll is there but no dwmapi.dll next to the exe, so it never loads.',
                      'Reinstall UE4SS (it ships dwmapi.dll for Win64).', None, 'proxy'))
        force = ini.get('Debug.bForceGUObjectArrayForIteration') or ini.get('General.bForceGUObjectArrayForIteration')
        if force is not None and force.lower() != 'true':
            F.append(('warn', 'bForceGUObjectArrayForIteration is false',
                      'VEINStable (the UE4SS build for VEIN on UE 5.6) and known working settings use true. With it false, UE4SS can stop '
                      'at "FName::StaticAlignment".', 'Set it to true in UE4SS-settings.ini (game closed).', None, 'force'))
        maj = ini.get('EngineVersionOverride.MajorVersion')
        mnr = ini.get('EngineVersionOverride.MinorVersion')
        if maj and mnr and engine:
            want = '.'.join(engine.split('.')[:2])
            if '%s.%s' % (maj, mnr) != want:
                F.append(('error', 'UE4SS engine override %s.%s but the game is UE %s' % (maj, mnr, want),
                          'UE4SS will read the game\'s memory with the wrong layout.',
                          'Set MajorVersion/MinorVersion under [EngineVersionOverride] to %s, or install the UE4SS build for this '
                          'VEIN branch (VEINStable = 5.6, VEINExperimental = 5.8).' % want.replace('.', '/'), None, 'override'))
        loadmap_off = (ini.get('Hooks.HookLoadMap') or '1').strip() == '0'
        users = [m['name'] for m in sc.get('mods') or [] if m['on'] and m['loadmap'] and not m['initgs']]
        if loadmap_off and users:
            F.append(('warn', 'HookLoadMap = 0 but %d mod(s) set up in the LoadMap hook' % len(users),
                      'These mods never run their setup with this setting.', 'Set HookLoadMap = 1 in UE4SS-settings.ini.', users,
                      'loadmap'))
    for m in sc.get('mods') or []:
        if m['nested']:
            F.append(('warn', 'Mod folder one level too deep: %s' % m['name'],
                      'UE4SS looks for Mods\\<Mod>\\Scripts\\main.lua; this folder holds %s.' % ', '.join(m['nested']),
                      'Move the inner folder up into Mods\\ (or let the mod manager redeploy).', None, 'nested'))
        elif m['empty']:
            F.append(('info', 'Leftover folder, no mod files: %s' % m['name'],
                      'Only logs or settings are left (the mod manager removed the mod but not the files it wrote), so nothing runs.',
                      'Reinstall the mod if you want it; otherwise the folder can go.', None, 'leftover'))
        elif not m['kind'] and m['on']:
            F.append(('warn', 'Not a UE4SS mod: %s' % m['name'], 'No Scripts\\main.lua or dlls\\main.dll inside.',
                      'Check the mod\'s install notes; it may belong in another folder.', None, 'nomain'))
        if m['mods_txt'] is False and m['enabled_txt']:
            F.append(('info', '%s: off in mods.txt but has enabled.txt' % m['name'],
                      'UE4SS starts enabled.txt mods after the mods.txt list, so it probably still runs (inferred).',
                      'Delete its enabled.txt to keep it off.', None, 'enabledtxt'))
    missing = [n for n, on in (sc.get('mods_txt') or {}).items() if on and not os.path.isdir(os.path.join(sc['mods_dir'], n))]
    builtin = {'Keybinds', 'CheatManagerEnablerMod', 'ConsoleCommandsMod', 'ConsoleEnablerMod', 'SplitScreenMod', 'LineTraceMod',
               'BPML_GenericFunctions', 'BPModLoaderMod', 'jsbLuaProfilerMod'}
    missing = [n for n in missing if n not in builtin]
    if missing:
        F.append(('info', 'mods.txt turns on %d mod(s) that are not installed' % len(missing), 'Harmless; UE4SS skips them.', '',
                  missing, 'mods_txt'))
    for mod, f, kind, detail in sc.get('native_logs') or []:
        F.append(('warn', '%s: native part does not work on this game build' % mod, detail,
                  'Wait for an update from the author, or remove the mod (its Lua part only loads the DLL).', None, 'native'))
    old = [p['rel'] for p in sc.get('paks') or [] if p['pre_56']]
    if old:
        F.append(('warn', '%d mod pak(s) older than VEIN 0.024 (UE 5.4)' % len(old),
                  'VEIN moved to Unreal 5.6 on 2026-05-29. Paks cooked before that rarely match the game\'s classes and can crash '
                  'it while loading.', 'Look for an updated version; remove them if the game crashes on start.', old, 'oldpak'))
    _, suspects = pak_blame(sc.get('runs') or [])
    present = {p['file'].lower() for p in sc.get('paks') or []}
    gone = []
    for p, t, in_all in suspects:
        why = ('From the game\'s last %d logs: crashed %d time(s) with it mounted (%d with it alone)%s, never exited normally '
               'with it.' % (len(sc['runs']), t['crash'], t['alone_crash'], ', in every crash' if in_all else ''))
        if p.lower() in present:
            F.append(('error', 'Mod pak in %d crash(es) and no clean run: %s' % (t['crash'], p), why,
                      'Remove this pak (disable it in Vortex and deploy) and launch again.', None, 'pakblame'))
        else:
            gone.append('%s: %d crash(es), no clean exit' % (p, t['crash']))
    if gone:
        F.append(('info', 'Paks that crashed earlier launches are no longer installed', 'From the kept Vein logs (P has the table). '
                  'Keep them off unless an update for this game build comes out.', '', gone, 'pakblame_gone'))
    keys = {}
    for m in sc.get('mods') or []:
        if m['on']:
            for k in m['keys']:
                keys.setdefault(k, []).append(m['name'])
    clash = ['%s: %s' % (k, ', '.join(v + ([GAME_KEYS[k]] if k in GAME_KEYS else []))) for k, v in sorted(keys.items())
             if len(v) > 1 or (k in GAME_KEYS)]
    if clash:
        F.append(('warn', 'Keys bound by more than one mod (or by the game)', 'Pressing the key does all of them. Keys set only '
                  'in a menu or read at runtime are not seen here.', 'Change one of them in that mod\'s config.lua (game closed).',
                  clash, 'keys'))
    if sc.get('vortex'):
        F.append(('info', 'Vortex manages these folders', 'Edits made by hand inside Mods\\ or ~mods are overwritten on the next '
                  'deploy.', 'Change mods through Vortex, or keep a copy of any edited config.', None, 'vortex'))
    return F
