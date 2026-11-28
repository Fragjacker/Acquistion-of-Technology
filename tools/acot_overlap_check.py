#!/usr/bin/env python3
"""
acot_overlap_check.py — re-evaluate which ACoT (Ancient Cache of Technologies)
definitions this mod overrides, and flag the ones a *base-mod update* may have
made worth re-merging.

WHAT THIS IS (and is NOT)
-------------------------
This project is a DELIBERATE FORK / integration layer on top of the ACoT base
mod. Many overrides differ from ACoT ON PURPOSE (e.g. Phanon-unlock
differences). A naive "ACoT has text we lack -> copy it over" diff is WRONG and
produces a wall of false positives. This tool therefore:

  1. Enumerates the top-level (column-0) definitions we override in ACoT.
  2. Classifies each overlap: identical / we-have-more / acot-has-more / divergent.
  3. STRIPS inline-script bodies (`script = { ... }`) before the token diff, so
     that "we implement X in an inline script, ACoT hardcodes X" (a DRY difference)
     is NOT mistaken for a real missing feature.
  4. Ranks the result so the few blocks that are genuinely worth a human re-merge
     decision after a base update float to the top (TIER 1).

It does NOT merge anything. It reports. A human makes the adoption decision.

USAGE
-----
  python tools/acot_overlap_check.py                     # full report (ACoT auto-detected, ours=acquistion_of_technology)
  python tools/acot_overlap_check.py --key <def_name>    # deep-dive one definition
  python tools/acot_overlap_check.py --acot <path>       # pin the base mod explicitly
  python tools/acot_overlap_check.py --json              # machine-readable
  python tools/acot_overlap_check.py --verbose           # also list TIER 2 (DRY-only)

ACoT AUTO-DETECTION
-------------------
Looks under <steam>/workshop/content/281990/*/ for a *.mod whose name is
"Ancient Cache of Technologies" (or remote_file_id "1419304439"). The folder id
is the stable handle across base-mod updates; the *.mod file is named
`descriptor.mod` (generic), so we match on the name/id, never the filename.

METHOD NOTES (the hard-won part — see docs/overriding-acot.md)
--------------------------------------------------------------
* Definitions are matched at COLUMN 0 only. Indented blocks (component_set,
  zone sub-blocks, script bodies) are nested, NOT separate overrides; matching
  them inflates counts and mis-labels them.
* Tokens, not words, are compared (whitespace/comment/brace-insensitive).
* Inline-script content is a separate view, so DRY refactors are demoted.
"""
import argparse
import collections
import difflib
import json
import os
import re
import sys

# ---------------------------------------------------------------- constants --
STELLARIS_APP_ID = "281990"
ACOT_DISPLAY_NAME = "Ancient Cache of Technologies"
ACOT_REMOTE_FILE_ID = "1419304439"
# Folders whose contents are script. gfx, localisation, binary etc. are excluded:
# `= {` there is not script vocabulary, and scanning them is pure noise + slow.
SCAN_SUBS = ["common", "events"]

TOKEN = re.compile(r"[A-Za-z_@][\w@.]*|\d+\.?\d*")
KEYLINE = re.compile(r"^([A-Za-z_]\w*)\s*=\s*(.*)$")
SCRIPT_START = re.compile(r"^script\s*=")
# A key at the start of a (de-indented) code line: a script STATEMENT.
LEAD_RE = re.compile(r"([A-Za-z_]\w*)\s*=")


# ------------------------------------------------------------- path finding --
def find_acot(steam_root):
    """Return the folder of the ACoT base mod under steam workshop content."""
    base = os.path.join(steam_root, "workshop", "content", STELLARIS_APP_ID)
    if not os.path.isdir(base):
        return None
    best = None
    for entry in sorted(os.listdir(base)):
        moddir = os.path.join(base, entry)
        if not os.path.isdir(moddir):
            continue
        for fn in os.listdir(moddir):
            if not fn.endswith(".mod"):
                continue
            try:
                text = open(os.path.join(moddir, fn), encoding="utf-8",
                            errors="replace").read()
            except OSError:
                continue
            if ('name="%s"' % ACOT_DISPLAY_NAME) in text or \
               ('remote_file_id="%s"' % ACOT_REMOTE_FILE_ID) in text:
                best = moddir  # keep scanning for an id match below
                if ('remote_file_id="%s"' % ACOT_REMOTE_FILE_ID) in text:
                    return moddir  # exact id match wins immediately
    return best


# ------------------------------------------------------------------- parsing --
def top_level_blocks(root):
    """Return {name: (relpath, [lines])} for COLUMN-0 definitions in `root`.

    A definition is a line that starts at column 0 with `name =`. Its extent is
    balanced by counting `{`/`}` from that line. Lines indented under a block
    are content, not definitions.
    """
    out = {}
    for dirpath, _, files in os.walk(root):
        for fn in sorted(files):
            if not fn.endswith(".txt"):
                continue
            p = os.path.join(dirpath, fn)
            try:
                L = open(p, encoding="utf-8", errors="replace").read().splitlines()
            except OSError:
                continue
            rel = os.path.relpath(p, root)
            i, n = 0, len(L)
            while i < n:
                m = KEYLINE.match(L[i])          # KEYLINE has ^ anchor => column 0
                if m:
                    rest = m.group(2).lstrip()
                    is_block = rest.startswith("{") or (
                        i + 1 < n and L[i + 1].lstrip().startswith("{"))
                    if is_block:
                        depth, j, started = 0, i, False
                        while j < n:
                            depth += L[j].count("{") - L[j].count("}")
                            if L[j].count("{"):
                                started = True
                            if started and depth <= 0:
                                break
                            j += 1
                        out.setdefault(m.group(1), (rel, L[i:j + 1]))
                        i = j
                i += 1
    return out


def strip_inline_scripts(lines):
    """Return lines with the body of each `script = { ... }` removed.

    `script = buildings/...` (file reference, no braces) is left intact: the
    point is to neutralise *inline* script implementations when comparing the
    non-script surface of two definitions.
    """
    out, i, n = [], 0, len(lines)
    while i < n:
        if SCRIPT_START.match(lines[i].strip()):
            depth, j, started = 0, i, False
            while j < n:
                depth += lines[j].count("{") - lines[j].count("}")
                if lines[j].count("{"):
                    started = True
                if started and depth <= 0:
                    break
                j += 1
            i = j + 1
            continue
        out.append(lines[i])
        i += 1
    return out


def tokens(lines, strip_scripts=False):
    if strip_scripts:
        lines = strip_inline_scripts(lines)
    s = "\n".join(lines)
    s = re.sub(r"#.*$", " ", s)
    s = s.replace("{", " ").replace("}", " ")
    return set(TOKEN.findall(s))


def _code_only(line):
    """Strip `#` comments and quoted string literals from a line.

    Needed so brace counting is not fooled by `{`/`}` inside tooltips, fail_texts
    or commented-out code. Without this a stray brace in a comment pushes the
    running depth out of sync and every key after it is misread.
    """
    out, i, in_str = [], 0, False
    while i < len(line):
        ch = line[i]
        if in_str:
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(" ")
            i += 1
            continue
        if ch == "#":
            break
        out.append(ch)
        i += 1
    return "".join(out)


def top_keys(lines):
    """Set of the block's DEFINITION-LEVEL `key =` names (brace depth 1).

    Call on script-stripped lines so only real definition-level keys count.
    This is the strongest signal for 'did ACoT add a capability we lack': a
    key like `building_sets`, `upgrades`, `cost`, `required_component_set` that
    ACoT's block has and ours does not. Unlike token-diffs, it is immune to the
    DRY-refactor false-positive (values/names inside inline scripts don't count
    as keys).

    NOTE: depth-based, NOT literal-column-0. The ACoT base mod indents block
    content with TABs (our fork uses spaces); a `^key =` column-0 test matches
    nothing inside either tree and silently reports "no gaps" forever.
    """
    keys, depth = set(), 0
    for ln in lines:
        code = _code_only(ln)
        s = code.strip()
        if depth == 1:
            m = re.match(r"([A-Za-z_]\w*)\s*=", s)
            if m:
                keys.add(m.group(1))
        depth += code.count("{") - code.count("}")
        if depth < 0:                      # unbalanced junk at file top level
            depth = 0
    return keys


# --------------------------------------------------------------- classification --
def inline_script_index(root):
    """Index every inline-script file under common/inline_scripts.

    Returns two maps keyed by the Stellaris script name (path under
    common/inline_scripts, minus `.txt`):
      keys[name]  -- lowercase `key =` names the file writes literally
      emits[name] -- pairs (KEY -> PARAM): a line `allow = ... $ALLOW$ ...`
                     means whoever passes `ALLOW = ...` supplies the `allow` key.

    Why this matters: this fork expresses whole definitions as
    `inline_script = { script = path  PARAM = v ... }`, and boilerplates re-export
    parameters (`ALLOW = "$ALLOW$"`) into scripts they themselves call, so the
    real key can be several levels down. A naive key-name diff therefore reports
    the base's inlined body as one enormous fake "gap".
    """
    keys, emits, nested = {}, {}, {}
    base = os.path.join(root, "common", "inline_scripts")
    if not os.path.isdir(base):
        return keys, emits, nested
    for dirpath, _, files in os.walk(base):
        for fn in files:
            if not fn.endswith(".txt"):
                continue
            p = os.path.join(dirpath, fn)
            name = os.path.relpath(p, base).replace("\\", "/")[:-4]
            kset, emap, refs = set(), {}, []
            try:
                txt = open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            for ln in txt.splitlines():
                m = re.match(r"\s*([a-z_][a-z0-9_]*)\s*=\s*", ln)
                if m:
                    kset.add(m.group(1))
                # KEY = ... $PARAM$ ...  (KEY lowercase => a real key being emitted)
                for km, pm in re.findall(
                        r"([a-z_][a-z0-9_]*)\s*=[^$]*\$([A-Z][A-Z0-9_]*)\$", ln):
                    emap.setdefault(pm, set()).add(km)
                s = re.match(r"\s*script\s*=\s*([A-Za-z_/][A-Za-z0-9_/]*)\s*$", ln)
                if s:
                    refs.append(s.group(1))
            keys[name], emits[name], nested[name] = kset, emap, refs
    return keys, emits, nested


def resolve_script_keys(lines, keys, emits, nested, depth=4):
    """Keys supplied to our block transitively through its `script = ...` chain.

    Collects the UPPERCASE parameters our block actually passes, then walks the
    referenced script and every script that script itself calls, adding any
    lowercase KEY that a visited file emits as `KEY = ...$PASSED_PARAM$...`.

    Conservative by construction: it can only ever REMOVE a reported gap, never
    invent one, and the walk is bounded by `depth`.
    """
    passed = set()
    for ln in lines:
        m = re.match(r"\s*([A-Z][A-Z0-9_]*)\s*=", ln)
        if m:
            passed.add(m.group(1))
    start = []
    for ln in lines:
        m = re.match(r"\s*script\s*=\s*([A-Za-z_/][A-Za-z0-9_/]*)\s*$", ln)
        if m:
            start.append(m.group(1))
    out, seen, frontier = set(), set(start), set(start)
    while frontier and depth > 0:
        nxt = set()
        for name in frontier:
            out |= keys.get(name, set())
            for pm, ks in emits.get(name, {}).items():
                if pm in passed:
                    out |= ks
            nxt |= {r for r in nested.get(name, []) if r not in seen}
        seen |= nxt
        frontier = nxt
        depth -= 1
    return out


def classify(o_lines, a_lines, sidx=None, pidx=None, nidx=None):
    o_raw, a_raw = tokens(o_lines, False), tokens(a_lines, False)
    o_s, a_s = tokens(o_lines, True), tokens(a_lines, True)
    # NOTE: tokens() returns a SET of words, so it must NOT be fed to top_keys()
    # (which walks lines and their brace depth). Feeding it made top_keys return
    # the empty set for both sides, so TIER 1a was permanently 0 — i.e. the
    # "structural gap" signal silently never fired.

    acot_only_raw = sorted(a_raw - o_raw)
    ours_only_raw = sorted(o_raw - a_raw)
    acot_only_ns = sorted(a_s - o_s)          # ACoT non-script tokens we lack
    ours_only_ns = sorted(o_s - a_s)
    ok, ak = top_keys(o_lines), top_keys(a_lines)
    # top_keys runs on the RAW block lines. strip_inline_scripts() is for TOKEN
    # comparison only: it removes block *bodies*, which destroys the column-0
    # key structure it is supposed to be measuring (it once swallowed a
    # `country_modifier` key whole). Do not route key analysis through it.
    #
    # Resolve `script = path` references: the boilerplate supplies definition-level
    # keys our override never spells out. Note the fork passes them as UPPERCASE
    # PARAMETERS (ALLOW, CAN_BUILD, PREREQUISITE, TIER, ...) which the boilerplate
    # emits as the real lowercase keys several levels deeper, so key-name matching
    # alone cannot follow that chain. A block whose ONLY top-level key is
    # `inline_script` is therefore a full delegation: treat its key gap as an
    # ARTIFACT of the DRY style, not a missing capability.
    resolved_ok = ok | resolve_script_keys(o_lines, sidx or {}, pidx or {}, nidx or {})
    script_alias = bool(ok) and ok <= {"inline_script", "script"}
    acot_only_keys = sorted(ak - resolved_ok) if not script_alias else []

    if not acot_only_raw and not ours_only_raw:
        raw_class = "identical"
    elif not acot_only_raw:
        raw_class = "we_have_more"
    elif not ours_only_raw:
        raw_class = "acot_has_more"
    else:
        raw_class = "divergent"

    # Review tiers (what actually matters after a base update):
    if acot_only_ns:
        tier = 1   # ACoT has non-script content we lack
    elif acot_only_raw:
        tier = 2   # DRY / inline-script-only difference
    else:
        tier = 3   # no ACoT-side gap

    # A tier-1 row where ACoT uses NO column-0 key we lack is very likely the
    # DRY-refactor false-positive (ACoT inlined a tier's logic; we expressed the
    # same logic as a parameter in an inline script). Flag it so reviewers can
    # skip straight past the noise.
    weak = (tier == 1 and not acot_only_keys)

    return {
        "class": raw_class,
        "tier": tier,
        "weak": weak,
        "acot_only_raw": acot_only_raw,
        "ours_only_raw": ours_only_raw,
        "acot_only_nonscript": acot_only_ns,
        "ours_only_nonscript": ours_only_ns,
        "acot_only_keys": acot_only_keys,
        "script_alias": script_alias,
    }


# ------------------------------------------------------- definition grammar --
# A missing key is only a real gap if that key is LEGAL WHERE THE BASE PUTS IT.
# The shipped game is the syntax ground truth, and the base mod is NOT: it still
# writes idioms the game never writes. Example found on this rebaseline --
#     tech_precursor_enigmalith = { ... modifier = { custom_tooltip = X } }
# The game writes `modifier` inside technology defs 228 times, but ALWAYS with
# real modifier statements; it has ZERO `custom_tooltip` children of any `modifier`
# block. So that base block is a base-side legacy idiom: copying it imports syntax
# the game does not document (harmless at best, a load error at worst). This gate
# is what separates "port it" from "the base itself is behind".
FAMILY = lambda name: name.split("_")[0]


def def_grammar(root, subs=None):
    """Return ({(def_family, key): n}, {(parent_key, child_key): n}).

    Walks column-0 definitions once, recording every key at brace depth 1 under
    its definition FAMILY (`tech`, `building`, `ship_size`, ...) and every nested
    key under its PARENT KEY. ~2s over the whole game tree.
    """
    fam, pairs = {}, {}
    dirs = [os.path.join(root, s) for s in (subs or SCAN_SUBS)]
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for dp, _, files in os.walk(d):
            for fn in files:
                if not fn.endswith(".txt"):
                    continue
                try:
                    L = open(os.path.join(dp, fn),
                             encoding="utf-8", errors="replace").read().splitlines()
                except OSError:
                    continue
                i, n = 0, len(L)
                while i < n:
                    m0 = KEYLINE.match(L[i])
                    if m0:
                        rest = m0.group(2).lstrip()
                        if rest.startswith("{") or (
                                i + 1 < n and L[i + 1].lstrip().startswith("{")):
                            depth, j, stack = 0, i, []
                            while j < n:
                                code = _code_only(L[j]).strip()
                                mm = LEAD_RE.match(code)
                                lead = mm.group(1) if mm else None
                                inline = [x.group(1)
                                          for x in INLINE_KEY.finditer(code)]
                                if lead is not None:
                                    if depth == 1:
                                        kk = (FAMILY(m0.group(1)), lead)
                                        fam[kk] = fam.get(kk, 0) + 1
                                    elif depth >= 2 and stack:
                                        pk = (stack[-1], lead)
                                        pairs[pk] = pairs.get(pk, 0) + 1
                                # Nested keys of a one-line block (`{ locator = ... }`)
                                # are attributed to the block that encloses them, i.e.
                                # the stack top, falling back to the line's own key:
                                # for `section_slots = { "mid" = { locator = "root" } }`
                                # that yields the pair (section_slots, locator), which
                                # is exactly the question the grammar gate asks.
                                par = stack[-1] if stack else lead
                                if par:
                                    for ik in inline:
                                        pk = (par, ik)
                                        pairs[pk] = pairs.get(pk, 0) + 1
                                opens = code.count("{")
                                # Push one stack entry per '{' opened on the line,
                                # in textual order, so a multi-open line nests correctly
                                # and deeper keys still reach the right PARENT.
                                for kk in (([lead] if lead else []) + inline)[:opens]:
                                    stack.append(kk)
                                depth += opens - code.count("}")
                                while stack and len(stack) > depth:
                                    stack.pop()
                                if j > i and depth <= 0:
                                    break
                                j += 1
                            i = j
                    i += 1
    return fam, pairs


def child_keys(lines, key):
    """Direct child key names of the block written as `key = { ... }` in `lines`."""
    kids, i, n = [], 0, len(lines)
    open_re = re.compile(r"^%s\s*=\s*\{" % re.escape(key))
    while i < n:
        if open_re.match(_code_only(lines[i]).strip()):
            depth, j = 0, i
            while j < n:
                code = _code_only(lines[j])
                mm = re.match(r"([A-Za-z_]\w*)\s*=", code.strip())
                if mm and depth > 1:
                    kids.append(mm.group(1))
                depth += code.count("{") - code.count("}")
                if j > i and depth <= 0:
                    break
                j += 1
            i = j + 1
            continue
        i += 1
    return kids


def grammar_verdict(def_name, key, base_lines, fam, pairs):
    """Is `key` game-legal inside `def_name`, and is its content game-legal?

    Returns (verdict, note). MERGE-CANDIDATE: the game uses this key in this
    kind of definition AND every child key it writes there is a child the game
    also writes. BASE-ONLY-IDIOM: the game never uses the key here, or the base
    fills it with children the game never puts there. VERIFY: bare `key = value`
    (no children to check) and the game does not use the key in this family.
    """
    fam_hit = fam.get((FAMILY(def_name), key), 0)
    kids = sorted(set(child_keys(base_lines, key)))
    bad = [c for c in kids if pairs.get((key, c), 0) == 0]
    note = "`%s` in `%s*` defs: game %s" % (
        key, FAMILY(def_name), "YES(%d)" % fam_hit if fam_hit else "NO")
    if kids:
        note += " | children %s" % ", ".join(kids)
    if bad:
        note += " | game NEVER writes inside `%s`: %s" % (key, ", ".join(bad))
    if fam_hit and kids and not bad:
        return "MERGE-CANDIDATE", note
    if fam_hit and kids and bad:
        return "BASE-ONLY-IDIOM", note
    if fam_hit and not kids:
        return "MERGE-CANDIDATE", note
    return ("BASE-ONLY-IDIOM" if not fam_hit and kids else "VERIFY"), note



# ---------------------------------------------------------------------- report --
# ------------------------------------------------------------- collect --------
# Names that are Stellaris block TYPES or DSL keywords rather than overridable
# definitions. They appear at column 0 MANY times inside a single file
# (`country_event = {` in events, `weapon_component_template = {` in components,
# `ai_weight = {` / `allow = {` / `default = {` nested at column 0 in some base
# files), so `top_level_blocks` keeps only the FIRST one per file and the
# comparison then matches two unrelated blocks. These MUST be excluded from
# definition-level comparison; events are covered by scan_events() and component
# templates by their own `name =` identity, so nothing is lost.
NON_DEFINITION = re.compile(
    r"^(?:"
    r"(?:[a-z][a-z0-9_]*_)?(?:event|startevent)"      # *event / startevent
    r"|(?:[a-z][a-z0-9_]*)?_component_template"        # weapon_/utility_/..._component_template
    r"|ship_section_template"
    r"|ai_weight|ai_update_type"
    r"|allow|deny|if|else|else_if|default|message_type|owner|location"
    r"|trigger|pre_triggers|immediate|effects|on_result|on_failing|on_success"
    r"|on_quarterly_pulse|on_yearly_pulse|on_monthly_pulse"
    r")$")


def collect(ours_root, acot_root):
    O = top_level_blocks(ours_root)
    A = top_level_blocks(acot_root)
    sidx, pidx, nidx = inline_script_index(ours_root)
    skipped = sorted(k for k in set(O) & set(A) if NON_DEFINITION.match(k))
    overlap = sorted(k for k in set(O) & set(A) if not NON_DEFINITION.match(k))
    results = {}
    for k in overlap:
        res = classify(O[k][1], A[k][1], sidx, pidx, nidx)
        res["ours_file"] = O[k][0]
        res["acot_file"] = A[k][0]
        results[k] = res
    return O, A, overlap, results, skipped


# ---------------------------------------------------------------- events --
# Events are NOT `name = {` definitions, so top_level_blocks() cannot see them.
# They are the most fragile override surface this fork has: an event override is
# matched by `namespace` + `id` + event TYPE, and getting any of the three wrong
# after a base update either silently stops the override working or stops the
# game loading.
# `<name> = {` possibly followed by more content on the SAME line: `country_event = {
# id = acot_precursor_databank.413 }` is a COMPLETE one-line event block, so the
# opener regex must not demand that `{` end the line; the inline `id =` is read from
# the remainder and the entry is flushed as soon as the braces balance.
BLOCK_OPEN = re.compile(r"^([A-Za-z_]\w*)\s*=\s*\{(.*)$")
# Event block TYPES: `<thing>_event = {`, the bare `event = {` catch-all type, and
# `startevent = {`. Anything else that opens a brace (option/immediate/trigger/
# if/create_point_of_interest...) is not an event, so its `id =` child is not an
# event reference. The bare `event` type is used by the game (143x), by the base
# mod (15x) and by us, and MUST be recognised or the definition is invisible to
# this scan and its fire sites report as false positives.
EVENT_TYPE = re.compile(r"^(?:[a-z][a-z0-9_]*_)?(?:event|startevent)$")
NAMESPACE = re.compile(r"^namespace\s*=\s*(\S+)")
EVENT_ID = re.compile(r"^(?:tid|id)\s*=\s*([A-Za-z_.][\w.]*)")
OVERRIDE_FILE = re.compile(r"override|overwrite", re.I)
# Inline fire form: `startevent = <ns>.<id> <leader|colonist|...>` (no braces).
START_EVENT = re.compile(r"^(startevent|random_event|call_event|execute_event)"
                         r"\s*=\s*([A-Za-z_.][\w.]*)\b")
# DYNAMIC FIRES — this fork fires most of its events through inline-script
# parameters: the script file writes `country_event = { id = $FOLLOW_UP_EVENT$ }`
# and the caller binds `FOLLOW_UP_EVENT = acot_precursor_databank.1300` inside
# the `inline_script = { ... }` block. Neither half looks like a fire site to a
# naive scanner, so an event reached only this way reports as a DEAD OVERRIDE
# (false positive). Both halves must be collected and joined on the parameter NAME.
# NOTE the fire is usually written ONE-LINE (`country_event = { id = $X$ }`), so
# the pattern must also be tested against the text FOLLOWING the `{`.
DYN_FIRE = re.compile(r"^(?:tid|id)\s*=\s*\$([A-Za-z_][A-Za-z_0-9]*)\$\s*[}]*\s*$")
PARAM_BIND = re.compile(r"^([A-Za-z_][A-Za-z_0-9]*)\s*=\s*"
                        r"([a-z][a-z0-9_]*\.[A-Za-z0-9_]+)\s*$")




def scan_events(root, subs=None):
    """Return `(defs, refs)` for a mod's event surface.

    `root` is the mod (or game) root; `subs` limits the walk to the folders whose
    contents are script — pass SCAN_SUBS, i.e. ["common", "events"]. An event surface
    is BOTH `events/` AND `common/inline_scripts/`: this fork fires most of its events
    by passing an id into an inline script (`AID_EVENT = acot_precursor_databank.13`
    in the caller, `country_event = { id = $AID_EVENT$ }` inside the script), and those
    two halves live in DIFFERENT folders. Scanning only `events/` therefore reports
    such events as dead overrides. Walking the whole mod root with one call is what
    lets the parameter join see both halves; `subs` exists only to skip gfx/,
    localisation/ and other non-script folders where `= {` does not mean script.

    defs: {`namespace.id`: [(event_type, relpath, lineno)]}
    refs: {`namespace.id`: [(event_type, relpath, lineno)]} — every place an
          event is FIRED: a nested `*_event = { id = ... }` block, the
          inline `startevent = ns.id leader.x` form, or a parameter bound to
          an id that some inline script fires as `id = $NAME$`.

    `namespace = X` sets the file's namespace; a bare `id = N` keys as `X.N`,
    an id that already contains a dot is fully qualified (that is how a mod
    names an event living in ANOTHER namespace) and is used verbatim.
    Blocks with no id (country_random_event, on_action, ...) are skipped.
    Only `<something>_event = {` openers count as event blocks, so the `id =`
    child of e.g. `create_point_of_interest = {` is NOT mistaken for an event.
    """
    defs = collections.defaultdict(list)
    refs = collections.defaultdict(list)
    # (param_name -> bound event id) pairs and the set of param names that are
    # actually used in a dynamic `id = $NAME$` fire; joined at the end of the scan.
    bindings = []
    dyn_names = set()

    def qualify(i, ns):
        return i if "." in i else ("%s.%s" % (ns, i) if ns else i)

    def flush(entry, rel):
        if entry["id"] is None:
            return
        key = qualify(entry["id"], entry["ns"])
        (defs if entry["top"] else refs)[key].append(
            (entry["type"], rel, entry["line"]))

    for dirpath, dirs, files in os.walk(root):
        if dirpath == root and subs:
            dirs[:] = [d for d in dirs if d in subs]
        for fn in sorted(files):
            if not fn.endswith(".txt"):
                continue
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root)
            try:
                L = open(p, encoding="utf-8", errors="replace").read().splitlines()
            except OSError:
                continue
            ns, depth, stack = None, 0, []
            inline_open = []
            for n, ln in enumerate(L, 1):
                c = _code_only(ln)
                s = c.strip()
                if depth == 0:
                    m = NAMESPACE.match(s)
                    if m:
                        ns = m.group(1)
                        continue
                mo = BLOCK_OPEN.match(s)
                tail = mo.group(2).strip() if mo else None
                if mo and EVENT_TYPE.match(mo.group(1)):
                    e = {"type": mo.group(1), "id": None, "line": n,
                         "ns": ns, "top": depth == 0, "open": depth + 1}
                    one = EVENT_ID.match(tail)
                    if one:
                        e["id"] = one.group(1)
                    stack.append(e)
                elif stack:
                    inner = [x for x in stack if x["open"] == depth]
                    if inner:
                        idm = EVENT_ID.match(s)
                        if idm:
                            inner[-1]["id"] = idm.group(1)
                if mo and mo.group(1) == "inline_script":
                    inline_open.append(depth)
                elif inline_open and depth > inline_open[-1]:
                    pb = PARAM_BIND.match(s)
                    if pb:
                        bindings.append((pb.group(1), pb.group(2), rel, n))
                elif PARAM_BIND.match(s) and stack:
                    # A parameter bound in a plain `script = { ... }` invocation
                    # (the same mechanism, invoked from a scripted effect rather
                    # than inline_script) still counts.
                    pb = PARAM_BIND.match(s)
                    bindings.append((pb.group(1), pb.group(2), rel, n))
                dm = DYN_FIRE.match(s) or (DYN_FIRE.match(tail) if tail else None)
                if dm:
                    dyn_names.add(dm.group(1))
                sm = START_EVENT.match(s)
                if sm:
                    refs[qualify(sm.group(2), ns)].append(
                        (sm.group(1), rel, n))
                depth += c.count("{") - c.count("}")
                if depth < 0:
                    depth = 0
                inline_open = [d for d in inline_open if depth > d]
                remaining = []
                for e in stack:
                    if e["open"] > depth:
                        flush(e, rel)
                    else:
                        remaining.append(e)
                stack = remaining
    for name, eid, rel, n in bindings:
        if name in dyn_names:
            refs[eid].append(("dynamic:%s" % name, rel, n))
    return defs, refs


def mod_names(steam_root):
    """{folder: display name} for every workshop mod under steam_root."""
    base = os.path.join(steam_root, "workshop", "content", STELLARIS_APP_ID)
    out = {}
    if not os.path.isdir(base):
        return out
    for entry in sorted(os.listdir(base)):
        moddir = os.path.join(base, entry)
        if not os.path.isdir(moddir):
            continue
        name = None
        for fn in os.listdir(moddir):
            if not fn.endswith(".mod"):
                continue
            try:
                text = open(os.path.join(moddir, fn), encoding="utf-8",
                            errors="replace").read()
            except OSError:
                continue
            m = re.search(r'name="([^"]*)"', text)
            if m:
                name = m.group(1)
                break
        out[entry] = name or entry
    return out


def sibling_namespace_owners(steam_root, acot_root, namespaces):
    """{namespace: {mod display names}} for namespaces some OTHER mod defines.

    This fork overrides events belonging to SIBLING mods as well as the ACoT
    base mod: `doa_acot_ascension.*` is defined by the separately installed
    "Dawn Of Ascension" mod, so an override that matches nothing in the ACoT
    mod is NOT dead. Cheap BY DESIGN: this is only ever asked for the handful of
    namespaces the main pass flagged, and each file gets one substring search for
    `namespace = <ns>` — no line splitting, no brace tracking, events/ only.
    """
    base = os.path.join(steam_root, "workshop", "content", STELLARIS_APP_ID)
    out = {}
    if not namespaces or not os.path.isdir(base):
        return out
    needles = [("namespace = %s" % ns).encode("utf-8") for ns in namespaces]
    for entry in sorted(os.listdir(base)):
        moddir = os.path.join(base, entry)
        ev = os.path.join(moddir, "events")
        if not os.path.isdir(ev) or os.path.abspath(moddir) == acot_root:
            continue
        name = entry
        for fn in os.listdir(moddir):
            if fn.endswith(".mod"):
                try:
                    t = open(os.path.join(moddir, fn), "rb").read()
                except OSError:
                    continue
                m = re.search(rb'name="([^"]*)"', t)
                if m:
                    name = m.group(1).decode("utf-8", "replace")
                break
        hits = set()
        for dp, _, files in os.walk(ev):
            for fn in files:
                if not fn.endswith(".txt"):
                    continue
                try:
                    data = open(os.path.join(dp, fn), "rb").read()
                except OSError:
                    continue
                for ns, nd in zip(namespaces, needles):
                    if nd in data:
                        hits.add(ns)
        for ns in hits:
            out.setdefault(ns, set()).add(name)
    return out


def compare_events(ev_ours, ev_base, ev_game, rf_ours, rf_base, rf_game, other_ns):
    """Event-side findings. `type_mismatch` / `dupe_in_ours` are hard crashes.

    A definition of ours that has no counterpart in the base is only a *dead
    override* when nothing fires it either AND no SIBLING mod owns its namespace.
    If the base (or we) fire it, or another installed mod owns the namespace, the
    event is an addition of ours / an override of a different mod — fine, not a
    regression. `other_ns` is {namespace: {mod display names}}; it is namespace-level
    on purpose (cheap), so CROSS-MOD OVERRIDE is a strong hint, not a proof: confirm
    the exact id in that mod's files before acting on it.
    """
    f = {"overridden": 0, "type_mismatch": [], "dead_override": [],
         "cross_mod_override": [], "orphan_but_fired": [],
         "dupe_in_ours": [], "vanilla_clash": []}
    fired = {}
    for src in (rf_base, rf_game, rf_ours):
        for k, v in src.items():
            fired.setdefault(k, []).extend(v)
    for key, defs in sorted(ev_ours.items()):
        ours_t = set(t for t, _, _ in defs)
        if len(defs) > 1:
            f["dupe_in_ours"].append((key, sorted(defs)))
        if key in ev_base:
            f["overridden"] += 1
            base_t = set(t for t, _, _ in ev_base[key])
            if not (ours_t & base_t):
                f["type_mismatch"].append(
                    (key, sorted(ours_t), sorted(base_t),
                    sorted(set(d for _, d, _ in defs))))
        elif OVERRIDE_FILE.search(os.path.basename(defs[0][1])):
            where = fired.get(key, [])
            if not where:
                ns = key.rsplit(".", 1)[0] if "." in key else key
                if ns in other_ns:
                    f["cross_mod_override"].append(
                        (key, defs[0], sorted(other_ns[ns])))
                else:
                    f["dead_override"].append((key, defs))
            else:
                # Only WE define it, but the base's chains call it: that is
                # an intentional addition that merely lives in an override file.
                f["orphan_but_fired"].append(
                    (key, defs[0], sorted(where)[:2]))
        if key in ev_game:
            gt = set(t for t, _, _ in ev_game[key])
            if not (ours_t & gt):
                f["vanilla_clash"].append(
                    (key, sorted(ours_t), sorted(gt),
                    sorted(set(d for _, d, _ in defs))))
    return f


SCRIPT_KEY = re.compile(r"([a-z][a-z0-9_]*)\s*=")
# Only a key at the START of a (de-indented) line counts as a script statement.
LEAD_KEY = re.compile(r"^\s*([a-z][a-z0-9_]*)\s*=")
# Keys written INSIDE a single-line block, e.g. the shipped game's
#   section_slots = { "mid" = { locator = "root" } }
# are just as live as the line-leading ones. Scanning only the leading key made
# `locator` (and every other single-line-block key) look unknown to the game,
# which produced false "renamed command" rows. A key is a script statement when
# it starts the line (LEAD_KEY) and a nested occurrence when it directly follows
# '{'; both count toward the vocabulary, only the statement drives attribution.
INLINE_KEY = re.compile(r"\{\s*([a-z][a-z0-9_]*)\s*=")
# A commented-out script line: leading '#'s, then the script text itself. The game
# keeps dead copies of old script behind '#', so this is how REMOVED commands are
# recognised rather than mistaken for live vocabulary.
COMMENT_HEAD = re.compile(r"^#+\s*(.*)$")
# The game's API documentation marks obsolete keys with this word; the text after
# it usually names the replacement.
DEPRECATION = re.compile(r"\bDEPRECATED\b", re.I)
# A doc line can flag a key that it MENTIONS rather than the key it DESCRIBES.
# e.g. "#\tcountry_modifier = {  # modifier = {} is a deprecated alias for this"
# deprecates `modifier` INSIDE an overclock, NOT `country_modifier`. Attributing
# the note to the described key produces a false "your 111 uses are deprecated"
# row, so the named key is tracked separately (see `alias`).
NAMED_ALIAS = re.compile(r"\b([a-z][a-z0-9_]{2,})\s*=\s*\{?")
# The alias reading is only applied when the doc line actually calls it an ALIAS.
# Otherwise the `x =` inside the note is prose about the described key's DEFAULT
# VALUE ("build_outside_gravity_well = no  # deprecated, default = no, decides if...")
# and the leading key is the deprecated one after all.
ALIAS_WORD = re.compile(r"\balias\b", re.I)
# Our own namespaced identifiers are never base-game commands.
OURS_NS = re.compile(r"^(aot|acot|doa|pha?non|giga|gigamax)_")
# Verb / iteration / effect prefixes: if one of these is unknown to BOTH the updated
# base mod and the shipped game files, it is a renamed-or-removed COMMAND and the
# code dies where it runs (this is the pop/colony command-rename crash class).
COMMANDISH = re.compile(
    r"^(every_|for_|each_|any_|all_|count_|random_|weighted_random_|"
    r"set_|get_|is_|has_|kill_|create_|add_|remove_|clear_|reset_|change_|"
    r"apply_|update_|run_|start_|end_|queue_|trigger_|triggered_|assign_|"
    r"make_|move_|copy_|give_|take_|build_|destroy_|found_|settle_|"
    r"upgrade_|downgrade_|convert_|abduct_|instant_|rush_|log_|"
    r"show_|hide_|snap_|locate_|find_|call_|fire_|execute_|broadcast_|"
    r"message_|newstext_|report_|record_|note_|import_|export_|load_|save_)")
# Records only this mod defines; "the game never writes it" means nothing here.
DATA_RECORD = re.compile(
    r"^(tech_|building_|wonder_|ship_|shipclass_|governor_|policy_|"
    r"trait_|phenotype_|race_|zone_|modifier_|bmg_|sgov_|religion_|"
    r"job_|office_|hob_|leader_|diplo_|treaty_|pirate_|raider_|milestone_|"
    r"hgw_|gov_|solution_|custom_colony|colony_|planet_|system_|region_)")


# ---------------------------------------------------------------------------
# 28.11.2026 FINDINGS — an event body is NOT a closed key vocabulary either.
# Matching OUR event keys against (event_type, key) and (parent, child) pairs
# produced 156 "unknown" rows, and every one of them was a legitimate shape
# that a name-only grammar cannot see:
#
#   1. MOD-DEF CALL. An event body calls a scripted trigger / scripted effect /
#      MTTH BY NAME: `hidden_effect = { add_phanon_traits = {...} }`,
#      `NOR = { is_memeable_ringworld = yes }`, `option = { assign_alpha_researcher
#      = {...} }`, `limit = { is_aot_habitat = yes }`. Those names are DEFINITIONS
#      of this fork (or of the base mod), resolved by the engine at RUN time, so
#      "the game never writes this key" says nothing. `stale_commands` already
#      exempted definition names; the event gate did not — that WAS the noise.
#   2. PARAM BINDING. Calling a mod script passes parameters AS keys:
#      `giga_fortress_damage_bombarding_ships_in_orbit = { MIN_DAMAGE = 10 }`,
#      `inline_script = { SR_COST = 1500 }`, `AoT_MTTH = { START_TRIGGER = ... }`.
#      The shipped game binds identically under `inline_script` (OWNER x147,
#      RESOURCE x56, AMOUNT x30, ISSUER, VARIANT, TYPE, EVENT, TECH), so an
#      UPPERCASE key under a mod script name or under inline_script is a
#      parameter, not a command.
#   3. SWITCH CASE LABEL. `switch = { RESEARCH_PRECURSOR_ATTEMPT = {...} }`.
#      The game writes 886 DISTINCT children under `switch`; they are labels
#      matched against the switch trigger's value — data-record names — and data
#      records reach the game's files mostly as VALUES (`type =
#      RESEARCH_PRECURSOR_ATTEMPT`), so a `name =`-based vocabulary under-counts
#      what the game knows. A case label is never a command.
#
# What is left is the signal: a LOWER-CASE key under a control parent (AND / OR
# / option / immediate / every_* / else_if) that NO tree defines is precisely the
# removed-or-renamed-command class (the pop/colony renames, `kill_pop`, ...).
PARAM_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")       # script parameter binding
CASE_PARENTS = {"switch"}                             # labels, not commands
# Record identifiers declared INSIDE a block: `key = "aot_sr_runic_power"`,
# `name = RESEARCH_PRECURSOR_ATTEMPT`. Matched on the RAW line, because `_code_only`
# erases string literals. Names containing '.' are localisation keys
# (`name = acot_precursor_databank.900.dm_hab`) and are skipped: text handles,
# never script vocabulary.
DECLARED = re.compile(r"^\s*(?:key|name)\s*=\s*\"?([A-Za-z_][A-Za-z0-9_]*)\"?"
                      r"\s*(#.*)?$")


def declared_names(root, subs=None):
    """Names this tree DECLARES: column-0 definitions + in-block record ids.

    Returns {name: (n, rel, lineno)}. `subs` limits the walk: the game only holds
    resolvable definitions under `common/` and `events/`, the mod trees are small
    enough to walk whole.

    Needed because a name the engine can resolve in a tree is a CALL, not a
    command the game dropped. Records matter as well as definitions: component
    templates name themselves with `key = "..."` (their block opener is the
    anonymous `weapon_component_template`), special projects and modifiers with
    `name = ...`, so `top_level_blocks` alone misses them.
    """
    out = {}
    for sub in (subs if subs else [None]):
        base = os.path.join(root, sub) if sub else root
        if not os.path.isdir(base):
            continue
        for dp, _, fs in os.walk(base):
            for fn in fs:
                if not fn.endswith(".txt"):
                    continue
                p = os.path.join(dp, fn)
                rel = os.path.relpath(p, root)
                try:
                    L = open(p, encoding="utf-8",
                             errors="replace").read().splitlines()
                except OSError:
                    continue
                for i, ln in enumerate(L, 1):
                    if ln.lstrip().startswith("#"):
                        continue
                    m = KEYLINE.match(ln)      # no strip => column 0 only
                    if m:
                        k = m.group(1)
                        v = out.setdefault(k, (0, rel, i))
                        out[k] = (v[0] + 1, v[1], v[2])
                    dm = DECLARED.match(ln)
                    if dm and "." not in dm.group(1):
                        k = dm.group(1)
                        v = out.setdefault(k, (0, rel, i))
                        out[k] = (v[0] + 1, v[1], v[2])
    return out


def event_grammar(root, subs=None):
    """Return ({(event_type, key): (n, rel, lineno)}, {(parent, child): n}).

    Events are the one definition kind a mod overrides by ID rather than by name,
    so their contents are NOT extensible: every key inside `country_event = {...}`
    has to be syntax the SHIPPED GAME writes inside `country_event` too. A key the
    game never writes there is either removed/renamed syntax (crash when that code
    path runs) or a typo (silently inert). This is where the pop/colony command
    renames show up: `every_owned_pop` / `kill_pop` style blocks live INSIDE events.

    The first site of each key is kept so a verdict can be turned into a fix.
    """
    d1, dp = {}, {}
    dirs = [os.path.join(root, s) for s in (subs or SCAN_SUBS)]
    for dd in dirs:
        if not os.path.isdir(dd):
            continue
        for dpath, _, files in os.walk(dd):
            for fn in files:
                if not fn.endswith(".txt"):
                    continue
                rel = os.path.relpath(os.path.join(dpath, fn), root)
                try:
                    L = open(os.path.join(dpath, fn),
                             encoding="utf-8", errors="replace"
                             ).read().splitlines()
                except OSError:
                    continue
                i, n = 0, len(L)
                while i < n:
                    m0 = BLOCK_OPEN.match(L[i].strip())
                    if not (m0 and EVENT_TYPE.match(m0.group(1))):
                        # Same block, but written with the brace on the next line
                        # (`country_event = {` split across two lines): accept it too
                        # so no event body escapes the grammar check.
                        k0 = KEYLINE.match(L[i].strip())
                        if k0 and EVENT_TYPE.match(k0.group(1)) and (
                                i + 1 < n and L[i + 1].strip().startswith("{")):
                            m0 = BLOCK_OPEN.match("%s= {" % k0.group(1))
                    if m0 and EVENT_TYPE.match(m0.group(1)):
                        etype, depth, j, stack = m0.group(1), 0, i, []
                        while j < n:
                            code = _code_only(L[j]).strip()
                            lead = (LEAD_RE.match(code).group(1)
                                    if LEAD_RE.match(code) else None)
                            if depth == 1 and lead:
                                kk = (etype, lead)
                                if kk in d1:
                                    d1[kk] = (d1[kk][0] + 1, d1[kk][1], d1[kk][2])
                                else:
                                    d1[kk] = (1, rel, j + 1)
                            elif depth >= 2 and stack and lead:
                                pk = (stack[-1], lead)
                                c = dp.get(pk)
                                dp[pk] = (c[0] + 1, c[1], c[2]) if c else (1, rel, j + 1)
                            opens = code.count("{")
                            for k2 in (([lead] if lead else []) +
                                       [x.group(1) for x in
                                        INLINE_KEY.finditer(code)])[:opens]:
                                stack.append(k2)
                            depth += opens - code.count("}")
                            while stack and len(stack) > depth:
                                stack.pop()
                            if j > i and depth <= 0:
                                break
                            j += 1
                        i = j
                    i += 1
    return d1, dp


def event_key_verdict(ev_ours, ev_base_grammar, ev_game_grammar, game_all_keys,
                      ours_declared, base_declared, game_declared):
    """Keys our event bodies write that the shipped game does not write there.

    Two passes, because event bodies are nested and the commands 4.x renamed
    (`every_owned_pop` / `kill_pop` / `every_owned_colony` style iteration) live
    inside `option = { ... }` / `immediate = { ... }`, i.e. at depth >= 2, NOT at
    the top of the event block:

      pass 1  depth-1 key    `(event_type, key)` — a key the game never writes
                             directly inside that event TYPE.
      pass 2  nested key     any key written at depth >= 2 inside one of our events.

    Pass 2 is deliberately keyed on the KEY ALONE, not on the (parent, child) pair:
    a parent inside our events is often a mod-defined name (an MTTH or inline
    script), so no such PAIR can exist in the game's files and pair matching
    drowns the real signal in false positives. A renamed command does not come
    back under its old name in any context, so "the game never writes this key
    anywhere" is the question that actually detects it.

    BUT the game's grammar is not the only legal shape inside an event body
    (see the FINDINGS block above `declared_names`). Three legitimate classes
    look "unknown" to a pure key comparison, and each is exempted with its own
    bucket so the report states WHY instead of crying crash risk 156 times:
    `mod_def_call` / `game_def_call` (the body CALLS a name some tree declares),
    `param_binding` (an UPPERCASE parameter passed to a mod script or to
    `inline_script`), `case_label` (a child of `switch`, matched against the
    switch trigger's value). DECLARED sets come from `declared_names`, which
    also picks up in-block record ids (`key = "..."`, `name = ...`) that
    `top_level_blocks` misses — that is what makes RESEARCH_PRECURSOR_ATTEMPT
    and aot_sr_runic_power resolvable.

    Buckets (dict keys):
      unknown      -- no tree writes it in any of those shapes: strong crash
                      candidate. Removed / renamed command, or a typo.
      context_only -- the game writes it in common/ data files but never inside
                      an event: usually legitimate, worth a look.
      mod_idiom    -- the BASE MOD writes it in that context, the game does not,
                      and no tree declares it as a name: THE BASE IS BEHIND.
                      Do NOT copy the pattern; ours needs porting too.
      mod_def_call / game_def_call / param_binding / case_label -- exempt, see
                      above. Only re-inspect if a count jumps after an update.
    """
    b = {k: [] for k in ("unknown", "context_only", "mod_idiom",
                         "mod_def_call", "game_def_call", "param_binding",
                         "case_label")}
    g1, gp = ev_game_grammar
    b1, bp = ev_base_grammar
    # Keys the game writes at the top of ANY event TYPE, as a set for cheap lookup.
    g1_keys = {k for (_, k) in g1}
    b1_keys = {k for (_, k) in b1}
    declared_mod = set(ours_declared) | set(base_declared)

    def why(ctx, key):
        """First matching rule wins; the bucket name IS the reason."""
        if key in declared_mod:
            return "mod_def_call"
        if key in game_declared:
            return "game_def_call"
        if PARAM_NAME.match(key) and (ctx in declared_mod
                                      or ctx == "inline_script"):
            return "param_binding"
        if ctx in CASE_PARENTS:
            return "case_label"
        if key in game_all_keys:
            return "context_only"
        if bp.get((ctx, key)) is not None or key in b1_keys:
            return "mod_idiom"
        return "unknown"

    for (etype, key), site in sorted(ev_ours[0].items()):
        if g1.get((etype, key)) is not None:
            continue
        row = ("depth1", etype, key) + site
        b[why(etype, key)].append(row)
    for (parent, child), site in sorted(ev_ours[1].items()):
        if child in g1_keys or gp.get((parent, child)) is not None:
            continue
        row = ("nested", parent, child) + site
        b[why(parent, child)].append(row)
    return b


def script_key_uses(root, subs):
    """Vocabulary of `name =` tokens in `subs`, split into three trustworthy buckets.

    Returns (live, commented, deprecated, documented, alias_notes).

      live      -- the key starts a real script line. The shipped game's live keys
                   ARE the vocabulary of the version being targeted.
      commented -- the key starts a line behind '#', but the FILE it is in also
                   contains live script. The game keeps commented-out copies of
                   script it stopped running: a key here and absent from `live`
                   is a REMOVED or RENAMED command.
      deprecated-- the key appears in a file that is 100% comments (00_README,
                   000_documentation and friends), i.e. in the game's own API
                   documentation, on a line flagged DEPRECATED, together with
                   the guidance text. Those files ARE the API reference: a key
                   documented there is VALID even when no game data uses it, so
                   documented keys are also kept in `documented` and must not be
                   reported as stale (this is what makes `damage_per_day` read
                   as alive when a naive grep shows '#' in front of its only hit).

    Counting a commented hit as live hides exactly the crash class this detects
    (`kill_pop`, `pop_group_transfer_ethic` look alive in a naive grep).
    """
    live, commented, deprecated, documented, alias_notes = {}, {}, {}, {}, {}
    for sb in subs:
        base = os.path.join(root, sb)
        if not os.path.isdir(base):
            continue
        for dp, _, fs in os.walk(base):
            for fn in fs:
                if not fn.endswith(".txt"):
                    continue
                p = os.path.join(dp, fn)
                try:
                    T = open(p, encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
                rel = os.path.relpath(p, root)
                hits = []          # (key, lineno, is_comment, guidance, alias_key)
                n_live = 0
                for i, ln in enumerate(T.splitlines(), 1):
                    s = ln.lstrip()
                    hash_ = s.startswith("#")
                    if hash_:
                        m = COMMENT_HEAD.match(s)
                        s = m.group(1) if m else s
                    m = LEAD_KEY.match(s)
                    # Every key the line writes: the statement key plus any key
                    # opened inside a single-line block (`{ locator = "root" }`).
                    ks = ([m.group(1)] if m else []) + \
                         [x.group(1) for x in INLINE_KEY.finditer(s)]
                    if not ks:
                        continue
                    if not hash_:
                        n_live += 1
                        # Live hits MUST be recorded too: without this append the
                        # `else` branch below is unreachable and every `live`
                        # vocabulary comes back empty, which silently turns the
                        # whole stale-command check into a no-op (0 findings).
                        for k in ks:
                            hits.append((k, i, False, "", None))
                    else:
                        g = DEPRECATION.search(s)
                        guidance = s[g.start():].strip()[:110] if g else ""
                        alias = None
                        if g and ALIAS_WORD.search(s):
                            # Search the whole remainder of the line, not just the
                            # text after "DEPRECATED": in
                            # `country_modifier = {  # modifier = {} is a deprecated
                            # alias for this` the alias name comes BEFORE the flag.
                            na = NAMED_ALIAS.search(s[m.end():]) if m else None
                            if na and na.group(1) != m.group(1):
                                alias = na.group(1)
                        # Attribution of a doc note follows the STATEMENT key only;
                        # the extra nested keys are vocabulary, not subjects.
                        hits.append((ks[0], i, True, guidance, alias))
                        for k in ks[1:]:
                            hits.append((k, i, True, "", None))
                for k, i, is_c, g, alias in hits:
                    if is_c:
                        if not n_live:
                            documented[k] = (documented.get(k, (0,))[0] + 1,
                                            "%s:%d" % (rel, i))
                            if g and not alias:
                                deprecated[k] = (deprecated.get(k, (0,))[0] + 1,
                                                 "%s:%d" % (rel, i), g)
                            elif g and alias:
                                # The note belongs to the key the doc NAMES, and
                                # only in the context of the block it describes:
                                # keep that block name so the row cannot be read
                                # as "every write of the block key is deprecated".
                                alias_notes[alias] = (
                                    alias_notes.get(alias, (0,))[0] + 1,
                                    "%s:%d" % (rel, i), g, k)
                        else:
                            v = commented.get(k)
                            commented[k] = (v[0] + 1, v[1]) if v else (1, "%s:%d" % (rel, i))
                    else:
                        v = live.get(k)
                        live[k] = (v[0] + 1, v[1]) if v else (1, "%s:%d" % (rel, i))
    return live, commented, deprecated, documented, alias_notes


def removed_in_game(ours, game_live, game_commented, base):
    """Keys our tree writes that the shipped game now writes only in dead comments.

    The game keeps commented-out copies of script it stopped running, so a key
    present in `game_commented` but absent from `game_live` is upstream evidence
    of a removed/renamed command -- not of a style preference. `base_flag` says
    whether the updated base MOD still writes it too: if it does, the dependency
    itself is behind the game, so the base mod must NOT be used as the reference
    for that line (it was the reference this fork relied on before).
    """
    hits = []
    for k, (n, where) in sorted(ours.items()):
        if k in game_live or k not in game_commented:
            continue
        hits.append((k, n, where, game_commented[k][0],
                     "ACoT STILL WRITES IT" if k in base else "-"))
    hits.sort(key=lambda x: -x[1])
    return hits


def deprecated_in_game(ours, doc_dep, game_live):
    """Keys our tree writes that the game's OWN API documentation marks DEPRECATED.

    This is documentation, not inference: the game's 100%-comment files list every
    valid key per data type and flag obsolete ones, usually naming the replacement.
    `live_flag` says whether game DATA still writes the key: if it does the form
    works today (a compatibility alias - prefer the modern one, do not churn 40
    call sites at once); if it does not, the key is documented-but-dead, i.e.
    effectively REMOVED and a crash risk wherever our tree writes it.
    """
    hits = []
    for k, (n, where) in sorted(ours.items()):
        d = doc_dep.get(k)
        if not d:
            continue
        hits.append((k, n, where, d[2],
                     ("game data still writes it x%d" % game_live[k][0])
                     if k in game_live else
                     "NOT in game data -> effectively REMOVED"))
    hits.sort(key=lambda x: (x[4][4] != "N", -x[1]))
    return hits


def doc_alias_notes(ours, doc_alias):
    """Doc deprecations aimed at a key MENTIONED inside a block, not the block key.

    The doc line "#\tcountry_modifier = {  # modifier = {} is a deprecated alias
    for this" deprecates `modifier` and only INSIDE an overclock. Reporting it
    against `country_modifier` would accuse every one of our 111 building
    `country_modifier` blocks. So the parent block name travels with the note:
    act ONLY if our writes of the named key sit inside that parent block.
    """
    hits = []
    for k, (n, loc, guidance, parent) in sorted(doc_alias.items()):
        if k in ours:
            hits.append((k, ours[k][0], ours[k][1], parent, guidance, loc))
    hits.sort(key=lambda x: -x[1])
    return hits


def stale_commands(ours, base, game, our_defs, base_defs, doc=None):
    """Commands/fields our tree writes that nothing in the known vocabularies writes.

    Split into COMMANDISH (verb / iteration prefixes: a command the game no
    longer knows, which errors where it runs) and OTHER (usually names only
    this mod defines, which are not commands at all).

    A `name =` token is legitimate whenever it is a top-level definition in OUR
    own tree or in the base MOD's tree (scripted effects, scripted triggers, data
    records are all resolved by name), or appears in either tree's vocabulary, or
    the shipped game writes it. That leaves the renamed/removed-command class.
    """
    cmd, other = [], []
    for k, (n, where) in sorted(ours.items()):
        if (k in base or k in game or k in (doc or {}) or OURS_NS.match(k)
                or DATA_RECORD.match(k) or k in our_defs or k in base_defs):
            continue
        (cmd if COMMANDISH.match(k) else other).append((k, n, where))
    return cmd, other


FORK_BRAND = {"aot", "acot", "phanon", "ancient"}


def _toks(s):
    return s.split("_")


def is_subsequence(small, big):
    """True when `small`'s tokens appear in `big` in order (not necessarily adjacently)."""
    it = iter(big)
    return all(t in it for t in small)


def rename_verdict(k, cands):
    """Label a stale-key candidate; the label is what makes the list usable.

    - DERIVED: the known spelling's tokens are a subsequence of ours, i.e. our
      name is that key with this fork's qualifiers inserted
      (pc_dm_habitat_habitability = pc_habitat_habitability + "dm"). Composed
      from data this fork declares -- NOT stale syntax, do not "fix" it.
    - REBRANDED: the only tokens that differ are fork brand words (aot/acot/
      phanon) -- deliberate Phanon naming, e.g. pop_phanon_* vs pop_acot_*.
    - GENUINE: the command verb/shape itself differs (pop_group_transfer_ethic
      vs pop_change_ethic) -- this is the crash class, verify against the game.
    """
    for c in cands:
        if is_subsequence(_toks(c), _toks(k)):
            return "DERIVED"
    kt, ct = set(_toks(k)), set(_toks(cands[0]))
    if (kt ^ ct) <= FORK_BRAND:
        return "REBRANDED"
    return "GENUINE"


def renamed_commands(ours, base, game, our_defs, base_defs):
    """Stale keys whose CLOSEST known spelling is a different game/base key.

    This is the highest-signal crash detector in the whole tool: a name our tree
    writes that resembles a command the shipped game writes, but is NOT that
    name, is often a RENAMED OR REMOVED command. Such a line does not fail at
    load -- the game dies the moment that code path executes, which is how the
    pop/colony reworks bite (`pop_group_transfer_ethic` -> the game now only
    writes `pop_change_ethic`, `create_pop` -> `create_pop_group`, and the
    singular `every_owned_pop` / `kill_pop` are gone entirely).

    But the same shape also matches names this fork INVENTS, so every row is
    labelled with `rename_verdict` and only GENUINE rows are a crash risk.
    """
    known = sorted(set(base) | set(game))
    hits = []
    for k, (n, where) in ours.items():
        if k in base or k in game or k in our_defs or k in base_defs:
            continue
        if OURS_NS.match(k) or DATA_RECORD.match(k):
            continue
        cand = difflib.get_close_matches(k, known, n=3, cutoff=0.75)
        if cand:
            hits.append((k, n, where,
                         [(c, game.get(c, (0,))[0], base.get(c, (0,))[0])
                          for c in cand],
                         rename_verdict(k, cand)))
    order = {"GENUINE": 0, "REBRANDED": 1, "DERIVED": 2}
    hits.sort(key=lambda x: (order[x[4]], -x[1]))
    return hits


def undefined_refs(refs, defined):
    """Event references whose NAMESPACE exists somewhere but whose ID does not.

    A missing id is a hard failure at the point the game tries to run the event:
    after a base update that renames or drops an event, every fire site naming
    the old id becomes one of these. A reference to a namespace nobody defines
    belongs to another mod (or is a typo) and is reported separately.
    """
    ns_defined = set(k.rsplit(".", 1)[0] for k in defined if "." in k)
    missing_id, unknown_ns = [], []
    for key, sites in sorted(refs.items()):
        if key in defined:
            continue
        ns = key.rsplit(".", 1)[0] if "." in key else key
        if ns in ns_defined:
            missing_id.append((key, sorted(sites)[:2]))
        else:
            unknown_ns.append((key, sorted(sites)[:2]))
    return missing_id, unknown_ns






def _cap(tokens, n=40):
    if len(tokens) <= n:
        return ", ".join(tokens)
    return ", ".join(tokens[:n]) + "  (+%d more — use --key)" % (len(tokens) - n)


def _ev_site(t, rel, n):
    return "%s @%s:%d" % (t, rel, n)


def print_events_report(ev_ours, ev_base, ev_game, cmp_, missing_id, unknown_ns,
                        ev_syntax):
    """Event-side report: overrides that no longer match, type clashes, dead refs.

    `ev_syntax` is the bucket dict from `event_key_verdict`; only `unknown` is a
    crash candidate, the rest of the buckets exist to explain the shapes that a
    name-only grammar cannot see (see the 28.11.2026 FINDINGS block).
    """
    def n_of(ev):
        return sum(len(v) for v in ev.values())
    defined = set(ev_ours) | set(ev_base) | set(ev_game)
    print("=" * 72)
    print("EVENTS (definitions) ours=%d  ACoT=%d  game=%d"
          % (n_of(ev_ours), n_of(ev_base), n_of(ev_game)))
    print("  our events that correctly override an ACoT event: %d" % cmp_["overridden"])
    print()

    def head(title, items, hard=False):
        print("%s (%d)%s" % (title, len(items),
                             "  <== CRASH RISK" if hard else ""))
        print()

    head("UNDEFINED EVENT REF — a fire site names namespace.ID that nothing defines",
         missing_id, hard=True)
    for key, sites in missing_id:
        print("   %-32s fired at %s" % (key, ", ".join(
            _ev_site(*s) for s in sites)))
    print()

    head("TYPE MISMATCH — we override an ACoT event with a DIFFERENT event type",
         cmp_["type_mismatch"], hard=True)
    for key, ours_t, base_t, files in cmp_["type_mismatch"]:
        print("   %-32s ours=%s base=%s  in %s"
              % (key, ",".join(ours_t), ",".join(base_t), ",".join(files)))
    print()

    head("DUPLICATE EVENT IN OUR TREE — same namespace.id twice",
         cmp_["dupe_in_ours"], hard=True)
    for key, defs in cmp_["dupe_in_ours"]:
        print("   %-32s %s" % (key, ", ".join(_ev_site(*d) for d in defs)))
    print()

    head("VANILLA CLASH — same namespace.id as a base-game event, different type",
         cmp_["vanilla_clash"], hard=True)
    for key, ours_t, game_t, files in cmp_["vanilla_clash"]:
        print("   %-32s ours=%s game=%s  in %s"
              % (key, ",".join(ours_t), ",".join(game_t), ",".join(files)))
    print()

    head("DEAD OVERRIDE — our event lives in an override file, ACoT no longer "
         "defines it AND nothing fires it",
         cmp_["dead_override"])
    for key, defs in cmp_["dead_override"]:
        print("   %-32s %s" % (key, ", ".join(_ev_site(*d) for d in defs)))
    print()

    head("CROSS-MOD OVERRIDE — only WE define it here, but ANOTHER installed mod "
         "owns that namespace.id (NOT a regression)",
         cmp_["cross_mod_override"])
    for key, d, mods in cmp_["cross_mod_override"]:
        print("   %-32s %s   owned by: %s"
              % (key, _ev_site(*d), ", ".join(mods)))
    print()

    head("ORPHAN BUT FIRED — only WE define it, yet base/our code calls it "
         "(intentional addition, not an override)",
         cmp_["orphan_but_fired"])
    for key, d, sites in cmp_["orphan_but_fired"]:
        print("   %-32s %s  called from %s"
              % (key, _ev_site(*d),
                 ", ".join(_ev_site(*s) for s in sites)))
    print()

    if unknown_ns:
        print("REFERENCE TO AN UNDEFINED NAMESPACE — belongs to another mod, "
              "or is a typo (%d)" % len(unknown_ns))
        for key, sites in unknown_ns[:40]:
            print("   %-32s %s" % (key, ", ".join(
                _ev_site(*s) for s in sites)))
        print()

    if ev_syntax is not None:
        # Bucket summary FIRST: after the 28.11.2026 finding that a raw
        # key-vs-game comparison flags mod-def calls / parameter bindings / switch
        # case labels, the number of EXEMPT rows is the interesting statistic
        # (it tells you the gate is working), not the total.
        print("EVENT SYNTAX buckets: unknown=%d  mod_idiom=%d  context_only=%d  "
              "mod_def_call=%d  game_def_call=%d  param_binding=%d  case_label=%d"
              % tuple(len(ev_syntax[k]) for k in
                      ("unknown", "mod_idiom", "context_only", "mod_def_call",
                       "game_def_call", "param_binding", "case_label")))
        print()
        head("EVENT SYNTAX NO TREE WRITES IN ANY SHAPE — "
             "removed/renamed command or a typo",
             ev_syntax["unknown"], hard=True)
        for kind, ctx, key, cnt, rel, n in ev_syntax["unknown"]:
            # kind='depth1' -> ctx is the event TYPE; kind='nested' -> ctx is the
            # parent KEY/NAME the child sits under (option, immediate, a mod script
            # name...).
            print("   [%-6s] %-18s %-30s x%-4d %s:%d"
                  % (kind, ctx, key, cnt, rel, n))
        print()
        head("CONTEXT-ONLY EVENT KEY — the game writes it in common/ data files but "
             "never inside one of ITS OWN events: usually a data field read from an "
             "event effect, so low risk, but check it is not a moved script command",
             ev_syntax["context_only"])
        for kind, ctx, key, cnt, rel, n in ev_syntax["context_only"][:60]:
            print("   [%-6s] %-18s %-30s x%-4d %s:%d"
                  % (kind, ctx, key, cnt, rel, n))
        if len(ev_syntax["context_only"]) > 60:
            print("   ... (%d more)" % (len(ev_syntax["context_only"]) - 60))
        print()
        head("MOD-IDIOM EVENT KEY — the base mod writes it there, the game does not "
             "AND no tree declares it as a name (base is behind; do not copy the "
             "pattern)",
             ev_syntax["mod_idiom"])
        for kind, ctx, key, cnt, rel, n in ev_syntax["mod_idiom"]:
            print("   [%-6s] %-18s %-30s x%-4d %s:%d"
                  % (kind, ctx, key, cnt, rel, n))
        print()
        print("EXEMPT SHAPES (not reported row by row; a JUMP HERE after an update "
              "means a mod name stopped resolving):")
        for k in ("mod_def_call", "game_def_call", "param_binding", "case_label"):
            ex = ev_syntax[k]
            print("   %-14s %d rows; distinct keys %d"
                  % (k, len(ex), len({r[2] for r in ex})))
        print()

    print("EVENT DECISION RULE: an override only takes effect when namespace + id +")
    print("event TYPE all match the definition it replaces. After a base update re-check")
    print("every file named *override* / *overwrite*: a renamed or renumbered base")
    print("event turns our override into a DEAD OVERRIDE (it silently stops overriding),")
    print("a changed base event TYPE turns it into a TYPE MISMATCH (the game dies at")
    print("load), and a base event that was removed turns every fire site naming it into")
    print("an UNDEFINED EVENT REF (hard error when that code path runs).")
    print("EVENT SYNTAX RULE: an event body is NOT extensible data. Every key inside")
    print("`country_event = {...}` must be syntax the SHIPPED GAME also writes inside")
    print("`country_event`. A key it never writes there is a command the game dropped or")
    print("renamed -- those die at RUN time, when the option/effect is reached, not at")
    print("load, so they survive every test that does not walk that branch. Grep the")
    print("game's own files for the command family and use the spelling the shipped")
    print("files use; the updated base mod is the second reference, never the first.")
    print("BUT 'the game does not write this key in an event' has three LEGAL exceptions")
    print("(the 28.11.2026 finding): the key is a NAME some tree DECLARES (a scripted")
    print("trigger/effect/MTTH CALLED from the body), it is an UPPERCASE PARAMETER bound")
    print("under a mod script name or under `inline_script`, or it is a CASE LABEL under")
    print("`switch` (matched against the switch trigger, i.e. a data-record name). Those")
    print("are the exempt buckets above. Only the `unknown` bucket is a defect, and it")
    print("means NO tree defines the name AND no legal shape explains it -- that is the")
    print("renamed-command class, and it is found by this gate, not by the mod's own")
    print("survival in the game (a base update can retire a command the base mod still")
    print("calls: `mod_idiom`).")


def print_stale_commands(cmdish, other, game_vocab_size, base_vocab_size,
                         ev_cmdish, renames, removed, depr, alias):
    """Script-key report — the renamed/removed-command crash class."""
    print("=" * 72)
    print("SCRIPT KEYS — `name =` tokens our tree writes that neither the updated")
    print("ACoT base mod (%d keys) nor the shipped base game (%d keys) ever write." %
          (base_vocab_size, game_vocab_size))
    print("A command the game no longer knows is a hard error at the point it runs,")
    print("which is how the pop/colony command renames break event code: the pop")
    print("vocabulary is pop_GROUP based (every_owned_pop_group, create_pop_group,")
    print("kill_pop_group, kill_single_pop, count_owned_pop_amount) and code still")
    print("writing the older singular form dies when that option/effect is reached.")
    print()
    print("REMOVED IN THE GAME (%d)  <== CRASH RISK — the SHIPPED GAME writes these"
          " only behind a '#':" % len(removed))
    for k, n, where, dead, flag in removed:
        print("   %-34s x%-4d %s  (game comment-only x%s; %s)"
              % (k, n, where, dead, flag))
    print("   The game file proves the command is dead and usually shows the NEW")
    print("   spelling right next to it; rewrite to the LIVE spelling. The GAME is")
    print("   ground truth even where a MOD still writes the old form — a mod may")
    print("   simply be un-updated, and the game only tolerates old syntax where it")
    print("   happens to keep a compatibility shim, which must not be assumed.")
    print()
    print("DEPRECATED BY THE GAME'S OWN API DOCS (%d) — the game's 100%%-comment" % len(depr))
    print("reference files (000_documentation / 00_README) list these on a line")
    print("flagged DEPRECATED, usually naming the replacement:")
    for k, n, where, guidance, flag in depr:
        print("   %-34s x%-4d %s" % (k, n, where))
        print("      doc says: %s" % guidance)
        print("      %s" % flag)
    print()
    if alias:
        print("DOC ALIAS NOTE (%d) — a doc line flagged DEPRECATED for a key it"
              " MENTIONS, not for the key the line DESCRIBES:" % len(alias))
        for k, n, where, parent, guidance, loc in alias:
            print("   %-24s x%-4d %s  (deprecated ONLY inside `%s` blocks; doc at %s)"
                  % (k, n, where, parent, loc))
            print("      doc says: %s" % guidance)
            print("      The parent key `%s` is NOT deprecated — do not touch its"
                  " %d uses unless they sit inside the documented block type."
                  % (parent, n))
        print()
    print("RENAME CANDIDATES (%d) — labelled; only GENUINE rows are a crash risk" % len(renames))
    for k, n, where, cands, verdict in renames:
        print("   %-8s %-34s x%-4d %s" % (verdict, k, n, where))
        print("      -> %s" % "; ".join(
            "%s (game %d, ACoT %d)" % (c, g, a) for c, g, a in cands))
    print("   DERIVED   our key = known key + this fork's qualifiers inserted;")
    print("             built from data this fork declares (pc_dm_habitat_* etc.). Safe.")
    print("   REBRANDED differs from the known key only by brand words (aot/acot/phanon):")
    print("             deliberate Phanon naming. Safe -- DO NOT revert to base naming.")
    print("   GENUINE   the command shape itself differs -> verify against the shipped")
    print("             game; this is where removed/renamed commands hide.")
    print()
    if ev_cmdish:
        print("^^ the keys above that also appear inside OUR events/ — the exact")
        print("surface that crashes at runtime when the base update reworked a command:")
        for k, n, where in ev_cmdish:
            print("   %-34s %s" % (k, where))
        print()
    print("COMMAND-SHAPED STALE KEYS (%d) — verify each against the current API:"
          % len(cmdish))
    for k, n, where in cmdish:
        print("   %-34s x%-4d %s" % (k, n, where))
    print()
    print("OTHER STALE KEYS (%d) — mostly names only this mod defines; not commands"
          % len(other))
    for k, n, where in other:
        print("   %-34s x%-4d %s" % (k, n, where))
    print()
    print("HOW TO RESOLVE: for each key above, grep the GAME tree (events/ + common/)")
    print("for the command family and use the spelling the SHIPPED game files use — they")
    print("are written against the version you are targeting. The updated base mod is")
    print("the second reference: it has already been ported. Never invent a name.")
    print()
    print("COUNT CAREFULLY: shipped game files still contain COMMENTED-OUT legacy")
    print("blocks, so a naive grep makes a removed command look alive. `kill_pop` and")
    print("`pop_group_transfer_ethic` appear in the game ONLY behind a '#' (live = 0)")
    print("while `kill_single_pop` / `kill_pop_group` / `pop_change_ethic` are live.")
    print("Count only lines where the command is the key of a NON-'#' line.")



def print_report(acot_root, ours_root, overlap, results, skipped=None,
                 A=None, fam=None, pairs=None):
    counts = {"identical": 0, "we_have_more": 0, "acot_has_more": 0, "divergent": 0}
    for r in results.values():
        counts[r["class"]] += 1
    print("ACoT base mod: %s" % acot_root)
    print("Ours root:     %s" % ours_root)
    print("Overlapping definitions compared: %d" % len(overlap))
    print("  identical=%(identical)d  we_have_more=%(we_have_more)d  "
          "acot_has_more=%(acot_has_more)d  divergent=%(divergent)d" % counts)
    if skipped is not None:
        print("  non-definition names excluded (%d): %s"
              % (len(skipped), _cap(skipped)))
    print()

    t1 = sorted([k for k, r in results.items() if r["tier"] == 1],
                key=lambda k: -len(results[k]["acot_only_keys"]))
    t2 = sorted([k for k, r in results.items() if r["tier"] == 2])

    # TIER 1 splits two ways. `acot_only_keys` is computed AFTER resolving
    # `script = path` references, so the boilerplate keys our override inherits
    # do NOT show up as a gap. What survives is a definition-level key the base
    # added that neither we nor our boilerplate provides.
    #  1a REAL   -- base added a capability: port it into our override style.
    #  1b NOISE  -- token/value-only differences (tuning, renames): usually leave.
    t1_real = [k for k in t1 if results[k]["acot_only_keys"]]
    t1_noise = [k for k in t1 if not results[k]["acot_only_keys"]]
    t1_alias = [k for k in t1_noise if results[k]["script_alias"]]
    print("TIER 1a — REVIEW: ACoT uses a top-level key we lack (real gap candidate) (%d)" % len(t1_real))
    verdicts = {"MERGE-CANDIDATE": 0, "BASE-ONLY-IDIOM": 0, "VERIFY": 0}
    for k in t1_real:
        r = results[k]
        print("  %-40s o=%-40s a=%s" % (k, r["ours_file"], r["acot_file"]))
        print("     new keys in ACoT: %s" % ", ".join(r["acot_only_keys"]))
        print("     (acot-only tokens: %s)" % _cap(r["acot_only_nonscript"], 8))
        if fam is not None and A is not None:
            # A gap is only worth merging when the game itself writes that key
            # there. This is where a base mod's own legacy syntax is caught:
            # a key the base added but the GAME never uses in that position
            # must NOT be merged, however new it looks.
            for mk in r["acot_only_keys"]:
                v, note = grammar_verdict(k, mk, A[k][1], fam, pairs)
                verdicts[v] = verdicts.get(v, 0) + 1
                print("     [%-16s] %s" % (v, note))
    if fam is not None:
        print()
        print("     grammar gate totals over TIER 1a keys: %s"
              % ", ".join("%s=%d" % (kk, vv) for kk, vv in sorted(verdicts.items())))
    print()

    print("TIER 1b — LIKELY DRY REFACOR / false-positive (no top-level key diff) (%d)"
          " — of these, %d are pure `inline_script` delegations" % (len(t1_noise), len(t1_alias)))
    for k in t1_noise:
        r = results[k]
        print("  %-40s acot-only tokens: %s" % (k, _cap(r["acot_only_nonscript"], 6)))
    print()

    print("TIER 2 — DRY / inline-script-only differences (%d)" % len(t2))
    for k in t2:
        r = results[k]
        print("  %-40s acot-only(raw): %s" % (k, _cap(r["acot_only_raw"], 12)))
    print()
    print("TIER 3 — no ACoT-side gap: %d  (identical or we-have-more; nothing to adopt)"
          % len([k for k, r in results.items() if r["tier"] == 3]))
    print()
    print("DECISION RULE: for each TIER 1 block, open BOTH files (paths above), read the")
    print("acot-only tokens in context, and adopt ONLY if it is a genuine new base feature")
    print("consistent with this fork's design. Never bulk-merge: differences are often")
    print("deliberate (Phanon integration). Run with --key <name> for a full side-by-side.")


def deep_dive(key, O, A, results, fam=None, pairs=None):
    if key not in results:
        print("key not in overlap set: %s" % key)
        return
    r = results[key]
    print("=" * 72)
    print(key)
    print("class=%s tier=%d weak=%s" % (r["class"], r["tier"], r.get("weak")))
    if r.get("acot_only_keys"):
        print("NEW top-level keys in ACoT (real gap signal): %s"
              % ", ".join(r["acot_only_keys"]))
        if fam is not None:
            print("-- GAME-GRAMMAR VERDICT (is the base's key legal where it puts it?) --")
            for mk in r["acot_only_keys"]:
                v, note = grammar_verdict(key, mk, A[key][1], fam, pairs)
                print("   %-8s %s" % (v, note))
    print("acot-only (non-script): %s" % (", ".join(r["acot_only_nonscript"]) or "-"))
    print("ours-only (non-script): %s" % (", ".join(r["ours_only_nonscript"]) or "-"))
    print("-" * 72)
    print("OURS — %s" % O[key][0])
    print("-" * 72)
    for ln in O[key][1]:
        print("  " + ln)
    print("-" * 72)
    print("ACoT — %s" % A[key][0])
    print("-" * 72)
    for ln in A[key][1]:
        print("  " + ln)


# ----------------------------------------------------------------------- main --
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ours", default="acquistion_of_technology",
                    help="path to this mod's source tree (default: acquistion_of_technology)")
    ap.add_argument("--acot", default=None,
                    help="explicit path to the ACoT base mod (overrides auto-detect)")
    ap.add_argument("--steam-root", default="D:/SteamLibrary/steamapps",
                    help="steamapps root for auto-detect (default: D:/SteamLibrary/steamapps)")
    ap.add_argument("--key", default=None, help="deep-dive a single definition name")
    ap.add_argument("--no-grammar", action="store_true",
                    help="skip the game-definition-grammar gate (key placement check)")
    ap.add_argument("--verbose", action="store_true", help="(reserved; TIER 2 already listed)")
    ap.add_argument("--json", action="store_true", help="emit JSON instead of a table")
    ap.add_argument("--no-events", action="store_true",
                    help="skip the events cross-check (slowest part: scans the game's events/)")
    ap.add_argument("--no-commands", action="store_true",
                    help="skip the stale-command-key cross-check")
    ap.add_argument("--no-mods", action="store_true",
                    help="skip scanning the OTHER installed workshop mods (used to "
                         "tell a DEAD OVERRIDE from an override of a sibling mod)")
    ap.add_argument("--game", default="D:/SteamLibrary/steamapps/common/Stellaris",
                    help="base Stellaris install; its events/ and common/ are the "
                         "vocabulary reference for the version being targeted")
    args = ap.parse_args(argv)

    ours_root = os.path.abspath(args.ours)
    if not os.path.isdir(ours_root):
        sys.exit("ours path not found: %s" % ours_root)
    acot_root = args.acot or find_acot(os.path.abspath(args.steam_root))
    if not acot_root or not os.path.isdir(acot_root):
        sys.exit("Could not locate the ACoT base mod. Pass --acot <path>. "
                 "Looked under: %s" % os.path.abspath(args.steam_root))

    O, A, overlap, results, non_definitions = collect(ours_root, acot_root)

    ev = ev_base = ev_game = None
    rf = rf_base = rf_game = None
    cmp_ = {"overridden": 0, "type_mismatch": [], "dead_override": [],
            "cross_mod_override": [], "orphan_but_fired": [],
            "dupe_in_ours": [], "vanilla_clash": []}
    missing_id = unknown_ns = stale = None
    groot = os.path.abspath(args.game)
    if not args.no_events:
        # The mod roots are scanned WHOLE (with SCAN_SUBS) so the inline-script
        # parameter join can see caller and callee halves in one pass.
        ev, rf = scan_events(ours_root, SCAN_SUBS)
        ev_base, rf_base = scan_events(acot_root, SCAN_SUBS)
        ev_game, rf_game = (scan_events(groot, SCAN_SUBS)
                            if os.path.isdir(os.path.join(groot, "events"))
                            else ({}, {}))
        cmp_ = compare_events(ev, ev_base, ev_game, rf, rf_base, rf_game, {})
        if not args.no_mods and cmp_["dead_override"]:
            # Only re-scan the workshop for the namespaces the first pass flagged,
            # then re-classify: an override of a SIBLING mod's namespace (e.g. the
            # separately installed "Dawn Of Ascension" mod) is NOT a regression.
            flagged = {k.rsplit(".", 1)[0] for k, _ in cmp_["dead_override"]}
            other_ns = sibling_namespace_owners(
                os.path.abspath(args.steam_root), os.path.abspath(acot_root), flagged)
            if other_ns:
                cmp_ = compare_events(ev, ev_base, ev_game, rf, rf_base, rf_game,
                                      other_ns)
        missing_id, unknown_ns = undefined_refs(
            rf, set(ev) | set(ev_base) | set(ev_game))
    # The script-key vocabulary is needed by BOTH the command report and the event
    # grammar verdict, so it is computed once, up front, and reused.
    k_ours = k_base = k_game = None
    d_ours = d_base = d_game = None
    if not args.no_commands or not args.no_grammar:
        k_ours = script_key_uses(ours_root, SCAN_SUBS)
        k_base = script_key_uses(acot_root, SCAN_SUBS)
        k_game = script_key_uses(groot, SCAN_SUBS)
        # `d_*` are the NAMES each tree DECLARES (column-0 definitions PLUS in-block
        # record ids). A key unknown to the game's file grammar but declared by
        # some tree is a CALL resolved at run time, not dead syntax — this is the
        # 28.11.2026 finding that removed the 156-row event false-positive flood.
        d_ours, d_base = declared_names(ours_root), declared_names(acot_root)
        d_game = declared_names(groot, SCAN_SUBS)
    if not args.no_commands:
        our_defs = set(O) | set(d_ours)
        base_defs = set(A) | set(d_base)
        cmdish, other = stale_commands(k_ours[0], k_base[0], k_game[0], our_defs,
                                       base_defs, dict(k_game[3]))
        k_ev = script_key_uses(ours_root, ["events"])[0]
        ev_cmdish = [(k, n, where) for k, n, where in cmdish if k in k_ev]
        stale = {"commandish": cmdish, "other": other, "in_events": ev_cmdish,
                 "renames": renamed_commands(k_ours[0], k_base[0], k_game[0],
                                            our_defs, base_defs),
                 "removed_in_game": removed_in_game(k_ours[0], k_game[0],
                                                    k_game[1], k_base[0]),
                 "deprecated_in_game": deprecated_in_game(k_ours[0],
                                                         k_game[2], k_game[0]),
                 "doc_alias_notes": doc_alias_notes(k_ours[0], k_game[4])}

    fam = pairs = None
    ev_syntax = None
    if not args.no_grammar:
        # The game's own definition grammar: which keys it writes at depth 1 per
        # definition FAMILY, and which children it writes per PARENT key.
        fam, pairs = def_grammar(groot, SCAN_SUBS)
        if not args.no_events:
            # And the game's EVENT grammar. Restricted to events/: an event body is
            # overridden by ID, so a key is only proven valid if the shipped game
            # writes it in THAT SAME EVENT CONTEXT -- keys it uses in common/ data
            # files do not generalise to event bodies.
            eg_ours = event_grammar(ours_root, ["events"])
            eg_base = event_grammar(acot_root, ["events"])
            eg_game = (event_grammar(groot, ["events"])
                       if os.path.isdir(os.path.join(groot, "events")) else
                       ({}, {}))
            ev_syntax = event_key_verdict(
                eg_ours, eg_base, eg_game,
                set(k_game[0]) if k_game else set(), d_ours, d_base, d_game)

    if args.key:
        deep_dive(args.key, O, A, results, fam, pairs)
        return
    if args.json:
        out = {
            "acot": acot_root,
            "ours": ours_root,
            "overlap": len(overlap),
            "non_definitions_excluded": len(non_definitions),
            "non_definitions": non_definitions,
            "results": {k: {kk: vv for kk, vv in r.items()}
                        for k, r in results.items()},
        }
        if ev is not None:
            out["events"] = {
                "ours": sum(len(v) for v in ev.values()),
                "acot": sum(len(v) for v in ev_base.values()),
                "game": sum(len(v) for v in ev_game.values()),
                "findings": cmp_,
                "undefined_refs": missing_id,
                "unknown_namespace_refs": unknown_ns,
                "event_syntax_buckets": ev_syntax,
            }
        if stale is not None:
            out["stale_command_keys"] = stale
        if fam is not None:
            out["grammar_families"] = len(fam)
            out["grammar_parent_child_pairs"] = len(pairs)
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return
    print_report(acot_root, ours_root, overlap, results, non_definitions,
                 A, fam, pairs)
    if ev is not None:
        print_events_report(ev, ev_base, ev_game, cmp_, missing_id, unknown_ns,
                            ev_syntax)
    if stale is not None:
        print_stale_commands(stale["commandish"], stale["other"],
                             len(k_game[0]), len(k_base[0]), stale["in_events"],
                             stale["renames"], stale["removed_in_game"],
                             stale["deprecated_in_game"], stale["doc_alias_notes"])


if __name__ == "__main__":
    main()
