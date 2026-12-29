# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Address space of the running 32-bit game: how much of its 4 GB is left. The game dies with Error 12 or a crash when this
runs out, however much RAM the PC has. Read-only (VirtualQueryEx)."""
import ctypes, sys

TOP = 0xFFFF0000


class _MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_uint64), ('AllocationBase', ctypes.c_uint64), ('AllocationProtect', ctypes.c_uint32),
                ('a1', ctypes.c_uint32), ('RegionSize', ctypes.c_uint64), ('State', ctypes.c_uint32), ('Protect', ctypes.c_uint32),
                ('Type', ctypes.c_uint32), ('a2', ctypes.c_uint32)]


def address_space(pid):
    """{'free': MB, 'largest': MB} or None."""
    if sys.platform != 'win32' or ctypes.sizeof(ctypes.c_void_p) != 8:
        return None
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.VirtualQueryEx.argtypes = (ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t)
    k.VirtualQueryEx.restype = ctypes.c_size_t
    k.CloseHandle.argtypes = (ctypes.c_void_p,)
    h = k.OpenProcess(0x0400, False, pid)          # PROCESS_QUERY_INFORMATION
    if not h:
        return None
    try:
        m, at, free, largest = _MBI(), 0x10000, 0, 0
        while at < TOP and k.VirtualQueryEx(h, at, ctypes.byref(m), ctypes.sizeof(m)):
            end = min(m.BaseAddress + m.RegionSize, TOP)
            if m.State == 0x10000:                 # MEM_FREE
                free += end - at
                largest = max(largest, end - at)
            if end <= at:
                break
            at = end
        return {'free': free / 1048576.0, 'largest': largest / 1048576.0} if at > 0x10000 else None
    finally:
        k.CloseHandle(h)
