# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only readers for The Sims 3's containers: DBPF 2.0 packages, RefPack compression, .Sims3Pack bundles and the
scrambled script resources (S3SA). Only indexes are read unless a resource is asked for, so a big folder stays quick."""
import os, re, struct
from itertools import accumulate

XML, S3SA, ITUN, OBJD, OBJK, JAZZ, LAYO = 0x0333406C, 0x073FAA07, 0x03B33DDF, 0x319E4F1D, 0x02DC343F, 0x02D5DF13, 0x025C95B6
MANIFEST = (0x0166038C, 0x73E93EEB)       # name map and package manifest: every package has them, never a conflict
TUNING = {XML: 'XML', S3SA: 'script', ITUN: 'tuning', OBJD: 'object', OBJK: 'object key', JAZZ: 'animation', LAYO: 'layout'}


class Bad(ValueError):
    """The file is not what its name says, or is cut short."""


def index(path, at=0, n=None):
    """[(type, group, instance, offset, size, unpacked size, compressed)] of a .package / .world / .nhd file. at, n: where
    the package sits inside a bigger file (a .Sims3Pack); offsets are from the package's own start."""
    n = os.path.getsize(path) if n is None else n
    with open(path, 'rb') as f:
        f.seek(at)
        h = f.read(96)
        if len(h) < 96 or h[:4] != b'DBPF':
            if h and not any(h):
                raise Bad('zeroed')
            raise Bad('protected' if h[:4] == b'DBPP' else 'not a package')
        count, size, pos = struct.unpack_from('<I', h, 36)[0], struct.unpack_from('<I', h, 44)[0], struct.unpack_from('<I', h, 64)[0]
        if not count:
            return []
        if pos + size > n:
            raise Bad('cut short')
        f.seek(at + pos)
        d = f.read(size)
    if len(d) < 4:
        raise Bad('cut short')
    flags = struct.unpack_from('<I', d, 0)[0]
    const = [i for i in range(8) if flags >> i & 1]
    vals = struct.unpack_from('<%dI' % len(const), d, 4) if const else ()
    rest = [i for i in range(8) if i not in const]
    row = struct.Struct('<%dI' % len(rest))
    start = 4 + 4 * len(const)
    if start + row.size * count > len(d):
        raise Bad('index cut short')
    base = [0] * 8
    for i, v in zip(const, vals):
        base[i] = v
    out = []
    for r in row.iter_unpack(d[start:start + row.size * count]):
        for i, v in zip(rest, r):
            base[i] = v
        t, g, hi, lo, off, sz, mem, comp = base
        sz &= 0x7FFFFFFF
        if off + sz > n:
            raise Bad('resource past the end')
        out.append((t, g, hi << 32 | lo, off, sz, mem, bool(comp & 0xFFFF)))
    return out


def refpack(d):
    """EA RefPack (0x10FB)."""
    if len(d) < 5 or d[1] != 0xFB:
        raise Bad('not RefPack')
    n = 4 if d[0] & 0x80 else 3
    size, i, o, end = int.from_bytes(d[2:2 + n], 'big'), 2 + n, bytearray(), len(d)
    try:
        while i < end:
            c = d[i]
            if c < 0x80:
                plain, copy, back = c & 3, (c >> 2 & 7) + 3, ((c & 0x60) << 3) + d[i + 1] + 1
                i += 2
            elif c < 0xC0:
                plain, copy, back = d[i + 1] >> 6, (c & 0x3F) + 4, ((d[i + 1] & 0x3F) << 8) + d[i + 2] + 1
                i += 3
            elif c < 0xE0:
                plain, copy, back = c & 3, ((c & 0x0C) << 6) + d[i + 3] + 5, ((c & 0x10) << 12) + (d[i + 1] << 8) + d[i + 2] + 1
                i += 4
            elif c < 0xFC:
                plain, copy, back = ((c & 0x1F) << 2) + 4, 0, 0
                i += 1
            else:
                o += d[i + 1:i + 1 + (c & 3)]
                break
            o += d[i:i + plain]
            i += plain
            if copy:
                if back > len(o):
                    raise Bad('bad RefPack')
                if back >= copy:
                    s = len(o) - back
                    o += o[s:s + copy]
                else:
                    for _ in range(copy):
                        o.append(o[-back])
    except IndexError:
        raise Bad('bad RefPack')
    if len(o) != size:
        raise Bad('bad RefPack')
    return bytes(o)


def read(path, entry):
    with open(path, 'rb') as f:
        f.seek(entry[3])
        d = f.read(entry[4])
    return refpack(d) if entry[6] else d


def script(d):
    """The .NET assembly inside an S3SA resource (XORed 512-byte blocks), or b''."""
    try:
        o = 1
        if d[0] > 1:
            o += 4 + 2 * struct.unpack_from('<i', d, o)[0]
        o += 4 + 64
        count = struct.unpack_from('<H', d, o)[0]
        o += 2
        table = d[o:o + 8 * count]
        o += 8 * count
        size = len(table)
        if size != 8 * count or not count:
            return b''
        seed = sum(struct.unpack('<%dQ' % count, table)) & 0xFFFFFFFFFFFFFFFF & (size - 1)
        out = []
        for i in range(count):
            if table[8 * i] & 1:
                out.append(bytes(512))
                continue
            b = d[o:o + 512]
            o += 512
            walk = list(accumulate(b, initial=seed))
            key = bytes([table[x % size] for x in walk[:-1]])
            out.append((int.from_bytes(b, 'little') ^ int.from_bytes(key, 'little')).to_bytes(len(b), 'little'))
            seed = walk[-1] % size
        out = b''.join(out)
        return out if out[:2] == b'MZ' else b''
    except (IndexError, struct.error):
        return b''


# NRaas mods: VersionStamp's static constructor is  ldstr <namespace>; stsfld; ldc.i4 <version>; stsfld; ret
STAMP = re.compile(rb'\x72...\x70\x80...\x04(?:\x1f(.)|\x20(....)|([\x17-\x1e]))\x80...\x04\x2a', re.S)


def nraas_version(assembly):
    m = STAMP.search(assembly)
    if not m or b'sVersion' not in assembly:
        return None
    a, b, c = m.groups()
    v = a[0] if a else struct.unpack('<i', b)[0] if b else c[0] - 0x16
    return v if 0 < v < 100000 else None


def sims3pack(path):
    """'ok', or what is wrong with a .Sims3Pack: zeroed | not a Sims3Pack | cut short | protected | damaged."""
    n = os.path.getsize(path)
    with open(path, 'rb') as f:
        h = f.read(17)
        if len(h) < 17 or not any(h):
            for at in (0, n // 3, n // 2, max(0, n - 65536)):
                f.seek(at)
                if any(f.read(65536)):
                    return 'not a Sims3Pack'
            return 'zeroed'
        if h[4:11] != b'TS3Pack':
            return 'not a Sims3Pack'
        size = struct.unpack_from('<I', h, 13)[0]
        if 17 + size > n:
            return 'cut short'
        xml, base = f.read(size), 17 + size
        for item in re.findall(rb'<PackagedFile>.*?</PackagedFile>', xml, re.S):
            try:
                length = int(re.search(rb'<Length>(\d+)', item)[1])
                offset = int(re.search(rb'<Offset>(\d+)', item)[1])
            except TypeError:
                return 'damaged'
            if base + offset + length > n:
                return 'cut short'
            if re.search(rb'<Name>[^<]*\.package\s*<', item, re.I):
                f.seek(base + offset)
                magic = f.read(4)
                if magic == b'DBPP':
                    return 'protected'
                if magic != b'DBPF':
                    return 'damaged'
    return 'ok'


def pack_parts(path):
    """[(content type, offset, length)] of the packages inside a .Sims3Pack."""
    with open(path, 'rb') as f:
        h = f.read(17)
        if h[4:11] != b'TS3Pack':
            return []
        size = struct.unpack_from('<I', h, 13)[0]
        xml = f.read(size)
    out = []
    for item in re.findall(rb'<PackagedFile>.*?</PackagedFile>', xml, re.S):
        m = [re.search(rb'<%s>\s*([^<]*?)\s*</' % k, item, re.I) for k in (b'Name', b'Offset', b'Length', b'ContentType')]
        if m[0] and m[1] and m[2] and m[0][1].lower().endswith(b'.package'):
            out.append((m[3][1].decode('ascii', 'replace').lower() if m[3] else '', 17 + size + int(m[1][1]), int(m[2][1])))
    return out


def pe(path):
    """{'bits': 32|64, 'laa': bool} of an exe or DLL, or None."""
    try:
        with open(path, 'rb') as f:
            h = f.read(4096)
        o = struct.unpack_from('<I', h, 0x3C)[0]
        if h[:2] != b'MZ' or h[o:o + 4] != b'PE\0\0':
            return None
        machine, flags = struct.unpack_from('<H', h, o + 4)[0], struct.unpack_from('<H', h, o + 22)[0]
        return {'bits': 64 if machine == 0x8664 else 32, 'laa': bool(flags & 0x20)}
    except (OSError, struct.error):
        return None
