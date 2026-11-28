#!/usr/bin/env python3
"""Port the base's NEW definition-level keys into our overrides.

Companion to tools/acot_overlap_check.py: that tool FINDS the TIER 1a gaps
(the base defines a top-level key inside a definition we also define, and we
do not have that key); this tool ADDs those missing keys to our files, copied
verbatim from the base and re-indented to our file's style.

Additive by design: it never edits or deletes keys we already have, so our
fork's deliberate values stay untouched. Keys we fork ON PURPOSE live in
SKIP_KEYS and must be reviewed by hand instead.

The base can be either dependency mod or the vanilla game data:
    python tools/acot_port_missing_keys.py            # base = Ancient Cache (default)
    python tools/acot_port_missing_keys.py --vanilla  # base = common/Stellaris

Two guards keep the tool from writing garbage (both were learned the hard way):
  * LIST-STYLE KEYS. `event = {`, `country_event = {`, `weapon_component_template
    = {`, `special_project = {`, `ambient_object = {` and friends are repeated
    anonymous blocks, not definitions addressed by name. Porting "into the first
    one" would splice the base's block into an unrelated event. Any key that
    occurs more than once in either tree is therefore skipped; `on_*` on_action
    handlers are skipped too, since the game MERGES those across files and our
    handler is additive by design.
  * TEMPLATE-EMITTED KEYS. We express whole definitions through
    `inline_script = { script = ...  ALLOW = ... }`; the boilerplate emits
    `allow`, `base_buildtime`, `building_sets`, ... several levels down. Those
    keys are resolved through tools/acot_overlap_check.py's inline-script index
    and treated as already present, exactly as classify() does.

Usage:
    python tools/acot_port_missing_keys.py            # dry run (default)
    python tools/acot_port_missing_keys.py --apply
    python tools/acot_port_missing_keys.py --keys on_queued on_unqueued --apply
    python tools/acot_port_missing_keys.py --defs acot_phanon_army --apply
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import acot_overlap_check as T  # noqa: E402

# The fork drops these ON PURPOSE (skills/acot-base-rebaseline.md): the `always`
# gate that unlocks base-locked techs, and hidden_trigger / custom_tooltip,
# which the base uses to reword failure texts we reword differently.
SKIP_KEYS = {"always", "hidden_trigger", "custom_tooltip"}

# Definitions whose delta against the base is a DELIBERATE FORK, not a lag:
# pasting the base's newer keys in would change THIS mod's behaviour.
#   is_aot_activated                    we answer `always = yes`; the base answers
#                                       with `has_global_flag = has_aot_mod`, a flag
#                                       we set ourselves in events/aot_start_up_events.txt.
#   create_fallen_empire_starting_navy  we raise our own fleets through
#                                       create_fallen_empire_fleet instead of the
#                                       base's create_fallen_empire_starting_battle_fleet.
# Name a fork explicitly with --defs to review it anyway; --skip-defs adds more.
FORK_DEFS = {"is_aot_activated", "create_fallen_empire_starting_navy"}


SUBKEY = re.compile(r"^(\s+)([A-Za-z_][\w]*)\s*=(.*)$")


def sub_block(lines, i):
    """(end_exclusive) of the entry that starts at line i."""
    m = SUBKEY.match(lines[i])
    if "{" in m.group(3):
        depth, j = 0, i
        while j < len(lines):
            depth += lines[j].count("{") - lines[j].count("}")
            if depth <= 0:
                break
            j += 1
        return j + 1
    return i + 1


def own_key_indent(lines):
    """Indentation of the definition's OWN key level (shallowest sub key)."""
    ind = [len(SUBKEY.match(l).group(1)) for l in lines if SUBKEY.match(l)]
    return min(ind) if ind else None


def index_tree(root, subs=None):
    """(definition blocks, occurrence counts) for `root`, in ONE pass.

    A name that occurs more than once is a LIST-STYLE anonymous block (events,
    component templates, special projects, ambient objects...), not a definition
    addressed by name, and must never be merged into. `subs` limits the walk:
    for the base GAME data only `common/` holds overridable definitions, and
    walking the whole game tree is slow.
    """
    blocks, counts = {}, {}
    for base in ([os.path.join(root, s) for s in subs] if subs else [root]):
        for dirpath, _, files in os.walk(base):
            if os.path.join("common", "inline_scripts") in dirpath:
                continue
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
                    m = T.KEYLINE.match(L[i])
                    if m:
                        rest = m.group(2).lstrip()
                        if rest.startswith("{") or (
                            i + 1 < n and L[i + 1].lstrip().startswith("{")):
                            d, j, started = 0, i, False
                            while j < n:
                                d += L[j].count("{") - L[j].count("}")
                                if L[j].count("{"):
                                    started = True
                                if started and d <= 0:
                                    break
                                j += 1
                            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
                            blocks.setdefault(m.group(1), (rel, L[i:j + 1]))
                            i = j
                    i += 1
    return blocks, counts


def missing_subkeys(our_lines, base_lines, extra_keys=frozenset()):
    """Yield (key, block_lines, base_indent) for keys the base has and we lack.

    `extra_keys` are the definition-level keys our block supplies transitively
    through its inline_script chain; they count as present.
    """
    our_keys = {SUBKEY.match(l).group(2) for l in our_lines if SUBKEY.match(l)}
    our_keys |= set(extra_keys)
    top = own_key_indent(base_lines)
    if top is None:
        return
    seen = set()
    for i, l in enumerate(base_lines):
        m = SUBKEY.match(l)
        if not m or len(m.group(1)) != top:
            continue
        key = m.group(2)
        if key in our_keys or key in seen or key in SKIP_KEYS:
            continue
        end = sub_block(base_lines, i)
        seen.add(key)
        yield key, base_lines[i:end], top


def reindent(block, base_indent):
    """Base indents with tabs (1 tab == 1 level); we use 4 spaces."""
    out = []
    for l in block:
        body = l.rstrip()
        if not body.strip():
            out.append("")
            continue
        lead = body[:len(body) - len(body.lstrip())]
        level = lead.count("\t") if "\t" in lead else len(lead) // 4
        out.append(" " * (4 * (level - base_indent + 1)) + body.strip())
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ours", default="acquistion_of_technology")
    ap.add_argument("--acot", default=None)
    ap.add_argument("--steam-root", default="D:/SteamLibrary/steamapps")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--vanilla", action="store_true",
                    help="diff against the base game data instead of the base mod")
    ap.add_argument("--game", default="D:/SteamLibrary/steamapps/common/Stellaris",
                    help="base game data root, used with --vanilla")
    ap.add_argument("--keys", nargs="*", default=None,
                    help="only these missing keys (default: all non-SKIP keys)")
    ap.add_argument("--defs", nargs="*", default=None,
                    help="only these definitions (default: all definitions with gaps)")
    ap.add_argument("--skip-defs", nargs="*", default=None,
                    help="never touch these definitions (deliberate fork deltas "
                         "that need a hand merge instead of a paste)")
    ap.add_argument("--show-blocks", action="store_true",
                    help="print the exact lines that would be inserted, for review")
    args = ap.parse_args(argv)

    ours_root = os.path.abspath(args.ours)
    if args.vanilla:
        base_root, base_subs = os.path.abspath(args.game), ["common"]
    else:
        base_root = args.acot or T.find_acot(os.path.abspath(args.steam_root))
        base_subs = None
    if not base_root or not os.path.isdir(base_root):
        sys.exit("base not found; pass --acot <path> (mod) or --game <path> (--vanilla)")

    O, oc = index_tree(ours_root)
    A, ac = index_tree(base_root, base_subs)
    sidx, pidx, nidx = T.inline_script_index(ours_root)

    plans = {}  # our file -> [(def name, [(key, block, indent), ...])]
    skipped = []
    forked = []
    for name in sorted(set(O) & set(A)):
        if args.defs and name not in args.defs:
            continue
        if args.skip_defs and name in args.skip_defs:
            continue                     # deliberate fork delta, merge by hand
        if name in FORK_DEFS and not (args.defs and name in args.defs):
            forked.append(name)         # deliberate fork delta, merge by hand
            continue
        if T.NON_DEFINITION.match(name):
            skipped.append(name)          # block TYPE / DSL keyword, not a definition
            continue
        if oc.get(name, 0) != 1 or ac.get(name, 0) != 1:
            skipped.append(name)          # LIST-STYLE anonymous block: never merge into
            continue
        if name.startswith("on_"):
            skipped.append(name)          # on_action handlers are merged by the game
            continue
        extra = T.resolve_script_keys(O[name][1], sidx, pidx, nidx)
        miss = [x for x in missing_subkeys(O[name][1], A[name][1], extra)
                if not args.keys or x[0] in args.keys]
        if miss:
            plans.setdefault(O[name][0], []).append((name, miss))

    touched = sum(len(v) for v in plans.values())
    print("definitions to touch: %d   files: %d" % (touched, len(plans)))
    print("skipped as LIST-STYLE / on_action: %d names" % len(skipped))
    if forked:
        print("held back as deliberate forks (%d): %s"
              % (len(forked), ", ".join(forked)))
    for rel, entries in sorted(plans.items()):
        p = os.path.join(ours_root, rel)
        raw = open(p, encoding="utf-8", newline="").read()
        nl = "\r\n" if "\r\n" in raw else "\n"
        lines = raw.split(nl)
        for name, miss in sorted(entries, key=lambda e: -1):  # stable order
            start = None
            for i, l in enumerate(lines):
                m = T.KEYLINE.match(l)
                if m and m.group(1) == name:
                    start = i
                    break
            if start is None:
                print("  !! %s: not found in %s" % (name, rel))
                continue
            depth, j = 0, start
            while j < len(lines):
                depth += lines[j].count("{") - lines[j].count("}")
                if depth <= 0:
                    break
                j += 1
            add = [""]
            for key, blk, ind in miss:
                add.extend(reindent(blk, ind))
            if args.apply:
                lines[j:j] = add
                print("  + %-44s <- %s" % (name, ", ".join(k for k, _, _ in miss)))
            else:
                print("  ? %-44s <- %-52s (%d lines)"
                      % (name, ", ".join(k for k, _, _ in miss)[:52], len(add)))
                if args.show_blocks:
                    for key, blk, ind in miss:
                        print("      [%s]  in %s" % (key, rel))
                        for b in reindent(blk, ind):
                            print("      |%s" % b)
        if args.apply:
            open(p, "w", encoding="utf-8", newline="").write(nl.join(lines))
            print("  written: %s" % rel)
    if not args.apply:
        print("\nDRY RUN: nothing written. Re-run with --apply to port these keys.")


if __name__ == "__main__":
    main()

