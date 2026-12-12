"""Audit the ACoT fork for stale *ethic tier* usage after the 4.5/4.6 ethics rework.

Background
----------
Stellaris 4.5 reworked pop groups (pops are no longer split by ethic) and 4.6
introduced the *Absolute* ethic tier above Fanatic, plus
``is_fanatic_<ethic>`` (= Fanatic **or** Absolute) and
``has_faction_with_ethic``. Vanilla's own DBs were updated accordingly, most
visibly the technology ethic ladders, which now step
regular -> fanatic -> absolute.

Fork code that predates this still assumes a two-tier world:
  * ``has_ethic = ethic_fanatic_X`` gates that Absolute polities slip through.
  * weight ladders with only regular/fanatic steps miss the absolute step.

This script enumerates every such site in the fork and shows the vanilla
counterpart for the same DB entry, so fixes can be verified rather than guessed.

Usage: python tools/ethics_tier_audit.py [--json]
"""

import json
import os
import re
import sys
from collections import defaultdict

BASE = r"D:\SteamLibrary\steamapps\common\Stellaris"
FORK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "acquistion_of_technology")

ETHICS = ["militarist", "pacifist", "spiritualist", "materialist",
          "authoritarian", "egalitarian", "xenophobe", "xenophile"]

TIER_RE = re.compile(r"ethic_(absolute|fanatic)_([a-z]+)")
TRIGGER_RE = re.compile(r"\b(is_fanatic_[a-z]+|has_faction_with_ethic|pop_has_ethic|"
                        r"pop_group_has_ethic)\b")
KEY_RE = re.compile(r'^\s{4}(\w+)\s*=\s*\{?\s*$')

# A `has_ethic = ethic_<x>` site, an opening `foo = {` block, and the blocks
# whose steps are weighting rather than gating.  `ethic_gestalt_consciousness`
# is skipped by the tier-blind rule below: it is the gestalt placeholder and
# has only one tier, so has_ethic and is_gestalt are interchangeable for it.
SITE_RE = re.compile(r"has_ethic\s*=\s*\"?ethic_([a-z_0-9]+)\"?")
OPEN_RE = re.compile(r"([a-z_][a-z_0-9]*)\s*=\s*\{")
WEIGHT_BLOCKS = ("weight_modifier", "ai_weight", "scripted_modifier_mult",
                 "scripted_wanderer_ai_modifier")


def structural_lines(lines):
    """Numbered lines with comments and quoted strings stripped, so that
    brace counting cannot drift on a file whose literals contain braces."""
    out = []
    for i, ln in enumerate(lines, 1):
        c = re.sub(r'"(?:[^"\\]|\\.)*"', '""', ln)
        c = re.sub(r"^\s*#.*$", "", c)
        if c.strip():
            out.append((i, ln, c))
    return out


def ethic_gate_sites(root):
    """Two ethic-ladder defects that tier counts alone cannot see.

    tier_blind   a `has_ethic = ethic_<regular>` check that is NOT one step of
                 a weight ladder. As a gate it matches only the regular tier,
                 so Fanatic and Absolute polities fall through - vanilla 4.6
                 writes `is_<ethic> = yes` (regular OR fanatic OR absolute)
                 at those ~4400 sites instead.
    dup_steps    two `modifier = {}` steps inside one weight block carrying the
                 identical ethic condition: they multiply instead of escalating,
                 inflating that ethic's weight. Vanilla never repeats an ethic.
    """
    tier_blind = []
    dup_steps = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".scratch", "__pycache__")]
        for fn in files:
            if not fn.endswith(".txt"):
                continue
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root)
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                lines = fh.read().split("\n")

            stack, depth = [], 0
            for i, ln, c in structural_lines(lines):
                hits = [(m.start(), m.group(1)) for m in SITE_RE.finditer(c)]
                for om in OPEN_RE.finditer(c):
                    stack.append((om.group(1), depth))
                    depth += 1
                for _, ethic in hits:
                    path = [k for k, _ in stack]
                    if ethic == "gestalt_consciousness":
                        continue
                    if not any(ethic.startswith(e) for e in ETHICS):
                        continue
                    if not ethic.startswith(("fanatic_", "absolute_")):
                        if not any(k in WEIGHT_BLOCKS for k in path):
                            tier_blind.append((rel, i, ln.strip(),
                                               "/".join(path[-3:])))
                depth -= c.count("}")
                while stack and depth <= stack[-1][1]:
                    stack.pop()

            i = 0
            while i < len(lines):
                if not re.match(r"^\s*(%s)\s*=\s*\{" % "|".join(WEIGHT_BLOCKS),
                                lines[i]):
                    i += 1
                    continue
                depth = lines[i].count("{") - lines[i].count("}")
                body, j = [], i + 1
                while j < len(lines) and depth > 0:
                    depth += lines[j].count("{") - lines[j].count("}")
                    body.append((j + 1, lines[j]))
                    j += 1
                seen = {}
                for ln_no, t in body:
                    sm = SITE_RE.search(t)
                    if not sm:
                        continue
                    key = sm.group(1)
                    if key in seen:
                        dup_steps.append((rel, ln_no, t.strip(), seen[key]))
                    else:
                        seen[key] = ln_no
                i = j
    return tier_blind, dup_steps


def db_dirs(root):
    out = []
    for name in sorted(os.listdir(root)):
        full = os.path.join(root, name)
        if os.path.isdir(full):
            out.append((name, full))
    return out


def entries(path):
    """Yield (entry_name, start_line, text) for a top-level DB block."""
    if not os.path.isfile(path):
        return
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().split("\n")
    name = None
    start = None
    for i, line in enumerate(lines):
        m = KEY_RE.match(line)
        if m:
            if name is not None:
                yield name, start, "\n".join(lines[start - 1:i - 1])
            name, start = m.group(1), i + 1
    if name is not None:
        yield name, start, "\n".join(lines[start - 1:])


def scan_side(root):
    """Collect per-file tier/trigger sites, plus ladder orphans.

    An orphan is a `has_ethic = ethic_fanatic_<ethic>` step whose block ladder
    never steps to `ethic_absolute_<ethic>` within the following lines: that is
    the exact shape vanilla 4.6 stopped shipping.
    """
    sites = []
    orphans = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".scratch", "__pycache__")]
        for fn in files:
            if not fn.endswith(".txt"):
                continue
            p = os.path.join(dirpath, fn)
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                lines = fh.read().split("\n")
            rel = os.path.relpath(p, root)
            for i, line in enumerate(lines, 1):
                if line.lstrip().startswith(("//", "#")):
                    continue
                if TIER_RE.search(line) or TRIGGER_RE.search(line):
                    sites.append((rel, i, line.strip()))
                m = re.search(r"has_ethic = ethic_fanatic_([a-z]+)", line)
                if m:
                    eth = m.group(1)
                    window = " ".join(lines[i - 1:i + 4])
                    if "ethic_absolute_" + eth not in window:
                        orphans.append((rel, i, line.strip()))
    return sites, orphans


def main(as_json):
    van, van_orphans = scan_side(BASE)
    fork, fork_orphans = scan_side(FORK)
    van_gates, van_dups = ethic_gate_sites(os.path.join(BASE, "common"))
    fork_gates, fork_dups = ethic_gate_sites(FORK)

    # Vanilla reference: how does vanilla treat each ethic's tiers?
    van_tiers = defaultdict(lambda: defaultdict(int))
    for _, _, line in van:
        for tier, eth in TIER_RE.findall(line):
            van_tiers[eth][tier] += 1
    van_triggers = defaultdict(int)
    for _, _, line in van:
        for t in TRIGGER_RE.findall(line):
            van_triggers[t] += 1

    fork_tiers = defaultdict(lambda: defaultdict(int))
    for _, _, line in fork:
        for tier, eth in TIER_RE.findall(line):
            fork_tiers[eth][tier] += 1
    fork_triggers = defaultdict(int)
    for _, _, line in fork:
        for t in TRIGGER_RE.findall(line):
            fork_triggers[t] += 1

    report = {
        "vanilla_tier_counts": {e: dict(v) for e, v in sorted(van_tiers.items())},
        "fork_tier_counts": {e: dict(v) for e, v in sorted(fork_tiers.items())},
        "vanilla_triggers": dict(sorted(van_triggers.items())),
        "fork_triggers": dict(sorted(fork_triggers.items())),
        "fork_fanatic_only_sites": [s for s in fork
                                    if re.search(r"ethic_fanatic_", s[2])
                                    and not re.search(r"ethic_absolute_", s[2])],
        "fork_absolute_sites": [s for s in fork if "ethic_absolute_" in s[2]],
        "fork_removed_apis": [s for s in fork
                              if re.search(r"\bpop_has_ethic\b|\bpop_group_has_ethic\b", s[2])],
        "fork_ladder_orphans": fork_orphans,
        "vanilla_ladder_orphans": van_orphans,
        "fork_tier_blind_gates": fork_gates,
        "fork_duplicate_steps": fork_dups,
        "vanilla_tier_blind_gates": len(van_gates),
        "vanilla_duplicate_steps": len(van_dups),
    }

    if as_json:
        print(json.dumps(report, indent=1))
        return 1 if (fork_orphans or report["fork_removed_apis"]
                     or fork_gates or fork_dups) else 0

    print("VANILLA 4.6 ethic tier counts (ethic -> tier: hits)")
    for e in ETHICS:
        v = van_tiers[e]
        print(f"  {e:<14} regular-n/a  fanatic={v.get('fanatic',0):>5}  "
              f"absolute={v.get('absolute',0):>5}")
    print("\nVANILLA ethic triggers:", dict(sorted(van_triggers.items())))
    print("FORK    ethic triggers:", dict(sorted(fork_triggers.items())))
    print(f"\nFORK tier counts:")
    for e in ETHICS:
        v = fork_tiers[e]
        print(f"  {e:<14} fanatic={v.get('fanatic',0):>5}  absolute={v.get('absolute',0):>5}")

    n_fan = len(report["fork_fanatic_only_sites"])
    n_abs = len(report["fork_absolute_sites"])
    n_rm = len(report["fork_removed_apis"])
    n_orphan = len(fork_orphans)

    print("\nFORK sites that mention fanatic but never absolute (%d lines):" % n_fan)
    for path, ln, line in report["fork_fanatic_only_sites"]:
        print("  %s:%d: %s" % (path, ln, line))

    print("\nFORK absolute sites (%d):" % n_abs)
    for path, ln, line in report["fork_absolute_sites"]:
        print("  %s:%d: %s" % (path, ln, line))

    print("\nFORK removed-4.5-API sites (%d):" % n_rm)
    for path, ln, line in report["fork_removed_apis"]:
        print("  %s:%d: %s" % (path, ln, line))

    print("\nFORK ladder orphans: fanatic step with no absolute step (%d):" % n_orphan)
    for path, ln, line in fork_orphans:
        print("  %s:%d: %s" % (path, ln, line))

    print("\nVanilla baseline orphans: %d  (vanilla is the reference shape)" % len(van_orphans))

    print("\nFORK tier-blind ethic gates - regular tier used as a gate, "
          "use is_<ethic> = yes (%d):" % len(fork_gates))
    for path, ln, line, block in fork_gates:
        print("  %s:%d: [%s] %s" % (path, ln, block, line))

    print("\nFORK duplicated ethic steps inside one weight block (%d):" % len(fork_dups))
    for path, ln, line, first in fork_dups:
        print("  %s:%d: repeats line %d -> %s" % (path, ln, first, line))

    print("Vanilla baseline: tier-blind gates %d, duplicated steps %d"
          % (len(van_gates), len(van_dups)))
    return 1 if (n_orphan or n_rm or fork_gates or fork_dups) else 0


if __name__ == "__main__":
    sys.exit(main("--json" in sys.argv))
