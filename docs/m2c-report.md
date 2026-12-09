# M2c comparison report and readiness table

Produced 2026-12-09 by `blueprint-smith compare` (every row is one `optimise` request through the headless harness, 2.0.77, legendary quality, everything researched; the requests are `compare.REQUESTS`, the same ones `tests/test_m2c_proof.py` runs). It is the input to two decisions that are the user's: whether to build a second layout (one K feeding many P), and whether the readiness table below is right.

## The table

| | P over K | built | P | K | K use (min / mean / max) | one K feeding many (K, tiles) |
|---|---|---|---|---|---|---|
| done test | assembling-machine-3 over electric-furnace | 60x19 = 1140 | 16 | 8 | 47% / 52% / 60% | 4 K, 950 (83%) |
| done test, gears in the block | assembling-machine-3 over assembling-machine-3 | 60x19 = 1140 | 16 | 8 | 9% / 10% / 12% | 1 K, 808 (71%) |
| row 1 | assembling-machine-1 over assembling-machine-1 | 33x15 = 495 | 8 | 4 | 26% / 26% / 26% | 2 K, 412 (83%) |
| row 2 | assembling-machine-2 over assembling-machine-2 | 39x19 = 741 | 8 | 4 | 13% / 14% / 16% | 1 K, 556 (75%) |
| row 3 | electric-furnace over electric-furnace | 39x19 = 741 | 8 | 4 | 100% / 100% / 100% | 4 K, 741 (100%) |
| row 4 | assembling-machine-3 over electric-furnace | 39x19 = 741 | 8 | 4 | 106% / 107% / 107% | 4 K, 741 (100%) |
| row 5 | assembling-machine-3 over assembling-machine-3 | 45x19 = 855 | 10 | 6 | 35% / 36% / 38% | 3 K, 695 (81%) |
| row 6 | stone-furnace over stone-furnace | 32x13 = 416 | 10 | 6 | 98% / 102% / 102% | 6 K, 416 (100%) |
| row 7 | steel-furnace over steel-furnace | 32x13 = 416 | 10 | 6 | 98% / 98% / 98% | 6 K, 416 (100%) |
| row 8 | assembling-machine-3 over steel-furnace | 42x20 = 840 | 10 | 6 | 107% / 107% / 107% | 6 K, 840 (100%) |
| mixed sizes | electromagnetic-plant over assembling-machine-3 | 36x21 = 756 | 6 | 4 | 99% / 100% / 101% | 4 K, 756 (100%) |

- **built** is the footprint of the winner (the bounding box without the input panels), **P** and **K** are the machines in it (both rows), and **K use** is the share of its capacity each K used over the harness window: the items per second it handed on over what it can make flat out, with its beacons, modules and quality as the harness measured them.
- **one K feeding many** is an estimate, not a design: the K count that the block's whole hand-off needs at one K's capacity (each K counts for at most its capacity), and the machines' own area at that count times the overhead of the block that was built (its footprint over its machines' area). A real layout of that kind has its own belts and hand-off geometry, so read the percentage as a direction. How it is worked out is in `compare.py`'s docstring.
- A K reading a few percent over 100% (rows 4, 6 and 8) is the window's rounding: an inserter's hand is up to 16 items, and a K-limited block hands them on in lumps.

## What it says

- **K-limited rows (3, 4, 6, 7, 8 and the mixed sizes):** each K is at 100% and the P wait on it, so one K feeding many would need the same K count and save nothing (100% in every one). These rows prove the geometry, the fuel lanes and the mixed sizes. They are no case for a second layout.
- **K-idle rows (the done test, 1, 2 and 5):** here the K are mostly idle, so the block pays for machines it doesn't use. The worst is the done test with the gear wheels made in the block: **eight gear assemblers at 10%**, where one would do the work, and the estimate is 808 tiles against 1140 (71%, 332 tiles less). Row 2 is the same shape (14%, 75%), then row 5 (36%, 81%), row 1 (26%, 83%) and the done test with the furnace K that the optimiser now picks (52%, 83%).
- **The two done-test picks.** The unconstrained request picks the block with copper plates smelted in electric furnaces (inputs copper ore and gear wheels), and it passes at 244.95/s; the gear block (inputs copper and iron plate) passes at 244.7/s. They are the same size (60x19). The furnace block uses its K five times as much (52% against 10%), which is the one thing in this report that tells them apart; which one the in-game check should build is still open (see the plan's E5 progress entry).
- **Why about half as many K as P.** Every K stands between two P and hands to both, so a block has about half as many K as P (4 to 8 in the science block, 6 to 10 where a row holds five P). That is what a layout with one K feeding many would change.

## Decision for the user: a second layout?

The plan left this to the report: build a layout where one K feeds several P, or stay with the one that exists.

- **Not now (recommended).** The saving is 17-29% of the footprint, and only in the blocks whose K is mostly idle: the cheap-intermediate cases (science, row 2). In every K-limited block there is none. It needs a new hand-off geometry (K to several P, probably by belt), which is a new tile-exact design with its own in-game risk, and nothing has been tested in-game yet beyond the science pick. Look at the in-game result first.
- **Build it for the K-idle cases.** The 29% on the gear block is the biggest, and the estimate has the K at 1 for the whole block. It would be a new generator, or a mode of this one, with its own preview, as the front end had.

## Readiness table (for sign-off)

What each deferred item would touch, against the code as it stands on `v2-m2c` after E7.

| Deferred item | Code that would change | Extension or rewrite |
|---|---|---|
| Fluids | `scope._problems` rejects any fluid ingredient or result (`scope.py:184`); `effects.py` drops fluids from the ingredient rates (`effects.py:295`); a new port kind and an infinity-pipe feed in the harness; pipes beside the machines | rewrite of the row spacing |
| Fission and fusion | heat and fluid machines outside the plant-array pattern | a new generator |
| Gleba | `scope.py` (surface, spoilage); a biochamber in `machines.py`; the harness needs spoilage timers | extension |
| Intermediates from 2+ items | `Recipe.far: str` (`plant_array.py:342`, and `scope.Pair.far`, `scope.py:85`) becomes a tuple; far mode already merges two items onto the far belt's lanes (fuel does) | extension |
| Chains of intermediates | `row_layout` (`plant_array.py:204`) becomes a tree, not P > K < P | rewrite |
| Arrays with no intermediate | `recipe_for` (`plant_array.py:436`) with no K; a P-only `row_layout` | extension |
| 3+ near items | the near belt has two lanes, so a second near belt or row (`scope.MAX_NEAR = 2`) | rewrite of the input side |
| A second layout (one K feeds many) | a new hand-off geometry; the K count from `sizing`; decided from the table above | a new layout |
| A beacon for a K shorter by 2 | the notch under K (rows `Hk..Hp`), only needed for a foundry P over a 3x3 K | extension |
| A growth floor by items per craft | `verdict.growth_max` and `GROWTH_MAX` (`verdict.py:35-44`), once a recipe makes more than 3 items a craft | extension |
| A burner P next to a K that takes beacons, or a burner P with two near items | `_refusal` (`plant_array.py`); neither is reachable with the machines built (every burner is a 2x2 furnace) | extension, if a machine that takes beacons is that small |
| A different fuel on the belts | the `fuel` spec key already takes any fuel the burners accept; the harness feeds it without limit | none |
