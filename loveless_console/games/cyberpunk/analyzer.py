# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""Reads the mod-framework logs of Cyberpunk 2077 as one session. Every log carries the date and time, so lines get epoch
seconds and the logs merge on one clock.

Built from the developer's 2026-08-16 session (game 2.31, RED4ext 1.30.0, CET 1.37.1, ArchiveXL 1.27.1, TweakXL 1.11.4, Codeware 1.20.3,
08:33 to 21:03, closed normally). What those logs showed:
  red4ext-<start>.log   one per launch. "RED4ext (vX) is initializing", "Product version: 2.31", each plugin as
                        "<name> (version: X, author(s): Y) has been loaded", "scc invoked successfully", and on a normal quit
                        "RED4ext is shutting down" ... "RED4ext has been shut down".
  ArchiveXL-<start>.log one per launch, rotated at 100 MB into <name>.1.log (about 140 MB for a 12-hour session, nearly all
                        [info]); 'Loading "X.xl"...' precedes the error about that file; world sectors are patched only once a
                        world is streaming ([WorldStreaming] Patching sector: used as the in-game marker, inferred).
  TweakXL-<start>.log   'Reading "Folder\file.yaml"...' precedes the errors about that file; missing-record warnings at the end.
  redscript_rCURRENT.log rewritten each launch: the list of .reds files, then diagnostics as "[WARN - date] At path:l:c:" followed
                        by unstamped code / ^^^ / message lines.
  cyber_engine_tweaks.log and scripting.log are APPENDED across launches (23 launches in one file): lines older than this run
                        are dropped (the run starts at the RED4ext start, or the floor the pack/monitor gives).
  redrequire-<start>.log + RedRequire\report.txt   written only when the script compile fails (2026-12-12, game 2.5): one
                        "[error] [RedRequire] Scripts did not compile: N mod problem(s) ..." line, and an unstamped report with
                        one "* <Mod> <reason>" block per broken mod ("(kind)", "missing: <names>", then path:line [CODE] message).
CET's window hook ("D3D12::Initialize() - initialization successful") is used as the main-menu marker (inferred: the game window
is up; the menu follows within seconds)."""
import re, time
from collections import deque

from loveless_console.core.analyzer import Analyzer, SKIP

D = r'(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)'
# spdlog: red4ext/mod_settings put [level] before [pid], ArchiveXL/TweakXL/Codeware after it, input_loader has no pid
SPD = re.compile(r'^\[' + D + r'\.(\d{3})\]\s*(?:\[\s*\d+\]\s*)?\[([a-z]+)\s*\]\s*(?:\[\s*\d+\]\s*)?(.*)$')
CET = re.compile(r'^\[' + D + r' UTC[^\]]*\]\s*\[(\w+)\]\s*\[.*?\]\s*\[\d+\]\s?(.*)$')
SCR = re.compile(r'^\[' + D + r' UTC[^\]]*\]\s*\[\d+\]\s?(.*)$')
RS = re.compile(r'^\[(INFO|WARN|WARNING|ERROR|DEBUG) - \w{3}, (\d{1,2}) (\w{3}) (\d{4}) (\d\d):(\d\d):(\d\d) [+-]\d{4}\]\s?(.*)$')
MONTHS = {m: i + 1 for i, m in enumerate(('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'))}

R4_INIT = re.compile(r'RED4ext \(v([\w.\-]+)\) is initializing')
R4_PLUGIN = re.compile(r'^\[info\] \[RED4ext\] (.+?) \(version: ([^,]+), author\(s\): (.*?)\) has been loaded')
RS_HEAD = re.compile(r'^\[(WARN|WARNING|ERROR)\] At (.+?):(\d+):(\d+):?\s*$')
RR_ENTRY = re.compile(r'^\*\s+(.+?)\s+((?:was|is|has|needs|requires|depends|conflicts|could|cannot|can\'t|failed|did)\b.*)$')
RR_PATH = re.compile(r'^\s*(\S.*?\.reds):(\d+)\s+(.*)$')

APPENDED = ('cet', 'scripting')
XL_SOURCES = ('archivexl', 'tweakxl', 'codeware')


def _epoch(y, mo, d, h, mi, s, cache={}):
    k = (y, mo, d, h, mi, s)
    v = cache.get(k)
    if v is None:
        if len(cache) > 200000:
            cache.clear()
        v = cache[k] = time.mktime((int(y), int(mo), int(d), int(h), int(mi), int(s), 0, 0, -1))
    return v


def stamp(source, line):
    """-> (epoch seconds or None, 'HH:MM:SS', body) for one raw line of any of the logs (body is "[level] message")."""
    line = line.rstrip('\r\n')
    order = {'cet': (CET, SCR), 'scripting': (SCR, CET), 'redscript': (RS,)}.get(source, (SPD, CET, SCR, RS))
    for rx in order:
        m = rx.match(line)
        if not m:
            continue
        g = m.groups()
        if rx is RS:
            sec = _epoch(g[3], MONTHS.get(g[2].lower(), 1), g[1], g[4], g[5], g[6])
            lvl = 'WARN' if g[0] == 'WARNING' else g[0]
            return sec, '%s:%s:%s' % g[4:7], '[%s] %s' % (lvl, g[7])
        sec = _epoch(*g[:6])
        if rx is SPD:
            return sec + int(g[6]) / 1000.0, '%s:%s:%s' % g[3:6], '[%s] %s' % (g[7].lower(), g[8])
        if rx is CET:
            return sec, '%s:%s:%s' % g[3:6], '[%s] %s' % (g[6].lower(), g[7])
        return sec, '%s:%s:%s' % g[3:6], g[6]
    return None, '', line


class CyberpunkAnalyzer(Analyzer):
    PHASES = [('start', 'Starting'), ('loading', 'Loading mods'), ('menu', 'Main menu'), ('ingame', 'In game'),
              ('closing', 'Closing')]
    MARKERS = [(r'RED4ext \(v[\w.\-]+\) is initializing', 'loading', 'red4ext'),
               (r'Cyber Engine Tweaks is starting|CET version v', 'loading', 'cet'),
               (r'D3D12::Initialize\(\) - initialization successful', 'menu', 'cet'),
               (r'RED4ext is shutting down', 'closing', 'red4ext')]
    CLEAN_EXIT = r'RED4ext has been shut down'
    WALLCLOCK = False

    def __init__(self, rules, known=None, ignore=None, expected=None, run_floor=None):
        self.run_floor = run_floor          # epoch s: appended logs' lines before this belong to earlier launches
        super().__init__(rules, known=known, ignore=ignore, expected=expected)

    def reset(self):
        super().reset()
        self.r4_ver = self.product_ver = self.file_ver = None
        self.r4_start = None
        self.plugins = {}           # RED4ext plugin name -> version (this run)
        self.plugin_count = None
        self.scc_ok = None
        self.scc_refs = None
        self.cet_ver = self.cet_game = None
        self.cet_mods = []
        self.axl_ver = self.txl_ver = self.cw_ver = None
        self.rs_files = 0
        self.rs_ok = None
        self.rs_compiling = False
        self.last_xl = None
        self.last_tweak = None
        self._tweak_sec = None
        self.mod_errors = {}
        self.old_lines = 0
        self._old = False
        self._pend = None           # redscript diagnostic being assembled
        self._held = deque(maxlen=5000)   # appended-log lines dropped by the pack's floor before this run's RED4ext start
        self.rr_failed = None       # RedRequire: number of mod problems it logged (None = no failure logged)
        self.rr_mods = {}           # mod -> reason, from report.txt
        self.rr_counts = {}         # 'scanned' / 'modules' / 'errors' from the report header
        self._rr = None             # report entry being assembled

    # ------------------------------------------------------------------ time
    def floor(self):
        """Epoch s before which an appended-log line belongs to an earlier launch: this run's RED4ext start once read
        (2 minutes of slack: CET starts a second before RED4ext), else the floor the pack gave (newest red4ext log's name)
        or the monitor's not_before."""
        if self.r4_start:
            return self.r4_start - 120
        f = [x for x in (self.run_floor, self.not_before if (self.not_before or 0) > 1e9 else None) if x]
        return max(f) if f else None

    def merge_key(self, source, line):
        return stamp(source, line)[0]

    def split(self, source, line):
        sec, ts, body = stamp(source, line)
        self._old = False
        if source in APPENDED and sec is not None:
            fl = self.floor()
            if fl and sec < fl:
                self._old = True
                if not self.r4_start:
                    self._held.append((source, line))   # the pack's floor may be off (--analyze of copied logs)
                return None, ts, body           # no time: an earlier launch must not stretch this run
        return sec, ts, body

    # ------------------------------------------------------------------ lines
    def on_line(self, source, line, body, sec, ts=None):
        if self._old:
            self.old_lines += 1
            return (SKIP, [])
        if source == 'redscript':
            return self._redscript(line, body, sec, ts)
        if source == 'rrreport':
            return self._report(line)
        if source == 'redrequire':
            m = re.search(r'Scripts did not compile: (\d+) mod problem', body)
            if m:
                self.rr_failed, self.rs_ok = int(m.group(1)), False
            return []
        if source in XL_SOURCES:
            return self._xl(source, body, sec)
        if source == 'red4ext':
            m = R4_INIT.search(body)
            if m:
                self.r4_ver, self.r4_start = m.group(1), sec
                return self._replay()
            m = R4_PLUGIN.match(body)
            if m:
                self.plugins[m.group(1)] = m.group(2).strip()
                return []
            m = re.search(r'Product version: (\S+)', body)
            if m:
                self.product_ver = m.group(1)
            m = re.search(r'File version: (\S+)', body)
            if m:
                self.file_ver = m.group(1)
            m = re.search(r'(\d+) plugin\(s\) loaded', body)
            if m:
                self.plugin_count = int(m.group(1))
            m = re.search(r'scc invoked successfully(?:, (\d+) source refs)?', body)
            if m:
                self.scc_ok = True
                self.scc_refs = int(m.group(1)) if m.group(1) else None
            return []
        if source == 'cet':
            m = re.search(r'CET version (\S+)', body)
            if m:
                self.cet_ver = m.group(1)
            m = re.search(r'\bGame version (\S+)', body)
            if m:
                self.cet_game = m.group(1)
            return []
        if source == 'scripting':
            m = re.match(r'Mod (.+?) loaded! \(', body)
            if m:
                self.cet_mods.append(m.group(1))
                return (SKIP, [])
        return []

    def _replay(self):
        """This run's RED4ext start is known now: feed the held appended-log lines that belong to it after all (CET starts
        a second before RED4ext; when the pack's floor came from another run, its header lines were held back)."""
        held, self._held = list(self._held), deque(maxlen=5000)
        fl, evs = self.floor(), []
        for src, line in held:
            sec = stamp(src, line)[0]
            if sec is not None and sec >= fl:
                self.old_lines -= 1
                evs += self.feed(line, src)
        return evs

    def _xl(self, source, body, sec):
        info = body.startswith(('[info]', '[debug]', '[trace]'))
        if source == 'archivexl':
            if info:
                if body.startswith('[info] Loading "'):
                    m = re.match(r'\[info\] Loading "(.+?)"\.\.\.', body)
                    self.last_xl = m.group(1) if m else self.last_xl
                    return (SKIP, [])
                if '[WorldStreaming] Patching sector' in body:
                    e = self.set_phase('ingame', sec) if self.phase in ('start', 'loading', 'menu') else None
                    return (SKIP, [e] if e else [])
                m = re.match(r'\[info\] ArchiveXL (\S+) is starting', body)
                if m:
                    self.axl_ver = m.group(1)
                return (SKIP, [])
            return []
        if source == 'tweakxl':
            if info:
                m = re.match(r'\[info\] Reading "(.+?)"\.\.\.', body)
                if m:
                    self.last_tweak = re.split(r'[\\/]', m.group(1))[0]
                    self._tweak_sec = sec
                    return (SKIP, [])
                m = re.match(r'\[info\] TweakXL (\S+) is starting', body)
                if m:
                    self.txl_ver = m.group(1)
                return (SKIP, [])
            return []
        if info:
            m = re.match(r'\[info\] Codeware (\S+) is initializing', body)
            if m:
                self.cw_ver = m.group(1)
            return (SKIP, [])
        return []

    # ------------------------------------------------------------------ redscript diagnostics
    def _redscript(self, line, body, sec, ts):
        stamped = bool(RS.match(line.rstrip('\r\n')))
        evs = []
        if stamped:
            if self._pend is not None:
                evs = self._flush()
            m = RS_HEAD.match(body)
            if m:
                self.rs_compiling = False
                self._pend = {'lvl': 'WARN' if m.group(1).startswith('WARN') else 'ERROR', 'path': m.group(2), 'line': m.group(3),
                              'lines': [], 'sec': sec, 'ts': ts}
                return (SKIP, evs)
            if body.startswith('[INFO] Compiling files in'):
                self.rs_compiling, self.rs_files = True, 0
            elif body.startswith('[INFO] Compilation complete'):
                self.rs_ok, self.rs_compiling = True, False
            elif re.search(r'compilation (?:has )?failed|failed to compile', body, re.I):
                self.rs_ok = False
            return evs           # the stamped line itself goes on to the rules
        text = line.rstrip('\r\n')
        if self._pend is not None:
            if not text.strip():
                if self._pend['lines']:
                    return (SKIP, self._flush())
                return (SKIP, [])
            self._pend['lines'].append(text)
            return (SKIP, [])
        if self.rs_compiling and text.lower().endswith('.reds'):
            self.rs_files += 1
        return (SKIP, [])

    def _flush(self):
        p, self._pend = self._pend, None
        if p is None:
            return []
        ls = p['lines']
        caret = max((i for i, l in enumerate(ls) if re.match(r'^\s*\^+\s*$', l)), default=None)
        msg = ' '.join(l.strip() for l in (ls[caret + 1:] if caret is not None else ls[-1:]) if l.strip()) or '(no message)'
        if p['lvl'] == 'ERROR':
            self.rs_ok = False if self.rs_ok is None else self.rs_ok
        body = '[%s] %s (at %s:%s)' % (p['lvl'], msg, p['path'], p['line'])
        rule, m = self.rules.classify(body, 'redscript')
        if rule is None:
            return []
        return self.problem(rule, m, body, p['ts'], p['sec'], 'redscript')

    # ------------------------------------------------------------------ RedRequire report.txt
    def _report(self, line):
        text = line.rstrip('\r\n')
        st = text.strip()
        m = RR_ENTRY.match(st)
        if m or st.startswith('* '):
            evs = self._rr_flush()
            mod, reason = (m.group(1), m.group(2)) if m else (st[2:].strip(), '')
            self._rr = {'mod': mod, 'reason': reason, 'kind': '', 'missing': [], 'detail': ''}
            return (SKIP, evs)
        if not st:
            return (SKIP, self._rr_flush())
        if self._rr is None:
            if st.lower().startswith('redrequire report') and 'fail' in st.lower():
                self.rs_ok = False
            for key, rx in (('scanned', r'Scanned (\d+) script files'), ('modules', r'(\d+) modules'),
                            ('errors', r'reported (\d+) error')):
                mm = re.search(rx, st)
                if mm:
                    self.rr_counts[key] = int(mm.group(1))
            return (SKIP, [])
        e = self._rr
        if re.match(r'^\(.*\)$', st):
            e['kind'] = st[1:-1].strip()
        elif st.lower().startswith('missing:'):
            e['missing'].append(st[8:].strip())
        elif not e['detail']:
            pm = RR_PATH.match(text)
            e['detail'] = ('at %s:%s %s' % pm.groups()) if pm else st
        return (SKIP, [])

    def _rr_flush(self):
        e, self._rr = self._rr, None
        if e is None:
            return []
        mod = e['mod']
        if not mod or mod.startswith(('C:', '\\')):
            pm = re.search(r'r6[\\/]scripts[\\/]([^\\/:]+)', e['detail'], re.I)
            mod = pm.group(1) if pm else (mod or '?')
        reason = e['reason'] or '(no reason given)'
        self.rr_mods[mod] = e['reason'].rstrip('.') if e['reason'] else (e['kind'] or 'broke the compile')
        body = '[report] %s | %s | %s | missing: %s | %s' % (mod, e['kind'] or '-', reason, ', '.join(e['missing']) or '-',
                                                            e['detail'] or '-')
        rule, m = self.rules.classify(body, 'rrreport')
        if rule is None:
            return []
        return self.problem(rule, m, body, None, None, 'rrreport')

    def idle(self, idle_s):
        evs = []
        if self._pend is not None and idle_s >= 2:
            evs += self._flush()
        if self._rr is not None and idle_s >= 2:
            evs += self._rr_flush()
        return evs

    def finish(self):
        return self._flush() + self._rr_flush()

    # ------------------------------------------------------------------ attribution
    def attribute(self, group, match, body):
        if group.mod:
            return
        if group.source == 'archivexl' and group.rule == 'axl.bad_format' and self.last_xl:
            group.mod = self.last_xl
            group.refs.append('the .xl file ArchiveXL was reading just before (inferred from the log order)')
        elif group.source == 'tweakxl' and group.rule in ('txl.clone_missing', 'txl.ambiguous', 'txl.unknown_prop', 'txl.parse',
                                                          'txl.error') and self.last_tweak:
            group.mod = self.last_tweak
            group.refs.append('tweak folder TweakXL read just before (inferred from the log order)')

    def after_group(self, g, is_new):
        if g.mod and g.level in ('error', 'fatal'):
            self.mod_errors[g.mod] = self.mod_errors.get(g.mod, 0) + 1

    # ------------------------------------------------------------------ results
    def sections(self):
        rows = [[n, v] for n, v in sorted(self.plugins.items(), key=lambda kv: kv[0].lower())]
        pv = self.plugins.get        # the plugin's own start line can be in a rotated-out part: RED4ext's list has it too
        fw = [['RED4ext', self.r4_ver or '-'], ['Cyber Engine Tweaks', self.cet_ver or '-'],
              ['ArchiveXL', self.axl_ver or pv('ArchiveXL') or '-'], ['TweakXL', self.txl_ver or pv('TweakXL') or '-'],
              ['Codeware', self.cw_ver or pv('Codeware') or '-'],
              ['redscript', ('%d files, %s' % (self.rs_files, {True: 'compiled', False: 'FAILED', None: '?'}[self.rs_ok]))
               if self.rs_files or self.rs_ok is not None else '-']]
        out = [{'id': 'frameworks', 'title': 'Frameworks this run (game %s)' % (self.product_ver or self.cet_game or '?'),
                 'head': ['framework', 'version'], 'rows': fw},
                {'id': 'plugins', 'title': 'RED4ext plugins loaded', 'head': ['plugin', 'version'], 'rows': rows,
                 'empty': 'RED4ext loaded no plugins (or its log was not read)'}]
        if self.rr_mods or self.rr_failed:
            c = self.rr_counts
            out.append({'id': 'redrequire', 'title': 'RedRequire: script compile failed (%s mod problem(s)%s)'
                        % (self.rr_failed if self.rr_failed is not None else len(self.rr_mods),
                           ', %d script files scanned' % c['scanned'] if c.get('scanned') else ''),
                        'head': ['mod', 'problem'], 'rows': [[k, v] for k, v in self.rr_mods.items()],
                        'empty': 'report.txt not read for this launch'})
        return out

    def cards(self):
        out = {}
        if self.product_ver:
            out['Game'] = self.product_ver
        if self.r4_ver:
            out['RED4ext'] = '%s (%s plugins)' % (self.r4_ver, self.plugin_count if self.plugin_count is not None else len(self.plugins))
        if self.cet_ver:
            out['CET'] = '%s (%d Lua mods)' % (self.cet_ver, len(self.cet_mods))
        if self.rs_files:
            out['redscript'] = '%d files' % self.rs_files + (' (FAILED)' if self.rs_ok is False else '')
        if self.rr_failed is not None or self.rr_mods:
            out['RedRequire'] = ', '.join(self.rr_mods) or '%d mod problem(s)' % self.rr_failed
        return out

    def run_extra(self):
        return {'game_product': self.product_ver, 'game_file': self.file_ver or self.cet_game, 'red4ext': self.r4_ver,
                'plugins': self.plugin_count, 'cet': self.cet_ver, 'cet_mods': len(self.cet_mods), 'redscript_files': self.rs_files,
                'redscript_ok': self.rs_ok, 'redrequire': sorted(self.rr_mods) or None}
