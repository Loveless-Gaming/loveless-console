# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
r"""What Cyberpunk 2077's mod-framework logs mean.

The analyzer turns every stamped line into "[level] message" (spdlog logs) before the rules see it, and assembles redscript's
multi-line diagnostics into one "[WARN] message (at path:line)" line. Tags in comments:
  CONFIRMED  seen in the developer's real logs (game 2.31, 2026-07-17..08-16)
  ISSUE      exact text from a public bug report (RED4ext issue #171, game 2.51, 2026-12-08)
  INFERRED   written from the framework's behaviour/docs; a hint until a real line is seen
"""
import re

from loveless_console.core.rules import builder

RULES, rule = builder()

FIX_PATCH = ('The game patch is newer than RED4ext. Update RED4ext (github.com/wopss/RED4ext/releases) to a build that names '
             'this patch, or pin Steam to the patch your mods target (Properties > Game Versions & Betas, e.g. 2_5_old) and '
             'clear r6\\cache before the next launch.')


def _script_mod(m, line):
    """r6\\scripts\\<Folder>\\file.reds -> Folder (also r6/scripts/ and a file sitting directly in r6\\scripts)."""
    mm = re.search(r'r6[\\/]scripts[\\/]([^\\/:]+)', line, re.I)
    if not mm:
        return None
    name = mm.group(1)
    return name[:-5] if name.lower().endswith('.reds') else name


def _cet_mod(m, line):
    mm = re.search(r'cyber_engine_tweaks[\\/]mods[\\/]([^\\/:\'"]+)', line, re.I) or re.search(r'mods[\\/]([^\\/:\'"]+)[\\/]', line)
    return mm.group(1) if mm else None


def _pin_mod(m, line):
    return 'VendorsXL' if 'vendorsxl' in line.lower() else None


# ================================================================ RED4ext (red4ext\logs\red4ext-*.log)
# ISSUE: the two lines a 2.51 game gives RED4ext 1.31.1. Nothing that needs RED4ext loads after this.
rule('r4.detour', r'Could not attach the hook for (.+?)\.?\s*Detour error code:?\s*(\d+)', 'fatal', 'version',
     'RED4ext could not hook the game ({0}, detour error {1})',
     explain='The game build changed under RED4ext: the function it hooks moved. RED4ext stops, so ArchiveXL, TweakXL, Codeware, '
             'redscript mods and everything that needs them do not load.', fix=FIX_PATCH, source='red4ext')
rule('r4.not_init', r'RED4ext did not initialize properly', 'fatal', 'version', 'RED4ext did not start',
     explain='RED4ext gave up during start-up (usually right after a hook error): no RED4ext plugin loads this run.',
     fix=FIX_PATCH, source='red4ext')
# INFERRED (RED4ext checks a plugin's declared game/API version and refuses it)
rule('r4.plugin_incompatible', r"'?([\w .\-]+?)'? (?:\(version: [^)]*\) )?(?:is (?:not compatible|incompatible)|was built for)"
     r".{0,80}(?:game|runtime|patch|api|RED4ext)", 'error', 'version', 'RED4ext refused plugin {0} (version mismatch)',
     explain='The plugin was built for another game patch or RED4ext API.', fix='Update {0} to a build for this patch.', mod=0,
     source='red4ext')
rule('r4.plugin_failed', r"(?:Could not load|Failed to load|Error loading) plugin (?:from )?'?([^'\n]+?)'?(?:\.\.\.|[.:]|\s*$)", 'error',
     'mods', 'RED4ext could not load plugin {0}',
     explain='Windows refused the DLL (missing dependency, wrong architecture, blocked file) or the plugin crashed in its load call.',
     fix='Reinstall the plugin from its mod page; check the plugin\'s own log in red4ext\\plugins\\<name>\\.', mod=0, source='red4ext')
# INFERRED: the script compiler step RED4ext runs (scc). CONFIRMED good case: "scc invoked successfully, N source refs were registered"
rule('r4.scc_failed', r'scc (?:invocation |run )?(?:failed|returned|exited with|could not|error)|failed to (?:invoke|run) (?:the )?(?:scc|script compiler)',
     'error', 'scripts', 'The script compiler (scc) failed',
     explain='redscript mods were not compiled into this run; the game runs with the scripts of the last good compile, or none.',
     fix='Open r6\\logs\\redscript_rCURRENT.log: the first [ERROR] names the mod. Remove or update it, then launch again.',
     source='red4ext')
rule('r4.error', r'^\[(?:error|critical)\]\s*(?:\[([^\]]+)\]\s*)?(.*)', 'error', 'red4ext', 'RED4ext: {1}', source='red4ext')
rule('r4.warn', r'^\[warn(?:ing)?\]\s*(?:\[([^\]]+)\]\s*)?(.*)', 'warn', 'red4ext', 'RED4ext: {1}', source='red4ext')

# ================================================================ redscript (r6\logs\redscript_rCURRENT.log), assembled lines
# CONFIRMED (3 of these on 2026-08-16): two mods @replaceMethod the same method; only one of them works.
rule('rs.replace_clash', r'^\[WARN\] this method replacement overwrites a previous annotation.*?\(at (.+?):(\d+)\)', 'warn', 'scripts',
     'Two script mods replace the same method (one of them is ignored)',
     explain='Only one @replaceMethod per method can be active. The mod named here lost to another one (or overrides it); '
             'the feature of the losing mod does not work.', fix='If something from this mod is missing in game, look for the other '
     'mod that replaces the same method and keep one.', mod=_script_mod, collapse='Method replacement clashes', source='redscript')
# INFERRED: redscript errors have the same shape as its warnings (At path:line:col: / code / ^^^ / message)
rule('rs.error', r'^\[ERROR\] (.*?)\s*\(at (.+?):(\d+)\)$', 'error', 'scripts', 'Script error in {1}:{2}', explain='{0}',
     fix='Update or remove the mod this script belongs to; one script error stops all redscript mods from compiling.',
     mod=_script_mod, source='redscript')
rule('rs.failed', r'^\[ERROR\].*(?:compilation (?:has )?failed|failed to compile|could not compile)', 'error', 'scripts',
     'redscript compilation failed', explain='No redscript mod is active this run.',
     fix='The [ERROR] lines above it name the mod; remove or update it.', source='redscript')
rule('rs.warn', r'^\[WARN\] (.*?)\s*\(at (.+?):(\d+)\)$', 'warn', 'scripts', 'Script warning: {0}', mod=_script_mod,
     collapse='Script warnings', source='redscript')
rule('rs.error_other', r'^\[ERROR\] (.*)', 'error', 'scripts', 'redscript: {0}', source='redscript')
rule('rs.info', r'^\[(?:INFO|DEBUG)\]', 'noise', 'scripts', source='redscript')

# ================================================================ RedRequire (red4ext\logs\redrequire-*.log, plugins\RedRequire\report.txt)
# CONFIRMED (2026-12-12, game 2.5, Weapon Quickhack System): the one line RedRequire logs when the compile fails
rule('rr.failed', r'Scripts did not compile: (\d+) mod problem', 'error', 'scripts',
     'Scripts did not compile: RedRequire found {0} mod problem(s)',
     explain='One broken script mod stops every redscript mod from compiling, so no r6\\scripts mod runs this launch.',
     fix='The RedRequire lines name the mod (red4ext\\plugins\\RedRequire\\report.txt). Update or disable it, then launch again.',
     source='redrequire')
rule('rr.error', r'^\[(?:error|critical)\]\s*(?:\[RedRequire\]\s*)?(.*)', 'error', 'scripts', 'RedRequire: {0}', source='redrequire')
rule('rr.warn', r'^\[warn(?:ing)?\]\s*(?:\[RedRequire\]\s*)?(.*)', 'warn', 'scripts', 'RedRequire: {0}', source='redrequire')
rule('rr.info', r'^\[(?:info|debug|trace)\]', 'noise', 'scripts', source='redrequire')
# report.txt entries, assembled by the analyzer into "[report] <mod> | <kind> | <reason> | missing: <names> | <first error>"
# CONFIRMED kind: "game version". The other kinds are INFERRED from what RedRequire checks.
rule('rr.version', r'^\[report\] (.+?) \| [^|]*game version[^|]* \| ([^|]*) \| missing: ([^|]*) \| (.*)$', 'error', 'version',
     'Script mod {0} was made for another game version',
     explain='RedRequire: {0} {1} It calls game code this patch does not have ({2}), so redscript stops and no script mod runs.',
     fix='Update {0} to a build for this game patch, or disable it in Vortex; then launch again.', mod=0, source='rrreport')
rule('rr.requirement', r'^\[report\] (.+?) \| [^|]*(?:requir|depend|missing mod)[^|]* \| ([^|]*) \| missing: ([^|]*) \| (.*)$',
     'error', 'mods', 'Script mod {0} is missing a mod it needs',
     explain='RedRequire: {0} {1} Missing: {2}.', fix='Install the mod {0} needs (its Nexus page lists it), or disable {0}.',
     mod=0, source='rrreport')
rule('rr.problem', r'^\[report\] (.+?) \| ([^|]*) \| ([^|]*) \| missing: ([^|]*) \| (.*)$', 'error', 'scripts',
     'Script mod {0} broke the script compile', explain='RedRequire ({1}): {0} {2} {4}',
     fix='Update or disable {0}, then launch again.', mod=0, source='rrreport')

# ================================================================ Cyber Engine Tweaks (cyber_engine_tweaks.log)
# INFERRED: CET refuses an unknown game build and disables itself (the game keeps running without Lua mods)
rule('cet.unsupported', r'(?:unsupported|unknown|not supported).{0,40}(?:game )?version|game version.{0,40}(?:unsupported|not supported)',
     'error', 'version', 'CET does not support this game version',
     explain='Cyber Engine Tweaks disabled itself: no CET (Lua) mod runs this session.',
     fix='Update CET (github.com/maximegmd/CyberEngineTweaks/releases) to a build for this patch.', source='cet')
rule('cet.hook_failed', r'(?:hook|pattern|signature).{0,60}(?:failed|not found|could not)|could not (?:find|hook)', 'error', 'version',
     'CET could not find a game function', explain='Usually a game patch newer than CET.',
     fix='Update CET to a build for this patch.', source='cet')
rule('cet.error', r'^\[(?:error|critical)\]\s*(.*)', 'error', 'cet', 'CET: {0}', source='cet')
rule('cet.warn', r'^\[warn(?:ing)?\]\s*(.*)', 'warn', 'cet', 'CET: {0}', source='cet')
rule('cet.info', r'^\[(?:info|debug|trace)\]', 'noise', 'cet', source='cet')

# ================================================================ CET Lua mods (scripting.log)
# CONFIRMED noise: a mod prints "error=userdata: 0x..." on every load (not an error)
rule('lua.cosv_probe', r'\[COSV\] cosv mappin data probe available=true error=', 'noise', 'lua', source='scripting')
# INFERRED: Lua runtime errors carry the chunk path (...\mods\<Mod>\file.lua:LINE: message)
rule('lua.error', r'mods[\\/]([^\\/]+)[\\/][^:\n]*?\.lua:(\d+):\s*(.*)', 'error', 'lua', 'Lua error in {0}', explain='{2}',
     fix='Update {0}; if it keeps erroring every frame, disable it.', mod=0, collapse='Lua errors', source='scripting')
rule('lua.load_failed', r'(?:Error|Failed|Unable)[^\n]{0,20}(?:loading|to load|while loading) (?:mod )?[\'"]?([\w#.\- ]+?)[\'"]?(?:[:!]|\s|$)',
     'error', 'lua', 'CET mod {0} failed to load', mod=0, source='scripting')
rule('lua.attempt', r'attempt to (?:index|call|perform arithmetic on|compare|concatenate) ', 'error', 'lua', 'Lua error in a CET mod',
     mod=_cet_mod, collapse='Lua errors', source='scripting')

# ================================================================ ArchiveXL (red4ext\plugins\ArchiveXL\ArchiveXL-*.log)
# CONFIRMED: INCF.xl after 2.31 (5 times on 2026-08-16): a sector mod built for another version of a world sector
rule('axl.sector_nodes', r'\[WorldStreaming\] (.+?\.xl): The target sector has (\d+) node\(s\), but the mod expects (\d+)', 'error',
     'world', 'World edit {0} does not fit this game version (sector has {1} nodes, mod expects {2})',
     explain='A world/sector mod was made for another game patch. ArchiveXL skips that edit; the place it changes looks vanilla '
             '(or broken if other edits depend on it).', fix='Update the mod that ships {0}; after a game patch this is expected '
     'until the author updates.', mod=0, collapse='World edits that do not fit this game version', source='archivexl')
# CONFIRMED
rule('axl.sector_missing', r'\[WorldStreaming\] (.+?\.xl): Sector "([^"]+)"', 'error', 'world', 'World edit {0}: sector {1} not found',
     explain='The mod patches a sector of another mod that is not installed (or was renamed).', mod=0, source='archivexl')
rule('axl.no_patches', r'\[WorldStreaming\] No patches have been applied to "([^"]+)"', 'warn', 'world',
     'World sector left unpatched', collapse='World sectors left unpatched', source='archivexl')
# CONFIRMED (994 per session, all VendorsXL map pins): harmless clutter
rule('axl.mappin', r"\[Journal\] Can't resolve mappin .*?\(([^)]*)\)", 'debug', 'world', 'Map pin without a position',
     mod=_pin_mod, collapse='Map pins without a position', source='archivexl')
rule('axl.loc_overwrite', r'\[Localization\] Item .* overwrites entry', 'noise', 'world', source='archivexl')
# CONFIRMED: the line after 'Loading "X.xl"...' (the analyzer names X as the mod)
rule('axl.bad_format', r'^\[error\] Bad format\. (.*)', 'error', 'archivexl', 'ArchiveXL could not read an .xl file',
     explain='{0}', fix='Reinstall or update the mod that ships this .xl file.', source='archivexl')
rule('axl.link_exists', r'\[ResourceManager\] Link "([^"]+)" is an existing resource', 'warn', 'archivexl',
     'Two mods link the same resource', collapse='Resource link clashes', source='archivexl')
rule('axl.error', r'^\[(?:error|critical)\]\s*(?:\[([^\]]+)\]\s*)?(.*)', 'error', 'archivexl', 'ArchiveXL {0}: {1}',
     collapse='ArchiveXL errors', source='archivexl')
rule('axl.warn', r'^\[warn(?:ing)?\]\s*(.*)', 'warn', 'archivexl', 'ArchiveXL: {0}', collapse='ArchiveXL warnings', source='archivexl')

# ================================================================ TweakXL (red4ext\plugins\TweakXL\TweakXL-*.log)
# CONFIRMED (60+ per session): tweaks pointing at records another mod or patch removed; mostly harmless
rule('txl.missing_ref', r'^\[warning\] (\S+?) refers to a non-existent (record|resource)', 'debug', 'tweaks',
     'Tweak points at a missing {1}', collapse='Tweaks pointing at missing records or resources', source='tweakxl')
# CONFIRMED
rule('txl.clone_missing', r'^\[error\] (\S+): Cannot clone (\S+), the record doesn.t exist', 'error', 'tweaks',
     'Tweak clones a record that does not exist', explain='A mod (or a mod it depends on) that defines the cloned record is missing.',
     collapse='Tweaks cloning missing records', source='tweakxl')
rule('txl.ambiguous', r'^\[error\] (\S+): Ambiguous definition', 'warn', 'tweaks', 'Tweak with an ambiguous value type',
     collapse='Ambiguous tweak definitions', source='tweakxl')
rule('txl.unknown_prop', r'^\[error\] (\S+): Unknown property (\S+?)\.?$', 'warn', 'tweaks', 'Tweak sets an unknown property',
     collapse='Tweaks setting unknown properties', source='tweakxl')
# CONFIRMED (2026-07-17): "yaml-cpp: error at line 27, column 2: alias not found after *" (the whole file is skipped)
rule('txl.parse', r'^\[error\].*(?:yaml|parse|syntax)', 'error', 'tweaks', 'TweakXL could not read a tweak file',
     explain='The whole file is skipped.', fix='Reinstall or update the mod named here.', source='tweakxl')
# CONFIRMED (about 55 per session with this list): two flat names share a hash; routine with thousands of tweaks
rule('txl.hash', r'^\[warning\] (\S+) has hash collision with', 'debug', 'tweaks', 'Tweak flat name hash collision',
     collapse='Tweak flat name hash collisions', source='tweakxl')
# CONFIRMED
rule('txl.type_mismatch', r'^\[warning\] Type mismatch for (\S+) assignment', 'warn', 'tweaks', 'Tweak assigns the wrong value type',
     collapse='Tweaks assigning the wrong value type', source='tweakxl')
rule('txl.error', r'^\[(?:error|critical)\]\s*(.*)', 'error', 'tweaks', 'TweakXL: {0}', collapse='TweakXL errors', source='tweakxl')
rule('txl.warn', r'^\[warn(?:ing)?\]\s*(.*)', 'warn', 'tweaks', 'TweakXL: {0}', collapse='TweakXL warnings', source='tweakxl')

# ================================================================ Codeware and Mod Settings
rule('cw.error', r'^\[(?:error|critical)\]\s*(.*)', 'error', 'codeware', 'Codeware: {0}', source='codeware')
rule('cw.warn', r'^\[warn(?:ing)?\]\s*(.*)', 'warn', 'codeware', 'Codeware: {0}', source='codeware')
rule('ms.error', r'^\[(?:error|critical)\]\s*(.*)', 'error', 'modsettings', 'Mod Settings: {0}', source='modsettings')

# CONFIRMED (PhotoModeEx 1.4.1): a photo-mode character without an icon; cosmetic
rule('pmx.no_icon', r'^\[error\] Cannot register character "([^"]+)": icon is not defined', 'debug', 'photomode',
     'Photo mode character without an icon', collapse='Photo mode characters without an icon', source='photomodeex')
rule('pmx.error', r'^\[(?:error|critical)\]\s*(.*)', 'warn', 'photomode', 'PhotoModeEx: {0}', source='photomodeex')
rule('il.error', r'^\[(?:error|critical)\]\s*(.*)', 'error', 'input', 'Input Loader: {0}', source='inputloader')
# any other spdlog-style plugin log
rule('any.error', r'^\[(?:error|critical)\]\s*(.*)', 'error', 'log', 'Plugin log: {0}')
rule('any.warn', r'^\[warn(?:ing)?\]\s*(.*)', 'warn', 'log', 'Plugin log: {0}')

# ================================================================ spdlog info/debug from any plugin log: noise
rule('any.info', r'^\[(?:info|debug|trace)\]', 'noise', 'log')
