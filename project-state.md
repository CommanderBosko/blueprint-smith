# Project State

## Current Project State

_Older blocks are in [project-state-archive.md](project-state-archive.md)._

**2026-12-09 (close): M2c is built on branch `v2-m2c` (pushed by this close, no PR). Paused at the user's request, with one change half-landed and the in-game check not started.**
- **Built and passing (full suite 1379 passed, 2 xfailed at `af48ca6`, ruff clean, red block byte-identical across 225 specs):** the plant array for any machine pair and any one-item intermediate (E1–E7). All six front-end drawings are pinned tile for tile (the user approved the E3 preview with "approved"), burner furnaces get fuel in near and far mode, a K can be shorter than its P, and all 162 scope pairs build. The done test and proof rows 1–8 pass the headless harness. `blueprint-smith compare` and `docs/m2c-report.md` are written, and `docs/techniques.md` has T13–T17 and F31–F37.
- **The user's four decisions (2026-12-09):** skip the second layout; the readiness table is signed off; a block whose output lanes are full and moving is exempt from the blocked-on-output bar; the in-game check should use "yellow science".
- **Half-landed (the WIP commit of this close):** the lanes-full exemption (`OutputMeasure.lane_capacity`, `LANE_FULL`, `lanes_full` in `harness/verdict.py`, 13 tests in `tests/test_verdict_full_lanes.py`). The quick suite and ruff pass, but **the full harness suite has not been run since**, and it changes the optimiser's science pick (see Known Issues), so `tests/test_m2c_proof.py`'s two done tests should be expected to fail until updated.
- **Yellow science can't be built.** It is the utility pack, and `scope.pairs_for` raises for it (no one-ingredient intermediate; processing unit takes a fluid). Red (automation) and military are the only science packs in scope. The user hasn't been told which they should pick; ask.
- **Nothing from M2c has been checked in-game.** Burners, mixed machine sizes and the new front ends are headless-only.

**2026-10-13 (close): M2c is scoped. The user confirmed its brief (`docs/m2c-brief.md`) after an interview and an independent review. No code changed.**
- **M2c:** `plant_array` for any machine and any one-item intermediate. `optimise` with just an item and a rate tries each capable electric machine (assembler 1/2/3, EM plant, electric furnace, the foundry for belts) and every one-item ingredient that can be made in-block, and footprint picks. Stone and steel furnaces only on request, with fuel on a belt.
- **Done test:** `optimise {"item": "automation-science-pack", "rate": 240}` passes the harness and the user's in-game check. Seven proof requests pass the harness at 4+ product machines a row, and every in-scope recipe builds statically. The red and green blocks and their picks don't change.
- **Docs:** `PROJECT_BRIEF.md`'s v2 section has an M2c summary and done criteria. `CLAUDE.md`'s Status points at M2c, and its stale "commit and PR `v2-red-circuits`" line is fixed.
- **Tests:** unchanged, 644 pass and 1 is a strict xfail (no code touched).

**2026-10-12 (close): M2, M2b and CI are all merged to `main` (`6f24bcf`), and CI is green. The user picked the next milestone, generalising `plant_array`, but paused its scoping interview before the first question.**
- **Merged since the last close** (all with merge commits; only `main` is left, locally and on GitHub):
  - #6: the project's `/ingame-test` skill, plus a tighter `/secret-scan`.
  - #7: piece F, the optimiser.
  - #8: the output-growth exemption for machines that feed only machines.
  - #9: M2b, the red circuit plant array, input labels and output balancers.
  - #10: CI.
- **CI (`.github/workflows/ci.yml`)** runs on every push to `main` and every PR. The first run on `main` passed all three jobs:
  - `lint` (ruff, errors only) and `quick` (`-m "not harness"`) run on GitHub's runners.
  - `harness` runs the full suite on the self-hosted runner `factorio`, on the user's gaming machine: 644 passed, 1 xfailed.
- **The runner** is defined in `~/NixOS/hosts/gaming/github-runner.nix`, committed there as `3f3cf9e`. Jobs run as a sandboxed dynamic user with no `/home`, apart from the server dir mounted read-only, and they find the server through `$BPS_FACTORIO_SERVER`. `BPS_REQUIRE_HARNESS=1` fails any skipped test.
  - A PR from a fork waits for the user's approval before any workflow runs, for anyone without write access (`all_external_contributors`).
- **Golden snapshots (`tests/test_confirmed.py`):** 7 fixtures pin every in-game-confirmed layout entity for entity, wires included. They run in about 3 s with no harness. To re-pin: `BPS_UPDATE_SNAPSHOTS=1`.
- **Next milestone (user, 2026-10-12):** make `plant_array` take any machine and any in-block intermediate. Today it only handles electromagnetic plants with copper cable. Nothing is settled yet: the why, the done-test recipe, the rate, and whether the red block must stay identical. The facts gathered for the interview are in memory (`project_next-milestone-plant-array.md`).
- **Tests:** 644 pass and 1 is a strict xfail (`.venv/bin/pytest -q`).

**2026-10-12 (latest): M2b is done (merged as PR #9). `blueprint-smith optimise` turns "fill a turbo belt of red circuits" into a two-row plant array that passes the harness and ran at 240/s in the user's game.**
- **In-game spot-check (2026-10-12):** "It shows 240.5/s with both lanes full. The balancer works. The display panels are placed perfectly." The Rate Calculator's 240.5/s is exactly the solver's 2 × 120.27 (F19, F21, F24).
- **`plant_array`:** generic over the recipe. Each red plant gets cable by direct insertion from a cable plant beside it, two mirrored rows share one beacon row, and the cable plants reach copper with long-handed inserters (T7–T10). It's 42×21 before the pipeline's ends.
- **The user's in-game copy cut resources in three places, now in the generator** (their exported string, diffed tile by tile: the generated block matches it entity for entity):
  - copper hops under both near belts in one go;
  - row B's near items merge as they surface;
  - both outputs side-load a middle belt.
  - That's 4 undergrounds and 5 belts fewer.
- **Every block now gets two ends from the pipeline:** a display panel showing each input's item, 2 tiles out (P3), and a lane balancer after each belt output (P4, T11). Both are the user's, both are confirmed in-game, and both apply to all four generators.
- **Then a fourth change, the lane reset (T12):** the user saw the output inserters waiting on a full lane and added T1's priority splitter and side-load halfway along each output belt. It's in the generator, which matches their blueprint entity for entity.
- **Harness:** 240.55/s crafted, 240.00/s delivered, lanes 120.00/120.00, no red plant blocked. Before the reset it was 238.09/s with 1.1% blocked.
- **1 output inserter a plant is enough with the reset** (user, in-game, 2026-10-12). The harness's growth bar had failed it on 4 items, which over 6× the window turned out to be a 16-item hand's swing, not a backlog. The bar now allows for the biggest hand unloading a machine, and `optimise` picks 1 a plant (8 stack inserters fewer).
- **Tests:** 631 pass and 1 is a strict xfail (`.venv/bin/pytest -q`, about 140 s).

**2026-10-12 (later): M2 piece F, the optimiser, is built on branch `v2-m2-f`. `blueprint-smith optimise` turns "fill a turbo belt of green circuits" into an 11×11 blueprint that passes the harness, and it worked in the user's game. That completes M2's definition of done. F is merged (PR #7).**
- **In-game spot-check (2026-10-12):** "It worked well." The user's screenshot shows both output lanes full, the north copper inserter feeding the cable plant, and the single iron inserter keeping up.
- **The user's tweak, now in the generator (T5):** the stub inserters sit at the east end of the plant's top edge, and the stub starts under the first one. That's 3 belt tiles instead of 5. `check_flow` enforces it, with mutation tests.
- **Scope (user):** the optimiser and a second layout, built together by two sub-agents in parallel.
- **Second layout (user approved): `circuit_block` with `copper: "north"` (T6).** Copper comes down into the cable plant from beside the substation, which takes the block from 13×11 (143 tiles) to 11×11 (121). At 240/s the machines and beacons can't shrink, so input routing is the only footprint lever. Harness: 239.74/s crafted, lanes 120/120. West stays the default.
- **Registry:** `register(..., variants=, research=)`. `circuit_block` declares `research="all"`, and `evaluate`/`build --evaluate` now default to it.
- **`optimise.py`:** builds every variant, ranks by footprint then estimated power, and runs the harness best-first in parallel batches. The real run took 17 s and 8 harness runs, and chose north with iron 1, cable 3, east 2 and north 2 inserters: 240.01/s, lanes 120/120. It's saved in the session scratchpad and is handed over via `/ingame-test`.
- **Tests:** 535 pass and 1 is a strict xfail (`.venv/bin/pytest -q`, about 85 s).

## Current Goals

- **M2c** (`docs/m2c-brief.md`, plan `docs/m2c-plan.md`): built on `v2-m2c`. Left: settle the pick change from the lanes-full exemption, update the done tests and the report, the user's in-game check of a science block, a fixture in `tests/fixtures/confirmed/`, then a PR (merge commit; delete branches only when the user says).
- **Deferred, each required eventually** (user: "You're going to have to be ready for anything"): fluids, fission, fusion, Gleba, intermediates made from 2+ items and chains of them, arrays with no intermediate, 3+ near items, and a second plant-array layout (the user chose to skip it for M2c, 2026-12-09, so it stays deferred).
- **CI done (2026-10-12):** every push to `main` and every PR runs lint, the quick tests and the full harness suite. Snapshots pin each in-game-confirmed layout.
- **M2b done (2026-10-12):** "fill a turbo belt of red circuits" goes through `optimise` to a passing plant array, and it ran at 240/s in the user's game.
- **M2 done (2026-10-12):** "fill a turbo belt of green circuits" goes through `optimise` to a passing blueprint, and that pick worked in the user's game.
- **Long term:** M3 (learning from existing blueprints) and M4 (freeform placement) are stretch goals. The logistics and power & fluids generators are paused.
- **Still open from v1:** 2 more `steel_column` samples to reach the brief's 3 per type.

## Recent Decisions

_Older entries are in [project-state-decisions-archive.md](project-state-decisions-archive.md)._

- **M2c build decisions** (user, 2026-12-08/09):
  - **The plan, as recommended:** all seven decisions, including a `no_fuel` failure bar in the harness (amends P2: the harness feeds fuel without limit, so any tick without it is the layout's fault), roles by entity tag, and static-only foundry. The E3 ASCII front-end preview was approved ("approved") before any front-end code, which is why every drawing is a tile-for-tile golden.
  - **Skip the second layout** (one K feeding many P). The report found it saves 17–29% of footprint only on rows where the K is mostly idle and nothing where the K is the limit. **Readiness table signed off.**
  - **Full lanes are acceptable** ("if the lanes are moving and full, that's acceptable"): the blocked-on-output bar doesn't apply when every output has both lanes at 98% of a lane. I read it as the blocked bar only, so growth, fuel and the output rate still judge. Why: the 240/s science block (and red) make slightly more than their belt carries, so their last plants block 15–17% in steady state and pass the 5% bar only because the harness measures early.
- **Harness windows** (mine, 2026-12-09): a longer global window failed the science done test (the capacity-bound block blocks more the longer it runs), and a per-machine "hand lump" allowance was vacuous at 3.2/s. So only furnace lines get 30 of their craft cycles (they craft in step and deliver in hands of 16); assembler lines keep 10.
- **Long-handed drops land exactly on a 2×2 furnace's collision edge** (1.7 tiles), so `checks.entities_at` looks 1e-6 toward the inserter. 642 burner builds failed on this before.
- **Fuel:** a burner product machine gets fuel on the near belt (K takes it through an ordinary inserter), a burner K under an electric P gets it on the far belt's second lane (drawing D). A fuel inserter takes a column, so a one-plant burner row is refused.

- **M2c's scope** (user, 2026-10-12/13, every decision confirmed explicitly; full list in `docs/m2c-brief.md`):
  - **Why:** toward the v2 goal, plain-word requests for more products without a generator per recipe.
  - **Machines:** any non-fluid electric machine. I'd recommended just assembler 3 + EM plant. Burner furnaces only when asked, never a default. P and K may be different machines and sizes.
  - **In-block intermediate:** the optimiser tries every qualifying one-item ingredient, smelted ones included, against my recommendation of plates on belts. So the science pick may ask for copper ore, and done 1 doesn't pin gears.
  - **Machine:** footprint picks, v2's rule. Speed-3 goes in machines whose recipe refuses productivity (F25).
  - **Layout:** stays P > K < P. Whether to add a second layout (one K feeding many) is decided from a comparison report, and if it comes, it's the next milestone.
  - **Regression:** existing confirmed fixtures, the red pick and the green pick (`circuit_block`'s 11×11) don't change. A science fixture is added after the in-game check.
  - **Proof:** 7 harness requests at 4+ product machines a row, a static build of every in-scope recipe, and only science in-game.
- **The next milestone is generalising `plant_array`** (user, 2026-10-12). The alternatives passed over were unpausing fluids, scoping M3/M4, and having the harness load the user's mods.
- **The harness job runs on a self-hosted runner** (2026-10-12), because factorio.com answers 403 to the server download from GitHub's runners. Lint and the quick tests stay on GitHub's runners.
- **Runner jobs can't act as the user** (from the NixOS session's review of the runner spec, agreed 2026-10-12). A fork's PR can edit `ci.yml`, including an `if:` guard, so the guard alone isn't enough. Jobs therefore run as a sandboxed dynamic user that sees only a read-only server dir, and fork PRs need approval. That's why tests must never find game files through `Path.home()`.
- **A skipped harness test fails CI** (`BPS_REQUIRE_HARNESS=1`). Without the server, a plain `pytest` passed with all 55 harness tests skipped.
- **Confirmed layouts are pinned by golden snapshots.** A change can keep every property test green and still move a confirmed block, and the snapshots catch that. Re-pinning means re-testing in-game too (`docs/techniques.md` checklist item 8).

## Known Issues / Tech Debt

- **The lanes-full exemption changes the optimiser's science pick, and the user hasn't seen it.** Both `{"item": "automation-science-pack", "rate": 240}` and the `"intermediate": "iron-gear-wheel"` form now pick assembler 3 over assembler 2 with an east beacon: 60×19, 119.92 MW, 239.74/s crafted (99.9%), the worst plant blocked 24.9%. It used to fail on blocking, so the furnace block (120.97 MW, 244.95/s) or the all-assembler-3 gear block (140.85 MW) won; ties on footprint go to lower power. Either accept it or narrow the exemption (for example, to a block that crafts at least the target). `tests/test_m2c_proof.py`'s two done tests, `tests/test_compare.py` and `docs/m2c-report.md` still describe the old pick.
- **`sizing` doesn't model the input belts' supply** (a near item rides one lane a row, 120/s; a far item 120/s a row), so a request past that is caught only by the harness.
- **Out of scope by design:** logistic, chemical, production and utility science (their intermediates take 2+ items or a fluid).
- **Not in-game yet:** burner furnaces, mixed machine sizes and the five new front ends; `docs/techniques.md` marks them headless-only.
- **Branches `worktree-agent-*` from M2c's pieces A–D are kept**; delete them only when the user says.

- **Inserter rates are measured for legendary stack inserters only.** At another `quality`, `circuit_block`'s defaults and warnings use the legendary numbers, and only the harness knows.
- **The machine→machine blocking exemption hides an under-sized hand-off** (from the PR #4 review). With `cable_inserters: 1` the verdict fails only on the output rate and no longer names the cable plant or its link. F doesn't need that, because variants are sized by the solver.
- **The chosen 240/s block runs iron at 0.2% headroom:** 1 inserter carries 87.47/s against 87.27/s needed. It worked in-game on 2026-10-12. If it ever starves, the next-best variant (2 iron inserters) has the same footprint and draws 0.84 MW more.
- **The optimiser ranks by footprint and power only, so it can't see belt counts.** The user's stub tweak saved 2 belts without changing either. The generator now builds the short stub itself, but a future layout choice that only saves materials would tie on the JSON tie-break.
- **`circuit_block`'s `check_flow` doesn't check belt continuity:** a missing iron, stub or output belt tile passes statically and only the harness catches it.
- **Smaller review follow-ups:** `tests/test_ports.py` lost its exact-port-count and default-belt assertions for the M1 generators; the verdict silently exempts non-working statuses other than idle (`no_recipe`, `invalid`); `_where` and the belt stack limit (4) are duplicated across modules.
- **Untested:** whether empty or unpowered beacons count toward a machine's beacon number N (`effects.py` assumes they do), exact .5 ties in the 2.0 rounding, and mixed beacon types.
- **draftsman 3.3.1 gaps still open:** `generate_power_connections(only_axis=True)` never wires a 2×2 pole to a 1×1 pole, and `power_coverage` ignores quality's effect on pole reach, which is conservative. D covered modules, undergrounds and beacon reach.
- **The pre-T1 steel jam doesn't reproduce in the harness** (strict xfail). Low priority, because no generator builds that layout any more.
- **Copper 30/s still needs the user's in-game look** at whether the bottom furnaces are blocked. The harness says they aren't.
- **Mods gap:** the harness runs vanilla plus Space Age, but every in-game confirmation was in the user's modded game. So far the two agree, circuit block included.
- **Untested:** loading the user's mods into draftsman (it overwrites the vanilla data in the venv), and a round trip against a real blueprint from `~/.factorio/blueprint-storage-2.dat`.
- Pyright shows draftsman typing noise in the editor; runtime and pytest are fine.
- `spike/` holds throwaway scripts, including the harness spike.

## Next Steps

**Session 2026-12-09 next steps (resume at the end of `docs/m2c-plan.md`'s progress log, "Where we left off"):**
1. Ask the user which science they meant by "yellow" (red automation is the done test; military is the other one in scope). Utility can't be built.
2. Run `.venv/bin/pytest -q -m harness tests/test_m2c_proof.py tests/test_compare.py tests/test_optimise.py` to list what the exemption moved. Decide with the user: accept the assembler-3-over-assembler-2 pick, or narrow the exemption. Update the two done tests and regenerate `docs/m2c-report.md` (`blueprint-smith compare -o docs/m2c-report.md`, about 2 minutes).
3. Add a harness test that runs the 240/s science block with a long warm-up (the old 15–17% blocked case) and passes now, with a mutation that judges it without `lane_capacity`.
4. Write the user's four answers into `docs/techniques.md` (the open question near line 451 and H1), `docs/m2c-plan.md` (the decision near line 205), `docs/m2c-report.md`, `CLAUDE.md` Status and `PROJECT_BRIEF.md`, replacing the "waiting on the user" lines.
5. Run `BPS_REQUIRE_HARNESS=1 .venv/bin/pytest -q` (about 7 minutes) and `.venv/bin/ruff check`, then commit.
6. Hand the science block to the user with the `ingame-test` skill; after their result, pin a fixture in `tests/fixtures/confirmed/` and update the status of every technique entry it exercised.
7. Open the PR for `v2-m2c` when the user asks (merge commit; delete branches only on their say-so).
8. Still owed to the user in-game from v1: re-check copper 30/s for blocked bottom furnaces, and run 2 more `steel_column` samples (a full red belt of ore at 6 steel/s with 48 pairs, and a small odd count such as 5 pairs).
