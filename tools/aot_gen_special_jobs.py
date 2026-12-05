"""Regenerate common/pop_jobs/aot_special_jobs.txt as merged one-job-per-role+form families.

Each family collapses its per-tier copies (ae_/phanon_/stellarite_, and aot_dm_/dm_ for delta)
into a single job `aot_<role>[<form>]` whose tier identity is the swappable_data swap layer
(part/tier_swaps) and whose tier economy is gated per colony tier (part/tier_econ or inline gated
step blocks). The retired tier keys are kept as inert swap anchors (part/swap_anchor) so third
-party references keep loading, matching common/pop_jobs/z_aot_jobs.txt.

Run from repo root:  python tools/aot_gen_special_jobs.py
Writes: acquistion_of_technology/common/pop_jobs/aot_special_jobs.txt
"""
from pathlib import Path

OUT = Path("acquistion_of_technology/common/pop_jobs/aot_special_jobs.txt")

# A family = one pop FORM (specialist/drone) of one role across tiers.
# Tiers: D=delta(aot_dm_/dm_), A=ae, P=phanon, S=stellarite(sigma).
# role_inline contract params mirror common/inline_scripts/pop_jobs/*.txt.

def hdr(title):
    return (
        "# ------------------------------------------------------------------------------------------------ #\n"
        f"#\t\t\t\t\t\t\t\t\t   {title}\t\t\t\t\t\t\t\t\t   #\n"
        "# ------------------------------------------------------------------------------------------------ #\n\n"
    )

def merged(name, category, cond, inline_call, tier_econ_call, icon, name_ae, name_pe, name_se,
           bi_def, bi_ae, bi_pe, bi_se, ic_ae, ic_pe, ic_se, extra_body=""):
    lines = [
        f"{name} = {{\n",
        "    inline_script = {\n",
        f"        script = pop_jobs/part/{category}\n",
        f"        JOB = {name}\n",
    ]
    for k, v in inline_call.items():
        lines.append(f"        {k} = {v}\n")
    lines.append("    }\n\n")
    # identity swap layer
    lines += [
        "    inline_script = {\n",
        "        script = pop_jobs/part/tier_swaps\n",
        f"        CONDITION_STRING = {cond}\n",
        f"        NAME_AE = {name_ae}\n" if name_ae else "",
    ]
    return lines

# This generator became too divergent from the hand-verified parts; fall back to hand edits.
