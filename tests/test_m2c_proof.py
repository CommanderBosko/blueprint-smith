"""M2c's proof table (docs/m2c-plan.md): requests the optimiser must build and the headless harness must pass.

Each row is one request through `optimise`, so these cover the whole path: the skeletons, their bound, the staged
search and the harness verdict. Rows are added as the front-end stages that unlock them land (E4-E7).
"""

import pytest

from blueprint_smith import harness, optimise as opt
from blueprint_smith.evaluate import evaluate
from blueprint_smith.pipeline import build

SCIENCE = "automation-science-pack"
A2 = "assembling-machine-2"
A3 = "assembling-machine-3"


@pytest.fixture(scope="module", autouse=True)
def _server():
    try:
        harness.find_server()
    except harness.HarnessUnavailable as e:
        pytest.skip(f"no headless server: {e}")


def _lanes(found):
    (o,) = found.winner.evaluation.result.outputs
    return o


@pytest.mark.harness
def test_done_test_240_science_a_second_passes_in_the_harness():
    """The milestone's done test: `optimise {"item": "automation-science-pack", "rate": 240}`. Eight assembler 3 a row
    with gears in assembler 3s (the assembler 2s block on output at this rate), 1 inserter on every link, 244.7/s
    measured with both lanes full."""
    found = opt.optimise({"item": SCIENCE, "rate": 240})
    assert found.winner is not None
    spec = found.winner.spec
    assert spec["type"] == "plant_array" and spec["item"] == SCIENCE and spec["plants_per_row"] == 8
    assert "product_machine" not in spec  # the default pair, assembler 3 for both
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    o = _lanes(found)
    assert o.produced_rate >= 0.98 * 240
    assert o.lane_rates == pytest.approx([120, 120], rel=0.02)


@pytest.mark.harness
def test_row_2_science_in_assembler_2s_passes_in_the_harness():
    """Plan row 2: 57/s of science with assembler 2 for both machines, 4 a row; 57.5/s measured."""
    found = opt.optimise({"item": SCIENCE, "rate": 57, "product_machine": A2, "intermediate_machine": A2})
    assert found.winner is not None
    spec = found.winner.spec
    assert (spec["product_machine"], spec["intermediate_machine"], spec["plants_per_row"]) == (A2, A2, 4)
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    assert _lanes(found).produced_rate >= 0.98 * 57


POLE = {"item": "big-electric-pole", "rate": 30, "intermediate": "copper-cable", "product_machine": A3,
        "intermediate_machine": A3}


@pytest.mark.harness
def test_two_near_items_at_3x3_pass_in_the_harness():
    """The tight front end (E3's drawing C) in the real game. Plan row 4 (engine units) needs a furnace K, which comes
    with E5, so this stands in for it: big electric poles in assembler 3 eat two near items, iron stick and steel plate.
    Iron stick caps it at 30/s (8 a pole, one lane of 120/s a row): measured 29.96/s with lanes 14.93/15.07."""
    found = opt.optimise(POLE)
    assert found.winner is not None
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    o = _lanes(found)
    assert o.produced_rate >= 0.98 * 30
    assert o.lane_rates == pytest.approx([15, 15], rel=0.02)


@pytest.mark.harness
def test_the_tight_front_end_feeds_four_plants_a_row():
    """The same request at 4 a row: the plan wants the front end proved on long rows, not only the smallest."""
    spec = {"type": "plant_array", **POLE, "plants_per_row": 4, "east_beacon": True, "near_inserters": 2,
            "hand_inserters": 1, "far_inserters": 2, "output_inserters": 1}
    ev = evaluate(build(spec), research="all")
    assert ev.verdict.passed, "\n".join(ev.verdict.problems)
    (o,) = ev.result.outputs
    assert o.produced_rate >= 0.98 * 30
    assert o.lane_rates == pytest.approx([15, 15], rel=0.02)


@pytest.mark.harness
def test_row_5_pipe_to_ground_with_iron_plate_on_both_belts_passes_in_the_harness():
    """Plan row 5, with a rate the block can carry: the plan's 130/s is the machines' capacity (134.6/s at 5 a row),
    but its K's three long-handed inserters bring 40 iron plates/s each, so six K make 48/s and 130/s would need
    650 plates/s. At 40/s: 5 a row, speed-3 in both machines (neither recipe takes productivity), measured 48.00/s."""
    found = opt.optimise({"item": "pipe-to-ground", "rate": 40, "product_machine": A3, "intermediate_machine": A3})
    assert found.winner is not None
    assert found.winner.spec["plants_per_row"] == 5
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    o = _lanes(found)
    assert o.produced_rate >= 0.98 * 40
    inputs = [p for p in found.winner.built.ports if p.role == "input"]
    assert [p.item for p in inputs] == ["iron-plate", "iron-plate"]
