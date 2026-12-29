# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reader for X-Ray .db archives (Anomaly 1.5.x). Read-only.

Format (xrCore LocatorAPI): a chunked file. Chunk 0x29A = [header] ltx text (entry_point),
chunk 1 = file table (flag 0x80000000 = LZHUF-compressed, first u32 = unpacked size),
chunk 0 = file data. Table entry: u16 size, u32 real, u32 compressed, u32 crc32, name, u32 offset.
File data is LZO1X-compressed when real != compressed. Verified against CRC32 on Anomaly 1.5.3.
"""
import os, struct, zlib
from bisect import bisect_right

# ---------------- LZHUF: the packed file table ----------------
# Written for this project from how the format works. A packed stream is the unpacked size (u32), then bits, highest first:
#   a symbol from a Huffman code that adapts as it goes: 0-255 is that byte, 256 and up is a copy of (symbol - 253) bytes;
#   after a copy symbol, how far back: the top 6 bits as a fixed prefix code, then 6 plain bits.
# Copies may reach up to 4096 bytes back; what lies before the start counts as spaces.
_SYMBOLS = 314
_REBUILD_AT = 0x4000   # total weight at which all weights are halved (0x8000 corrupts tables larger than ~60 KB)
_FAR_CODES = {3: 1, 4: 3, 5: 8, 6: 12, 7: 24, 8: 16}   # fixed prefix code: how many values have a code of each length
_WINDOW = 4096


class _AdaptiveCode:
    """The adapting Huffman code. Places are sorted by weight, the root is last. What a place holds is either a symbol,
    stored as ~symbol, or the first of its two children, which always sit side by side."""

    def __init__(self):
        self._build([1] * _SYMBOLS, [~x for x in range(_SYMBOLS)])

    def _build(self, weight, holds):
        for first in range(0, 2 * _SYMBOLS - 2, 2):
            both = weight[first] + weight[first + 1]
            at = bisect_right(weight, both)
            weight.insert(at, both); holds.insert(at, first)
        self.weight, self.holds = weight, holds
        self.root = len(holds) - 1
        self.above = [0] * len(holds)       # place -> its parent's place
        self.home = [0] * _SYMBOLS          # symbol -> its place
        for place in range(len(holds)):
            self._link(place)

    def _link(self, place):
        what = self.holds[place]
        if what < 0:
            self.home[~what] = place
        else:
            self.above[what] = self.above[what + 1] = place

    def count(self, symbol):
        """One more of this symbol: every place on its way to the root gets heavier, and the order is kept."""
        if self.weight[self.root] == _REBUILD_AT:
            leaves = [i for i, what in enumerate(self.holds) if what < 0]
            self._build([(self.weight[i] + 1) // 2 for i in leaves], [self.holds[i] for i in leaves])
        weight, holds = self.weight, self.holds
        place = self.home[symbol]
        while True:
            last = bisect_right(weight, weight[place], place) - 1     # the last place that weighs the same
            if last != place:
                holds[place], holds[last] = holds[last], holds[place]
                self._link(place); self._link(last)
            weight[last] += 1
            if last == self.root:
                return
            place = self.above[last]


def lzhuf_decompress(src):
    size = struct.unpack_from('<I', src, 0)[0]
    end, at = len(src) * 8, 32

    def bit():
        nonlocal at
        b = src[at >> 3] >> (7 - (at & 7)) & 1 if at < end else 0
        at += 1
        return b

    code = _AdaptiveCode()
    out = bytearray(b' ' * _WINDOW)
    while len(out) < _WINDOW + size:
        what = code.holds[code.root]
        while what >= 0:
            what = code.holds[what + bit()]
        symbol = ~what
        code.count(symbol)
        if symbol < 256:
            out.append(symbol); continue
        got = bit() << 1 | bit()
        first = top = 0         # first code of this length, and the value it stands for
        for length, many in _FAR_CODES.items():
            got = got << 1 | bit(); first <<= 1
            if got - first < many:
                top += got - first; break
            first += many; top += many
        low = 0
        for _ in range(6):
            low = low << 1 | bit()
        start = len(out) - (top << 6 | low) - 1
        for i in range(start, start + symbol - 253):
            out.append(out[i])
    return bytes(out[_WINDOW:_WINDOW + size])


# ---------------- LZO1X (xrCore rtc_decompress) ----------------
# Follows lzo1x_decompress of the LZO library, Copyright (C) Markus F.X.J. Oberhumer, GPL-2.0-or-later (oberhumer.com).
def lzo1x_decompress(src):
    out = bytearray(); ip = 0

    def cp(m_pos, n):
        dist = len(out) - m_pos
        if dist >= n:
            out.extend(out[m_pos:m_pos + n])
        else:
            for k in range(n):
                out.append(out[m_pos + k])
    state = 'loop'; t = 0
    if src[0] > 17:
        t = src[0] - 17; ip = 1
        if t < 4:
            state = 'match_next'
        else:
            out += src[ip:ip + t]; ip += t; state = 'first_literal_run'
    while True:
        if state == 'loop':
            t = src[ip]; ip += 1
            if t >= 16:
                state = 'match'; continue
            if t == 0:
                while src[ip] == 0:
                    t += 255; ip += 1
                t += 15 + src[ip]; ip += 1
            out += src[ip:ip + t + 3]; ip += t + 3
            state = 'first_literal_run'; continue
        if state == 'first_literal_run':
            t = src[ip]; ip += 1
            if t >= 16:
                state = 'match'; continue
            m_pos = len(out) - (1 + 0x800) - (t >> 2) - (src[ip] << 2); ip += 1
            cp(m_pos, 3); state = 'match_done'; continue
        if state == 'match':
            if t >= 64:
                m_pos = len(out) - 1 - ((t >> 2) & 7) - (src[ip] << 3); ip += 1
                cp(m_pos, (t >> 5) + 1); state = 'match_done'; continue
            elif t >= 32:
                t &= 31
                if t == 0:
                    while src[ip] == 0:
                        t += 255; ip += 1
                    t += 31 + src[ip]; ip += 1
                m_pos = len(out) - 1 - ((src[ip] >> 2) + (src[ip + 1] << 6)); ip += 2
            elif t >= 16:
                m_pos = len(out) - ((t & 8) << 11)
                t &= 7
                if t == 0:
                    while src[ip] == 0:
                        t += 255; ip += 1
                    t += 7 + src[ip]; ip += 1
                m_pos -= (src[ip] >> 2) + (src[ip + 1] << 6); ip += 2
                if m_pos == len(out):
                    return bytes(out)
                m_pos -= 0x4000
            else:
                m_pos = len(out) - 1 - (t >> 2) - (src[ip] << 2); ip += 1
                cp(m_pos, 2); state = 'match_done'; continue
            cp(m_pos, t + 2); state = 'match_done'; continue
        if state == 'match_done':
            t = src[ip - 2] & 3
            state = 'loop' if t == 0 else 'match_next'; continue
        if state == 'match_next':
            out += src[ip:ip + t]; ip += t
            t = src[ip]; ip += 1
            state = 'match'; continue


class DbArchive:
    """One .db archive. Only the header and file table are read until read() is called."""

    def __init__(self, path):
        self.path = path
        self.entry_point = ''
        self.files = {}  # lower-case relative name -> (real, comp, crc, ptr)
        self._data_off = None
        self._load()

    def _load(self):
        with open(self.path, 'rb') as fh:
            size = os.fstat(fh.fileno()).st_size
            off = 0
            while off + 8 <= size:
                fh.seek(off)
                cid, sz = struct.unpack('<II', fh.read(8))
                cid_base = cid & 0x7FFFFFFF
                if cid_base == 0x29A:
                    txt = fh.read(sz).decode('latin-1', 'replace')
                    for line in txt.splitlines():
                        if line.strip().lower().startswith('entry_point'):
                            self.entry_point = line.split('=', 1)[1].strip()
                elif cid_base == 1:
                    raw = fh.read(sz)
                    table = lzhuf_decompress(raw) if cid & 0x80000000 else raw
                    p = 0
                    while p + 2 <= len(table):
                        bs = struct.unpack_from('<H', table, p)[0]
                        real, comp, crc = struct.unpack_from('<III', table, p + 2)
                        name = table[p + 14:p + 14 + bs - 16].decode('latin-1')
                        ptr = struct.unpack_from('<I', table, p + 14 + bs - 16)[0]
                        p += 2 + bs
                        if name.endswith('\\'):
                            continue
                        self.files[name.lower()] = (real, comp, crc, ptr)
                off += 8 + sz

    def prefix(self):
        """Path prefix below the game root that the archive mounts at (normally 'gamedata\\')."""
        ep = self.entry_point.replace('/', '\\')
        if ep.lower().startswith('$fs_root$'):
            ep = ep[len('$fs_root$'):]
        ep = ep.strip('\\')
        return (ep + '\\').lower() if ep else ''

    def read(self, name, verify=True):
        real, comp, crc, ptr = self.files[name.lower()]
        with open(self.path, 'rb') as fh:
            fh.seek(ptr)
            raw = fh.read(comp)
        data = raw if real == comp else lzo1x_decompress(raw)
        if verify and (zlib.crc32(data) & 0xFFFFFFFF) != crc:
            raise ValueError('CRC mismatch in %s : %s' % (self.path, name))
        return data


def find_archives(anomaly_root):
    db = os.path.join(anomaly_root, 'db')
    out = []
    for dirpath, dirs, files in os.walk(db):
        for f in files:
            fl = f.lower()
            if '.db' in fl and ' - copy' not in fl:
                out.append(os.path.join(dirpath, f))
    out.sort()
    return out
