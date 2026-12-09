"""M2c coverage (docs/m2c-plan.md, verification 6): every pair the scope offers builds statically, with the machine
combinations rotated so that each one a pair can run is built at least once.

Static only: a build proves the geometry and the flow checks, not throughput. The harness proofs are in
test_m2c_proof.py. Three classes of pair never get one (decisions 1 and 3): the foundry, the 4x4-over-3x3 pairs (every
one is K-starved) and the 11 pairs that need over 64 K per P.
"""
import pytest

from blueprint_smith import machines, scope
from blueprint_smith.generators import plant_array as pa
from blueprint_smith.pipeline import build

PAIRS = scope.eligible_pairs()


def _plan() -> list[tuple[scope.Pair, pa.Geo]]:
    """One machine pair per scope pair, taking a combination not yet built if the pair offers one and rotating
    through its machine pairs otherwise; then one more build for each combination the rotation never reached, with the
    first pair that offers it."""
    built: set[tuple[str, str]] = set()
    plan = []
    for i, pair in enumerate(PAIRS):
        geos = pa._geos(pair)
        fresh = [g for g in geos if (g.product, g.intermediate) not in built]
        geo = fresh[0] if fresh else geos[i % len(geos)]
        built.add((geo.product, geo.intermediate))
        plan.append((pair, geo))
    for combo in sorted({(g.product, g.intermediate) for pair in PAIRS for g in pa._geos(pair)} - built):
        pair, geo = next((p, g) for p in PAIRS for g in pa._geos(p) if (g.product, g.intermediate) == combo)
        plan.append((pair, geo))
    return plan


PLAN = _plan()


def _spec(pair, geo, **more) -> dict:
    return {"type": "plant_array", "item": pair.product, "intermediate": pair.intermediate,
            "product_machine": geo.product, "intermediate_machine": geo.intermediate, **more}


def test_every_scope_pair_offers_a_machine_pair():
    assert len(PAIRS) == 162
    assert all(pa._geos(pair) for pair in PAIRS)


def test_the_rotation_builds_every_combination_the_scope_can_run():
    """Every machine pair `_geos` offers for some pair is built at least once. Of the plan's 25 electric combinations
    all but three are: an assembler over an electromagnetic plant has a K taller than its P, which is refused."""
    offered = {(g.product, g.intermediate) for pair in PAIRS for g in pa._geos(pair)}
    built = {(g.product, g.intermediate) for _, g in PLAN}
    assert built == offered
    missing = scope.machine_combinations() - built
    assert missing == {(p, "electromagnetic-plant") for p in
                       ("assembling-machine-1", "assembling-machine-2", "assembling-machine-3")}
    assert all(machines.info(k).height > machines.info(p).height for p, k in missing)


@pytest.mark.parametrize("pair, geo", PLAN, ids=[f"{p.product}|{p.intermediate}|{g.product}|{g.intermediate}"
                                                  for p, g in PLAN])
def test_a_pair_builds_at_the_smallest_rate_and_in_a_wider_block(pair, geo):
    """A rate of 1 a second gives the smallest block the pair can have, and four plants a row exercises the pole seams
    and the hand-off gaps. A one-plant row is the only thing refused: a burner K that takes its fuel from the near belt
    has no column left for its long-handed inserter there."""
    build(_spec(pair, geo, rate=1))
    build(_spec(pair, geo, plants_per_row=4))
