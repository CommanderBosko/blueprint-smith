"""M2c's proof table (docs/m2c-plan.md): requests the optimiser must build and the headless harness must pass.

Each row is one request through `optimise`, so these cover the whole path: the skeletons, their bound, the staged
search and the harness verdict. Rows are added as the front-end stages that unlock them land (E4-E7).
"""

import pytest

from blueprint_smith import harness, optimise as opt
from blueprint_smith.evaluate import evaluate
from blueprint_smith.pipeline import build

SCIENCE = "automation-science-pack"
A1 = "assembling-machine-1"
A2 = "assembling-machine-2"
A3 = "assembling-machine-3"
EF = "electric-furnace"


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
    """The milestone's done test: `optimise {"item": "automation-science-pack", "rate": 240}`, with the gear wheels made
    in the block (E2's pick): eight assembler 3 a row with gears in assembler 3s (the assembler 2s block on output at
    this rate), 1 inserter on every link, 244.7/s measured with both lanes full. It takes copper and iron plates."""
    found = opt.optimise({"item": SCIENCE, "rate": 240, "intermediate": "iron-gear-wheel"})
    assert found.winner is not None
    spec = found.winner.spec
    assert spec["type"] == "plant_array" and spec["item"] == SCIENCE and spec["plants_per_row"] == 8
    assert "product_machine" not in spec  # the default pair, assembler 3 for both
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    o = _lanes(found)
    assert o.produced_rate >= 0.98 * 240
    assert o.lane_rates == pytest.approx([120, 120], rel=0.02)
    assert {p.item for p in found.winner.built.ports if p.role == "input"} == {"copper-plate", "iron-plate"}


@pytest.mark.harness
def test_done_test_240_science_with_the_optimiser_free_to_smelt_passes_too():
    """E5 lets a furnace be the intermediate machine, so the unconstrained request also finds copper plates smelted in
    the block from copper ore, with the gear wheels brought in. It ties on footprint (60x19) and is ahead on the power
    estimate, so it's the pick: 244.95/s with both lanes full. Whichever wins, it must pass and fill both lanes."""
    found = opt.optimise({"item": SCIENCE, "rate": 240})
    assert found.winner is not None
    spec = found.winner.spec
    assert spec["item"] == SCIENCE and spec["plants_per_row"] == 8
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


@pytest.mark.harness
def test_row_1_science_in_assembler_1s_has_no_beacons_and_passes_in_the_harness():
    """Plan row 1: assembler 1 takes no beacons, so there's no band and the rows share one output belt. 4 a row, 2.0/s
    crafted (3 a row make 1.5), one lane each. At this low rate the sink also drains a start-up backlog of about 50 packs
    on the stacked output belt (delivered 2.56/s over the 100 s window, 2.13/s over 300 s, exactly 2.0/s without
    belt stacking), so the lanes read 1.28 each; the verdict judges crafted output, and so does this."""
    found = opt.optimise({"item": SCIENCE, "rate": 2, "product_machine": A1, "intermediate_machine": A1})
    assert found.winner is not None
    assert found.winner.spec["plants_per_row"] == 4
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    assert not [e for e in found.winner.built.blueprint.entities if e.name == "beacon"]
    o = _lanes(found)
    assert o.produced_rate >= 0.98 * 2
    assert o.lane_rates[0] == pytest.approx(o.lane_rates[1], rel=0.02) and sum(o.lane_rates) >= 0.98 * 2  # one each


@pytest.mark.harness
def test_row_3_steel_in_electric_furnaces_has_no_near_item_and_passes_in_the_harness():
    """Plan row 3: steel from iron ore through two electric furnaces, no near item. The product furnaces run at about
    70-75% (one K makes less iron than two P could eat): 37.08/s measured, lanes 18.7/18.7."""
    found = opt.optimise({"item": "steel-plate", "rate": 36, "intermediate": "iron-plate", "product_machine": EF,
                          "intermediate_machine": EF})
    assert found.winner is not None
    assert found.winner.spec["plants_per_row"] == 4
    assert [p.item for p in found.winner.built.ports if p.role == "input"] == ["iron-ore"]
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    o = _lanes(found)
    assert o.produced_rate >= 0.98 * 36
    assert o.lane_rates == pytest.approx([18, 18], rel=0.05)


@pytest.mark.harness
def test_row_4_engine_units_over_a_steel_furnace_pass_in_the_harness():
    """Plan row 4: assembler 3 engine units beside an electric furnace that makes the steel, two near items (gears,
    pipes) at 3x3 (the tight front end) and a different machine for K: 49.44/s measured, lanes 24.8/24.7."""
    found = opt.optimise({"item": "engine-unit", "rate": 48, "intermediate": "steel-plate", "product_machine": A3,
                          "intermediate_machine": EF})
    assert found.winner is not None
    assert found.winner.spec["plants_per_row"] == 4
    assert {p.item for p in found.winner.built.ports if p.role == "input"} == {"iron-plate", "iron-gear-wheel", "pipe"}
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    o = _lanes(found)
    assert o.produced_rate >= 0.98 * 48
    assert o.lane_rates == pytest.approx([24, 24], rel=0.05)


@pytest.mark.harness
def test_a_shorter_unbeaconed_k_under_an_em_plant_passes_in_the_harness():
    """E6: electromagnetic plants (4x4) with assembler 3 cable plants (3x3) beside them. The band sits 2 tiles under P,
    so K gets no beacons and is the limit (100% busy against P's 15%): 27.5/s measured for 20/s asked, 3 a row. At
    full-lane rates the throttle is 0.01-0.12 (plan finding 12), so this is a low-rate proof."""
    found = opt.optimise({"item": "advanced-circuit", "rate": 20, "product_machine": "electromagnetic-plant",
                          "intermediate_machine": A3})
    assert found.winner is not None
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    o = _lanes(found)
    assert o.produced_rate >= 0.98 * 20
    assert o.lane_rates[0] == pytest.approx(o.lane_rates[1], rel=0.05)


@pytest.mark.harness
def test_row_6_steel_in_stone_furnaces_takes_its_coal_on_the_near_belt():
    """Plan row 6 (drawing F): iron ore smelted and made into steel in stone furnaces, 5 a row, no beacons, the coal the
    only near item. 1.03/s crafted for 1/s asked; the sink sees a few lumps less over the window (steel comes 5 plates
    at a time)."""
    found = opt.optimise({"item": "steel-plate", "rate": 1, "intermediate": "iron-plate", "product_machine": "stone-furnace",
                          "intermediate_machine": "stone-furnace"})
    assert found.winner is not None
    assert found.winner.spec["plants_per_row"] == 5
    assert [p.item for p in found.winner.built.ports if p.role == "input"] == ["iron-ore", "coal"]
    assert not [e for e in found.winner.built.blueprint.entities if e.name == "beacon"]
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    assert "fuel: 16 burner machine(s), none out of fuel" in found.winner.evaluation.verdict.summary
    o = _lanes(found)
    assert o.produced_rate >= 0.98 * 1
    assert o.lane_rates[0] == pytest.approx(o.lane_rates[1], rel=0.05)


@pytest.mark.harness
def test_row_7_steel_in_steel_furnaces_passes_in_the_harness():
    """Plan row 7: the same block with steel furnaces at 2/s: 2.06/s crafted. A window of 10 craft cycles read 1.95/s
    for it (10 crafts a furnace), so a furnace line is measured over 30 cycles now (evaluate.FURNACE_WINDOW_CYCLES)."""
    found = opt.optimise({"item": "steel-plate", "rate": 2, "intermediate": "iron-plate", "product_machine": "steel-furnace",
                          "intermediate_machine": "steel-furnace"})
    assert found.winner is not None
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    assert [p.item for p in found.winner.built.ports if p.role == "input"] == ["iron-ore", "coal"]
    o = _lanes(found)
    assert o.produced_rate >= 0.98 * 2
    assert o.lane_rates[0] == pytest.approx(o.lane_rates[1], rel=0.05)


@pytest.mark.harness
def test_row_8_low_density_structure_over_steel_furnaces_takes_its_coal_on_the_far_belt():
    """Plan row 8 (drawing D): assembler 3 low density structure over a steel furnace that makes the steel, two near
    items (copper, plastic) and the furnace's coal merged onto the far belt's second lane; K is shorter than P and runs
    unbeaconed. 2.26/s crafted for 2/s asked."""
    found = opt.optimise({"item": "low-density-structure", "rate": 2, "intermediate": "steel-plate", "product_machine": A3,
                          "intermediate_machine": "steel-furnace"})
    assert found.winner is not None
    assert found.winner.evaluation.verdict.passed, "\n".join(found.winner.evaluation.verdict.problems)
    assert [p.item for p in found.winner.built.ports if p.role == "input"] == [
        "coal", "iron-plate", "copper-plate", "plastic-bar"]
    assert "fuel: 6 burner machine(s), none out of fuel" in found.winner.evaluation.verdict.summary
    o = _lanes(found)
    assert o.produced_rate >= 0.98 * 2
    assert o.lane_rates[0] == pytest.approx(o.lane_rates[1], rel=0.05)
