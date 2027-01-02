# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Throwaway ECDSA P-256 keys for the updater tests, through Windows CNG (bcrypt.dll). The same calls as the release
signing tool, so the tests also run in the public source, which does not ship that tool. No key here is ever stored."""
import ctypes, hashlib, struct
from ctypes import wintypes as w

_PRIVATE_P256 = 0x32534345
ptr = ctypes.c_void_p
_b = ctypes.WinDLL('bcrypt')
_b.BCryptOpenAlgorithmProvider.argtypes = [ptr, ctypes.c_wchar_p, ctypes.c_wchar_p, w.ULONG]
_b.BCryptGenerateKeyPair.argtypes = [ptr, ptr, w.ULONG, w.ULONG]
_b.BCryptFinalizeKeyPair.argtypes = [ptr, w.ULONG]
_b.BCryptExportKey.argtypes = [ptr, ptr, ctypes.c_wchar_p, ptr, w.ULONG, ptr, w.ULONG]
_b.BCryptImportKeyPair.argtypes = [ptr, ptr, ctypes.c_wchar_p, ptr, ctypes.c_char_p, w.ULONG, w.ULONG]
_b.BCryptSignHash.argtypes = [ptr, ptr, ctypes.c_char_p, w.ULONG, ptr, w.ULONG, ptr, w.ULONG]


def _ok(status, what):
    if status:
        raise OSError('Windows refused: %s (%08x)' % (what, status & 0xffffffff))


def _algorithm():
    a = ptr()
    _ok(_b.BCryptOpenAlgorithmProvider(ctypes.byref(a), 'ECDSA_P256', None, 0), 'open ECDSA')
    return a


def new_key():
    """-> 96 bytes: public x, public y, private d"""
    k, n = ptr(), w.ULONG()
    _ok(_b.BCryptGenerateKeyPair(_algorithm(), ctypes.byref(k), 256, 0), 'make key')
    _ok(_b.BCryptFinalizeKeyPair(k, 0), 'finish key')
    out = ctypes.create_string_buffer(104)
    _ok(_b.BCryptExportKey(k, None, 'ECCPRIVATEBLOB', out, 104, ctypes.byref(n), 0), 'read key')
    return out.raw[8:104]


def sign_bytes(key, data):
    k, n, out = ptr(), w.ULONG(), ctypes.create_string_buffer(64)
    blob = struct.pack('<II', _PRIVATE_P256, 32) + key
    _ok(_b.BCryptImportKeyPair(_algorithm(), None, 'ECCPRIVATEBLOB', ctypes.byref(k), blob, len(blob), 0), 'load key')
    _ok(_b.BCryptSignHash(k, None, hashlib.sha256(data).digest(), 32, out, 64, ctypes.byref(n), 0), 'sign')
    return out.raw
