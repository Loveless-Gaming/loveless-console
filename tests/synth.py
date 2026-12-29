# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic minidumps for tests (no real crash data in the repo)."""
import struct


def minidump(code, modbase=0x140000000, addr=0x140001234, modname='C:\\Game\\game.exe', av=None, modsize=0x100000):
    name = modname.encode('utf-16-le')
    nst, dir_rva = 2, 32
    mod_rva = dir_rva + nst * 12
    mod = bytearray(108)
    struct.pack_into('<QI', mod, 0, modbase, modsize)
    str_rva = mod_rva + 4 + 108
    struct.pack_into('<I', mod, 20, str_rva)
    modlist = struct.pack('<I', 1) + bytes(mod)
    strb = struct.pack('<I', len(name)) + name
    exc_rva = str_rva + len(strb)
    exc = bytearray(168)
    struct.pack_into('<I', exc, 0, 1)
    struct.pack_into('<II', exc, 8, code, 0)
    struct.pack_into('<Q', exc, 24, addr)
    if av:
        struct.pack_into('<I', exc, 32, 2)
        struct.pack_into('<QQ', exc, 40, av[0], av[1])
    h = b'MDMP' + struct.pack('<III', 0xa793, nst, dir_rva) + struct.pack('<IIQ', 0, 1700000000, 0)
    d = struct.pack('<III', 4, len(modlist), mod_rva) + struct.pack('<III', 6, len(exc), exc_rva)
    return h + d + modlist + strb + bytes(exc)


def minidump32(modules, at, av=(1, 0), stack=(), eax=0x1234, esp=0):
    """A dump of a 32-bit process: modules [(name, base, size, (major, minor, build, rev))], the fault address, 32-bit stack words."""
    nst, body = 4, bytearray()
    base = 32 + nst * 12

    def put(data):
        body.extend(data)
        return base + len(body) - len(data)
    rows = b''
    for name, b, size, v in modules:
        n = name.encode('utf-16-le')
        m = bytearray(108)
        struct.pack_into('<QI', m, 0, b, size)
        struct.pack_into('<I', m, 20, put(struct.pack('<I', len(n)) + n))
        struct.pack_into('<II', m, 24 + 8, v[0] << 16 | v[1], v[2] << 16 | v[3])
        rows += bytes(m)
    mod_rva = put(struct.pack('<I', len(modules)) + rows)
    sys_rva = put(struct.pack('<HHHBB', 0, 6, 0, 8, 1) + struct.pack('<III', 10, 0, 26100) + bytes(40))
    raw = struct.pack('<%dI' % len(stack), *stack)
    th = bytearray(48)
    struct.pack_into('<I', th, 0, 7)
    struct.pack_into('<QII', th, 24, 0x1AB000, len(raw), put(raw))
    th_rva = put(struct.pack('<I', 1) + bytes(th))
    ctx = bytearray(0x2CC)
    struct.pack_into('<I', ctx, 0xB0, eax)
    struct.pack_into('<I', ctx, 0xB8, at)
    struct.pack_into('<I', ctx, 0xC4, esp)
    exc = bytearray(168)
    struct.pack_into('<I', exc, 0, 7)
    struct.pack_into('<IIQQII', exc, 8, 0xC0000005, 0, 0, at, 2, 0)
    struct.pack_into('<QQ', exc, 40, *av)
    struct.pack_into('<II', exc, 160, len(ctx), put(bytes(ctx)))
    exc_rva = put(bytes(exc))
    h = b'MDMP' + struct.pack('<III', 0xa793, nst, 32) + struct.pack('<IIQ', 0, 1700000000, 0)
    d = b''.join(struct.pack('<III', *s) for s in ((7, 56, sys_rva), (4, 4 + len(rows), mod_rva), (3, 52, th_rva), (6, 168, exc_rva)))
    return h + d + bytes(body)


REG_OFF = {'rax': 0x78, 'rcx': 0x80, 'rdx': 0x88, 'rbx': 0x90, 'rsp': 0x98, 'rbp': 0xA0, 'rsi': 0xA8, 'rdi': 0xB0,
           'r8': 0xB8, 'r9': 0xC0, 'r10': 0xC8, 'r11': 0xD0, 'r12': 0xD8, 'r13': 0xE0, 'r14': 0xE8, 'r15': 0xF0, 'rip': 0xF8}


def minidump_ctx(code, addr, modbase=0x140000000, modsize=0x2000000, modname='C:\\Game\\game.exe', regs=None, memory=None):
    """A minidump with a thread context (x64 registers) and a memory list: {address: bytes} regions the readers can follow."""
    name = modname.encode('utf-16-le')
    nst, dir_rva = 3, 32
    body = bytearray()
    base = dir_rva + nst * 12

    def put(data):
        rva = base + len(body)
        body.extend(data)
        return rva
    mod = bytearray(108)
    struct.pack_into('<QI', mod, 0, modbase, modsize)
    mod_rva = put(b'\0' * (4 + 108))
    str_rva = put(struct.pack('<I', len(name)) + name)
    struct.pack_into('<I', mod, 20, str_rva)
    body[mod_rva - base: mod_rva - base + 112] = struct.pack('<I', 1) + bytes(mod)
    ctx = bytearray(0x4D0)
    for r, v in (regs or {}).items():
        struct.pack_into('<Q', ctx, REG_OFF[r], v)
    struct.pack_into('<Q', ctx, REG_OFF['rip'], addr)
    ctx_rva = put(bytes(ctx))
    regions = sorted((memory or {}).items())
    raw = [(a, put(bytes(d)), len(d)) for a, d in regions]
    mem = struct.pack('<I', len(raw)) + b''.join(struct.pack('<QII', a, n, rva) for a, rva, n in raw)
    mem_rva = put(mem)
    exc = bytearray(168)
    struct.pack_into('<I', exc, 0, 1)
    struct.pack_into('<II', exc, 8, code, 0)
    struct.pack_into('<Q', exc, 24, addr)
    if code == 0xC0000005:
        struct.pack_into('<I', exc, 32, 2)
        struct.pack_into('<QQ', exc, 40, 1, 0x10)
    struct.pack_into('<II', exc, 160, len(ctx), ctx_rva)
    exc_rva = put(bytes(exc))
    h = b'MDMP' + struct.pack('<III', 0xa793, nst, dir_rva) + struct.pack('<IIQ', 0, 1700000000, 0)
    d = struct.pack('<III', 4, 112, mod_rva) + struct.pack('<III', 5, len(mem), mem_rva) + struct.pack('<III', 6, len(exc), exc_rva)
    return h + d + bytes(body)


def msvc_string(text, heap_addr=None):
    """An MSVC std::string (32 bytes): inline when it fits in 15 bytes, else a pointer to heap_addr. -> (bytes, heap bytes)."""
    t = text.encode('utf-8')
    if len(t) < 16:
        return t.ljust(16, b'\0') + struct.pack('<QQ', len(t), 15), None
    return struct.pack('<Q', heap_addr).ljust(16, b'\0') + struct.pack('<QQ', len(t), max(31, len(t))), t + b'\0'
