# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""A tiny fake game for testing the core end to end (no real game or personal data needed)."""
import os, re

from loveless_console.core.pack import GamePack, Finding, preflight_result
from loveless_console.core.analyzer import Analyzer
from loveless_console.core.rules import Rule
from loveless_console.core.saves import SaveSet


class DemoAnalyzer(Analyzer):
    PHASES = [('start', 'Starting'), ('loading', 'Loading mods'), ('menu', 'Main menu'), ('ingame', 'In game')]
    MARKERS = [(r'^Loading mods', 'loading', None), (r'^Main menu', 'menu', None), (r'^Save loaded', 'ingame', None)]
    CLEAN_EXIT = r'^Shutdown complete'
    TS = re.compile(r'^\[(\d\d):(\d\d):(\d\d)\] ')

    def split(self, source, line):
        m = self.TS.match(line)
        if not m:
            return None, '', line
        h, mi, s = map(int, m.groups())
        return h * 3600 + mi * 60 + s, line[1:9], line[m.end():]


class Pack(GamePack):
    id = 'demo'
    name = 'Demo Game'
    short = 'Demo'
    status = 'experimental'
    process_names = ['DemoGame.exe']
    keys = {'P': ('demo plan', 'plan')}
    commands = {'plan': 'demo plan'}
    Analyzer = DemoAnalyzer
    rules = [
        Rule('demo.lua', r'^LUA ERROR in mods/([^/]+)/(\S+): (.*)', 'error', 'script', 'Script error in {0}',
             explain='{2}', fix='Update or disable {0}.', mod=0),
        Rule('demo.tex', r'^Missing texture (\S+)', 'warn', 'assets', 'Missing texture', explain='{0}', collapse=True),
        Rule('demo.fatal', r'^FATAL: (.*)', 'fatal', 'crash', 'The game stopped: {0}'),
        Rule('demo.noise', r'^Loaded asset', 'noise'),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self.root = os.environ.get('DEMO_ROOT', '')

    def detect(self):
        self.paths = {'game_dir': self.root, 'user_dir': os.path.join(self.root, 'user')}
        return os.path.isdir(self.root)

    def logs(self):
        p = os.path.join(self.root, 'user', 'game.log')
        return {'game': p} if os.path.exists(p) else {}

    def save_sets(self):
        return [SaveSet('saves', os.path.join(self.root, 'user', 'saves'), r'.*\.sav$')]

    def fingerprint(self):
        mods = os.path.join(self.root, 'mods')
        items = {n: {'size': os.path.getsize(os.path.join(mods, n))} for n in sorted(os.listdir(mods))} if os.path.isdir(mods) else {}
        return {'game': self.id, 'items': items, 'order': sorted(items), 'settings': {}, 'files': {}}

    def preflight(self, progress=None):
        f = [Finding('warn', 'An old mod is installed', 'oldmod targets an earlier game version', 'Update oldmod', ['oldmod'])]
        return preflight_result(f, expected={'demo.tex': 'known harmless in vanilla'}, stats={'seconds': 0.1})

    def cmd_plan(self):
        return ['step 1 of 3']

    def action_plan(self, ui):
        ui.out('  demo plan: step 1 of 3')
