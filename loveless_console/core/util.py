# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small helpers shared by everything: levels, formatting, safe file IO."""
import os, json, datetime, threading, time

IS_WIN = os.name == 'nt'

LEVELS = ['noise', 'debug', 'info', 'warn', 'error', 'fatal']


def level_num(name):
    try:
        return LEVELS.index(name)
    except ValueError:
        return 2


def now_stamp():
    return datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')


def human_size(n):
    if n is None:
        return '-'
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024:
            return ('%d %s' % (n, unit)) if unit == 'B' else ('%.1f %s' % (n, unit))
        n /= 1024.0
    return '%.1f PB' % n


def gb(n):
    return (n or 0) / 1024.0 ** 3


def fmt_dur(sec):
    if sec is None:
        return '-'
    sec = int(sec)
    if sec < 60:
        return '%ds' % sec
    if sec < 3600:
        return '%dm %02ds' % (sec // 60, sec % 60)
    return '%dh %02dm' % (sec // 3600, (sec % 3600) // 60)


def fmt_time(ts):
    return datetime.datetime.fromtimestamp(ts).strftime('%Y-%m-%d %H:%M') if ts else '-'


def decode(b):
    try:
        return b.decode('utf-8')
    except UnicodeDecodeError:
        return b.decode('cp1252', 'replace')


def read_text(path, max_bytes=None):
    with open(path, 'rb') as fh:
        data = fh.read(max_bytes) if max_bytes else fh.read()
    if data.startswith(b'\xef\xbb\xbf'):
        data = data[3:]
    elif data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16', 'replace')
    return decode(data)


def load_json(path, default=None):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return default


def load_json_kept(path, default=None, tries=3):
    """For files that are read, changed and written back (history, ledger). Unlike load_json, only a missing file gives
    the default: a file that cannot be read raises OSError (after a few tries: an antivirus or sharing lock passes), so
    the caller never writes a near-empty list over the real one. A file that cannot be parsed (cut off by a hard reset)
    is moved aside as <name>.broken-<time>, kept, and the default is returned."""
    for i in range(tries):
        try:
            with open(path, encoding='utf-8') as fh:
                text = fh.read()
            break
        except FileNotFoundError:
            return default
        except OSError:
            if i == tries - 1:
                raise
            time.sleep(0.2)
    try:
        return json.loads(text)
    except ValueError:
        aside = '%s.broken-%s' % (path, time.strftime('%Y%m%d-%H%M%S'))
        os.replace(path, aside)
        return default


def save_json(path, data, indent=1):
    """Atomic write: a crash or power loss mid-write never leaves half a file. Each write has its own temp file (two
    threads writing state.json used to share one) and is flushed to disk before it replaces the old file."""
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    tmp = '%s.%d.%d.tmp' % (path, os.getpid(), threading.get_ident())
    try:
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, indent=indent, default=str)
            fh.flush()
            os.fsync(fh.fileno())
        for i in range(20):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:                  # Windows: another writer is replacing the same file this instant
                if i == 19:
                    raise
                time.sleep(0.01 * (i + 1))
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def newest(paths):
    best = None
    for p in paths:
        try:
            m = os.path.getmtime(p)
        except OSError:
            continue
        if best is None or m > best[0]:
            best = (m, p)
    return best[1] if best else None
