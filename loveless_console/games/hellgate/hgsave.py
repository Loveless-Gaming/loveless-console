# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Loveless Gaming: Hellgate: London single-player save editor (.hg1).

Written from scratch.
Standard library only. No game files are included; the few stat codes, row numbers and widths below were read from
the game's own stats table.

Interface
---------
    save = HellgateSave.load(path)      or  HellgateSave(data_bytes)
    save.name, save.level, save.experience, save.item_count, save.variant
    save.values()                       {"palladium": 1298, "stat_points": 0, ...}
    save.limits()                       {"palladium": (0, 9999999), ...}
    save.can_set("stat_points")         (True, "") or (False, "reason")
    save.set("palladium", 50000)        changes the save in memory only
    save.to_bytes()                     the whole file, checksum and lengths rebuilt
    edit_file(path, {"palladium": 50000}, backup_dir)   the safe way to change a file on disk

Everything raises SaveError, with a message fit to show the player, instead of guessing.
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

__all__ = ["HellgateSave", "SaveError", "edit_file", "game_running", "FIELDS"]


class SaveError(Exception):
    """The save is not understood, or the change is not safe to make."""


# --- fixed parts of the file -----------------------------------------------------------------------------------
HEADER_SIZE = 0x2028            # everything before the packed part; carried through unchanged
BODY = 0x1C                     # the checksummed part starts this many bytes into the packed part
PLAYER_WORD = 0xBDE77D81         # second word of a record; looks like a set of 'what is present' bits
ITEM_WORDS = (0x21A76E09, 0x21A76E89)    # the second is a companion with its own health
RECORD_END = 0x2B523460         # last 32 bits of every record
TAIL_MAGIC = 0x91103A74
# (record version word, record flags) -> extra bits between the code list and the stat list
VARIANTS = {(0x020000BF, 1): ("current", 0), (0x020000CF, 9): ("older", 64)}
NAME_GAP = 100                  # undecoded bits between the tail pointer and the name
LIST_LEAD = 26                  # bits before the stat count; always the same value
LIST_LEAD_VALUE = 0x14
MAX_RECORD_BITS = 1 << 24


@dataclass(frozen=True)
class Field:
    code: int                   # the game's 16-bit code for the stat
    row: int                    # its row in the game's stats table: entries are stored in this order
    width: int                  # bits used when a new entry has to be added
    low: int
    high: int
    addable: bool               # the game leaves the entry out at zero, so it may have to be added


# Codes, rows and widths: from the game's own stats table. High limits below the field width are ours, on purpose.
FIELDS = {
    "palladium": Field(0x3532, 145, 24, 0, 9_999_999, True),
    "stat_points": Field(0x3932, 149, 10, 0, 1000, True),
    "skill_points": Field(0x7534, 326, 12, 0, 4000, True),
    "accuracy": Field(0x4730, 22, 10, 1, 1000, False),
    "strength": Field(0x5530, 34, 10, 1, 1000, False),
    "stamina": Field(0x4B30, 24, 10, 1, 1000, False),
    "willpower": Field(0x4D30, 26, 10, 1, 1000, False),
}
LEVEL_CODE = 0x3030
EXPERIENCE_CODE = 0x3632
# Table rows of the stats seen in characters so far. Used only to find where a new entry belongs.
_ROW_OF = {
    0x3030: 0, 0x3430: 6, 0x3530: 7, 0x4230: 13, 0x4330: 15, 0x4430: 19, 0x4730: 22, 0x4B30: 24, 0x4D30: 26,
    0x5530: 34, 0x6330: 48, 0x3231: 75, 0x4D31: 95, 0x4F31: 97, 0x6231: 111, 0x6431: 114, 0x7031: 126,
    0x3532: 145, 0x3632: 146, 0x3732: 147, 0x3832: 148, 0x3932: 149, 0x6A32: 183, 0x5033: 230, 0x5133: 231,
    0x5233: 232, 0x4334: 242, 0x6E41: 243, 0x5034: 293, 0x6B34: 314, 0x6C34: 315, 0x7534: 326, 0x7634: 327,
    0x7734: 328, 0x7834: 329, 0x7934: 330, 0x7A34: 331, 0x4635: 347, 0x4735: 348, 0x4835: 350, 0x4935: 351,
    0x3536: 400, 0x4436: 409, 0x4536: 410, 0x7136: 450, 0x7536: 454, 0x7636: 455, 0x5245: 499, 0x7A41: 568,
    0x3042: 572, 0x3142: 573, 0x7339: 656, 0x7639: 659, 0x7839: 661, 0x7939: 662, 0x4F41: 689, 0x6842: 743,
    0x6143: 769, 0x5044: 830, 0x5144: 831, 0x5844: 836, 0x5944: 837, 0x5A44: 838, 0x6144: 839, 0x6644: 844,
    0x7944: 856, 0x3245: 859,
}


def _crc_table():
    table = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7 if c & 0x80000000 else c << 1) & 0xFFFFFFFF
        table.append(c)
    return table


_CRC = _crc_table()


def checksum(data: bytes) -> int:
    """CRC-32, polynomial 04C11DB7, high bit first, start 0, no final change."""
    c = 0
    for x in data:
        c = ((c << 8) & 0xFFFFFFFF) ^ _CRC[(c >> 24) ^ x]
    return c


class _Bits:
    """Bits read low bit first. Positions count from the start of the packed part."""

    def __init__(self, data: bytes, count: int):
        self.data, self.count = data, count

    def get(self, pos: int, width: int) -> int:
        if pos < 0 or width < 0 or pos + width > self.count:
            raise SaveError("The save ends in the middle of a value.")
        first, last = pos >> 3, (pos + width + 7) >> 3
        return (int.from_bytes(self.data[first:last], "little") >> (pos & 7)) & ((1 << width) - 1)


@dataclass
class Param:
    width: int
    extra: int | None
    table: int | None


@dataclass
class Entry:
    """One stat: a code, how its value is packed, and one or more values."""
    pos: int
    code: int
    params: list[Param]
    width: int
    shift: int | None
    offset: int | None
    extra: int | None
    table: int | None
    many: bool
    values: list[tuple[tuple[int, ...], int]]
    value_pos: list[int] = field(default_factory=list)
    end: int = 0

    def encode(self) -> tuple[int, int]:
        """The entry as (bits, bit length), built from its parts."""
        out = _Writer()
        out.put(self.code, 16)
        out.put(len(self.params), 2)
        for p in self.params:
            out.put(1, 1)
            out.put(p.width, 6)
            out.put(0, 1)
            out.put(p.extra is not None, 1)
            if p.extra is not None:
                out.put(p.extra, 1)
            out.put(p.table is None, 1)
            if p.table is not None:
                out.put(p.table, 16)
        out.put(self.width, 6)
        for part in (self.shift, self.offset, self.extra):
            out.put(part is not None, 1)
        for part, width in ((self.shift, 4), (self.offset, 12), (self.extra, 1)):
            if part is not None:
                out.put(part, width)
        out.put(self.table is None, 1)
        out.put(0, 1)
        if self.table is not None:
            out.put(self.table, 16)
        out.put(self.many, 1)
        if self.many:
            out.put(len(self.values), 10)
        for keys, value in self.values:
            for p, key in zip(self.params, keys):
                out.put(key, p.width)
            out.put(value, self.width)
        return out.value, out.length


class _Writer:
    def __init__(self):
        self.value = self.length = 0

    def put(self, value: int, width: int) -> None:
        value = int(value)
        if value < 0 or value >> width:
            raise SaveError("A value does not fit in the space the save has for it.")
        self.value |= value << self.length
        self.length += width


def _read_entry(bits: _Bits, pos: int) -> Entry:
    start = pos

    def take(width):
        nonlocal pos
        value = bits.get(pos, width)
        pos += width
        return value

    code = take(16)
    params = []
    for _ in range(take(2)):
        present, width, flag = take(1), take(6), take(1)
        if not present or flag:
            raise SaveError(f"Unknown parameter layout for stat {code:04X}.")
        extra = take(1) if take(1) else None
        params.append(Param(width, extra, None if take(1) else take(16)))
    width = take(6)
    has_shift, has_offset, has_extra = take(1), take(1), take(1)
    shift = take(4) if has_shift else None
    offset = take(12) if has_offset else None
    extra = take(1) if has_extra else None
    plain, reserved = take(1), take(1)
    if reserved:
        raise SaveError(f"Unknown value layout for stat {code:04X}.")
    table = None if plain else take(16)
    many = bool(take(1))
    entry = Entry(start, code, params, width, shift, offset, extra, table, many, [])
    for _ in range(take(10) if many else 1):
        keys = tuple(take(p.width) for p in params)
        entry.value_pos.append(pos)
        entry.values.append((keys, take(width)))
    entry.end = pos
    return entry


@dataclass
class _Layout:
    variant: str
    name: str
    tail_pointer: int           # where the pointer to the tail section is
    count_pos: int              # where the 16-bit stat count is
    entries: list[Entry]
    items_pos: int              # the 32-bit pointer and 10-bit count before the first item
    items: list[tuple[int, int]]
    tail: int
    pointers: list[int]         # every 32-bit absolute bit position stored after the stat list, plus tail_pointer


def _item_pointers(bits: _Bits, start: int, length: int) -> list[int]:
    """Pointers inside one item: each holds the position of a record-end marker inside the same item."""
    end = start + length
    window = bits.get(start, length)
    found = []
    for pos in range(start + 128, end - 63):
        value = (window >> (pos - start)) & 0xFFFFFFFF
        if pos + 32 <= value <= end - 32 and (window >> (value - start)) & 0xFFFFFFFF == RECORD_END:
            found.append(pos)
    if not found or not any(bits.get(p, 32) == end - 32 for p in found):
        raise SaveError("An item in this save has a layout that is not understood.")
    if any(b - a < 32 for a, b in zip(found, found[1:])):
        raise SaveError("An item in this save can be read in two ways, so it was left alone.")
    return found


def _analyse(bits: _Bits) -> _Layout:
    key = (bits.get(0, 32), bits.get(64, 32))
    if bits.get(32, 32) != PLAYER_WORD or key not in VARIANTS:
        raise SaveError("This save comes from a game version that is not supported.")
    variant, extra = VARIANTS[key]

    # These words are the same in every known save.
    if bits.get(256, 8) != 0x1B or bits.get(288, 64) != 0xFFFFFFFFFFFFFFF4 or bits.get(352, 4) != 0xF:
        raise SaveError("The start of this save is not laid out as expected.")
    codes = bits.get(356, 8)
    pos = 364 + 16 * codes + 5
    if bits.get(pos, 16) != 0x3030:
        raise SaveError("The start of this save is not laid out as expected.")
    tail_pointer = pos + 16
    tail = bits.get(tail_pointer, 32)

    pos = tail_pointer + 32 + NAME_GAP
    length = bits.get(pos, 8)
    chars = [bits.get(pos + 8 + 16 * i, 16) for i in range(length)]
    name = "".join(map(chr, chars))
    pos += 8 + 16 * length
    pos += 8 + 16 * bits.get(pos, 8) + extra
    if bits.get(pos, LIST_LEAD) != LIST_LEAD_VALUE:
        raise SaveError("The character's stats are not where they should be.")
    count_pos = pos + LIST_LEAD
    pos = count_pos + 16
    entries = []
    for _ in range(bits.get(count_pos, 16)):
        entries.append(_read_entry(bits, pos))
        pos = entries[-1].end
    if not entries or entries[0].code != LEVEL_CODE:
        raise SaveError("The character's stats are not where they should be.")

    # Tail section: its own magic word, then a pointer to its own last 32 bits.
    if not pos < tail < bits.count - 64 or bits.get(tail, 32) != TAIL_MAGIC:
        raise SaveError("The end section of this save was not found.")
    if bits.get(tail + 32, 32) != bits.count - 32 or bits.get(bits.count - 32, 32) != RECORD_END:
        raise SaveError("The end section of this save is not complete.")

    items_pos, items = _find_items(bits, pos, tail)
    pointers = [tail_pointer, items_pos]
    for start, size in items:
        pointers += _item_pointers(bits, start, size)
    pointers.append(tail + 32)
    return _Layout(variant, name, tail_pointer, count_pos, entries, items_pos, items, tail, pointers)


def _find_items(bits: _Bits, stats_end: int, tail: int) -> tuple[int, list[tuple[int, int]]]:
    """The item list: a pointer to the tail section, a 10-bit count, then exactly that many records up to the tail.

    The fields between the stats and this list are not decoded, so the list is searched for, and accepted only if
    one single place fits completely.
    """
    window = bits.get(stats_end, tail - stats_end)
    fits, at = [], -1
    # Search for the pointer value itself, then prove the whole chain.
    text = bin(window | 1 << (tail - stats_end))[3:][::-1]
    needle = bin(tail | 1 << 32)[3:][::-1]
    while (at := text.find(needle, at + 1)) >= 0:
        pos = stats_end + at
        if pos + 42 > tail:
            break
        items, here = [], pos + 42
        for _ in range(bits.get(pos + 32, 10)):
            if here + 128 > tail or bits.get(here + 32, 32) not in ITEM_WORDS:
                break
            size = bits.get(here + 96, 32)
            if not 128 < size <= min(MAX_RECORD_BITS, tail - here) or bits.get(here + size - 32, 32) != RECORD_END:
                break
            items.append((here, size))
            here += size
        if len(items) == bits.get(pos + 32, 10) and here == tail:
            fits.append((pos, items))
    if len(fits) != 1:
        raise SaveError("The item list in this save is not laid out as expected.")
    return fits[0]


class HellgateSave:
    """One save, in memory. Reading checks every length, pointer and the checksum before anything is offered."""

    def __init__(self, data: bytes):
        self._load(bytes(data))
        if self.to_bytes() != bytes(data):
            raise SaveError("This save could not be rebuilt exactly, so it will not be edited.")

    @classmethod
    def load(cls, path) -> "HellgateSave":
        try:
            data = Path(path).read_bytes()
        except OSError as error:
            raise SaveError(f"The save could not be read: {error.strerror or error}") from error
        return cls(data)

    def _load(self, data: bytes) -> None:
        if len(data) < HEADER_SIZE + BODY + 16 or data[:4] != b"RGMH":
            raise SaveError("This is not a Hellgate: London save.")
        if struct.unpack_from("<III", data, 4) != (1, HEADER_SIZE, HEADER_SIZE):
            raise SaveError("This save has an unknown file header.")
        packed = data[HEADER_SIZE:]
        count, tag, crc, size, start = struct.unpack_from("<I4sIII", packed, 12)
        if tag != b"Flag" or start != BODY * 8:
            raise SaveError("This save has an unknown file header.")
        if size != len(packed) - BODY or (count + 7) // 8 != len(packed):
            raise SaveError("This save is cut short or has extra data at the end.")
        if checksum(packed[BODY:]) != crc:
            raise SaveError("The save's checksum is wrong: the file is damaged.")
        self._header = data[:HEADER_SIZE]
        self._bits = _Bits(packed, count)
        self._spare = packed[-1] >> (count & 7) if count & 7 else 0
        self._layout = _analyse(self._bits)

    # --- reading ---
    @property
    def name(self) -> str:
        return self._layout.name

    @property
    def variant(self) -> str:
        """"current", or "older" for saves written with an older stats table."""
        return self._layout.variant

    @property
    def item_count(self) -> int:
        return len(self._layout.items)

    def _entry(self, code: int) -> Entry | None:
        found = [e for e in self._layout.entries if e.code == code and not e.params]
        if len(found) > 1:
            raise SaveError("The save holds the same stat twice.")
        return found[0] if found else None

    def _number(self, code: int) -> int:
        entry = self._entry(code)
        if entry is None:
            return 0
        if entry.many or entry.table is not None or entry.shift is not None:
            raise SaveError(f"Unknown value layout for stat {code:04X}.")
        return entry.values[0][1] - (entry.offset or 0)

    @property
    def level(self) -> int:
        return self._number(LEVEL_CODE)

    @property
    def experience(self) -> int:
        return self._number(EXPERIENCE_CODE)

    def values(self) -> dict[str, int]:
        return {name: self._number(f.code) for name, f in FIELDS.items()}

    def limits(self) -> dict[str, tuple[int, int]]:
        return {name: (f.low, f.high) for name, f in FIELDS.items()}

    def can_set(self, name: str) -> tuple[bool, str]:
        spec = FIELDS.get(name)
        if spec is None:
            return False, "This value cannot be edited."
        if self._entry(spec.code) is None:
            if not spec.addable:
                return False, "The save has no such value for this character."
            if self.variant != "current":
                return False, "This save is from an older version: values it does not already hold cannot be added."
        return True, ""

    # --- changing ---
    def set(self, name: str, value: int) -> None:
        """Change one value in memory. Nothing on disk is touched."""
        ok, reason = self.can_set(name)
        if not ok:
            raise SaveError(reason)
        spec = FIELDS[name]
        if isinstance(value, bool) or not isinstance(value, int) or not spec.low <= value <= spec.high:
            raise SaveError(f"{name.replace('_', ' ').capitalize()} must be a whole number "
                            f"from {spec.low} to {spec.high}.")
        if value == self._number(spec.code):
            return
        entry = self._entry(spec.code)
        if entry is not None:
            value += entry.offset or 0
            if value >> entry.width:
                raise SaveError("That value does not fit in the space this save has for it.")
            self._replace(entry.value_pos[0], entry.width, value)
        else:
            self._insert(spec, value)

    def _rebuild(self, stream: int, count: int) -> None:
        # The unused bits of the last byte are kept only while the length stays the same.
        spare = self._spare if count == self._bits.count else 0
        packed = bytearray((stream | spare << count).to_bytes((count + 7) // 8, "little"))
        struct.pack_into("<I", packed, 12, count)
        struct.pack_into("<I", packed, 24, len(packed) - BODY)
        struct.pack_into("<I", packed, 20, checksum(bytes(packed[BODY:])))
        before = self._header, self._bits, self._spare, self._layout
        try:
            self._load(self._header + bytes(packed))
        except SaveError:
            self._header, self._bits, self._spare, self._layout = before
            raise

    def _stream(self) -> int:
        return int.from_bytes(self._bits.data, "little") & ((1 << self._bits.count) - 1)

    def _replace(self, pos: int, width: int, value: int) -> None:
        stream = self._stream()
        stream ^= (self._bits.get(pos, width) ^ value) << pos
        self._rebuild(stream, self._bits.count)

    def _insert(self, spec: Field, value: int) -> None:
        """Add an entry the game left out because it was zero, and move every stored position after it."""
        layout, entries = self._layout, self._layout.entries
        index = self._insert_index(spec)
        at = entries[index].pos
        new, grow = Entry(0, spec.code, [], spec.width, None, None, None, None, False, [((), value)]).encode()

        stream = self._stream()
        # First correct the stored positions where they are now, then make room.
        for pos in layout.pointers:
            old = self._bits.get(pos, 32)
            stream ^= (old ^ (old + grow)) << pos
        old = len(entries)
        stream ^= (old ^ (old + 1)) << layout.count_pos
        low = stream & ((1 << at) - 1)
        stream = low | new << at | (stream >> at) << (at + grow)
        self._rebuild(stream, self._bits.count + grow)
        if len(self._layout.pointers) != len(layout.pointers) or len(self._layout.entries) != old + 1:
            raise SaveError("The changed save did not read back as expected.")

    def _insert_index(self, spec: Field) -> int:
        """Entries are in table order: the new one must land between two neighbours whose rows are known."""
        rows = [_ROW_OF.get(e.code) for e in self._layout.entries]
        known = [r for r in rows if r is not None]
        lower = [i for i, r in enumerate(rows) if r is not None and r < spec.row]
        higher = [i for i, r in enumerate(rows) if r is not None and r > spec.row]
        if known != sorted(known) or not lower or not higher or higher[0] != lower[-1] + 1:
            raise SaveError("There is no safe place for that value in this save.")
        return higher[0]

    # --- writing ---
    def to_bytes(self) -> bytes:
        """The whole file. The stat list is written from its decoded parts, not copied."""
        layout, bits = self._layout, self._bits
        start = layout.count_pos
        out = _Writer()
        out.put(len(layout.entries), 16)
        for entry in layout.entries:
            out.put(*entry.encode())
        end = layout.entries[-1].end
        if start + out.length != end:
            raise SaveError("This save could not be rebuilt exactly, so it will not be edited.")
        stream = self._stream()
        stream = (stream & ((1 << start) - 1)) | out.value << start | (stream >> end) << end
        packed = bytearray((stream | self._spare << bits.count).to_bytes(len(bits.data), "little"))
        struct.pack_into("<I", packed, 12, bits.count)
        struct.pack_into("<I", packed, 24, len(packed) - BODY)
        struct.pack_into("<I", packed, 20, checksum(bytes(packed[BODY:])))
        return self._header + bytes(packed)


# --- files on disk ---------------------------------------------------------------------------------------------
GAME_PROGRAMS = ("hellgate_sp_dx9_x64.exe", "hellgate_sp_dx10_x64.exe", "hellgate_sp_dx9_x86.exe",
                 "hellgate_sp_dx10_x86.exe", "hellgate_mp_dx9_x64.exe", "hellgate_mp_dx10_x64.exe",
                 "hellgate_mp_dx9_x86.exe", "hellgate_mp_dx10_x86.exe", "hellgate.exe")


def game_running() -> bool:
    """True if a Hellgate program is running. Raises SaveError if that cannot be found out."""
    try:
        done = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=30,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as error:
        raise SaveError("Could not check whether the game is running, so nothing was changed.") from error
    names = {line.split('","')[0].strip('"').lower() for line in done.stdout.splitlines() if line}
    if done.returncode or not names:
        raise SaveError("Could not check whether the game is running, so nothing was changed.")
    return any(n in GAME_PROGRAMS or n.startswith("hellgate_") for n in names)


def edit_file(path, changes: dict[str, int], backup_dir, *, is_running=game_running) -> Path:
    """Apply changes to a save on disk and return the path of the backup.

    The game must be closed. The original is backed up first; the new file is written beside the save, read back and
    checked, and only then put in its place.
    """
    path = Path(path)
    if not changes:
        raise SaveError("There is nothing to change.")
    if is_running():
        raise SaveError("Hellgate: London is running. Close it first.")
    save = HellgateSave.load(path)
    original = save.to_bytes()
    for name, value in changes.items():
        save.set(name, value)
    new = save.to_bytes()
    check = HellgateSave(new).values()
    if any(check[name] != value for name, value in changes.items()):
        raise SaveError("The changed save did not read back as expected. Nothing was written.")

    backup_dir = Path(backup_dir)
    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = backup_dir / f"{path.stem}.{stamp}.hg1"
        number = 1
        while backup.exists():
            number += 1
            backup = backup_dir / f"{path.stem}.{stamp}-{number}.hg1"
        shutil.copy2(path, backup)
        if backup.read_bytes() != original:
            raise SaveError("The save changed while it was being backed up. Nothing was written.")
        handle, temp = tempfile.mkstemp(prefix=path.stem + ".", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(new)
                out.flush()
                os.fsync(out.fileno())
            if Path(temp).read_bytes() != new:
                raise SaveError("The new save did not read back correctly. Nothing was changed.")
            if is_running():
                raise SaveError("Hellgate: London was started meanwhile. Nothing was changed.")
            if path.read_bytes() != original:
                raise SaveError("The save changed meanwhile. Nothing was changed.")
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
        if path.read_bytes() != new:
            shutil.copy2(backup, path)
            raise SaveError("The save did not read back correctly, so the backup was put back.")
    except OSError as error:
        raise SaveError(f"The save could not be written: {error.strerror or error}") from error
    return backup
