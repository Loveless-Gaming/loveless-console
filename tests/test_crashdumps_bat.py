# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Enable-CrashDumps.bat, run on a scratch key under HKEY_CURRENT_USER: other programs' settings must survive."""
import os, shutil, subprocess, sys, tempfile

BAT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'Enable-CrashDumps.bat')
KEY = r'Software\LovelessConsoleTest\LocalDumps'
OURS = {'DumpFolder': r'%LOCALAPPDATA%\CrashDumps', 'DumpType': 1, 'DumpCount': 10}


def _drop(winreg, key):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            subs = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except OSError:
        return
    for s in subs:
        _drop(winreg, key + '\\' + s)
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


def _values(winreg, sub=''):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY + sub) as k:
            return {n: v for n, v, _ in (winreg.EnumValue(k, i) for i in range(winreg.QueryInfoKey(k)[1]))}
    except OSError:
        return None


def _set(winreg, sub, vals):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY + sub) as k:
        for n, v in vals.items():
            winreg.SetValueEx(k, n, 0, winreg.REG_DWORD if isinstance(v, int) else winreg.REG_EXPAND_SZ, v)


def test_only_our_own_setting_is_touched():
    if sys.platform != 'win32':
        return
    import winreg
    root = tempfile.mkdtemp(prefix='lmc bat-')          # with a space, like many real folders
    try:
        s = open(BAT, encoding='ascii').read()
        for old, new in ((r'HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps', 'HKCU\\' + KEY),
                         ('net session >nul 2>nul ||', 'ver >nul ||'), ('\npause', '\nrem')):
            assert s.count(old) == 1, old
            s = s.replace(old, new)
        bat = os.path.join(root, 'dumps.bat')
        open(bat, 'w', encoding='ascii').write(s)

        def run(*a):
            return subprocess.run(['cmd', '/c', bat, *a], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30).stdout

        _drop(winreg, KEY)
        assert 'Done.' in run() and _values(winreg) == OURS
        assert 'Done.' in run() and _values(winreg) == OURS                    # twice is fine
        assert 'off again' in run('off') and _values(winreg) is None           # nothing else in there: the key goes too
        assert 'nothing was changed' in run('off')
        # another program's entry stays, whatever we do
        other = {'DumpFolder': r'%PROGRAMDATA%\Other\Dumps', 'DumpType': 2}
        _set(winreg, r'\other.exe', other)
        run()
        assert _values(winreg) == OURS and _values(winreg, r'\other.exe') == other
        assert 'left alone' in run('OFF')
        assert _values(winreg) == {} and _values(winreg, r'\other.exe') == other
        # a general setting that is not ours is neither overwritten nor removed
        for theirs in ({'DumpFolder': r'D:\Dumps', 'DumpType': 1, 'DumpCount': 10}, dict(OURS, DumpType=2), dict(OURS, DumpCount=100), {'DumpType': 2}):
            _drop(winreg, KEY)
            _set(winreg, '', theirs)
            assert 'nothing was changed' in run() and _values(winreg) == theirs
            assert 'nothing was changed' in run('off') and _values(winreg) == theirs
    finally:
        _drop(winreg, r'Software\LovelessConsoleTest')
        shutil.rmtree(root)


def test_admin_request_works_without_an_argument():
    """Start-Process refuses an empty -ArgumentList, so a plain double-click must still pass something."""
    s = open(BAT, encoding='ascii').read()
    assert "-ArgumentList $env:DO" in s and 'set "DO=on"' in s and "'%*'" not in s
