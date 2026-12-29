# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
import sys

try:
    from .cli import run
except Exception:                     # a broken install: exit 3 so the launcher .bat keeps the window open
    import traceback
    traceback.print_exc()
    sys.exit(3)

if __name__ == '__main__':
    sys.exit(run())
