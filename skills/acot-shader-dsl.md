# Skill: Clausewitz shader DSL — `.shader` / `.fxh` (HLSL with engine-only grammar)

## When to use
Whenever you touch **`gfx/FX/`** or anything that references a shader (`*.gfx`
`meshsettings = { shader = ... }`, `*.gui`). The shader layer uses **the same file-
replacement precedence as the script DSL but a completely different grammar**, and
that grammar is not standard HLSL: block openers without `=`, HLSL bodies wrapped in
`[[ ]]`, a second preprocessor (`@ifdef`), struct-binding markers (`#SName`), and
**four backend define files** that mean your code is also compiled as GLSL and PSSL.

Companion skills: **`skills/acot-syntax-structure.md`** (the `.txt` DSL half) and
**`skills/acot-base-rebaseline.md`** (fork-vs-base diff workflow).

Section map: `Files & measured facts` · `How a mod adds a shader (the ACoT recipe)` ·
`Measured binding facts` · `DSL block grammar` · `Two preprocessor layers` ·
`#S struct markers` · `Backend portability traps` · `Effect-name collisions` ·
`Debug & validation loop` (incl. the grep traps) · `Pitfalls recap`.

## Files & measured facts (this machine)

| Tree | Shader files | Notes |
|---|---|---|
| Vanilla `D:/SteamLibrary/steamapps/common/Stellaris` | `gfx/FX/` = **50 `.shader` + 23 `.fxh`**; `pdx_online_assets/gfx/FX/` = 2 `.shader`; `tweakergui_assets/gfx/FX/` = 2 `.shader` | the only place the schema can be *learned* from |
| Base ACoT `…/workshop/content/281930…/1419304439` | **exactly 2**: `gfx/FX/pdxmesh.shader` (126 801 B) + `gfx/FX/aot_shaders.fxh` (6 771 B) | vanilla `pdxmesh.shader` + appended ACoT Effects |
| Fork (this repo) | **exactly 2**: `gfx/FX/pdxmesh.shader` (132 531 B) + `gfx/FX/aot_shaders.fxh` (6 639 B) | same content as base, see §diffs |

Verified diffs (whitespace-insensitive `git diff --no-index`):
- **vanilla → base `pdxmesh.shader`: `+136 / -2`** — 1 added `Includes` entry + 16
  new `Effect` blocks appended at EOF; the file **loses its trailing newline**.
  *This is where the real ACoT shader work lives.*
- **base → fork `pdxmesh.shader`: `96 / 94`** — pure **reordering** of the same 6
  `PdxMesh{Flow,Additive}EmpireColor*` Effect blocks; no functional change.
- **base → fork `aot_shaders.fxh`: `-10 / +5`** — the include list was trimmed
  (removed `pdxmesh_astral_rift.fxh`, `pdxmesh_ship.fxh`, `standard_vertex.fxh`,
  the duplicate `shadow.fxh`, `utils.fxh`); the 4 `MainCode` bodies are identical.
- Size delta base→fork `pdxmesh.shader` (132 531 − 126 801 = **5 730 B**) equals the
  **line count**: vanilla and base are **LF**, the fork copy is **CRLF**. Cosmetic.
- `*.mesh` under `gfx/models/**` are **binary PDX assets** — never open/edit as text.
- `checksum_manifest.txt` covers `common` (`.txt/.shader/.csv`), `events` (`.txt`),
  `map` (`.shader/.txt`) — **`gfx/FX/` is not covered**, so shader edits do not
  bump the checksum. (The `common`/`map` `.shader` entries are latent: no such
  files currently ship.)

Other useful counts: vanilla `pdxmesh.shader` declares **358 `Effect` blocks**, the
fork's copy **374** (= 358 + 16 `Aot*`); `gfx/FX` has **147 `#ifdef` / 55 `#else` /
167 `#endif`** (HLSL layer, plus one commented-out pair) and **9 `@ifdef` / 9
`@endif`** with **no `@else`/`@elseif` at all** (DSL layer). Grep trap: `pdxmesh.shader`
has **zero** unindented `MainCode` — its bodies sit inside `PixelShader = { … }`, so
`^MainCode` misses them. Largest helper lib:
`standardfuncsgfx.fxh` (17.5 kB), `pdxmesh_ship.fxh` (18.3 kB), `constants.fxh` (4.4 kB).

## How a mod adds a shader — the ACoT recipe (4 steps)

Shader files have **no partial-override mechanism**: unlike the `.txt` DSL, where one
file may redefine a single named block, a `.shader`/`.fxh` in a mod **replaces the
vanilla file wholesale by path**. So you always ship a full copy of the file you touch.

1. **Ship a new `.fxh`** with your HLSL bodies, and let it pull the engine libs it needs:

```
Includes = {
	"constants.fxh"
	"pdxmesh_samplers.fxh"
	"shadow.fxh"
	"standardfuncsgfx.fxh"
	"tiled_pointlights.fxh"
	"vertex_structs.fxh"
}

MainCode PixelAotPlanetShieldDM
		ConstantBuffers = { Common, ShipConstants, Shadow }
[[
		float4 main( VS_OUTPUT_PDXMESHSTANDARD In ) : PDX_COLOR
		{
			float3 RimColor = HSVtoRGB( float3( 2.3f, 1.0f, 1.0f ) );
			...
			vColor.rgb = ApplyDissolve( PrimaryColor.rgb, ShipVars.b, vColor.rgb, RimColor, In.vUV0 );
			vColor.rgb *= vBloomFactor;
			return vColor;
		}
]]
```

2. **Copy vanilla `gfx/FX/pdxmesh.shader` into the mod's `gfx/FX/`** and add your
   include to its `Includes = {` list (base ACoT added `"aot_shaders.fxh"`, tab-indented,
   as line 15 — identical in the base and fork copies).

3. **Append the `Effect` blocks** that expose your pixel shaders (base ACoT added 16:
   `AotPlanetShield{DM,AE,Stellarite,PE}` × `{plain, Skinned, Shadow, SkinnedShadow}`).

4. **Reference the Effect from a `.gfx`**, next to the mesh:

```
objectTypes = {
	pdxmesh = {
		name = "dm_planet_shield_ambient_mesh"
		file = "gfx/models/planets/dm_planet_shield_ambient.mesh"
		scale = 1.0
		meshsettings = {
			texture_diffuse = "ship_mask_green.dds" # for dark matter shields
			shader = "AotPlanetShieldDM"
		}
	}
}
```

`shader = "Name"` **and** `shader = Name` (unquoted) both occur in vanilla `.gfx`
(e.g. `shader = PdxMeshAlphaAdditiveAnimateUVNoDissolve`) — either is accepted.

**Measured binding facts (this machine):**
- Vanilla: **348** `.gfx` under `gfx/`, **480** `Effect` blocks across its 50 `.shader` files.
- Base ACoT (71 `.gfx`/`.gui`) binds **only vanilla Effect names** — `PdxMeshShip`,
  `PdxMeshTerra`, `PdxMeshPortrait`, `PdxMeshExtraDimensionalShip`, `AlphaBlend_00`, …
  It has **zero** references to the `AotPlanetShield*` Effects its own `pdxmesh.shader`
  defines.
- The **fork** (37 `.gfx`/`.gui`, 24 of them under `gfx/`) is what binds them: **36 sites
  in 7 files** — `ascended_habitat.gfx` carries 30 of them, plus one each in
  `dm/ae/phanon/stellarite_planet_shield_ambient.gfx:9`, `phanon_pylon.gfx:25`,
  `sigma_star.gfx:25`.
- So the ACoT shield shaders are a **fork-side feature**: Effects inherited from the
  base, wiring added by the fork. Before editing a shader, answer **three** questions —
  which tree **defines** the Effect, which tree **ships** the file that defines it, and
  which tree **binds** it. Those three can be different trees.
- The fork also ships its **own** `gfx/FX/pdxmesh.shader` + `aot_shaders.fxh`, so the
  shader layer is fork-self-sufficient: the fork's copies win over the base's by load
  order, and shader work needs **no** base-mod edit.
- One `.gfx` may bind the same Effect from many `meshsettings` blocks (30 in
  `ascended_habitat.gfx`), and a binding can be disabled with a leading `#` — see
  the grep-traps note in §debug & validation loop.

## DSL block grammar — the engine-only part

A `.shader` is a **DSL document that contains HLSL**, not an HLSL file. Top-level
directives (verified in `simple.shader`, `color.shader`, `pdxmesh.shader`):

| Directive | Form | Quirk |
|---|---|---|
| `Includes = {` … `}` | one **quoted** `"file.fxh"` per line | **no commas**; **duplicates tolerated** — vanilla `pdxmesh.shader` lists `"shadow.fxh"` twice; paths are relative to `gfx/FX/` |
| `VertexStruct NAME { … };` | HLSL-ish members with `: SEMANTIC;` | the closing brace **takes a trailing `;`** |
| `ConstantBuffer( NAME, 0, 0 ) { … };` | name + **two positional numbers** | the parens are a call, not an assignment; signature undocumented — never guess-edit the numbers (seen: `(Common,0,0)`, `(VFXConstants,1,28)`, `(SecondKind,1,28)`, `(PostEffect,1,32)`); also takes `;` after `}` |
| `PixelShader = {` / `VertexShader = {` | containers of `Samplers = { … }` and `MainCode` blocks | |
| `Samplers = { NAME = { Index = 0  MagFilter = "Linear" MinFilter = "Linear" MipFilter = "Linear" AddressU = "Wrap" AddressV = "Wrap" } }` | sampler name becomes the `tex2D(NAME, uv)` handle in code | filter/address values are **quoted strings** |
| `MainCode NAME`<br>`ConstantBuffers = { A, B }`<br>`[[ …HLSL… ]]` | the **HLSL body is delimited by `[[` / `]]`**, not braces | `MainCode` has **no `=`** after the name; `ConstantBuffers` list is optional |
| `Code [[ … ]]` | bare HLSL library block (used in `utils.fxh`, `constants.fxh`) | lets helper funcs / `static const` tuning values live in `.fxh` |
| `BlendState NAME { BlendEnable = yes  SourceBlend = "SRC_ALPHA"  DestBlend = "INV_SRC_ALPHA" }` | booleans are **`yes`/`no`**, exactly like the `.txt` DSL — never `true`/`false` | enum-ish values are quoted |
| `DepthStencilState NAME { … }`, `RasterizerState NAME { … }` | same grammar | named states are referenced by string from `Effect` |
| `Effect NAME { … }` | the public entry point; **name has no `=`** | |

`Effect` members (all observed; all optional except the two shaders):

```
Effect AotPlanetShieldDMSkinned
{
	VertexShader = "VertexPdxMeshStandardSkinned"
	PixelShader  = "PixelAotPlanetShieldDM"
	BlendState   = "BlendStateAlphaBlend"
	RasterizerState  = "RasterizerStateNoCulling"
	DepthStencilState = "DepthStencilNoZWrite"
}

Effect PdxMeshFlowAlpha
{
	VertexShader = "VertexPdxMeshStandard"
	PixelShader  = "PixelPdxMeshAdditive"
	BlendState = "BlendStateAlphaBlend"
	DepthStencilState = "DepthStencilNoZWrite"
	Defines =
		{
			"ANIMATE_UV"
			"USE_FLOWMAP"
			"DISSOLVE"
			"DISSOLVE_USE_EROSION"
		}
}
```

`Defines = { "MACRO" … }` (again: one per line, no commas) is the **variant matrix**
— it is what turns the `#ifdef`s inside the HLSL body on/off, so one `MainCode`
body yields many GPU programs. Vanilla state names to reuse rather than invent:
`BlendState` (49×), `DepthStencilState` (27×), `BlendStateAdditiveBlend`,
`BlendStateAlphaBlend`, `BlendStateAlphaClear`, `DepthStencilNoZWrite`,
`DepthStencilNoZ`, `RasterizerStateNoCulling`.

## Two preprocessor layers (do not mix them up)

1. **`@ifdef` / `@endif` — the DSL layer, used *outside* `[[ ]]`.** Applies to
   `VertexStruct` bodies and other DSL regions. Vanilla's only flags:
   `PDX_MESH_UV1` (`vertex_structs.fxh:7`, `:18`, `asteroid.shader:78`),
   `ANIMATED` (`buttonstate_onlyanim/_onlydisable/buttonstate.shader`),
   `MASKING` (`buttonstate_rendertarget*.shader`, `buttonstate.shader:81`).

```
VertexStruct VS_INPUT_PDXMESHSTANDARD
{
    float3 vPosition		: POSITION;
	float2 vUV0				: TEXCOORD2;
@ifdef PDX_MESH_UV1
	float2 vUV1				: TEXCOORD3;
@endif
};
```

   There is **no `@else`/`@elseif`** anywhere in vanilla — write two `@ifdef`s
   (`X` and `!X`-style naming) if you need both branches.

2. **`#ifdef` / `#else` / `#endif` — the real HLSL preprocessor, used *inside*
   `[[ ]]`**, keyed by the referencing Effect's `Defines` and by backend defines
   (`PIXEL_SHADER`, `NO_SHADER_TEXTURE_LOD`, …). Also `#define NAME( a, b ) ( … )`
   function-like macros live here.

Comments: outside `[[ ]]` the DSL comment char is **`#`**, and it works at end of
line inside DSL regions — e.g.
`float4 vPosition : PDX_POSITION; #Position * World * ViewProj`.
Inside `[[ ]]` use HLSL `//` and `/* */`. ACoT's appended header mixes both:
`# // ####…####` (the `#` hides the line from the shader parser).

## `#SName` — struct-binding markers inside `ConstantBuffer`

Seven markers in `pdxmesh.shader` (indented, so `^#S` misses them — grep `#S[A-Z]\w+`):
`#SEntityCustomDataInstance` (39, 72, 92, 167), `#SGameShipConstants` (44),
`#SPlanetMeshUserData` (77), `#SStarMeshUserData` (97). They mark where the engine
splices a **C++ struct's fields** into the buffer layout:

```
ConstantBuffer( VFXConstants, 1, 28 )
{
	float4x4 WorldMatrix;
	float4   Erosion;

	#SEntityCustomDataInstance
float2 vUVAnimationDir;
float  vUVAnimationTime;
float  vBloomFactor;

	#SGameShipConstants
float4 PrimaryColor;
float  vEmissiveRecolorCrunch;
float  vDamage;
…
}
```

Treat these as **load-bearing**: fields after a marker must keep the layout the
engine expects. Adding your own fields is safest in a *new* `ConstantBuffer` in your
own `.fxh`, or at the very end of an existing one.

## Backend portability traps — your HLSL is also compiled as GLSL and PSSL

`gfx/FX/` ships **four backend selector files**; the engine picks one when compiling
every shader, so the HLSL you write must survive all three targets:

| File | Selects | Notable mappings |
|---|---|---|
| `defines_hlsl.fxh` | `#define PDX_DIRECTX_9` | `PDX_POSITION → POSITION`, `PDX_COLOR → COLOR`, `Create3x3 → float3x3`, `GetMatrixData(M,r,c) → M[r][c]`, `FIX_FLIPPED_UV(X) → (X)`, `mod(X,Y) → (X % Y)` |
| `defines_hlsl_dx11.fxh` | `#define PDX_DIRECTX_11` | `PDX_POSITION → SV_POSITION`, `PDX_COLOR → SV_TARGET` |
| `defines_pssl.fxh` | `#define PDX_ORBIS` | `PDX_POSITION → S_POSITION`, `PDX_COLOR → S_TARGET_OUTPUT`, `mod → fmod`, `sampler2D` becomes a **struct** + `CreateSampler2D()` |
| `defines_glsl.fxh` | OpenGL path | `float4 → vec4`, `float4x4 → mat4`, `tex2D → texture2D`, `lerp → mix`, `frac → fract`, `trunc → floor`, `#define static` (so `static const` compiles), `clip(X) → if (X < 0) { discard; }`, `saturate()`/`mul()`/`sincos()` emulated as overloads, `ddx/ddy → dFdx/dFdy`, `uintIfSupported → int` |

Rules that fall out of this:
- **Use the wrapper names, never backend-native ones:** semantics `PDX_POSITION` /
  `PDX_COLOR` (not `POSITION` / `SV_POSITION`); matrix access via
  `GetMatrixData(M, r, c)` — GLSL **swaps** it to `M[c][r]`; UVs through
  `FIX_FLIPPED_UV(uv)` (GLSL negates it); matrices built with `Create3x3(...)` /
  `CastTo3x3(M)`; `mod(a, b)` instead of `%`; `vec3(0.5f)` for scalar splats;
  `tex2Dlod0(s, uv)` for base-level samples; `uintIfSupported` instead of `uint`.
- HLSL-idiomatic calls (`lerp`, `frac`, `saturate`, `mul`, `clip`) are safe — the
  GLSL file maps/emulates them. Hand-writing GLSL names breaks the other backends.
- `defines_glsl.fxh` opens with an explicit warning: **OpenGL misbehaves when a
  `#define`d type alias has a capitalised name** — keep new aliases lowercase.
- Feature-gate with the engine's own defines (`PIXEL_SHADER`,
  `NO_SHADER_TEXTURE_LOD`) instead of assuming availability.

Helper surface reachable from any lib you include: `utils.fxh`
(`GreyOutDot`, `GreyOutDotPow2`, `GreyOutDotLerp`, `GreyOutLuminosity` — the last
reads `GREY_OUT_VECTOR`), `constants.fxh` (`static const float` tuning block:
`SUN_DIFFUSE`, `LUMINANCE_VECTOR`, `SPECULAR_*`, `WATER_*`, `COMBAT_*`, `ROAD_*`),
`standardfuncsgfx.fxh`, `shadow.fxh`, `tiled_pointlights.fxh`, `pdxmesh_samplers.fxh`
(sampler names usable as `tex2D(NAME, uv)`: `DiffuseMap`, `NormalMap`,
`EnvironmentMap`, …), `vertex_structs.fxh`. ACoT's own bodies call `HSVtoRGB`,
`ApplyDissolve`, `UnpackRRxGNormal`, `Create3x3`, `texCUBElod` and read the ambient
globals `vCamPos`, `vCamLookAtDir`, `vBloomFactor`, `HdrRange_Time_ClipHeight`,
`vUVAnimationTime`, `vUVAnimationDir`, `ShipVars.b`, `PrimaryColor`, plus the
`VS_OUTPUT_PDXMESHSTANDARD` fields `vNormal`, `vTangent`, `vBitangent`, `vUV0`,
`vUV1`, `vPos`, `vSphere`, `vObjectNormal`. **Grep the definition before relying on
a signature** — `standardfuncsgfx.fxh` (17.5 kB) alone defines ~10 top-level
functions and more exist in the other libs.

## Effect / MainCode names are **not namespaced**

`Up`, `Down`, `Disable`, `Over`, `TextUp`, `TextDown`, `TextDisable`, `TextOver` are
each defined by **six different vanilla files** (`buttonstate.shader`,
`buttonstate_onlyanim.shader`, `buttonstate_onlydisable.shader`,
`buttonstate_rendertarget.shader`, `buttonstate_rendertarget_hologram.shader`,
`flag_sprite.shader`).
Consequences:

- Shader definitions resolve by the **same load-order precedence as the `.txt` DSL**,
  so a mod *can* override an engine `Effect` by shipping a later-loaded file that
  defines the same name. Powerful, but a silent breakage vector: **grep every new
  `Effect` / `MainCode` / `BlendState` / `DepthStencilState` name across the vanilla
  `gfx/FX` tree before adding it.**
- The `PdxMesh*` family is one large shared namespace: vanilla `pdxmesh.shader` declares
  **358 `Effect` blocks from only 33 inline `MainCode` bodies** (plus 10 more across
  `.fxh` libs — `standard_vertex.fxh` 4, `pdxmesh_ship.fxh` 3, and one each in
  `pdxmesh_astral_rift/gravity_snare/reanimated.fxh`). One body serves many Effects
  because `Defines` is what multiplies it into GPU-program variants. ACoT sidesteps
  collisions by prefixing
  everything with `Aot` (`AotPlanetShield{DM,AE,Stellarite,PE}` × `{plain, Skinned,
  Shadow, SkinnedShadow}` = 16 Effects over 4 shared `MainCode` bodies).
- `Effect` name ≠ file name. The binding is **`shader = "EffectName"` in a `.gfx`**;
  nothing in the `.shader` file references a `.gfx`.

## Debug & validation loop

- **Hot reload without restarting:** `reloadfx all` — quoted verbatim in the
  `constants.fxh` header ("To update: run `reloadfx all`"). That file's `static const`
  block is the intended tuning surface; you are not supposed to relaunch to try a
  value.
- **Diff before shipping**, because your file replaces vanilla's wholesale:

```powershell
git --no-pager diff --no-index --ignore-space-change `
  'D:/SteamLibrary/steamapps/common/Stellaris/gfx/FX/pdxmesh.shader' `
  'D:/Github/Acquistion-of-Technology/acquistion_of_technology/gfx/FX/pdxmesh.shader'
```

  A reviewable shader change is **one added `Includes` line + one block of appended
  `Effect`s**. Anything else — like the fork's 96/94 block reorder — is noise to
  either justify or drop before committing.
- **Line endings:** vanilla and base ACoT shader copies are **LF**; the fork's copy
  is **CRLF**, which costs exactly one byte per line (5 730 B = the line count) and
  changes no behaviour. Decide deliberately when re-copying a vanilla shader, and
  never let mixed endings produce a 100 %-diff that hides the real change.
- **No checksum / cache ritual:** `gfx/FX/` is absent from `checksum_manifest.txt`
  (unlike `common` and `map`, whose `.shader` entries are latent — no such files
  ship there). `reloadfx all` is the shader equivalent of the `.txt` cache clear.
- **Census commands that avoid the known grep traps:**

```powershell
# every Effect the engine defines (480 across the 50 vanilla .shader files)
Select-String -Path 'D:/SteamLibrary/steamapps/common/Stellaris/gfx/FX/*.shader' `
  -Pattern '^Effect\s+\w+\s*$'
# DSL-level conditionals — only 2 live in .fxh, the other 7 are in .shader files
Select-String -Path 'D:/SteamLibrary/steamapps/common/Stellaris/gfx/FX/*.fxh' -Pattern '@ifdef'
# struct-binding markers — NOT anchored '^#S', they are indented
Select-String -LiteralPath '…/gfx/FX/pdxmesh.shader' -Pattern '#S[A-Z]\w+'
# who binds an Effect — enumerate with Get-ChildItem, do NOT use a ** glob:
Get-ChildItem -LiteralPath 'D:/Github/Acquistion-of-Technology/acquistion_of_technology/gfx' `
  -Recurse -Filter '*.gfx' | Select-String -Pattern '^\s*#?\s*shader\s*='
```

Two grep traps that **silently under-report** (both measured on this machine):
- `-Path 'ROOT/gfx/**/*.gfx'` does **not** do unbounded recursion here: that form
  returned **0** hits for `shader = "Aot…"`, while the `Get-ChildItem -Recurse` form
  above returns **36 binding sites in 7 files**. Prefer `Get-ChildItem -Recurse -Filter/-Include … | Select-String`.
- Bindings get commented out upstream — `acot_fauna_meshes.gfx:12` is
  `#\t\t\tshader = "PdxMeshExtraDimensionalShip"` — so allow an optional leading
  `#` (as above) or you will count disabled shaders as live ones.

## Pitfalls recap

1. `Aot*` Effect names exist **only** while the base ACoT (or this fork) is loaded —
   if neither provides them, a `.gfx` pointing at `AotPlanetShieldDM` has no matching
   `Effect` to bind to (expect a shader error in the log; the visual fallback is
   engine-side behaviour and is not documented, so do not rely on it).
2. Which copy is active is decided by **path + load order**, never by folder name.
   Three `pdxmesh.shader` copies exist on this machine (vanilla, workshop base, fork);
   edit the fork's, diff it against vanilla, and be sure the base mod is still
   installed as a dependency (see `skills/acot-base-rebaseline.md`).
3. `true`/`false`, commas in `Includes`/`Defines`, `{ }` around HLSL bodies, `#include`,
   `SV_POSITION`, `%` for modulo, `uint` — all are syntax errors or wrong-backend bugs.
4. `@ifdef` and `#ifdef` are different languages; a stray `@ifdef` inside `[[ ]]`
   reaches the HLSL compiler and fails there.
5. Renaming/moving a `#SName` marker or inserting fields before it corrupts the CPU→GPU
   struct splice — the failure mode is garbage rendering, not a parse error.
6. `*.mesh` is binary; `.gfx` is the only text handle to a model. Shader tweaks that
   need new UVs require mesh regeneration, which is out of scope here.
7. Keep edits **local**: the fork's `pdxmesh.shader` is 130 kB. Appending is safe;
   reformatting, reordering or "cleaning" it is not reviewable.



