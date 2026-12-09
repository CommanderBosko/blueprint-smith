"""M2c's proof table (docs/m2c-plan.md): requests the optimiser must build and the headless harness must pass.

Each row is one request through `optimise`, so these cover the whole path: the skeletons, their bound, the staged
search and the harness verdict. Rows are added as the front-end stages that unlock them land (E4-E7).
"""

import pytest

from blueprint_smith import harness, optimise as opt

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
