# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Where this copy gets its updates from. Running from source, and any program made with build.py: nowhere.

Only the official download updates itself; its build fills this file in.
"""
UPDATES = False
BASE = ''           # https://github.com/<owner>/<repo>/releases
KEYS = ()           # public signing keys, hex (x + y of a P-256 point); more than one while a key is being replaced
TEST_HOST = ''      # test builds only: the one http:// address allowed besides GitHub
