# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""Loveless Mod Console: live log console, pre-flight checks and crash post-mortems for heavily modded PC games.

One shared core (loveless_console.core) and one small pack per game (loveless_console.games.<id>).
Read-only toward games, mod managers and Steam: everything it writes goes to its own data folder, except the two
writes the README names (Hellgate's save editor, Kenshi's side-log rotation).
"""
VERSION = "2.1.1"
BRAND = "Loveless Mod Console"
ORG = "Loveless Gaming"
SITE = "https://lovelessgaming.com/mods/"
DISCORD = "https://discord.gg/qcmgVa2Fx6"
