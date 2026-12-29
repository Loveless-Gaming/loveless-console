# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks that an update was signed by Loveless Gaming: ECDSA P-256 over SHA-256, done by Windows itself (bcrypt.dll).

The VEIN Manager uses this file too: do not rename check, open_signed or PREFIX without telling that project.

update.json holds {"signed": "<JSON text>", "signature": "<base64, 64 bytes>"}. The signature covers PREFIX + the text.
"""
import base64, ctypes, hashlib, json, struct

PREFIX = b'loveless-update-1\n'
_PUBLIC_P256 = 0x31534345      # BCRYPT_ECDSA_PUBLIC_P256_MAGIC


def check(key_hex, data, signature):
    """True when `signature` (r + s, 64 bytes) over `data` was made with this key. False for anything else."""
    try:
        xy = bytes.fromhex(key_hex)
    except ValueError:
        return False
    if len(xy) != 64 or len(signature) != 64:
        return False
    b = ctypes.WinDLL('bcrypt')
    ptr = ctypes.c_void_p
    b.BCryptOpenAlgorithmProvider.argtypes = [ptr, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong]
    b.BCryptImportKeyPair.argtypes = [ptr, ptr, ctypes.c_wchar_p, ptr, ctypes.c_char_p, ctypes.c_ulong, ctypes.c_ulong]
    b.BCryptVerifySignature.argtypes = [ptr, ptr, ctypes.c_char_p, ctypes.c_ulong, ctypes.c_char_p, ctypes.c_ulong, ctypes.c_ulong]
    b.BCryptDestroyKey.argtypes = [ptr]
    b.BCryptCloseAlgorithmProvider.argtypes = [ptr, ctypes.c_ulong]
    alg, key = ptr(), ptr()
    if b.BCryptOpenAlgorithmProvider(ctypes.byref(alg), 'ECDSA_P256', None, 0) != 0:
        return False
    try:
        blob = struct.pack('<II', _PUBLIC_P256, 32) + xy
        if b.BCryptImportKeyPair(alg, None, 'ECCPUBLICBLOB', ctypes.byref(key), blob, len(blob), 0) != 0:
            return False
        try:
            return b.BCryptVerifySignature(key, None, hashlib.sha256(data).digest(), 32, signature, 64, 0) == 0
        finally:
            b.BCryptDestroyKey(key)
    finally:
        b.BCryptCloseAlgorithmProvider(alg, 0)


def open_signed(raw, keys):
    """The content of an update.json, or ValueError when it is damaged or not signed with one of our keys."""
    try:
        d = json.loads(raw.decode('utf-8'))
        text, sig = d['signed'].encode('utf-8'), base64.b64decode(d['signature'], validate=True)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError('the update information is damaged')
    if not any(check(k, PREFIX + text, sig) for k in keys):
        raise ValueError('the signature is not ours')
    try:
        body = json.loads(text.decode('utf-8'))
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise ValueError('the update information is damaged')
    return body
