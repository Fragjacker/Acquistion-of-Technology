"""Extract per-job resource literals (produces/upkeep) so merged jobs can be compared
with the retired per-tier jobs. Run:
    python tools/aot_job_economy_extract.py [--file PATH] [--label NEW|OLD]
Parses one pop_jobs file, walks top-level job definitions, and prints every numeric
`produces`/`upkeep` assignment inside them tagged with the tier gate (delta/alpha/phanon/sigma/none)
of the enclosing trigger. Used to confirm a merged job reproduces each retired tier's values.
"""
import argparse
import re
import subprocess
from pathlib import Path

TIER_GATES = {
    "aot_tier_delta_trigger": "DELTA",
    "aot_tier_alpha_trigger": "AE",
    "aot_tier_phanon_trigger": "PHANON",
    "aot_tier_sigma_trigger": "SIGMA",
}
RES_KEYS = [
    "unity", "trade", "physics_research", "engineering_research", "society_research",
    "influence", "consumer_goods", "energy", "minerals", "alloys", "food",
    "sr_dark_matter", "acot_sr_dark_energy", "aot_sr_runic_power", "acot_sr_stellarite",
    "nanites", "sr_zro", "sr_living_metal", "volatile_motes", "exotic_gases", "rare_crystals",
]

def load_text(args):
    if args.rev:
        return subprocess.check_output(["git", "--no-pager", "show", args.rev + ":" + args.file]).decode("utf-8", "replace")
    return Path(args.file).read_text(encoding="utf-8-sig", errors="replace")

def top_level_jobs(text):
    # find lines `name = {` at column 0
    for m in re.finditer(r"(?m)^([a-z_0-9]+) = \{\r?\n", text):
        name = m.group(1)
        start = m.end()
        depth, quote, i = 1, False, start
        while i < len(text) and depth:
            c = text[i]
            if c == '"':
                quote = not quote
            elif not quote and c == "{":
                depth += 1
            elif not quote and c == "}":
                depth -= 1
            i += 1
        yield name, text[start:i - 1]

def classify_tier(block, name):
    g = [TIER_GATES[k] for k in TIER_GATES if k in block]
    if g:
        return g[0]
    # retired per-tier jobs encode the tier in the job key instead of a gate
    if name.startswith(("ae_", "aot_ae_")):
        return "AE"
    if name.startswith("phanon_"):
        return "PHANON"
    if name.startswith("stellarite_"):
        return "SIGMA"
    if name.startswith(("aot_dm_", "dm_")):
        return "DELTA"
    return "none"

def literals(body):
    out = []
    for m in re.finditer(r"(?m)^\s*([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.+?)\s*$", body):
        k, v = m.group(1), m.group(2)
        if k in RES_KEYS:
            out.append((k, v))
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="common/pop_jobs/aot_special_jobs.txt")
    ap.add_argument("--rev", default="")
    ap.add_argument("--label", default="")
    args = ap.parse_args()
    text = load_text(args)
    print("==== %s %s ====" % (args.label or args.file, args.rev or "worktree"))
    for name, body in top_level_jobs(text):
        res_pos = body.find("resources = {")
        if res_pos == -1:
            continue
        sub = body[res_pos:]
        # split into produce/upkeep sub-blocks by tier gate proximity
        lines = sub.split("\n")
        cur_tier = classify_tier(body, name)
        buf = []
        def flush():
            for k, v in literals("\n".join(buf)):
                print("%-40s %-8s %s = %s" % (name, cur_tier, k, v))
        for ln in lines:
            for gate, tier in TIER_GATES.items():
                if gate in ln:
                    flush(); buf = []; cur_tier = tier; break
            buf.append(ln)
        flush()

if __name__ == "__main__":
    main()
