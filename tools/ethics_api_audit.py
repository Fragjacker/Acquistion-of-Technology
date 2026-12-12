#!/usr/bin/env python3
"""Audit the Acquistion of Technology fork for outdated Stellaris ethics APIs.

Stellaris 4.5 reworked pop ethics (pop groups are no longer split by ethic) and
removed the deprecated `pop_has_ethic` / `pop_group_has_ethic` triggers; 4.6
added `pop_ethic_attraction_add/_mult` and `has_faction_with_ethic`, replaced the
`bureaucrat_is_culture_worker` bureaucrat tag with a dedicated Culture Worker
job, and moved leader background weights off ethics/civics onto jobs.

The tool cross-checks the fork against the installed base game and the upstream
Ancient Cache of Technologies mod:

1. scripted trigger / effect / value names the fork references but nothing defines
   (i.e. API from an older game version);
2. a watchlist of ethics APIs that 4.5/4.6 added, renamed or removed;
3. ethics blocks whose scoping idiom drifted from vanilla (job scope needs
   `colony? = {}`, not a bare `any_owned_planet = {}`).

Usage:  python tools/ethics_api_audit.py [--json]
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MOD = REPO / "acquistion_of_technology"

BASE_ROOT = Path(os.environ.get("STELLARIS_ROOT", r"D:/SteamLibrary/steamapps/common/Stellaris"))
UPSTREAM_GLOB = Path(
    os.environ.get("ACOT_GLOB", r"D:/SteamLibrary/steamapps/workshop/content/281990")
)

DEF_RE = re.compile(r"^([a-z][a-z_0-9]*)\s*=\s*\{\s*$")
IDENT_RE = re.compile(r"\b([a-z][a-z_0-9]{3,})\s*=\s*(?:\{|\s*(?:yes|no|root|this|from|value:|variable:))")
SCRIPTEDISH_RE = re.compile(r"(?:^|_)(?:is|are|has|check|trigger|weight|mult|value|add)(?:_|$)")
def defined_names(root: Path, dirs: tuple[str, ...]) -> dict[str, str]:
    """Return {name: relative path} for top-level DB entries in the given dirs."""
    out: dict[str, str] = {}
    for d in dirs:
        base = root / d
        if not base.exists():
            continue
        for path in base.rglob("*.txt"):
            depth = 0
            rel = str(path.relative_to(root))
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    if depth == 0:
                        m = DEF_RE.match(stripped)
                        if m:
                            out.setdefault(m.group(1), rel)
                    depth = max(depth + stripped.count("{") - stripped.count("}"), 0)
    return out


WATCHLIST = {
    # --- removed / renamed by the 4.5 + 4.6 ethics rework ---
    "pop_has_ethic": "REMOVED in 4.5; use pop_ethic_amount / pop_ethic_percentage",
    "pop_group_has_ethic": "REMOVED in 4.5; use pop_ethic_amount / pop_ethic_percentage",
    "pop_group_transfer_ethic": "REMOVED; use pop_force_transfer_ethic / pop_change_ethic",
    "bureaucrat_is_culture_worker": "GONE in 4.6; Culture Worker is now a real job granting pop_government_ethic_attraction",
    "leader_background_job_weight": "DEPRECATED in 4.6; use leader_background_weight / _class_weight / _ethic_weight",
    "attraction_custom_title": "REMOVED in 4.5 (pop faction type param)",
    "attraction_custom_desc": "REMOVED in 4.5 (pop faction type param)",
    "POP_CURRENT_FACTION_WEIGHT": "REMOVED in 4.5 (define)",
    # --- still valid in 4.6, listed so their usage is auditable ---
    "pop_ethic_amount": "4.5 pop group trigger",
    "pop_ethic_percentage": "4.5 pop group trigger",
    "pop_force_add_ethic": "4.5 effect",
    "pop_force_remove_ethic": "4.5 effect",
    "pop_force_transfer_ethic": "4.5 effect",
    "pop_change_ethic": "4.5 effect",
    "has_any_ethic": "valid pop group trigger in 4.6",
    "pop_ethic_attraction_add": "4.6 modifier (all ethics)",
    "pop_ethic_attraction_mult": "4.6 modifier (all ethics)",
    "pop_government_ethic_attraction": "valid governing-ethic attraction modifier",
    "has_faction_with_ethic": "4.6 trigger",
    "scripted_ethics_weight_mult": "valid vanilla script value",
    "scripted_modifier_ethics_weight_mult": "valid vanilla script value",
}
DEAD = {
    "pop_has_ethic",
    "pop_group_has_ethic",
    "pop_group_transfer_ethic",
    "bureaucrat_is_culture_worker",
    "leader_background_job_weight",
    "attraction_custom_title",
    "attraction_custom_desc",
    "POP_CURRENT_FACTION_WEIGHT",
}

ATTRACT_RE = re.compile(r"pop_(?:[a-z_]+_)?ethic[a-z_]*attraction[a-z_]*|pop_government_ethic_attraction")
JOB_TAG_RE = re.compile(r"\b([a-z][a-z_0-9]*_is_[a-z0-9_]+)\s*=\s*(?:yes|no)\s*$")
SCOPE_RE = re.compile(r"\b(colony\?|any_owned_planet|all_owned_planet|every_owned_planet|"
                      r"any_realm_planet|all_ship|every_.*?ship|planet_colonies)\s*=\s*\{\s*$")
MODK_RE = re.compile(r"^\s*(triggered_(?:country|planet|starbase|colony|ship)_modifier)\s*=")


def _scope_of(lines, lineno, lookback=6):
    """Innermost scope block wrapping `lineno`, scanning backwards."""
    for i in range(lineno - 2, max(0, lineno - 2 - lookback), -1):
        m = SCOPE_RE.search(lines[i])
        if m:
            return m.group(1)
    return None


def _enclosing_modifier_kind(lines, lineno, lookahead=14):
    """Which triggered_*_modifier block this line sits in (scan back)."""
    for i in range(lineno - 2, max(0, lineno - 2 - lookahead), -1):
        m = MODK_RE.match(lines[i])
        if m:
            return m.group(1)
    return None


def tag_idioms(root, label, dirs=("inline_scripts", "pop_jobs", "scripted_triggers",
                                  "scripted_modifiers", "economic_categories")):
    """For every `<job_tag> = yes|no` reference, record the scope block wrapping
    it and the triggered modifier it sits in.

    Vanilla 4.6 scopes the ethic-flavoured job tags (`bureaucrat_is_memorialist`
    etc.) with `colony? = {}`.  A fork that wraps the same tag in
    `any_owned_planet = {}` evaluates a job-scope trigger in planet scope: the
    block can never pass, so the modifier silently stops working.
    """
    idioms: dict[str, set] = {}
    sites: dict[str, list] = {}
    for d in dirs:
        base = root
        for part in d.split("/"):
            base = base / part
        if not base.exists():
            continue
        for path in base.rglob("*.txt"):
            rel = str(path.relative_to(root))
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            for lineno, line in enumerate(lines, 1):
                if line.strip().startswith("#"):
                    continue
                m = JOB_TAG_RE.search(line)
                if not m:
                    continue
                tag = m.group(1)
                scope = _scope_of(lines, lineno)
                mod = _enclosing_modifier_kind(lines, lineno)
                idioms.setdefault(tag, set()).add((label, scope, mod))
                sites.setdefault(tag, []).append((rel, lineno, scope))
    return idioms, sites


def collect() -> dict:
    upstream = sorted(UPSTREAM_GLOB.glob("*")) if UPSTREAM_GLOB.exists() else []
    roots = [BASE_ROOT, *(p for p in upstream if (p / "descriptor.mod").exists())]
    external: dict[str, str] = {}
    for root in roots:
        if root.exists():
            for name, rel in defined_names(root, DB_DIRS).items():
                external.setdefault(name, rel)

    mod_defs = defined_names(MOD, DB_DIRS)
    refs: dict[str, list[str]] = {}
    watch: dict[str, list[str]] = {}
    drift: list[dict] = []

    for path in MOD.rglob("*.txt"):
        rel = str(path.relative_to(MOD))
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for lineno, line in enumerate(lines, 1):
            if line.strip().startswith("#"):
                continue
            for name in IDENT_RE.findall(line):
                if SCRIPTEDISH_RE.search(name):
                    refs.setdefault(name, []).append(f"{rel}:{lineno}")
            for name in WATCHLIST:
                if re.search(rf"\b{re.escape(name)}\b", line):
                    watch.setdefault(name, []).append(f"{rel}:{lineno}")
            m = ATTRACT_RE.search(line)
            if m:
                drift.append({"kind": "attraction_modifier", "file": rel, "line": lineno, "detail": m.group(0)})

    van_idioms, _ = tag_idioms(BASE_ROOT / "common", "vanilla")
    for up in roots:
        if up != BASE_ROOT and (up / "common").exists():
            sub, _ = tag_idioms(up / "common", "upstream")
            van_idioms.update(sub)
    fork_idioms, fork_sites = tag_idioms(
        MOD, "fork",
        dirs=("common/inline_scripts", "common/pop_jobs", "common/scripted_triggers",
              "common/scripted_modifiers", "common/economic_categories"),
    )

    for tag, entries in sorted(fork_idioms.items()):
        fork_scopes = {s for (_lbl, s, _mod) in entries}
        van_scopes = {s for (lbl, s, _mod) in van_idioms.get(tag, set()) if lbl == "vanilla"}
        up_scopes = {s for (lbl, s, _mod) in van_idioms.get(tag, set()) if lbl == "upstream"}
        reference = van_scopes or up_scopes
        if not reference:
            continue
        for scope in sorted(fork_scopes - reference):
            hit = next((s for s in fork_sites[tag] if s[2] == scope), None)
            if hit is None:
                continue
            drift.append({
                "kind": "job_tag_scope_drift",
                "file": hit[0],
                "line": hit[1],
                "detail": f"{tag} scoped {scope} in fork, vanilla uses {sorted(reference)}",
            })

    undefined = {
        name: hits
        for name, hits in refs.items()
        if name not in external and name not in mod_defs
    }
    return {
        "external_defs": len(external),
        "mod_defs": len(mod_defs),
        "undefined_scripted_refs": undefined,
        "watchlist_hits": watch,
        "watchlist_dead": {n: h for n, h in watch.items() if n in DEAD},
        "ethics_drift": drift,
    }


DB_DIRS = (
    "common/scripted_triggers",
    "common/scripted_effects",
    "common/script_values",
    "common/scripted_modifiers",
)


def main() -> int:
    r = collect()
    if "--json" in sys.argv:
        print(json.dumps(r, indent=1))
        return 1 if r["watchlist_dead"] else 0

    print("=== scripted-API references the fork makes but nothing defines ===")
    if not r["undefined_scripted_refs"]:
        print("  none")
    for name, hits in sorted(r["undefined_scripted_refs"].items()):
        print(f"  {name}: {', '.join(hits[:8])}")

    print("\n=== ethics watchlist ===")
    for name, hits in sorted(r["watchlist_hits"].items()):
        flag = "DEAD" if name in r["watchlist_dead"] else "ok  "
        print(f"  [{flag}] {name} -> {', '.join(hits[:5])}")

    print("\n=== ethics drift candidates ===")
    for e in r["ethics_drift"]:
        print(f"  {e['kind']:<34} {e['file']}:{e['line']} :: {e['detail']}")
    return 1 if r["watchlist_dead"] else 0


if __name__ == "__main__":
    sys.exit(main())

