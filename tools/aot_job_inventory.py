"""Inventory of pop job definitions: per job, its inline_script call params and swappable_data.
Run:  python tools/aot_job_inventory.py --file PATH [--rev HEAD]
Prints each top-level job with its EXPONENT, inline script name, and other params, plus a
tier x role x form matrix so families to collapse can be grouped.
"""
import argparse, re, subprocess
from pathlib import Path

TIER_OF_EXP = {
    "@DELTA_EXPONENT": "DELTA", "@ALPHA_EXPONENT": "AE",
    "@PHANON_EXPONENT": "PHANON", "@SIGMA_EXPONENT": "SIGMA",
    "@THETA_EXPONENT": "THETA", "@OMEGA_EXPONENT": "OMEGA",
}
RES_KEYS = [
    "unity", "trade", "physics_research", "engineering_research", "society_research",
    "influence", "consumer_goods", "energy", "minerals", "alloys", "food",
    "sr_dark_matter", "acot_sr_dark_energy", "aot_sr_runic_power", "acot_sr_stellarite",
    "nanites", "sr_zro", "sr_living_metal", "volatile_motes", "exotic_gases", "rare_crystals",
]

def load_text(args):
    if args.rev:
        f = args.file if not args.file.startswith("common") else args.file
        if not (Path(args.file).exists()):
            # git path is relative to repo root
            return subprocess.check_output(["git", "--no-pager", "show", "%s:%s" % (args.rev, args.file)]).decode("utf-8","replace")
        return subprocess.check_output(["git","--no-pager","show","%s:acquistion_of_technology/%s" % (args.rev,args.file)]).decode("utf-8","replace")
    return Path(args.file).read_text(encoding="utf-8-sig", errors="replace")

def top_level_jobs(text):
    for m in re.finditer(r"(?m)^([a-z_0-9]+) = \{\r?\n", text):
        name = m.group(1)
        start = m.end(); depth, quote, i = 1, False, start
        while i < len(text) and depth:
            c = text[i]
            if c == '"': quote = not quote
            elif not quote and c == "{": depth += 1
            elif not quote and c == "}": depth -= 1
            i += 1
        yield name, text[start:i-1]

def params(body):
    m = re.search(r"(?ms)inline_script = \{(.*?)\n\s*\}", body)
    p = {}
    if m:
        for ln in m.group(1).split("\n"):
            k, sep, v = ln.strip().partition("=")
            if sep and re.fullmatch(r"[A-Za-z_0-9]+", k.strip()):
                p[k.strip()] = v.strip()
    return p

def swappable(body):
    m = re.search(r"(?ms)swappable_data = \{(.*?)\n\s*\}\s*\}?\s*$", body)
    d = {}
    if m:
        for ln in m.group(1).split("\n"):
            k, sep, v = ln.strip().partition("=")
            if sep: d[k.strip()] = v.strip()
    return d

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="common/pop_jobs/aot_special_jobs.txt")
    ap.add_argument("--rev", default="")
    ap.parse_args()
    args = ap.parse_args()
    text = load_text(args)
    for name, body in top_level_jobs(text):
        p = params(body)
        exp = p.get("EXPONENT", "?")
        tier = TIER_OF_EXP.get(exp, "none")
        script = p.get("script", "?")
        sw = swappable(body)
        print("%-42s tier=%-6s script=%-24s icon=%-20s cond=%s" % (
            name, tier, script, sw.get("icon",""), sw.get("condition_string","")))
        if p:
            print("     params:", {k:v for k,v in p.items() if k not in ("script","EXPONENT","CATEGORY","JOB")})

if __name__ == "__main__":
    main()
