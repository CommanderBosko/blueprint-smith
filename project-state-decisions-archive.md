# Project State Archive — Recent Decisions

Older `Recent Decisions` entries rotated out of [project-state.md](project-state.md) by session-closer, most recent first. Git history holds every pre-rotation version of that file.

- **Ruff gates errors only** (`E4,E7,E9,F`). Pyright isn't gated, because most of its ~78 errors come from draftsman's types.
- **The output-growth bar allows for the biggest hand unloading a machine** (user, 2026-10-12, choosing to make 1 output inserter a plant the default after it worked in-game): a flowing machine's result slots swing by up to that hand.
- **Every input gets a display panel showing its item, 2 tiles out with one free tile between** (P3, user, 2026-10-12, from a screenshot of their own build). The pipeline adds them; they're left out of port tiles, the footprint and the harness's box.
- **Every belt output ends in a lane balancer** (P4/T11, user, 2026-10-12): a splitter, then both halves side-load the middle belt from opposite sides. The pipeline adds it and moves the output port to its end. Generator checks judge the generator's layout before the ends are added.
- **Spend undergrounds and belts sparingly** (user, 2026-10-12, their in-game copy of the red block): one hop under many belts, not many under one; merge two items as soon as they sit side by side (T8); merge two outputs by side-loading from both sides (T9). It's checklist item 12 in `docs/techniques.md`.
- **Machines that unload only into other machines are exempt from the output-growth check too** (user, 2026-10-12). Under direct insertion, their buffer fills to a cap and then they wait, so growth can't jam anything. Before the exemption it falsely failed 2 of 8 good variants in every optimiser run; with it, all 8 pass and the pick is the same (branch `verdict-growth-exemption`).
- **Stub inserters go at the output end of the plant's edge, and the stub starts under the first one** (user, 2026-10-12, an in-game tweak that saves 2 turbo belts). The generator and `check_flow` follow it (T5).
- **F covers the optimiser and a second layout, built together** (user, 2026-10-12). The second layout is `copper: "north"`, approved from an ASCII preview over a vertically stacked alternative of the same size.
- **Variants are solver-feasible without a margin, and the harness decides the borderline ones.** `variants` keeps a spec if its `sizing` bound reaches 98% of the rate, so 1 iron inserter (87.47/s for 87.27/s) is tried even though the static 98% margin warns about it. The harness passed it.
- **Power ranks with a static estimate**, since the harness doesn't measure draw. Inserters count as an upper bound (drain plus both motions every tick, ×quality), and the estimate only breaks footprint ties.
- **Power is never judged** (user, 2026-10-12: "power is not a problem in my save"). Unpowered time is reported only. Saved to memory (`feedback_power-not-judged.md`). The harness-power-not-linked failure stays, because it guards the measurement itself.
- **A machine that unloads only into other machines isn't judged on blocking** (user, 2026-10-12). Under direct insertion, spare capacity shows as `full_output` instead of idle: the circuit block's cable plant read 55% blocked while the block delivered 240/s. A machine unloading onto a belt is still held to 5%.
- **`circuit_block` layout** (user approved, 2026-10-12): one cable plant and one circuit plant with 2 shared beacons. The second output lane comes from a side-load stub (T5), not T1's splitter, because a 4×4 plant has no rows to spare. Copper comes in stacked like iron (user).
- **Each M2 piece gets its own stacked PR** (user's choice), so each reviews on its own.
- **B's measured rates are code, held by tests.** `effects.LEGENDARY_STACK_INSERTER` is checked against the harness, so drift fails. Plant speed is held to 1e-6, not the plan's 1%, because 1% can't see the 2.0 rounding (45.45 versus 45.44 is a 0.014% difference).
- **`effects.py` is separate from `ratios.py`.** It reuses `ratios.recipe_info`, and the M1 generators keep base-speed `ratios`.
- **2.0.77 facts the checks follow** (D, confirmed headless):
  - Hidden entities are marked on their item, not the entity.
  - An underground pairs with the first same-tier underground on its line.
  - Beacon reach is the beacon's footprint grown by 3, overlapped with the machine's collision box.
  - Only a module's bonuses must be allowed.
- **v2 is a search-and-harness optimizer, not a trained ML model** (user, 2026-10-11). The request was "an ML algorithm to optimise blueprints". The interview reduced it to a solver, generator variants and a headless harness as ground truth, with ML used only where it beats those. An independent reviewer's fixes were folded in: numeric bars, footprint defined as bounding-box tiles including the belts (power breaks ties), electromagnetic plants by default, and M3 and M4 moved to stretch. Recorded in the v2 section of `PROJECT_BRIEF.md`.
- **The harness uses the free Linux headless server, not the Steam copy.** The Steam install is the Windows build under Proton. The headless 2.0.77 build needs no login. Each run gets its own write-data dir, because two instances can't share a lock file.
- **Amended P2:** a harness failure fails the build. Builds checked only statically keep throughput as `WARNING:` notes.
- **Output is judged on what the machines crafted**, not on what reaches the sink, and the measurement window scales with the slowest craft cycle.
- **The harness assumes no research by default** (M1 cases). M2 runs pass `research="all"`.
- **Blueprint strings go to the user as a file path or a `wl-copy` command, never retyped in a reply.** A hand-retyped steel string looped and came out corrupted on 2026-10-11.
- **Use draftsman 3.3.1, not 4.0.0.** 4.0.0 can't run its data lifecycle on 2.0.77: the wheel ships `compatibility/defines.lua` but `update.py` wants `compatibility/defines/2.0.lua`. `pyproject.toml` pins `<4`.
- **Warnings are failures.** Draftsman only warns on overlaps and unknown entities, so the pipeline escalates them to `BuildError`.
- **The pipeline wires poles, and `pole_network` checks the wiring.** Pasted blueprints keep only the wires they carry.
- **Flow correctness is per-generator.** The generic checks can't tell a reversed inserter from a correct one, so each generator registers its own `check_flow`.
- **Every generator is designed to use whole belts** (P1): both output lanes full, the whole input belt eaten, no machine blocked.
- Verified: directions N=0 NE=2 E=4 S=8 W=12; underground `max_distance` is 5/7/9/11 in total, not the gap; an inserter's blueprint `direction` is the side it picks up from.
