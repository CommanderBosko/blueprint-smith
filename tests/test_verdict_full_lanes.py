"""The blocked-on-output bar doesn't apply to a block whose output lanes are full and moving (user, 2026-12-09: "if the
lanes are moving and full, that's acceptable"). Judged on synthetic results; the real server runs the 240/s science
block with a long window in test_m2c_proof.py."""
import json
from dataclasses import replace
from pathlib import Path

import pytest

from blueprint_smith.harness.runner import (BuildStatus, HarnessResult, MachineMeasure, OutputMeasure, PowerMeasure,
                                            parse_result)
from blueprint_smith.harness.verdict import LANE_FULL, judge, lanes_full, output_is_the_limit

FIXTURES = Path(__file__).parent / "fixtures" / "harness"
WINDOW = 3600
LANE = 7.5  # items/s one lane of a transport belt carries
BLOCKED_40 = {"working": WINDOW * 6 // 10, "full_output": WINDOW * 4 // 10}
NOTE = "output lanes full and moving: the belt is the limit, so blocked on output isn't judged"


def machine(statuses: dict[str, int], at=(5.0, 5.0), **kw) -> MachineMeasure:
    working = (statuses.get("working", 0) + statuses.get("normal", 0)) / WINDOW
    return MachineMeasure("assembling-machine-2", at, working, statuses, burner=False, **kw)


def output(lanes=(LANE, LANE), cap: float | None = LANE, item="iron-plate", **kw) -> OutputMeasure:
    kw.setdefault("produced_rate", 15.0)  # crafted at target, so only the lanes decide
    return OutputMeasure(item, 15.0, round(sum(lanes) * 60), sum(lanes), list(lanes), lane_capacity=cap, **kw)


def result(*machines: MachineMeasure, outputs=None) -> HarnessResult:
    return HarnessResult(
        build=BuildStatus(0, 0, []), ticks={"warmup": 7200, "window": WINDOW},
        outputs=[output()] if outputs is None else outputs,
        machines=list(machines), power=PowerMeasure(True, 0, 0), series=[], wall={}, raw={})


def test_a_machine_blocked_on_output_passes_when_both_lanes_are_full():
    v = judge(result(machine(BLOCKED_40)))
    assert v.passed, v.problems
    assert NOTE in v.summary
    assert any("most blocked on output 40.0%" in line for line in v.summary)  # still reported, just not judged


def test_the_same_machine_fails_when_the_lanes_are_not_full():
    """Mutation: take the lanes below the bar and the exemption goes."""
    v = judge(result(machine(BLOCKED_40), outputs=[output((LANE * 0.9, LANE * 0.9))]))
    assert v.problems == ["assembling-machine-2 at (5, 5): blocked on output 40.0% of the window (needs <= 5%), "
                          "mostly full_output"]
    assert NOTE not in v.summary


@pytest.mark.parametrize("share, full", [(LANE_FULL, True), (LANE_FULL - 0.001, False)])
def test_the_lane_bar_is_98_percent_of_a_lane_on_both_lanes(share, full):
    both = output((LANE * share, LANE * share))
    assert lanes_full(both) is full
    assert judge(result(machine(BLOCKED_40), outputs=[both])).passed is full
    one = output((LANE, LANE * share))  # one lane at the bar, the other at the belt's limit
    assert lanes_full(one) is full


def test_one_full_lane_is_not_a_full_belt():
    assert not lanes_full(output((LANE, 0.0)))
    assert not judge(result(machine(BLOCKED_40), outputs=[output((LANE, 0.0))])).passed


def test_a_lane_capacity_the_result_doesnt_carry_means_no_exemption():
    assert not lanes_full(output(cap=None))
    assert not judge(result(machine(BLOCKED_40), outputs=[output(cap=None)])).passed


def test_a_lane_count_other_than_two_means_no_exemption():
    assert not lanes_full(replace(output(), lane_rates=[LANE]))
    assert not lanes_full(replace(output(), lane_rates=[]))


def test_an_output_the_harness_didnt_measure_is_not_full():
    assert not lanes_full(replace(output(), measured=False))


def test_with_several_outputs_every_one_must_be_full():
    full, short = output(item="iron-plate"), output((LANE * 0.5, LANE * 0.5), item="copper-plate")
    assert output_is_the_limit([full, full])
    assert not output_is_the_limit([full, short])
    assert not output_is_the_limit([])
    assert not judge(result(machine(BLOCKED_40), outputs=[full, short])).passed


def test_the_exemption_is_for_blocking_only():
    """Backing up, fuel and the output bar still judge a block with full lanes."""
    growing = judge(result(machine({"working": WINDOW}, output_growth=4)))
    assert growing.problems == ["assembling-machine-2 at (5, 5): output backing up, 4 more items waiting in it than "
                                "when the window opened"]
    dry = judge(result(replace(machine({"working": WINDOW - 600, "no_fuel": 600}), burner=True)))
    assert len(dry.problems) == 1 and "out of fuel for 600 ticks" in dry.problems[0]
    short = judge(result(machine({"working": WINDOW}), outputs=[replace(output(), produced_rate=13.0)]))
    assert len(short.problems) == 1 and "13.00/s is 86.7% of the 15/s target" in short.problems[0]


def test_no_note_when_nothing_blocks_more_than_the_bar():
    v = judge(result(machine({"working": WINDOW - 100, "full_output": 100})))
    assert v.passed and NOTE not in v.summary


def test_the_summary_note_follows_the_bar_it_was_judged_against():
    r = result(machine({"working": WINDOW - 400, "full_output": 400}))  # 11.1%
    assert NOTE in judge(r).summary
    assert NOTE not in judge(r, blocked_max=0.2).summary


def test_parse_result_reads_the_lane_capacity_off_the_port():
    data = json.loads((FIXTURES / "iron_15.json").read_text())
    ports = [{"role": "output", "item": "iron-plate", "belt": "transport-belt", "tile": (6, 71), "direction": 8,
              "rate": 15}]
    assert parse_result(data, ports).outputs[0].lane_capacity == pytest.approx(LANE)
    stacked = [dict(ports[0], stack=4)]
    assert parse_result(data, stacked).outputs[0].lane_capacity == pytest.approx(4 * LANE)
    assert parse_result(data, [dict(ports[0], belt="turbo-transport-belt", stack=4)]).outputs[0].lane_capacity \
        == pytest.approx(120)


def test_an_output_with_no_port_has_no_capacity():
    data = json.loads((FIXTURES / "iron_15.json").read_text())
    assert parse_result(data, []).outputs[0].lane_capacity is None
