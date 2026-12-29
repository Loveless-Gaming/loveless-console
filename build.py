# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile the console into a folder that runs without Python. Windows, 64-bit.

    py -m pip install -r requirements.txt
    py build.py [--out FOLDER] [--jobs N]

The result is <out>\\Loveless Mod Console: the .bat files, the texts and program\\<version>. The first time, Nuitka may
download a C compiler. The compile takes some minutes. The compiler can store the path of the folder it works in: before you
share a build, use an --out folder without your name in it.

A program made here never updates itself: the updater is left out, so it can't install the official releases over your own
version. If you share your build, the GPL asks you to share its source too, and please give it your own name and logo.
"""
import argparse, os, re, shutil, subprocess, sys, sysconfig

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = 'Loveless Mod Console'
EXE = 'loveless-mod-console.exe'
UPDATER_FILES = ('updater.py', 'signing.py')
NO_UPDATES = "UPDATES = False\nBASE = ''\nKEYS = ()\nTEST_HOST = ''\n"


def text(path, content):
    with open(path, 'wb') as f:
        f.write(content.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-8'))


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def copy_source(src):
    """The compiler works on a copy, so this folder stays as it is."""
    shutil.copytree(os.path.join(HERE, 'loveless_console'), os.path.join(src, 'loveless_console'),
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    core = os.path.join(src, 'loveless_console', 'core')
    for f in UPDATER_FILES:
        os.remove(os.path.join(core, f))
    text(os.path.join(core, 'channel.py'), NO_UPDATES)


def compile_exe(src, out, version, jobs):
    logo = 'loveless_console/core/logo.svg'
    subprocess.run([sys.executable, '-m', 'nuitka', '--mode=standalone', '--python-flag=-m,no_docstrings,no_asserts',
                    '--include-package=loveless_console', '--include-data-files=%s=%s' % (logo, logo),
                    '--nofollow-import-to=tkinter,unittest,pytest,pydoc,doctest,setuptools,pip',
                    '--include-windows-runtime-dlls=yes', '--assume-yes-for-downloads', '--output-dir=' + out,
                    '--output-filename=' + EXE, '--jobs=%d' % jobs, '--product-name=' + NAME,
                    '--file-description=%s (built from source)' % NAME, '--file-version=' + version,
                    '--product-version=' + version, '--copyright=GPL-3.0-or-later', 'loveless_console'], cwd=src, check=True)
    return os.path.join(out, next(d for d in os.listdir(out) if d.endswith('.dist')))


def assemble(dist, dest, version):
    shutil.copytree(dist, os.path.join(dest, 'program', version))
    for f in sorted(os.listdir(HERE)):
        if f == 'Enable-CrashDumps.bat':
            shutil.copyfile(os.path.join(HERE, f), os.path.join(dest, f))
        elif f.endswith(' Console.bat') and f != 'Loveless Console.bat':
            # not with `call`: it reads % signs twice, which breaks a folder such as "100% mods"
            game = re.search(r'--game (\w+)', read(os.path.join(HERE, f))).group(1)
            text(os.path.join(dest, f), '@"%%~dp0Loveless Console.bat" --game %s %%*\n' % game)
    # 0, 1, 2 = the results of --check: close. Anything else: keep the window open so the message can be read.
    text(os.path.join(dest, 'Loveless Console.bat'),
         '@echo off\nsetlocal\ncd /d "%%~dp0"\n"%%~dp0program\\%s\\%s" %%*\n'
         'if not "%%ERRORLEVEL%%"=="0" if not "%%ERRORLEVEL%%"=="1" if not "%%ERRORLEVEL%%"=="2" pause\n' % (version, EXE))
    text(os.path.join(dest, 'MANUAL.txt'), read(os.path.join(HERE, 'docs', 'MANUAL.md')))
    text(os.path.join(dest, 'LICENSE.txt'), read(os.path.join(HERE, 'LICENSE')))
    notices = 'This program includes the Python runtime, compiled with Nuitka.\n'
    python_license = os.path.join(sysconfig.get_paths()['stdlib'], '..', 'LICENSE.txt')
    if os.path.isfile(python_license):
        notices += 'The Python licence follows.\n\n' + read(python_license)
    text(os.path.join(dest, 'THIRD-PARTY-NOTICES.txt'), notices)


def main():
    ap = argparse.ArgumentParser(description='Compile the console into a folder that runs without Python.')
    ap.add_argument('--out', default=os.path.join(HERE, 'build'), help='where to build (default: build, next to this file)')
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 4, help='how many compilers run at once')
    a = ap.parse_args()
    if sys.platform != 'win32':
        sys.exit('The console is a Windows program: build it on Windows.')
    version = re.search(r'^VERSION = "([\d.]+)"', read(os.path.join(HERE, 'loveless_console', '__init__.py')), re.M).group(1)
    out = os.path.abspath(a.out)
    src, work, dest = os.path.join(out, 'src'), os.path.join(out, 'nuitka'), os.path.join(out, NAME)
    if os.path.exists(os.path.join(dest, 'data')):
        sys.exit('%s has a data folder with settings and save backups. Move that folder away first.' % dest)
    for d in (src, work, dest):
        if os.path.isdir(d):
            shutil.rmtree(d)
    copy_source(src)
    assemble(compile_exe(src, work, version, a.jobs), dest, version)
    print('\nDone: %s' % dest)


if __name__ == '__main__':
    main()
