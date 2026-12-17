# Skill: Syntax & structure map — fork vs base ACoT vs vanilla Stellaris

## When to use
Whenever you need to **read, write or review** script in this repo and are not sure
which syntax, folder, file name or field schema applies. It answers three recurring
questions:

1. *Where does this kind of definition live, and which file may I touch?*
2. *What grammar does the parser accept here (variables, maths, inline scripts, params)?*
3. *Is the field I want real, or am I inventing it?* → go to the vanilla README (below).

Section map (jump straight to what you need):
`Folder taxonomy` · `File-name prefixes` · `Vanilla README index` ·
`Token grammar` + `Where the "definition" line is, per file type` ·
`Expression layer (@define / @[ maths ] / $PARAM$)` · `Inline scripts` ·
`Localisation grammar (§, £, $, BOM)` · `Interface / sound / flags grammar` ·
`Definition-level field card` · `Measured structural facts` · `Validation loop`.

Companion skill: **`skills/acot-base-rebaseline.md`** (fork-vs-base *diff* workflow).
This skill is the *authoring/reading* half; that one is the *comparison* half.
Third companion: **`skills/acot-shader-dsl.md`** — the `gfx/FX` half. `.shader` /
`.fxh` are **not** `.txt` DSL: bodies are wrapped in `[[ ]]`, blocks open without `=`,
there is a second preprocessor (`@ifdef`), `#SName` markers splice C++ structs into
`ConstantBuffer`s, and assets bind to shaders via `shader = "EffectName"` in a `.gfx`.

Fourth companion: **`skills/acot-ship-size-balance.md`** — the `common/ship_sizes/` +
`common/section_templates/` half. Grammar stays this skill's job; the *invariants* (HP
semantics vs `ship_hull_add` layering, the 25-slot section ceiling, `weapon_type_…` buff-key
prefixes, `prerequisites =` tech names, `target_weights` registration parity) live there.

## The three trees (verified on this machine)

| Tree | Root | Identity | Notes |
|---|---|---|---|
| Fork (this repo) | `D:/Github/Acquistion-of-Technology/acquistion_of_technology` | `descriptor.mod`: `name = "Acquisition of Technology"`, `remote_file_id = "2178603631"`, `version = "7.2.11.0"`, `supported_version = "v4.6.*"`, **`dependencies = { "Ancient Cache of Technologies" }`** | folder spelled `acquistion_of_technology` (repo's "Acquistion" typo) — always |
| Base mod | `D:/SteamLibrary/steamapps/workshop/content/281990/1419304439` | `name = "Ancient Cache of Technologies"`, `remote_file_id = "1419304439"`, `version = "4.*"` | identified by **id/name**, never by folder or file name |
| Vanilla game data | `D:/SteamLibrary/steamapps/common/Stellaris` | no `descriptor.mod`; `checksum_manifest.txt` covers `common` (`.txt/.shader/.csv`), `events` (`.txt`), `map` (`.shader/.txt`) | treat as a **third base**: `tools/acot_port_missing_keys.py --vanilla` already does this |

Why vanilla matters structurally: the game ships its own content in the **same
schema as a mod** (`common/`, `events/`, `localisation/`, `interface/`, `gfx/`,
`flags/`, `sound/`). So a fork file may override a *vanilla* definition the same
way it overrides a base-mod one. Vanilla additionally ships the only **schema
documentation** (see §Vanilla README index) — the base mod and the fork do not.

### Precedence: what actually wins
- Same definition **name/ID** defined in several loaded trees → the **later-loaded
  file replaces** the earlier one.
- **Mod-to-mod order is set by `descriptor.mod` `dependencies = { ... }`**, not by
  the file name. The fork declares the base as a dependency, so the fork always
  loads after the base and its overrides win. Do **not** assume `!!_` alone beats
  a definition in a mod that is not a declared dependency.
- `on_actions` handlers are **merged across files** (multiple `on_building_complete
  = { ... }` blocks all fire). Do not treat them as "override targets" — see
  `tools/acot_port_missing_keys.py` SKIP list for the same conclusion.
- Verify precedence by *reading both definitions* (grep the definition name across
  the three trees) rather than trusting a prefix; recipes are at the end of this file.

## Folder taxonomy (one DB folder per definition type)
`common/<db_folder>/<file>.txt`, and **the folder name == the kind of definition**
it holds. Measured on this machine (15.12.2026): vanilla has **169** such folders,
the fork uses **46** of them, and **every fork folder name is also a vanilla folder
name** — so adding a definition never needs a new folder. Examples that exist in both:
`buildings districts zones zone_slots pop_jobs strategic_resources economic_categories
static_modifiers technology component_templates component_sets decisions edicts …` —
the fork's full set (verified):

```
ai_budget ambient_objects armies bombardment_stances buildings button_effects colony_types
component_sets component_templates country_limits country_types decisions deposits districts
economic_categories event_chains game_rules global_ship_designs inline_scripts megastructures
message_types on_actions opinion_modifiers planet_classes pop_jobs script_values scripted_actions
scripted_loc scripted_effects scripted_modifiers scripted_triggers scripted_variables
section_templates ship_sizes situations solar_system_initializers special_projects
star_classes starbase_buildings starbase_levels static_modifiers strategic_resources
technology traits zone_slots zones
```

Rule of thumb: **to add a definition, drop it in the vanilla folder of the same name.**
To find the schema of any of them, open that vanilla folder's README (below).

Non-`common` trees (all three trees use the same layout):
- `events/*.txt` — event blocks + `namespace =` lines.
- `localisation/<lang>/<name>_l_<lang>.yml` — lang dirs in vanilla: braz_por, english,
  french, german, japanese, korean, polish, russian, simp_chinese, spanish.
  The fork adds **`localisation/replace/`** for keys whose *value* it redefines
  (e.g. `replace/z_aot_00_localisation_override_l_english.yml`).
- `interface/*.gfx` + `*.gui` — sprites and window layouts (`spriteTypes = {…}`,
  `guiTypes = {…}`); `sound/*.asset` — `category = {…}`, `sound = { name, file }`;
  `gfx/**.dds`, `flags/**`.
- Vanilla-only: `unchecked_defines/00_interface.txt` (defines referenced by docs,
  e.g. `SPECIAL_PROJECTS_AUTOMATION_PRIORITY`), `common/defines/00_defines.txt`,
  `prescripted_countries/`, `tools/`. The fork has **no** `unchecked_defines`.

## File-name prefixes = load-priority convention (measured counts)

| Tree | prefix census |
|---|---|
| Vanilla `common/**` | numeric `00_…100_` **1148**, `000_…` **21**, plain **1013**. **Zero** files start with `!` or `~`. Docs are `00_README.txt` / `99_README_*.txt` / `99_HOW_TO_*.txt` / `00_example.txt` / `000_documentation.txt` |
| Base ACoT | plain **1462**, numeric **13**, `zz…` **5** |
| Fork | plain **1533**, `z_…` **53**, `!_…` **21**, `!!_…` **14**, `zz…` **7**, `~…` **2**, numeric **1** |

Meanings as used in these trees (community convention, and consistent with the
README statement "when the real mod is present and loaded after this one, its
definition takes precedence"):

- `!!_<target>_override.txt` — "this replaces the base mod's / vanilla's block".
  Fork example: `events/!!_acot_options_events_override.txt` redefines
  `acot_mod_options.0` from the base's `events/acot_options_events.txt`.
- `~z_…` / `zz…` / `z_…` — late-loading override / addition layer.
  Fork example: `common/buildings/~z_aot_delta_buildings_override.txt`.
- `!_…` — early stub layer that other mods are expected to supersede.
  Fork example: `common/scripted_triggers/!_aot_placeholder_triggers.txt`
  (all `always = no`), `common/scripted_variables/!_aot_00_scripted_variables.txt`,
  `~~BPV_compatibility.txt`.
- Vanilla never uses priority prefixes; it sorts with numeric prefixes
  (`00_`, `07_`, `99_`, `100_`, `000_`) — so a fork file may also override
  *vanilla* by name/id without any prefix at all.

## Vanilla README index — read this BEFORE inventing fields
The vanilla game folder is the only tree with per-folder schema docs. Each is a
commented full field list, and it is **more current than any mod**:

```
common/inline_scripts/00_README.txt                      inline scripts + $PARAM$ rules
common/scripted_effects/99_advanced_documentation.txt    params, [[PARAM]] booleans, optimize_memory, inline maths
common/pop_jobs/00_README.txt + 000_pretriggers.txt      job schema, swappable_data, workforce/output math
common/pop_categories/00_README.txt                    pop category strata
common/zones/99_HOW_TO_ZONE.txt  common/zone_slots/99_HOW_TO_ZONE.txt  zone & zone-slot schema
common/buildings/00_example.txt                        building schema (potential/allow/abort/convert_to/…)
common/technology/000_documentation.txt                technology schema
common/strategic_resources/… + common/deposits/99_README_DEPOSITS.txt
common/on_actions/99_README_ON_ACTIONS.txt             on_actions, random_events, weight_multiplier, pre_triggers
common/scripted_actions/99_README_SCRIPTED_ACTIONS.txt fleet/megastructure scripted actions (new system)
common/static_modifiers/000_readme.txt                 static modifiers
common/economic_categories/99_README_ECONOMIC_CATEGORIES.txt
common/HOW_TO_MAKE_NEW_SHIPS.txt                     ship/section templates
events/000_how_to_use_variables_in_script.txt            dot-scoping, trigger:/modifier:/value:, variables everywhere
localisation/99_README_GRAMMAR.txt                     $slot$ grammar system
```

Recipe: `common/<db>/` in vanilla → open its `*README*`/`*HOW_TO*`/`00_example.txt`,
copy the field skeleton, then fill it in the fork's style.

## Token grammar (verified against vanilla docs + observed usage in all three trees)
The reader is whitespace-insensitive and brace-counted. Everything below is
accepted in `common/**`, `events/**`, `interface/**`, `sound/**`:

- `key = value` and `key = { … }`. Braces must balance; a definition's extent
  ends at its matching `}` — that is the ONLY reliable block boundary (no
  terminators, no blank-line rules).
- Comments start with `#` and run to end of line. `#` inside a quoted string is
  content. There is **no** `//`, and **no** `;` statement separator.
- Booleans are the literals `yes` / `no` (never `true`/`false`, never `1`/`0`).
- Numbers may be decimal, negative, or explicitly `+`-signed
  (`planet_jobs_sr_dark_matter_produces_mult = +5.0`), and are whitespace-tolerant
  inside maths (`@[ - 0.10 * $TIER$ ]`).
- Quotes are needed only when the value contains whitespace or is a
  multi-statement blob: `icon = "GFX_edict_type_policy"`,
  `MODIFIER = "num_tech_alternatives_add = 1 scientist_skill_levels = 2"`.
- Keys are matched **verbatim**: `upgrades`, not `upgrade_to` (see the
  rebaseline skill); `swappable_data`, `triggered_planet_modifier`, etc.

### Where the "definition" line is, per file type (this is where naive scans lie)
| File tree | Definition opener | Anchored regex |
|---|---|---|
| `common/**/*.txt` | `^name = {` at **column 0** | `^[a-z_0-9]+ = \{` |
| `common/scripted_variables/*` | `^@name = value` at column 0 | `^@` |
| `common/inline_scripts/*` | none — the whole file *is* one script fragment | n/a |
| `events/*.txt` | `^<something>_event = {` at column 0 (`country_event`, `orbital_event`, `fleet_event`, `pop_event`, `empire_event`…) | `^[a-z_]*event\s*=\s*\{` |
| `interface/*.gfx` | one `spriteTypes = {` root; children `spriteType = {` | — |
| `interface/*.gui` | one `guiTypes = {` root; children `containerWindowType`/`iconType`/`instantTextBoxType`… | — |
| `sound/*.asset` | root-ish `category = {` + repeated `sound = {` | — |
| `localisation/*/*.yml` | `^l_<lang>:` header, then `key: "value"` at column 0 | — |

**The `id =` trap (measured on this tree):** event IDs are *indented one level*
inside their block, and `id =` also appears as an **event call** inside effects.
Fork example `events/!!_aot_precursor_databank_events_override.txt` lines
1009-1012:

```
            country_event = {
                id = acot_precursor_databank.901
                days = 1
            }
```

So a `^\s*id\s*=` census reports phantom duplicates (the fork shows 14 hits for
that one ID this way, most of them calls). Count `^[a-z_]*event\s*=\s*\{`
instead: fork **149** event blocks, vanilla **10428**.

## The expression layer (`@define`, `@[ maths ]`, `$PARAM$`)
Three distinct sigils — do not mix them up:

1. **`@name = value`** — global constants, defined in
   `common/scripted_variables/*.txt` ("Add global variables here … They can be
   overridden in each normal script file"). Referenced elsewhere as `@name`.
   Vanilla also has `common/defines/00_defines.txt` + `unchecked_defines/` —
   **the fork has neither**, so any `@define` the fork relies on is its own
   scripted_variable or comes from the base mod.
   Fork ladder idiom (`common/scripted_variables/!_aot_00_scripted_variables.txt`):
   `@two_exp0 = 1`, `@two_exp1 = 2`, `@two_exp2 = 4` … a doubling table used
   later through **concatenation**: `planet_housing_add = @[ 6000 * two_exp$EXPONENT$ ]`
   → `two_exp` + param value → `@two_exp6`. Same trick in vanilla docs:
   `"$PARAM$_flag"`.
2. **`@[ <equation> ]`** — inline maths. Operators `+ - * / %`, grouping
   `( )`, absolute value `|x|`, normal precedence. Defines are referenced **without**
   the `@` inside it: `@[ 1 + tier1materialmin ]`.
   In **scripted effects / scripted triggers / scripted modifiers the bracket must be
   escaped**: `@\[ 1 + 1 ]` (see `common/scripted_effects/99_advanced_documentation.txt`).
   Fork usage: `base_buildtime = @[ 450 * $TIER$ ]`,
   `capital_tier = @[ $TIER$ + 5 ]`.
3. **`$PARAM$`** — inline-script / scripted-effect parameter substitution (below),
   **not** a shell-style variable. `$PARAM|7$` supplies a default when the caller
   omits it.

Cross-reference prefixes (works "almost everywhere a variable is used", per
`events/000_how_to_use_variables_in_script.txt`):

- `value = owner.capital_scope.my_variable` (dot scoping), `value = trigger:pop_amount`,
  `value = modifier:pop_citizen_happiness`, `value:my_script_value` (from
  `common/script_values/`), and combinations like `owner.capital_scope.trigger:pop_amount`.
- Fork usage in `common/inline_scripts/buildings/capital_buildings_boilerplate.txt`:
  `mult = owner.modifier:habitat_max_districts_add`,
  `mult = solar_system.value:num_major_celestial_objects`.
- Scoping chains concatenate: `from`, `fromfrom`, `fromfromfrom` —
  `value = fromfromfrom.owner.trigger:pop_amount`.
- `mult =` is a **repeatable-block multiplier** (`triggered_planet_modifier`
  accepts `mult =`, and `resources = { cost = { multiplier = my_var } }`).

## Inline scripts — the fork's DRY backbone (and the reason token diffs misreport)
Vanilla doc: `common/inline_scripts/00_README.txt`. Rules, verbatim in effect:

- **One inline script per file.** The file path under `common/inline_scripts/`
  minus the extension *is* the reference key; subfolders are just organisation.
- Two call forms:
  `inline_script = "edicts/upkeep_low"` (plain include) and
  `inline_script = { script = test_basic_policy  KEY = test_1  MODIFIER_A = evermore_science }`.
- `$KEY$` substitution may land on a **key**, a **value**, or an **icon/name string**
  (`name = "$KEY$_a"`), and params may carry whole quoted statements.
- Boolean params: `[[PARAM]` executes the block when the param is set and not `no`;
  `[[!PARAM]` when it is `no` or absent. `optimize_memory` is an optional tag for
  heavily reused scripted effects/triggers.
- **Limits:** not supported everywhere ("unexpected token" / "encountered before
  init"), and never inside a plain item list — `examples = { abc test2 test3 }` cannot
  contain an inline script. This is why the fork's overrides re-express base blocks
  as `inline_script` calls: to compare fork vs base you must strip inline-script
  bodies first (see `tools/acot_overlap_check.py` `strip_inline_scripts`).

Census on this machine: vanilla **699** inline-script files in **34** subfolders
named after the owning db (`buildings districts jobs zones technologies …`);
the fork has **167** files in **16** subfolders and goes **one level deeper**
(`buildings/civilian`, `buildings/military`, `buildings/production`,
`buildings/capital_buildings_*`, `zones/aot_habitat/part`, `zones/aot_vanilla_zones/base`,
`pop_jobs/part/robo/…`). Consequence: a fork definition's real content is often
`inline_script = { script = buildings/capital_buildings_boilerplate  TIER = 2 }`,
so **read the inline script, not just the definition**, when reviewing a tier.

### Vanilla inline-script skeletons worth reusing
- `common/inline_scripts/buildings/planet_job_resource_produces_add.txt`
  — turns `planet_<job>_<resource>_produces_add` into a parameterised
  `triggered_planet_modifier` (`$JOB`, `$RESOURCE`, `$AMOUNT`); its header comment
  documents the exact call form. The fork mirrors this with
  `pop_jobs/basic_resource_job_mandrone`, `pop_jobs/extra_upkeep_job_mandrone`,
  `pop_jobs/extra_upkeep_job_blankdrone`, `pop_jobs/trader`, each called with
  `resource / resource_plural / building_string / planet_category / icon_* / IS_TECHNICIAN`.

## Localisation grammar (all three trees agree)
File shape: UTF-8 **with BOM** (`EF BB BF` — verified present in both vanilla
`achievements_l_english.yml` and fork `aot_00_building_l_english.yml`; keep it),
first line `l_english:`, then `key: "value"` at column 0. `\n` escapes newlines
inside the string; `# …` lines are section comments.

| Sigil | Meaning | Evidence |
|---|---|---|
| `§H … §!` | colour a span (`§R §Y §G §H §C §M …`), closed by `§!` | fork `requires_building_fe_capital: "§R…§!"` |
| `£key£` | inline **game-object reference**: renders that key's label in its own UI colour | vanilla `£planet£ Available Planets in Sector: $COUNT$`, `£mod_ship_sensor_range_add£ Sensor Range:`, `£ctrl£ §GClick to queue 5 Armies simultaneously.§!`; fork `£sr_dark_matter£ $sr_dark_matter$`, `£aot_sr_runic_power£` |
| `$key$` | **localisation substitution** — the value of another key, recursively. Chaining is normal in the fork: `tech_precursor_gateway: "$acot_ancient_gateway$"`, `acot_ancient_gateway_portal_DESC: "$acot_ancient_gateway_DESC$ Additionally …"` | fork `localisation/replace/z_aot_00_localisation_override_l_english.yml` |
| `$NAME\|Y$` | format/colour flag after a pipe (escaped here) | vanilla `Click to distribute recruitment of $TYPE\|Y$ …` |
| `$KEY$` with no such key | **UI slot**, filled by the game (not a bug) | `99_README_GRAMMAR.txt` §2d: "UI text … dollar sign slots that don't refer to other localization keys" |
| `KEY:1`, `KEY:0` | numeric sub-index variants of one key | `MACRO_BUILDER_CAPACITY:1`, `ARMY_BUILDER_ENTRY:0` |
| `[This.GetName]`, `[fromfrom.System.GetName]` | property injection | `99_README_GRAMMAR.txt`, `000_how_to_use_variables_in_script.txt` (also `[This.my_variable]` prints a set variable) |
| `$1$` nested slots | grammar/name composition (`"Holy $1$"` → adj → noun) | `localisation/99_README_GRAMMAR.txt` |

Extra rules: in **scripted effects/triggers**, a loc property must be escaped —
`\\[This.GetName]` (unescaped `[…]` "will bug out", per
`common/scripted_effects/99_advanced_documentation.txt`). The fork keeps value
overrides in **`localisation/replace/`** so a grep for a *redefined* key must cover
`localisation/english/` **and** `localisation/replace/`.

## Interface / sound / flags grammar
- `interface/*.gfx`: `spriteTypes = { spriteType = { name = GFX_…  textureFile = gfx/….dds } }`.
  The fork adds e.g. `interface/aot_mega_icons.gfx` and reuses vanilla
  `gfx/interface/icons/megastructures/debug_icon.dds` as a placeholder outliner icon.
- `interface/*.gui`: `guiTypes = { containerWindowType = { name orientation origo moveable
  size = { width height } background = { … } iconType = { name  spriteType = "GFX_…"  alwaysTransparent }
  instantTextBoxType = { name font position = { x y } maxWidth maxHeight format text scrollbartype } … } }`.
  A `.gui` **references sprites by name** (`spriteType = "GFX_aot_production_core_bg"`), so
  the `GFX_` key must exist in some loaded `.gfx` — cross-file dependency, invisible to
  a per-file diff.
- `sound/*.asset`: `category = { name = "Effects"  soundeffects = { <names> } }` then
  `sound = { name = "…"  file = "weapons/phanon_bombardment1.wav"  volume = 0.5 }`
  (`file` is relative to `sound/`). Event `show_sound = event_acot_greetings` resolves
  against these names.
- `flags/**`: vanilla and the **base mod** ship `flags/` (vanilla also
  `flags/colors.txt`); the **fork has no `flags/` folder** — flag art therefore always
  comes from base/vanilla.
- Fork root folders (verified): `common events gfx interface localisation sound`
  (+ `.idea`, `.vscode`). No `data/`, `flags/`, `map/`, `tools/`, `unchecked_defines/`.

## Definition-level field card (from the vanilla docs, cross-checked in both mods)
- **Repeatable blocks** may appear *several times in one definition*:
  `triggered_planet_modifier`, `triggered_country_modifier`, `triggered_system_modifier`,
  `triggered_planet_pop_group_modifier_for_all` / `_for_species`, `triggered_desc`,
  `triggered_tags`, `triggered_buildings`, `modifier`, `weight_modifier`, `ai_weight`,
  `prereqfor_desc`, `empire_limit` / `planet_limit`.
  → A parser that stores blocks in a dict keyed by field name **silently drops
  all but the last one**; the fork is repeat-heavy (e.g.
  `common/inline_scripts/buildings/capital_buildings_boilerplate.txt` has six
  `triggered_planet_modifier` blocks in one inline script). Keep them as lists.
- **Gate verbs are db-specific — never borrow one db's verb into another:**
  zones: `potential` / `unlock` / `destroy_trigger` / `convert_to` / `on_built` /
  `on_queued` / `on_unqueued` / `show_in_tech`;
  jobs: `possible_pre_triggers` / `possible_precalc = can_fill_worker_job` / `possible` /
  `weight` / `swappable_data`;
  buildings/zones costs: `resources = { category = … cost = { trigger = {…}  <resource> = n  multiplier = my_var } upkeep = {…} }`;
  limits: `empire_limit = { base = N modifier = { … } }` ("multiply by -1 to remove limit").
- Perf idioms the vanilla docs insist on: `pre_triggers` for planet/system/starbase/leader/pop
  events (`events/000_added_pre_triggers_to_planet_events.txt`), and
  `random_events = {}` supports **no** weight modifiers — use
  `weight_multiplier = { factor = 1 modifier = { factor = X … } }` on the event
  (`common/on_actions/99_README_ON_ACTIONS.txt`).

## Measured structural facts (this machine — a Nov/Dec 2026 game build)
- Vanilla data is **fresher than either mod**: mtimes 23.11.2026 … 09.12.2026, and
  `common/pop_jobs/00_README.txt` opens with "Updated: 2026-10-20".
- **Zero matches for `acot_` under vanilla `common/**`.** ACoT identifiers exist only in
  the base mod, so a "missing `acot_*` key" is always a base-mod / load-order question,
  never a vanilla one (and vice versa: never assume a `building_*` id in vanilla is ACoT's).
- `checksum_manifest.txt` recompiles `common` (.txt/.shader/.csv), `events` (.txt),
  `map` (.shader/.txt) — hence the README rule about clearing the mod cache after edits.
- Folder sets: **fork `common/` ⊂ vanilla `common/`** — 0 fork-only db folders,
  **123** vanilla db folders the fork does not use. Adoption surface worth knowing
  before inventing a parallel system: `pop_categories`, `scripted_actions`,
  `dynamic_text`, `name_lists`, `game_concepts`, `country_focus`, `traditions`,
  `resolutions`, `policies`, `edicts`, `ethics`, `governments`, `anomalies`,
  `archaeological_site_types`, `missions`, `mutations`, `starbase_modules`, …
- Census: vanilla `common/` **169** db folders and **2182** `.txt` files (numeric-prefixed
  1148 + `000_` 21 + plain 1013), inline scripts 699 in 34 subfolders, event blocks 10428;
  fork `common/` **46** db folders (all 46 names also exist in vanilla), inline scripts 167
  in 16 subfolders, event blocks 149; base mod 1462 plain-prefixed files.

## Vanilla doc index — additions (beyond the list above; all verified present)
```
common/HOW_TO_MAKE_NEW_SHIPS.txt          common/README_TRIGGERED_MODIFIERS.txt
common/button_effects/example.txt         common/decisions/example.txt
common/dynamic_text/example.txt           common/economic_plans/00_example.txt
common/districts/00_DOCUMENTATION.txt     common/component_templates/000_documentation.txt
common/component_templates/99_README_WEAPON_COMPONENTS_STAT_DOCS.txt
common/global_ship_designs/000_documentation.txt
common/technology/000_documentation.txt   common/starbase_levels/00_documentation.txt
common/starbase_modules/00_example.txt    common/static_modifiers/000_readme.txt
common/traits/000_documentation_species_traits.txt (+ _leader_traits, _autmodding_species_traits)
common/event_chains/00_tutorial_chains.txt  common/crisis_paths/crisis_path_documentation.txt
common/council_agendas/99_README_AGENDAS.txt common/country_focus/focus_cards/99_HOW_TO_FOCUS.txt
common/anomalies/98_anomaly_categories_tutorial.txt (+ 99_README_ANOMALIES.txt)
common/astral_actions/00_astral_actions_tutorial.txt
common/{colony_types,ethics,pop_categories,governments,civics}/00_README.txt
common/{edicts,deposits,relics,pop_faction_types,resolution_*}/… README/example files
common/{federation_laws,federation_perks,federation_types,lawsuits,resolution_categories,galactic_focuses}/00_example.txt
common/{on_actions,situations,scripted_actions,first_contact,resource_converters,megastructures,…}/99_README_*.txt
events/000_fleet_action_examples.txt      events/000_added_pre_triggers_to_planet_events.txt
localisation/99_README_SAVED_LEADERS.txt  map/setup_scenarios/static_galaxy_example.txt
```
One-shot way to re-derive that index:
`Get-ChildItem <vanilla>/common -Recurse -Filter *.txt | Where-Object Name -match '(READ|HOW_TO|documentation|example|tutorial)'`

## Validation loop for anything authored in this style
1. Braces balance and every definition starts at column 0 (`events/` uses the block opener,
   not `id =`). `python -c` brace count beats eyeballing.
2. Every field name you wrote appears in that db's vanilla doc — grep the key inside the
   README; if absent, it is invented or belongs to another db/generation.
3. Cross-tree resolution check: grep the definition name across the three trees and read
   every hit (prefixes are conventions, not guarantees; `dependencies = {…}` decides order).
4. For events: verify each `id =` has a matching `namespace =` in the same file and that
   any `show_sound` / `GFX_` / `£…£` / `$…$` token resolves in `sound/`, `interface/`,
   `localisation/**` (including `localisation/replace/`).
5. Preserve CRLF **and** the `.yml` BOM; then clear the cache
   (`del "%LOCALAPPDATA%\Paradox Interactive\Stellaris\cache\*.bin"`) and read
   `.scratch/logs/error.log` for "unknown/unexpected token" lines before believing a change works.

