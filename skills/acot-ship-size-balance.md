# Skill: Ship size / section balance meta (HP semantics, slot ceilings, class yardsticks)

## When to use
Whenever you **tune, review or extend** anything under `common/ship_sizes/`,
`common/section_templates/`, or the `common/inline_scripts/ship_sections/` buff
scripts. These are the rules this repo's balance actually obeys — none of them are
in the vanilla docs, and breaking one produces effects you cannot see in the logs
(unclickable slots, silent no-op buffs, flattened tier ladders).

Companion skills: `acot-syntax-structure.md` (grammar / where definitions live),
`acot-base-rebaseline.md` (fork-vs-base diff workflow).

Rule index: **1** `max_hitpoints` is a base, not a cap · **2** 25 component slots + 25 utility
slots per section · **3** class yardsticks (Gatekeeper = Titan class) · **4** buff-key prefixes
(component-tag whitelist) · **5** ship-size registration sites (`target_weights`, role triggers)
· **6** `entity =` names must exist in the shipped mesh `.asset` · **7** a section's
`prerequisites =` must name a real technology · then *Measured buff ladders* and
*Validation loop*.

## Rule 1 — `max_hitpoints` is a BASE value, never a cap
`max_hitpoints` in a `ship_size` block is the **starting** hitpoint value. Every
`ship_hull_add` (from `ship_size.modifier`, `ship_modifier`, section templates,
component templates) is *added on top of it*; a design's real HP may far exceed
the declared value.

- **Anti-pattern:** raising `max_hitpoints` to "make a ship tougher". The buff
  layers are per-tier (section templates) while the base is per-ship-size (shared
  by all tiers), so inflating the base flattens the Warden→Omega ladder and
  overshoots the class balance by orders of magnitude.
- **Correct lever:** `ship_hull_add` / `ship_shield_add` / `ship_armor_add` and
  their `*_regen_add_static` partners, in the section templates / buff inline
  scripts.

Measured ladders (verified on this machine, 16.12.2026):

| Tree | Definition | Base HP | Notes |
|---|---|---|---|
| vanilla `common/scripted_variables/03_scripted_variables_ships.txt` | corvette 200 · destroyer 1200 · cruiser 2400 · battleship 4800 · **titan 20000** · colossus 30000 · **juggernaut 100000** | section + component adds push any design well above these |
| base ACoT `common/ship_sizes/acot_precursor_ships.txt:312` | `precursor_titan` 400000 | plus `ship_armor_add`/`ship_shield_add` = 30000, `ship_hull_regen_add_static` = 40000, then section adds 30k→360k |
| fork `common/ship_sizes/aot_gatekeeper.txt:26` | `aot_gatekeeper` 450000 | Titan-class peer parity +12.5%; sized off `precursor_titan`, **not** off a juggernaut |
| fork `common/ship_sizes/aot_juggernauts.txt:3` | `@ascended_juggernaut_hp = 250000` | its own class — never a yardstick for Titan-tier ships |
| fork `common/ship_sizes/aot_defense_platforms.txt` | `@enigmatic_fortress_platform_max_hp = 1000000`, `@megaturret_max_hp = 50000000` | fortress tier, out of scope for Titans |

## Rule 2 — per-section slot ceilings: 25 component slots **and** 25 utility slots
Inside **one** `ship_section_template` block, both counters are capped at 25,
independently:

- `component_slot = { … }` blocks: **≤ 25**
- `large_utility_slots + aux_utility_slots` (plus any `small/medium_utility_slots`
  — they clutter the same way): **≤ 25**
- 25 + 25 = **50 slots in one section is the absolute maximum**; both counters
  at their cap is legal.
- Past the cap the design editor overlaps the slot markers: they render but are
  **not clickable** — capacity that exists in script and not in the UI. In
  practice keep `aux_utility_slots ≤ 4` (aux markers collapse onto each other
  first).

Anchors at exactly the cap: `common/section_templates/precursor_juggernaut.txt`
(CORE_ALPHA / PHANON / SIGMA / OMEGA and LEFT/RIGHT_OMEGA = 25 component slots),
`phanon_megaturret.txt` (6 sections = 25), `enigmatic_fortress_platform.txt`
(9 sections = 25); vanilla `common/section_templates/juggernaut.txt` core = 11
component slots + 21 large + 4 aux = 25 utility.

Pre-existing **violations** (bugs, not precedents — never copy them):

| Count | Section | Ship size | File |
|---|---|---|---|
| 30 | `SIGMA / MASTER / OMEGA_PRECURSOR_TITAN_MID_TORPEDO_KEY` | `precursor_titan` | `common/section_templates/!!aot_precursor_titans_{2,4,5}_*_override.txt` |
| 27 | `…_SPINAL_TORPEDO_KEY` | `precursor_titan` | same files |
| 29 | `ACOT_FE_MACHINE_HYPERION_KEY` | `acot_fe_titan` | `!!aot_fe_hyperion_titan_override.txt` |
| 26 | `CORE_ASCENDED_JUGGERNAUT_SECTION` | `ascended_juggernaut` | `aot_juggernaut.txt` |
| 30 | `SIGMA_*_COLOSSUS_{XL,L,H}` (`:102`, `:189`) | vanilla designable titans/colossus (25 large + 5 aux) | `common/section_templates/!!_aot_herculean_override.txt` |

Fallen-empire sizes are `is_designable = no`, so the FE/annihilator rows are only
cosmetic; the `precursor_titan` torpedo rows and the herculean rows are
designable and are the ones worth a follow-up changelist.

Recipe (from the mod root; `.scratch/aot_gatekeeper_validate.py` is a working
example): split the file on `ship_section_template = {`, per block count
`component_slot = {` and read `large_utility_slots` / `aux_utility_slots`, then
assert `comp <= 25 and large + aux <= 25 and aux <= 4`.

## Rule 3 — class yardsticks: the Gatekeeper is Titan class; juggernauts are their own class
`common/ship_sizes/aot_gatekeeper.txt` is modelled on the titan tier:
`use_shipnames_from = titan`, `icon = acot_ship_titan_icon`,
`default_behavior = origin_defense_goliath`, and it is the only member of
`is_aot_titan` (`common/scripted_triggers/z_aot_ship_size_triggers.txt:19`).

- Benchmark it against `precursor_titan` and the `!!aot_precursor_titans_*` tier
  ladder (delta / alpha / sigma / master / omega override files), **not** against
  juggernauts, fortress platforms or annihilators.
- Never borrow juggernaut/fortress levers for it: `fleet_slot_size = 64`,
  `size_multiplier = 360`, `ship_modifier { ship_fire_rate_mult = 0.5 }`,
  multi-million base HP. `aot_juggernauts.txt` (`@ascended_juggernaut_hp = 250000`)
  and `aot_defense_platforms.txt` are separate classes and stay untouched.
- Because `max_hitpoints` is a base (Rule 1), "slightly stronger than Titans"
  is expressed with the buff / regen / hardening layers and section density:
  `aot_gatekeeper.txt` keeps `fleet_slot_size = 100` — the `precursor_titan`
  value for the same `size_multiplier = 300` — and `max_hitpoints = 450000`.

## Rule 4 — buff key validity: a wrong prefix is a silent no-op
Weapon-type buffs are generated keys
`weapon_type_<TYPE>_weapon_fire_rate_mult` / `…_weapon_damage_mult`. They resolve
only for:

- `acot_enigmatic`, `acot_runic`, `acot_stellarite` → `weapon_type_acot_<x>_weapon_*`
- `light_power` → **unprefixed** `weapon_type_light_power_weapon_*`
  (see `common/section_templates/!!aot_precursor_titans_5_omega_override.txt:17`)

`weapon_type_acot_light_power_weapon_*` does **not** exist: a buff script whose
template already contains `acot_` (`weapon_type_acot_$WEAPON_TYPE$_weapon_*`) must
be given `WEAPON_TYPE = enigmatic`, never `acot_enigmatic`; and a light-power
tier must never be routed through an `acot_`-prefixed template. Such a key
compiles, loads and does nothing — the tier's buff is silently void, which is
how an "obviously buffed" ship ends up with vanilla-tier damage soak.

The whitelist of valid `weapon_type_…` prefixes is the **component tag list** — no file
anywhere declares those keys:

- vanilla `common/component_tags/00_tags.txt` (44 tags: `weapon_type_energy`,
  `weapon_type_kinetic`, `weapon_role_anti_hull`, `s_slot`, `gunship`, …)
- base ACoT `common/component_tags/acot_tags.txt`, measured on this machine, 10 tags:
  `artillery_spinal`, `weapon_type_psionic`, `weapon_type_acot_enigmatic`,
  `weapon_type_acot_runic`, `weapon_type_acot_stellarite`, `weapon_type_acot_psionic`,
  `weapon_type_light_power`, `weapon_type_acot_dark_matter`,
  `weapon_type_acot_nanite`, `weapon_type_acot_corrosive`
- the **fork has no `common/component_tags/` folder** — it inherits both files, so a
  tag cannot be added from the fork; pick an existing one.

The invariant: the **rendered** key must equal `weapon_type_<real tag suffix>_weapon_*`.
Two template shapes exist in this tree and they therefore take **different param values**
— read the script before copying a call site:

| Buff script | Template in the script | What the callers pass |
|---|---|---|
| `ship_sections/common_precursor_{core,side}_section_modifiers` | `weapon_type_acot_$WEAPON_TYPE$_weapon_*` | bare type: `enigmatic` / `runic` / `light_power` (`enigmatic_fortress_platform.txt:13`, `:766`, `:1952`) |
| `ship_sections/common_aot_gatekeeper_{core,side}_section_modifiers` | `weapon_type_$WEAPON_TYPE$_weapon_*` | **whole tag suffix**: `acot_enigmatic` / `acot_runic` / `acot_stellarite` / `light_power` |

Minting your own buff script: prefer the **un-prefixed** template — one param then carries
the entire tag suffix, so `light_power` works without a second code path (the shared
precursor script cannot handle light power and `acot_` tiers with one param value each).

## Rule 5 — a new ship size is only real once every ship-size list registers it
The `ship_size` block and its section templates are necessary but not sufficient:

| Site | Field | What fails if missing |
|---|---|---|
| `common/ship_sizes/<size>.txt` | the definition | size unknown, nothing builds |
| `common/section_templates/<size>.txt` | `ship_size = <size>` per section | design editor shows an empty hull |
| `common/component_templates/**` | `target_weights = { <size> = 3 }` in `weapon_component_template` | that weapon is never offered on the ship |
| `common/scripted_triggers/z_aot_scripted_triggers_override.txt` | `ship_uses_acot_huge_ship_roles` | huge-ship roles (crew, docking, garrison) never apply |
| `common/scripted_triggers/z_aot_ship_size_triggers.txt` | `is_aot_titan` | excluded from Titan-class logic |
| `common/situations/aot_precursor_reimagination_project.txt` + `common/scripted_effects/aot_phanon_effects.txt` | `situation_<name>` block, `PROJECT_FLAG = project_<name>_selected`, `…_selected` cleanup | the ship's Phanon project flow never runs (**measured: these two files key on project/tech flags, NOT on `is_ship_size`** — `:101` `situation_acot_precursor_gatekeeper`, `:104` `ABORT_TECH_TRIGGER = tech_gatekeepers`, `:105` `PROJECT_FLAG = project_aot_gatekeeper_selected`, `:1150` in the effects file) |

**Check the trigger block's own aggregate predicate before adding a line.** Measured
on `z_aot_scripted_triggers_override.txt` (16.12.2026): `ship_uses_titan_reactors` (`:115`)
and `ship_uses_acot_large_ship_roles` (`:138`) each end with `is_aot_titan = yes`, so a size
already listed in `is_aot_titan` needs **no** explicit entry there;
`ship_uses_acot_huge_ship_roles` (`:191`) instead ends with `is_ascended_juggernaut = yes`,
which does not cover Titans — that is why `aot_gatekeeper` gets exactly **one** explicit
`is_ship_size = aot_gatekeeper` (`:209`, beside `sbtg_gatekeeper_warden` at `:205`).
`ship_uses_acot_precursor_hangar_standard` (`:261`) lists `precursor_titan` but no
Gatekeeper-class size — correct, do **not** "fix" it. For every `is_ship_size = <peer>` hit,
read the enclosing block head (`^[a-z_0-9]+ = {`) and its trailing predicate.

`target_weights` convention (measured): `titan / juggernaut /
precursor_assault_carrier / precursor_titan = 3`, `battleship / offspring_battleship /
precursor_battlecruiser / large_ship_fallen_empire = 2` → a new size gets **its class
peer's** weight; `1` or absent means "rarely / never offered".

Completeness recipe — require the numeric registration counts of the peer and of the new
size to be equal per file:

```
python -c "import io,glob,re
for f in glob.glob('common/**/*.txt',recursive=True):
    t=io.open(f,encoding='utf-8',errors='replace').read()
    a=len(re.findall(r'precursor_titan\s*=\s*-?\d+',t)); b=len(re.findall(r'aot_gatekeeper\s*=\s*-?\d+',t))
    if a or b: print(a,b,f)"
```

Current tree: **18 / 18** — 10 sites in `common/component_templates/!_aot_2_components_weapons_runic.txt`,
8 in `!_aot_3_components_weapons_sigma.txt`; and `is_ship_size = aot_gatekeeper` appears in
exactly the two trigger files where `is_ship_size = precursor_titan` appears.

## Rule 6 — `entity =` names must already exist in the shipped mesh `.asset`
A section's `entity = "<name>"` is a mesh reference resolved from `gfx/**/*.asset` / `*.gfx`
(not from `common/`), and there is **no override and no fallback**: an invented name renders
as an invisible / placeholder part in the design editor and the battle viewer, with **no
loader error**.

Measured for the Gatekeeper — the 7 entity names used by `common/section_templates/gatekeeper.txt`
all resolve in the base mod's `gfx/models/ships/gatekeeper/precursor_gatekeepers_entities.asset`:
`aot_gatekeeper_spinal_entity`, `alpha_aot_gatekeeper_spinal_entity`,
`phanon_aot_gatekeeper_spinal_entity`, `stellar_aot_gatekeeper_spinal_entity`,
`omega_aot_gatekeeper_spinal_entity`, `aot_gatekeeper_mid_entity`,
`aot_gatekeeper_stern_entity` — **five spinal variants but only one mid and one stern**, shared by
every tier. So adding a tier (or extra slots) must reuse a shipped entity; minting
`sigma_aot_gatekeeper_mid_entity` buys nothing. Recipe: search the name across
`gfx/**/*.asset` of base and fork — `.scratch/aot_gatekeeper_entities.py`.

Log noise to expect, and what it proves: the shipped Gatekeeper meshes have **no
`moving` / `death` states**, so a loaded game logs
`graphics/pdx_entity.cpp:2637: State 'moving' in animated entity 'aot_gatekeeper_spinal_entity'
is missing an animation!` for the spinal variants (`alpha_`, `stellar_` as well) — measured
as 140 gatekeeper lines in `.scratch/logs/error.log`. That line is **cosmetic and
good news**: it only appears once the name resolved. A *wrong* `entity =` name prints nothing
at all, which is why the recipe is a scripted lookup and not "read the log".

## Rule 7 — a section's `prerequisites =` must name a real technology
A `ship_section_template`'s `prerequisites = { <tech_id> }` gates the **whole section**, so a
tier ladder is one tech name per group of blocks. A name that is not a technology in some
loaded tree compiles, loads, and **never unlocks** — the tier becomes unbuildable and the
loader says nothing at all.

Measured Gatekeeper ladder, all five in the fork's `common/technology/z_aot_ship_tech.txt`:
`tech_gatekeepers` (`:409`, tier 6, `cost = @acot_tier6cost3`, prereq
`tech_dark_matter_power_core_dm`) → `tech_gatekeepers_alpha` (`:441`, tier 7, prereq
`tech_dark_matter_power_core_ae` **and** `tech_gatekeepers`) → `tech_gatekeepers_phanon`
(`:507`) → `tech_gatekeepers_sigma` (`:572`) → `tech_gatekeepers_omega` (`:646`). The ship
size itself carries `prerequisites = { tech_gatekeepers }`
(`common/ship_sizes/aot_gatekeeper.txt:59`), so the **Warden** sections deliberately have **no**
`prerequisites` block — the base tier is gated once, on the size. The other 16 sections are
gated: 4 each for alpha / phanon / sigma (multi-line form) and 4 for omega
(`prerequisites = { tech_gatekeepers_omega }`, one-line form) — **parse both forms**.

Recipe: collect the identifiers from both forms, then require `^<tech_id> = {` in some
`common/technology/*.txt` of fork or base. Do **not** anchor on `^name =` here as in Rule 5 —
technology definitions open with the tech id itself at column 0.

## Measured buff ladders (this tree, 16.12.2026)
`common/scripted_variables/!_aot_00_scripted_variables.txt` drives the ladder:
`@DELTA_EXPONENT = 0`, `@ALPHA_EXPONENT = 1`, `@PHANON_EXPONENT = 2`,
`@SIGMA_EXPONENT = 3`, `@THETA_EXPONENT = 4`, `@OMEGA_EXPONENT = 5`, with the table
`@two_exp0 = 1 … @two_exp10 = 1024` (the game has no `2^n`). A size with **no THETA
tier** — like the Gatekeeper's 5 tiers — therefore jumps **×4** between sigma and omega.

| Ladder | per-section add (core) | notes |
|---|---|---|
| `ship_sections/common_precursor_core_section_modifiers` | hull 10000 · shield 2000 · armor 2000 × 2^E; weapon buff `= 0.05 × 2^E` | template already prefixes `acot_`, so pass `WEAPON_TYPE = enigmatic` |
| `ship_sections/common_precursor_side_section_modifiers` | hull + regens halved, **shield/armor NOT halved**, **no weapon buffs at all** | do not copy this shape for a custom size |
| `ship_sections/common_aot_gatekeeper_core_section_modifiers` | hull 16000 · shield 3600 · armor 3600 × 2^E (regens 2000/720/360); `WEAPON_MULT` passed in | Gatekeeper-only |
| `ship_sections/common_aot_gatekeeper_side_section_modifiers` | exactly half of the core, weapon mult halved | Gatekeeper-only |
| `!!aot_precursor_titans_*_override.txt` | hardcoded: alpha 30000/6000/6000 · phanon & sigma 90000/18000/18000 · master 180000/36000/36000 · omega 360000/72000/72000 (sides half) | the Titans' ladder is **irregular**, hence a parameterised script for a new size cannot just reuse it |

Gatekeeper totals for a 1 spinal + 3 side design, `max_hitpoints = 450000` as the base
(Rule 1): warden **490 000** · alpha **530 000** · phanon **610 000** · sigma **770 000**
· omega **1 730 000**, with weapon mults 0.06 `acot_enigmatic` · 0.12 `acot_enigmatic`
· 0.24 `acot_runic` · 0.48 `acot_stellarite` · 1.2 `light_power`. The same 4-section
shape on `precursor_titan` reaches 400 000 + 900 000 = **1.30 M**, i.e. the Gatekeeper
ends the ladder ~1.3× over the Titans — the intended "Titan-class peer, slightly above"
position from Rule 3.

## Validation loop for ship-balance edits
Run `.scratch/aot_gatekeeper_final_check.py` from the mod root; it asserts in one pass:

1. CRLF-only, balanced braces and **no BOM** for `gatekeeper.txt`, both buff scripts,
   `common/ship_sizes/aot_gatekeeper.txt` and `z_aot_scripted_triggers_override.txt`; the
   expected section count, and per section
   `component_slot ≤ 25`, `large + aux ≤ 25`, `aux ≤ 4`, unique slot names, exactly one
   `ship_size = <size>` line, and buff script matching the slot
   (`spinal → core script`, `shoto/mid/stern → side script`).
2. Rule 4: every `WEAPON_TYPE` passed to a buff script exists as a `weapon_type_*`
   **component tag**, and both scripts still generate the two weapon buff keys.
3. every `EXPONENT = @X_EXPONENT` is defined and its value exists in the `two_exp`
   table (a missing `two_exp4` silently produces an empty modifier).
4. Rule 1 / Rule 3: `max_hitpoints`, `fleet_slot_size`, `size_multiplier` unchanged from
   the tuned values, and the per-tier hull totals printed for eyeballing.
5. Rule 5: registration parity vs the class peer, plus the two trigger listings.
6. Rule 6 is a **second pass**: run `.scratch/aot_gatekeeper_entities.py` — every
   `entity =` name must resolve in a shipped `gfx/**/*.asset` (fork **or** base). The
   first pass cannot detect a minted name; the second pass cannot detect a bad buff key.
7. Rule 7: every `prerequisites =` identifier in the section file **and** in the ship-size
   block names a technology defined at column 0 in some `common/technology/*.txt`, and the
   gated-section count matches the tier ladder (16 for the Gatekeeper: 4 tiers × 4 sections,
   Warden tier intentionally ungated).
8. Every inline-script key referenced by the section file — `inline_script = { script = <path> … }`
   (and the quoted `inline_script = "<path>"` form) — must exist as
   `common/inline_scripts/<path>.txt` in the fork **or** the base mod. A missing one is the
   rare case the loader **does** complain about ("unexpected token" / "encountered before init").
   Measured for the Gatekeeper: 3 keys, all resolving —
   `ship_sections/common_aot_gatekeeper_core_section_modifiers`,
   `ship_sections/common_aot_gatekeeper_side_section_modifiers` (both new, fork-only) and
   `resources/convert_to_food` (fork `common/inline_scripts/resources/`).

Then clear the mod cache and read the log — the loader **never** complains about an
unknown modifier key, so "no errors" proves only syntax:

```
del "%LOCALAPPDATA%\Paradox Interactive\Stellaris\cache\*.bin"
```

and grep `.scratch/logs/error.log` for `unknown token` / `unexpected token`.

