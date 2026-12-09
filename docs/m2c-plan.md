# M2c plan: the plant array for any machine and any one-item intermediate

The plan for `docs/m2c-brief.md` (scoped with the user 2026-10-12/13). Written 2026-11-12 from four read-only recon passes (the generator's geometry, the solver's numbers, a survey of every in-scope recipe, the optimiser and harness), then revised after an independent review and a re-check of every number against the generator's own geometry.
- **Status: approved by the user 2026-12-08, all seven decisions as recommended (see "Decisions" at the end). Work is on branch `v2-m2c`.**
- **The user's two changes on 2026-11-12:** no legendary-belt request (the foundry proof row goes), and fuel for both burner cases (a burner P and a burner K under an electric P).
- **How the numbers were made.** A scratch script reproduces the generator's `row_layout`, `band` and `_reaches` with the machine sizes as parameters, then asks the solver for each machine's rate at the beacon counts the geometry gives. It reproduces the red block exactly (EM/EM, 4 a row, east beacon: beacons 4, 4, 4, 5 and 240.53/s against the game's 240.5, F19). Piece A re-derives every figure below and pins it in a test before anything relies on it. Line references were checked against the source on 2026-11-12.

## What the recon changed in the brief

| # | Finding | What the plan does |
|---|---|---|
| 1 | **The foundry row is gone** (user). Its only fluid-free recipes are the six `pressing` ones (belts, undergrounds, splitters). In this project `quality` is the quality of the *machines*, so a legendary foundry makes ordinary belts. I read the answer as dropping the belt row, not the foundry. | The foundry stays in the machine table and gets **static builds only** (the coverage test). The 5×5 geometry has **no harness proof**. |
| 2 | **K is the limit, not P.** One K hands to two P. Without modules a furnace K makes exactly what one steel P eats (F12), so under two P it's 200% used and the P run at 50% (the burner rows). With the default modules and beacons an electric-furnace pair is 133% and the P run at 75%. | `sizing` models the throttle: a pair's output is 2 × P at full speed × min(1, K output ÷ (2 × P intake)). Proof rates are the K-aware ones, so the 98% bar is judged against what the array can make. The comparison report shows this to the user. |
| 3 | **Beacon counts come from the geometry, not the solver's table.** The band is contiguous (a beacon every 3 tiles), so a 3×3 machine gets 3 or 4 beacons (5 with the east beacon), a 4×4 gets 4, and no machine gets 1. A K one row shorter than its P gets none. | Every rate below uses the geometry's counts. `beacon_counts` already does this per machine. |
| 4 | **A request that fills a lane must land each row in a window.** `plants_per_row` is 1–8, the two rows are equal, and `blocks()` rejects a row whose capacity tops 126.3/s when the rate asks for a full lane (`plant_array.py:289-293`). The done test sits at the cap: 8 per row. | Each request below is checked against that window. If a request has no variant inside it, `optimise` says so; a "drop a band beacon" option or a higher cap is added only if a proof row needs one. |
| 5 | **"4+ product machines a row" can't hold for every recipe.** 11 of the 162 pairs below need over 64 K per P (cargo-wagon via steel is 320). And a K-limited array doesn't need more P than 2 per K. | Those pairs are static-only. A proof rate has to sit above what the previous plant count can make, so the smallest passing array has 4+ a row. |
| 6 | **"Every recipe in scope" is 162 (product, intermediate) pairs over 107 recipes.** 44 recipes have 2 or 3 eligible intermediates, and the optimiser tries each. | The coverage test iterates the pairs. |
| 7 | **The literal scope rule admits recipes that can't run on Nauvis:** 18 pairs from Gleba (soils, bacteria, nutrients), Fulgora (lightning-rod) and the space platform, with spoilage or probabilistic results. | The scope rule excludes them (usable on Nauvis, one deterministic item result, no spoilage). Each excluded class gets a reject test with a clear error. |
| 8 | **18 pairs have the same item on both belts** (transport belt, inserter, steam engine, pipe-to-ground, car). `block_inputs` is keyed by item (`plant_array.py:656`), so the two collide. | Two ports may carry the same item, and `block_inputs` returns per-role rates. Proof row 5 covers it. |
| 9 | **"Ore" means iron ore, copper ore or stone** (stone makes brick). 50 pairs are steel from iron plate, which isn't ore. | Wording only. 53 pairs can be answered with a raw input. |
| 10 | **A K taller than its P can't be built** top-aligned (it runs into the output rows). Only a copper-cable K can be an EM plant, and an assembler makes the same recipe. | The generator rejects it with a clear error. |
| 11 | **A K shorter than its P runs unbeaconed.** The band sits 2 tiles below P (F24). Shorter by 2 happens only with a foundry P (5×5 over 3×3), which is static-only, so the notch beacon I'd considered is dropped. | Listed in the readiness table as an extension. |
| 12 | **No 4×4-over-3×3 pair is usable in the harness.** Over the ten EM-made recipes, an unbeaconed 3×3 K can't feed a beaconed EM plant: the throttle is 0.01–0.12. | Those pairs build statically. The harness proof of mixed sizes is row 8 (3×3 P over a 2×2 burner K). |
| 13 | **Low density structure can't force 4+ P a row.** Its copper demand is 9.52/s per product, so a lane (240/s over both rows) caps it near 25.2/s, and 3 plants a row already reach 25.15/s. | Row 4 is engine units instead. |
| 14 | **No proof row used a recipe that refuses productivity**, so the speed-3 fallback (F25) had no harness proof once the belt row went. | Row 5 is pipe-to-ground over pipe, which refuses productivity in both machines. |
| 15 | **The harness doesn't judge lane fullness.** `verdict.py` reports `lane_rates` and never fails on them. | The proof test asserts both lanes itself for the done test. |

## Numbers (solver, `effects.py`)

### Machines (prototype data, 2.0.77)

| Machine | Size | Module slots | Speed | Base prod. | Takes beacons |
|---|---|---|---|---|---|
| assembler 1 | 3×3 | 0 | 0.5 | 0 | no |
| assembler 2 | 3×3 | 2 | 0.75 | 0 | yes |
| assembler 3 | 3×3 | 4 | 1.25 | 0 | yes |
| EM plant | 4×4 | 5 | 2 | +50% | yes |
| electric furnace | 3×3 | 2 | 2 | 0 | yes |
| foundry | 5×5 | 4 | 4 | +50% | yes |
| stone furnace | 2×2 | 0 | 1 | 0 | no (burner, 90 kW) |
| steel furnace | 2×2 | 0 | 2 | 0 | no (burner, 90 kW) |

Legendary quality multiplies speed by 2.5. Size, slots, beacon eligibility and categories come from prototype data. The hard-coded ones that must go are `PLANT` (`beaconed.py:10`), `PLANT_SIZE` (`plant_array.py:71`) and the module choice by name (`plant_array.py:537`).

### Proof requests (legendary, everything researched)

"Capacity" is the array's K-aware output at the smallest plant count that passes, from the geometry's beacon counts. **Rate** is chosen inside the window where that count passes and the previous one doesn't, so every passing variant has 4+ P a row. Piece A pins each in a test. `product_machine` and `intermediate_machine` are the request keys that override the machines.

| # | Request | Rate | Smallest passing array (capacity) | Covers |
|---|---|---|---|---|
| done | `{"item": "automation-science-pack", "rate": 240}` | 240 | 8 a row, 16 P, 3–5 beacons each, K 3–4 (245.4/s; 7 a row makes 217–221) | the user's in-game check; 1 near item; both lanes full |
| 1 | science, assembler 1 for both machines | 2.0 | 4 a row, 8 P, no beacons (2.0/s; 3 a row makes 1.5) | no slots, no beacons: **band-less** |
| 2 | science, assembler 2 for both | 57 | 4 a row, 8 P (57.5/s; 3 a row makes 40.8–42.7) | 2 slots |
| 3 | `steel-plate` from `iron-plate`, electric furnace for both | 36 | 4 a row, 8 P (37.1/s; 3 a row makes 31.3–33.0) | 0 near items, furnace roles, the throttle (P at about 70–75%) |
| 4 | `engine-unit`, assembler 3 P, electric furnace K, `steel-plate` | 48 | 4 a row, 8 P (49.4/s; 3 a row makes 40.4–42.5) | mixed machines, **2 near items** (gears, pipes) at 3×3 |
| 5 | `pipe-to-ground`, assembler 3 for both, `pipe` | 130 | 5 a row, 10 P (134.6/s; 3 and 4 a row make up to 92.5) | **speed-3 in both machines** (neither recipe takes productivity), the **same item on both belts** (iron plate), K-limited (throttle 0.05) |
| 6 | `steel-plate` from `iron-plate`, stone furnace for both | 1.0 | 5 a row, 10 P (1.03/s; 4 a row makes 0.69) | burner P, **fuel on the near belt**, band-less |
| 7 | the same, steel furnace for both | 2.0 | 5 a row, 10 P (2.06/s; 4 a row makes 1.375) | the same, faster |
| 8 | `low-density-structure`, assembler 3 P, steel furnace K, `steel-plate` | 2.0 | 5 a row, 10 P (2.17/s; 4 a row makes 1.44) | **burner K under an electric P: fuel on the far belt's second lane**, 2 near items, **mixed sizes** (3×3 over 2×2, K shorter by 1, unbeaconed) |

- **Machines are not given for the done test:** the optimiser picks them, and whichever wins counts. At 240/s every capable machine combination is tried.
- **Burner fuel:** coal is 0.0225/s per working furnace. A row of 5 P and 3 K peaks near 0.18/s.
- **Inputs at the done test:** copper 120/s and iron 120/s. The 98% bar and the machine bar apply to every row; the done test also needs both lanes at 98% of 120/s.
- **Search cost.** Today red gives 24 variants and green 144, and each serial build costs about 0.29 s. With about 8 P × 8 K × 2–3 intermediates × 4 layouts × 6–30 inserter tuples, M2c could reach 1–4k variants: 5–20 minutes of building before the first harness run, and about 2 GB held. The build loop, not the harness (6–10 s a run), is the cost.

## Layout

**It stays P > K < P**, two mirrored rows around one shared beacon band when anything in the row takes beacons. At 4×4 every constant equals today's.

- **Vertical stack from P's height `Hp`.** The input side stays 3 rows (`FAR_Y -3`, `NEAR_Y -2`, `IN_Y -1`, from long-handed reach, `plant_array.py:67`). With `ROW_Y = 0`: `OUT_IN_Y = Hp`, `OUT_Y = Hp + 1`, and with a band `BAND_Y = Hp + 2`, `MIRROR = 2 (Hp + 3)`, with `OUT_B_Y`, `MERGE_Y` and `M_B_Y` following. That gives 4, 5, 6 and 14 at `Hp = 4`; 3×3 gives a band at 5 and a mirror at 12; 5×5 gives 7 and 16.
- **Row pattern from the two widths.** K at `x + Wp + 1`, the second P at `x + Wp + Wk + 2`, hand-off gaps at `x + Wp` and `x + Wp + Wk + 1`, step `2 Wp + Wk + 2`, an odd tail step `Wk + Wp + 1`. At 4-wide these are today's 5, 10, 4, 9, 14 and 9 in `row_layout` (`plant_array.py:105-121`).
- **Edge counts.** `COUNTS` stays (2, 2, 4, 2) at 4×4 (`plant_array.py:80`: far is K's width, the others leave a tile for a pole). For other sizes each maximum is derived from the edge width in E1 and pinned, so the red variant set doesn't change.
- **Poles.** Today's poles sit at 0, every gap and the row's end (`pole_columns`, `plant_array.py:150-153`), at the wire limit for 4-wide machines. A 5-wide pair leaves 11 between neighbours and fails `pole_network`. The generator adds a pole at each pair seam whenever neighbours would be more than 9 apart (the inserter rows are free there).
- **Beacon band** is laid when P or K takes beacon effects, with beacons every 3 tiles from `WEST_BEACON_X` to the last P's east edge + 3. `_reaches` takes each machine's own collision box instead of `PLANT_SIZE / 2` (`plant_array.py:130-137`).
- **Band-less end stage** (neither P nor K takes beacons: assembler 1, the burner furnaces). The rows share **one output belt**: row A's inserters drop onto its south lane, row B's onto its north lane. No band, no output merge (T9), no lane reset. `MIRROR = 2 Hp + 2`. The lane-fill model (T7) tells `sizing` when a row would outrun its lane, and the variant is dropped. The front end needs no hop under a band.
- **Mixed rows.** P and K are top-aligned and `Hk <= Hp`. K shorter by 1 or 2 runs unbeaconed.
- **Front end, designed once for every case.** Today it's hand-drawn for `Hp = 4` (`p_y = 3` at `plant_array.py:596`; with 2 near items the hop exits at `p_y + 1` and must abut the riser underground at `BAND_Y - 1`). At `Hp = 3` those collide on one row; at 5 they leave a gap. Every front-end y becomes an offset from `BAND_Y` (or from the shared belt when band-less). The cases are {band, band-less} × {0, 1, 2 near items} × {no fuel, near-mode fuel, far-mode fuel}. E3 draws all of them as ASCII for the user's approval before any code. The 1-near path is already height-generic. `recipe.near[0]` raises `IndexError` for 0 near items today (`plant_array.py:644`).
- **Fuel, two modes** (a burner machine's fuel is one more belt input):
  - **Near mode, a burner P** (steel from plate has 0 near items): fuel counts as a near item, so the near belt exists for fuel alone and rides its free lane. P takes it with its ordinary near inserters. A burner K takes fuel from the near belt too, with one ordinary inserter on its top edge at distance 1.
  - **Far mode, a burner K under an electric P:** the far belt carries the K's input on one lane and fuel on the other. They merge at a riser with one side-load each, as T8 does for two near items. K takes both through its existing long-handed inserters. The far belt then holds one lane (120/s stacked) of ore, which a burner K never nears.
  - A burner P can't use far mode: a long-handed inserter on it would also deliver the far item. Fuel ports are items like any other, which the harness already feeds.
- **Data model.** `Recipe` gains `fuel` and per-role machines. `far` stays one item, held in one place, so the deferred multi-item case is one change (the far-mode fuel lane already adds the second lane). `recipe_for` takes its rules from `scope.py` (piece C), not the two-entry `INTERMEDIATES` dict (`plant_array.py:64`), and `ingredients()` (`plant_array.py:198-199`) stops ignoring ingredient type. Spec keys: `product_machine`, `intermediate_machine`, `intermediate` (an item), `quality`, `fuel` (default coal), beside today's.
- **`check_flow` sees every machine.** `_roles` reads `e.recipe` of assembling machines only (`plant_array.py:350-356`), so furnaces (F13, no recipe) are invisible, and patching it alone would let furnaces skip every check. The generator **tags each plant with its role** (product or intermediate) and `check_flow` reads the tags. That avoids passing the spec to every generator's checks. Piece A first confirms draftsman round-trips entity tags through the string.

## Work breakdown

| Piece | Files (its boundary) | Delivers | Depends on |
|---|---|---|---|
| **A. Machines and solver** | `machines.py` (new), `effects.py`, `tests/test_machines.py` (new), `tests/test_effects.py`, `tests/test_harness_m2c_primitives.py` (new) | the API below; `entity_rates` for furnaces (recipe picked from the input, F13); burner fuel in items/s; module choice by `allow_productivity` (F25); slotless machines without a `KeyError`; the K throttle; inserter rates against item stack size, measured for stack 10 and one more; every number in this plan pinned | none |
| **B. Harness and verdict** | `harness/verdict.py`, `harness/mod/control.lua`, `harness/runner.py`, `evaluate.py`, `tests/test_verdict_m2c.py` (new), `tests/test_harness_m2c.py` (new) | a `no_fuel` failure bar; the K→P pairing in `record_unloads` (`control.lua:347-368` records only the kind of target); K use per machine in the result | none |
| **C. Scope** | `scope.py` (new), `tests/test_scope.py` (new), `tests/fixtures/m2c_pairs.json` (new) | `eligible_pairs()` from prototype data; the 162 triples pinned so data drift fails; a reject test per excluded class | none |
| **D. Optimiser** | `optimise.py`, `generators/__init__.py`, `cli.py`, `tests/test_optimise.py` | the staged search below and its registry hook (signature fixed in D's first commit); a run cap; burners tried only when the request names one; the report lists the winner's input belts (item and rate) | none (tested on a synthetic generator and red/green) |
| **E. Generator** | `generators/plant_array.py`, `generators/beaconed.py` (generalised, keeping `circuit_block`'s signatures), `checks.py` if needed, `tests/test_plant_array.py`, `tests/test_m2c_coverage.py` (new), `tests/test_m2c_proof.py` (new, harness), fixtures | stages E1–E7 | A (the API), C (`scope`), D (the hook) |
| **F. Report and readiness** | `cli.py` (`compare`), `docs/m2c-report.md` | the comparison report and the readiness table | B, D, E |
| **G. In-game and docs** | `docs/techniques.md`, fixtures, `PROJECT_BRIEF.md` | the user's science check; every new technique and fact with a check and a mutation test; a science fixture | all |

**A's API, fixed here so E can start against it:**
- `machines.info(name) -> MachineInfo(width, height, module_slots, takes_beacons, burner, categories, crafting_speed, base_productivity)`
- `machines.capable(machine, recipe) -> bool`
- `machines.furnace_recipe(item) -> str` (the smelting recipe a furnace picks for that input, F13)
- `machines.fuel_rate(machine, quality, fuel) -> float` (items/s while crafting)
- `effects.throttle(k_rates, p_rates, item) -> float` (the K throttle for one K and its P)

**Parallel waves.**
1. **A, B, C, D** each go to a `slice-builder` sub-agent in its own git worktree off `v2-m2c`, with the boundary above (no two share a file). They merge in the order B, A, C, D. Meanwhile the main session starts **E1**. E is one tightly coupled design, as in M2b, so it stays in the main session.
2. **E2–E7**, in order, in the main session. Each stage ends with the static tests green and the red snapshot unchanged.
3. **F, G** after E.

**E stages**
- **E1:** size-parametrise (`Wp`, `Hp`, `Wk`, `Hk`) with EM/EM equal to today. `tests/test_confirmed.py` stays byte-identical, and the red variant set is unchanged.
- **E2:** machines by name, modules by recipe, any 3×3 or 4×4 machine, roles by tag, 1 near item with a band. **The done test builds here**, and row 2.
- **E3 ★:** the front end for every case (above), previewed as ASCII for the user. Nothing in E4–E7 starts until it's approved.
- **E4:** 2 near items at 3×3 with a band (row 4), and the same item on both belts (row 5).
- **E5:** 0 near items and furnaces (row 3), and the band-less end stage (rows 1, 6, 7, without fuel).
- **E6:** mixed rows, K shorter and unbeaconed, pole seams (row 8's geometry, without fuel).
- **E7:** fuel in near and far mode (rows 6, 7, 8).

**Optimiser (D).** `optimise()` builds every variant serially before its first harness run (`optimise.py:175-187`), because `pipeline.build` records warnings process-wide. The loop becomes staged:
1. Enumerate **skeletons** (P machine, K machine, intermediate, plants per row, east beacon) through the registry hook, and drop any whose solver bound is under 98% of the rate, with no build.
2. Build one representative per surviving skeleton and rank by footprint, then power. This needs inserter counts not to change footprint, which a test pins.
3. Expand the best skeleton's inserter tuples, keeping only the Pareto-minimal ones (fewest inserters per link), and run them in batches as today. If a skeleton fails whole, move to the next.

The harness stage is cheap when a pass lands in batch 1. A default run cap per skeleton bounds the worst case. **Precedence:** the union is ranked by footprint alone (`optimise.py:143-154`), so a smaller `plant_array` green block would beat `circuit_block`'s 11×11 and break the brief's regression rule. `plant_array`'s skeletons therefore return nothing for a request a bespoke generator also answers, unless the request names the generator. `circuit_block.variants` is untouched. The red and green picks get tests.

**Harness (B).** One bar changes, and it's the user's P2. The user approved it 2026-12-08:
- **`no_fuel` fails a run.** It isn't blocked or failed today (`verdict.py:18`, it only lowers `working`). The harness feeds fuel without limit, so any `no_fuel` means the layout doesn't deliver it, unlike idle from spare capacity. Rows 6–8 need it.
- The growth floor, `max(3, biggest hand)` (`verdict.py:27-33`), stays as it is. No proof row makes more than 3 items a craft after productivity, so nothing needs a change yet.
- Idle and unpowered time stay unjudged.

## Verification plan

1. **Baseline.** `.venv/bin/pytest -q` is green before any code (644 pass, 1 strict xfail).
2. **Each piece, static.** Its own tests, `ruff check`, and for every new technique a `check_flow` invariant with a mutation test that breaks the layout and expects the build to fail (CLAUDE.md).
3. **The red and green blocks don't move.** `tests/test_confirmed.py` stays byte-identical after every E stage. `optimise` on red still picks the 42×21 array and on green still picks `circuit_block`'s 11×11, each with a test. The red harness result stays at 240.55/s.
4. **Measurements before trust (A).** Each new measured rate repeats within 2% across 2 runs and goes into `docs/techniques.md` as "Headless 2.0.77". Each number in this plan's tables is pinned in a test.
5. **Harness proof, named.** `tests/test_m2c_proof.py` runs `optimise` on the done test and rows 1–8 (each with its request JSON above) and asserts: a pass, at least 98% of the rate, no machine over the machine bar, and 4+ P a row in the winner. For the done test it also asserts both lane rates at least 98% of 120/s.
6. **Coverage.** `tests/test_m2c_coverage.py` builds each of the 162 pairs statically at a K-aware rate, in one rotation of machine combinations that covers all 25 occurring (P, K) combinations. Excluded classes each have a reject test. The 11 over-64-K pairs, the foundry and the 4×4-over-3×3 pairs are static-only.
7. **CI.** Lint, quick, and the self-hosted harness job all green.
8. **The user, in-game.** The science pick imports and runs at 240/s with both lanes full. A science fixture is added and `docs/techniques.md` updated for every entry it exercised.
9. **Report and readiness (F).** The comparison report gives, for the done test and each row: the footprint, the K count, and each K's use (items consumed ÷ the solver's capacity), plus an estimate for one K feeding many: the machines' area at the K count the solver needs, scaled by the overhead (belts, band, front end) of the block just built. The user decides the second layout from it and signs off the readiness table.

## Risks

- **Geometry** is still the main risk. The 3×3 two-near front end, the band-less stage and the fuel lanes are new tile-exact designs. The E3 preview and the red snapshot are the guard rails.
- **The lane window** (finding 4): the done test fits at the 8-per-row cap, with 122.7/s a row in a 117.6–126.3 window. A request that has no variant in the window gets an honest "none".
- **Only the science pick is checked in-game.** The harness has matched every in-game result except the pre-T1 steel jam (a strict xfail), and only for furnaces and EM plants. Burners and mixed rows have no in-game evidence beyond science.
- **Inserter rates are measured for EM-plant links only.** Stack-size-capped hands (7 of the product items are stack 1, such as the car and the four armors; 17 more are 5 or 10) break the 16-item assumption. Piece A measures the stack-size dependence before any of it feeds sizing.
- **Solver gaps** (piece A): `entity_rates` raises on every furnace (`effects.py:397`), `beaconed.modules` raises `KeyError` on slotless machines (`beaconed.py:35`), burner power is an electric-sized number, and fluids are dropped silently.
- **Heavily K-limited proofs.** Rows 5 and 8 have throttles of 0.03–0.05, so their P are mostly idle (unjudged). They prove geometry, speed-3 and fuel, not utilisation.
- **The foundry has no harness proof.** Whether its +50% base productivity shows in `products_finished` stays unverified.
- **Run time.** Stone and steel furnace steel is a 16 s craft, so each run takes about 10 s instead of 6.

## Readiness table (draft; finished in piece F, signed off by the user)

| Deferred item | Code that would change | Extension or rewrite |
|---|---|---|
| Fluids | `ingredients()` ignores ingredient type (`plant_array.py:198-199`); `effects.py` drops fluids silently; a new port kind and an infinity-pipe feed in the harness; pipes beside the machines | rewrite of the row spacing |
| Fission and fusion | heat and fluid machines outside the plant-array pattern | a new generator |
| Gleba | `scope.py` (surface, spoilage); biochamber in `machines.py`; the harness needs spoilage timers | extension |
| Intermediates from 2+ items | `Recipe.far: str` (`plant_array.py:185-190`, `:202`) becomes a tuple; far mode already carries a second lane | extension |
| Chains of intermediates | `row_layout` becomes a tree, not P > K < P | rewrite |
| Arrays with no intermediate | `recipe_for` with no K; a P-only `row_layout` | extension |
| 3+ near items | the near belt has two lanes, so a second near belt or row | rewrite of the input side |
| A second layout (one K feeds many) | a new hand-off geometry; K count from `sizing`; decided from the report | a new layout |
| A beacon for a K shorter by 2 | the notch under K (rows `Hk..Hp`), only needed for a foundry P over a 3×3 K | extension |
| A growth floor by items per craft | `verdict.py:27-33`, once a recipe makes more than 3 items a craft | extension |

## Decisions (answered 2026-12-08)

The user answered "all recommended" to all seven, and confirmed the reading of the belt answer: the foundry stays in the machine table, static builds only. Work then starts as in "Parallel waves": pieces A–D to sub-agents in worktrees, E1 in the main session, and E3's ASCII preview goes to the user before any front-end code.

1. **The proof table.** Row 4 is engine units, not low density structure (its copper lane caps it near 25.2/s, so it can't force 4+ P a row). Row 5 is pipe-to-ground over pipe, for the speed-3 fallback and the same item on both belts. Row 8 proves far-mode fuel with a burner K. No 4×4-over-3×3 row exists, because every such pair is K-starved.
2. **The P2 amendment:** a `no_fuel` failure bar. The growth-floor change I first proposed is dropped.
3. **Static-only:** the foundry (your answer on legendary belts, read narrowly), the 4×4-over-3×3 pairs, and the 11 pairs with over 64 K per P.
4. **Scope narrowings:** recipes limited to Nauvis, one deterministic item result and no spoilage; a K taller than its P is rejected; a K shorter than its P runs unbeaconed (the notch beacon is dropped).
5. **Coverage by pair:** 162 builds, not 107 or 931.
6. **Roles by entity tag** in `check_flow`, not by passing the spec to every generator's checks.
7. **One ★ preview, E3:** every front-end case, band-less and fuel lanes included, as ASCII before any code. Anything it doesn't settle comes back to you before it's built.

## Progress log

- **2026-12-08, E1 done** (`generators/plant_array.py`, `generators/beaconed.py`, `tests/test_plant_array.py`; main session). The 4x4 constants became a `Geo` (machine pair -> sizes -> every y under the machines, the row pattern from the two widths, the pole rule, the inserter maxima). The red block is unchanged: 225 specs (every plants-per-row count from 1 to 8 with and without the east beacon, red and green, every inserter tuple at 4 a row, and the optimiser's variants) rebuilt entity for entity, note for note and port for port against a snapshot taken before the change, and `tests/test_confirmed.py`, the red harness runs and the 24 red variants are as before.
  - **Finding, fixed:** in an odd-length row the lone K at the west end, or the one at the tail, sits partly out of a pole's reach and holds 3 long-handed inserters, not 4. The old maxima said 4, so `sizing` counted 4 and the build placed 3 without saying so. `room_counts(row, geo)` now holds each maximum to what the row's edges take, and `variants` stops offering the infeasible ones: the 16 green-100/s variants at 1 plant a row with 4 far inserters are gone. No red variant changes (red needs 4 a row).
  - **Plan figures checked against the geometry** (finding 3): a 3x3 pair at 4 a row gets 3, 4, 4, 4 beacons (3, 4, 4, 5 with the east beacon) and its Ks 4 and 3; no machine gets 1 or 2; a K one tile shorter than its P gets none. The wide-pair pole rule keeps neighbours within 9.
  - **Not yet done in E1's scope:** the generator still builds only EM/EM (the spec doesn't choose machines until E2), and the front end still assumes `Hp = 4` (E3).
- **2026-12-08, pieces A–D built by four sub-agents in worktrees and merged into `v2-m2c`** (merge commits; the agents' branches `worktree-agent-*` are kept). Full suite with `BPS_REQUIRE_HARNESS=1`: 1085 passed, 2 xfailed (the pre-T1 steel jam, and A's strict xfail for burner fuel use, which the harness doesn't report yet).
  - **A (machines, solver):** every plan figure reproduced (machine table, the red block's 4, 4, 4, 5 beacons and 240.53/s, the done test and rows 1–8, the lane window, row 3's 70–75% use). New: `machines.py` (`info`, `capable`, `furnace_recipe`, `fuel_rate`), `effects.entity_rates` for furnaces and burners, `machine_modules`, `standard_rates`, `throttle`, and legendary stack-inserter rates by item stack size, measured in the harness (items/s, belt-to-machine / machine-to-machine / machine-to-belt: stack 1: 7.5 / 7.5 / 7.5; stack 5: 33.33 / 25 / 21.83; stack 10: 60 / 75 / 53.33; 16+: 87.47 / 120 / 80; long-handed 13.33 from stack 4 up, 3.33 for stack 1). **Findings:** beacons don't reach stone furnaces, steel furnaces or assembler 1 (confirmed on the server: speeds 2.5, 5.0, 1.25 beside a beacon); the foundry's +50% base productivity shows in crafts (180/s against 120 from speed alone); the `bps_role` entity tag round-trips through a blueprint string and the harness paste (the plan's first unverified assumption holds); a burner's fuel use is not measured yet (the harness result has no fuel count).
  - **B (harness):** the `no_fuel` failure bar (the P2 amendment) and the per-machine hand-off pairing (`hands_to`, `handed_items`, `handed_rate`) are in. The red block's result is identical under the old and new `control.lua` (240.5499992/s, lanes 120/120). An unfuelled burner reports `no_fuel` for the whole window even when idle, so fuel is judged first.
  - **C (scope):** `scope.eligible_pairs()` gives the plan's 162 pairs over 107 recipes, and every other count in the plan reproduces (44, 18 same-item, 11 heavy-K, 50 steel from plate, 25 machine combinations). Two sentences of the plan read two ways, and both readings are pinned: "18 pairs excluded" is 18 only if K may be any one-ingredient recipe (12 with a single-result rule); "53 raw-input pairs" is 55 with the ore or stone as the far item, 53 of them with a furnace K (the other 2 are boiler and burner-mining-drill, whose K is a stone furnace made from stone in an assembler). **Nauvis has magnetic-field 90**, so the EM plant's own recipe (needs 99) can't be crafted there; no pair is affected. Re-pin after a data update with `BPS_UPDATE_SNAPSHOTS=1 .venv/bin/pytest -q tests/test_scope.py`.
  - **D (optimiser):** `register(..., skeletons=, expand=)` with `Skeleton`, `Tuning`, the staged search, `--skeleton-runs` (default 16 runs a skeleton), the request key `type` to name a generator, the precedence rule (a skeleton generator is asked only when no variants-only generator answers, or when named) and the burner rule. The report lists the winner's input belts. **Pareto-minimal tuples cut red from 24 variants to 1 (counts 1,1,2,1) and green from 144 to 1 a skeleton**, both the old winners, so a run needs about 1 harness run instead of 8; the cost is that a skeleton whose only minimal tuple fails goes down whole (the old green run once had a dominated tuple fail, 3,3,2,2, from output backing up).
  - **Integration fixes in the main session:** D's footprint test asked for 4 far inserters in odd rows (now 3, see E1), and A's vertical-stack test read module constants E1 replaced by `Geo`.
  - **E2 (machines by name, roles by tag, the science block):** `plant_array` picks machines by spec keys `product_machine`, `intermediate_machine`, `intermediate` (the default is the pair the scope lists first, or the long-standing copper-cable for the circuits) and builds any same-size pair from the electromagnetic plant, assembler 3 and assembler 2 (`BUILT`). Plants carry `bps_role` and `bps_recipe` tags that `check_flow` reads; the pipeline strips every `bps_` tag, so the red string is byte-identical (225 specs unchanged against the E1 snapshot, `test_confirmed` and the red harness runs pass). Modules come from `effects.machine_modules` (productivity-3 where the recipe takes it, else speed-3, F25), rates from `effects.standard_rates`, inserter rates from the stack size (F31), and the output lane from the product's stack size. `skeletons` and `expand` are registered; `variants` stays as the legacy default-machine list (red 240 is still 1 tuple). **Done test: `optimise {"item": "automation-science-pack", "rate": 240}` picks 8 assembler 3 a row (24 plants, 60x19), 244.66/s, lanes 120/120, 25 s.** Its assembler 2 gear plants block on output at that rate (rejected: "output backing up"), so the pick has assembler 3 for both. **Row 2** (57/s, assembler 2 for both): 4 a row, 57.51/s, 741 tiles, passes. Red 240 still picks the same block as `main`: 45x21 = 945 tiles, 4 a row, east beacon, counts 1,1,2,1, 240.55/s (the "42x21" in CLAUDE.md's Status is the figure from before the user's in-game changes added the east merge).
  - **E2 finding: lane-reset room for 3-wide plants.** With 3-wide plants two output inserters leave no two free columns between plants for the lane reset's splitter (T12), so every science skeleton failed `check_flow` ("0 lane reset splitters"). `output_plan` now takes the leftmost columns for the plant before the reset when the rightmost leave no room, and `room_counts` caps the output inserters at what still leaves a reset. The 4-wide red block never needs this (its plan is unchanged).
  - **E2 finding: only 19 of the 162 pairs build so far.** The rest wait for the stages that need furnaces (smelted K), no near items, a shared item, or 3-tall plants with two near items (E4-E7). Buildable now: 6 electromagnetic-plant pairs and 13 assembler 3 pairs.
  - **E3 (front-end preview, awaiting the user's approval):** `docs/m2c-frontend-preview.md` draws the front end for every case the proof table needs (A band + 1 near, B band + 0 near, C band + 2 near at 3x3, D band + 2 near + far-mode fuel with K shorter, E band-less + 1 near, F band-less with fuel as the one near item) and the matrix of the other cells. The drawings come from a scratch prototype of the placement rules with an overlap check and a belt tracer; the same rules reproduce the real generator's red front end (62 tiles) and the science block's (45 tiles) with zero differences. The one new idea for 3x3 with two near items is the "tight" variant (both near splitters fed on their lower half), which keeps the red block byte-identical because it only applies below height 4. Underground belts here are turbo (reach 9), so no hop is near its limit.
  - **E3 approved by the user, 2026-12-09:** drawings A-F as drawn, including the tight 3x3 variant, and the three refusals (a burner P next to a K that takes beacons; a burner P needing two near items plus fuel; a burner P in far mode). E4-E7 go ahead against `docs/m2c-frontend-preview.md`.
  - **E4 (two near items at any plant height, one item on both belts):** the front end is now `front_end(geo, n_near)`, with the wide shape (red's, 4 tall and up, plus filler belts at 5 tall) and E3's tight shape (3 tall, two near items). Five shapes are pinned tile for tile against the approved drawings, and red's emission order is unchanged (225 specs byte-identical, `test_confirmed` passes). `check_flow` now follows each input belt from the west edge through belts, undergrounds and splitters (reaches both rows, the first near item enters each riser from the west and the second from the east, no dead end, no belt facing back, no underground side-fed or out of reach), with a mutation per failure. `block_inputs` returns a rate per belt, so a shared item gets two ports, two panels and two rates.
  - **E4 finding (row 4):** plan row 4 (engine units) needs a furnace K, which is E5. But lifting the "two near items need 4-tall plants" limit also lets assembler 3 make big electric poles (iron stick and steel plate near, copper cable K), so the tight shape is proved in the real game now: **29.96/s, lanes 14.93/15.07** at 2 a row (`optimise`), **29.97/s** at 4 a row. Iron stick caps it at 30/s (8 a pole, one 120/s lane a row). Row 4 itself is still due after E5.
  - **E4 finding (row 5 rate):** the plan's 130/s (5 a row, 134.6/s) is the machines' capacity only. A K's three long-handed inserters bring 40 iron plates/s, which is 8 pipe-to-ground/s a K, so six K make **48/s** and 130/s would need 650 plates/s (the sizing has no skeleton for it). The proof uses **40/s**: 5 a row, speed-3 in both machines, iron plate on both belts at 200/s (K) and 100/s (P), **measured 48.00/s, lanes 24/24**.
  - **E4 finding (red):** assemblers can now make advanced circuits too, but only the electromagnetic plant array reaches 240/s (one skeleton passes the 98% bound), so red's pick is unchanged and its 24 legacy variants too.
  - **Open (for F):** `sizing` has no link for the input belts' supply (a near item rides one lane a row, 120/s; the far item 120/s a row), so a request past that is only caught by the harness. Big poles at 30/s sit exactly on it (iron stick 240/s over both rows).
- **2026-12-09, E5 done (no near items, furnaces, and blocks with no beacons).** Furnaces are built as P and K (no recipe: they pick it from what's put in, F13, so the role tags carry it), a block can have no near item (drawing B: the far belt only, no riser, no hop), and a block whose machines take no beacons has no band (drawing E): the near and far belts run straight down to row B, the two rows share **one output belt** (row A drops on its far lane, row B on its near one) and there's no east merge, lane reset, east beacon or east pole. `BUILT` is now the electromagnetic plant, assembler 3, 2 and 1, and the electric furnace. Red is byte-identical (225 specs, `test_confirmed`). `_unbuilt` is gone: every pair the scope lists is offered, and `_geos` says which machines build it.
  - **Proofs in the real game (all through `optimise`):** **row 1** (science, assembler 1 both, 2/s): 4 a row, no beacons, 2.00/s crafted, one lane each. **Row 3** (steel from iron ore, electric furnace both, 36/s): 4 a row, **37.08/s**, lanes 18.7/18.7, product furnaces 72% busy (the throttle, as planned). **Row 4** (engine units, assembler 3 over an electric-furnace K, 48/s): 4 a row, two near items at 3x3 through the tight front end, **49.44/s**, lanes 24.8/24.7. All three passed first time.
  - **Finding (the done test now has a rival):** with smelted intermediates buildable, `optimise {"item": "automation-science-pack", "rate": 240}` also tries copper plate made in the block from copper ore, with gear wheels brought in. It ties the gear block on footprint (60x19), is ahead on the power estimate (a furnace K draws less than an assembler 3) and passes at **244.95/s with both lanes at 120/120**, so it is now the unconstrained pick. Its inputs are copper ore 80/s and gear wheels 120/s, not copper and iron plate. The gear block is unchanged and still passes (name it with `"intermediate": "iron-gear-wheel"`). A bare spec keeps meaning what it meant (assembler-made intermediate first), so no earlier spec changed. **Decision for the user at the in-game check (G):** which of the two to test, or whether the optimiser should prefer plates in and out.
  - **Finding (low-rate harness runs):** with belt stacking researched, a run that makes about 2/s reports `delivered` above `crafted` (2.56/s against 2.00/s in the 100 s window, 2.13/s over 300 s, exactly 2.00/s with no research): the sink drains a start-up backlog of about 50 items off the stacked output belt. The verdict judges crafted output, so nothing changes; the proof test judges crafted output and that the two lanes are equal.
  - **Finding (output belt end):** the lane balancer the pipeline adds after the output hit the east pole (at `row.end + 1`, there for the east beacon), so a block with no band leaves that pole out and its belt ends at its last output inserter.
  - **Still open for E6/E7:** mixed rows (K shorter than P), the pole seams, and fuel (burner machines are not built yet: `BUILT` has none). `scope` offers 162 pairs; the static coverage test comes with F.
- **2026-12-09, E6 done (a K shorter than its P).** `_geos` takes any pair whose K is no taller than its P (the foundry joins `BUILT`, static builds only); a taller K is refused ("no taller than P"). The K is top-aligned, the band sits 2 tiles under P, so a K one row shorter is out of every beacon's reach and the solver already counts it at 0 beacons. Two things the shape needed: **the band is pruned to beacons that reach a machine taking effects** (a row that starts with an unbeaconed K, or a P that takes none, would otherwise lay beacons that reach nothing, which `checks.py` rightly rejects; red's band is untouched), and **the east beacon is only for a P that takes beacons** (`Geo.east_ok`).
  - **Static sweep:** every one of the scope's 162 pairs with every machine pair `BUILT` offers (892 builds) builds clean, at rate 1 and at each recipe's maximum rate (the biggest rows). Before the band pruning 359 of the 892 failed on one message ("beacon … reaches no machine"). The coverage test comes with F.
  - **Harness proof of mixed sizes:** electromagnetic plants over assembler 3 cable plants (`advanced-circuit`, 20/s): 3 a row, **27.51/s**, lanes 13.73/13.73, K 100% busy and unbeaconed, P 15%. At full-lane rates the K is too slow (finding 12), so this is a low-rate proof; the plan's row 8 (3x3 over a 2x2 burner K) comes with E7, which brings the burners.
  - **Pole seams:** the wide-pair pole rule needed no change for a 2-wide K (poles at both hand-off gaps cover its 2 columns); the sweep exercises every width pair except the burners, which E7 adds.
