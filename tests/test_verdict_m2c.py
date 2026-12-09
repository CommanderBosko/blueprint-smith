"""M2c piece B: the harness fails a burner that runs out of fuel (user, 2026-12-08, amending P2), and reports which
machine each machine hands its output to. Verdicts here are judged on synthetic results; the real server runs in
test_harness_m2c.py."""
import json
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from blueprint_smith.harness import runner
from blueprint_smith.harness.runner import (BuildStatus, HarnessError, HarnessResult, Handoff, MachineMeasure,
                                            OutputMeasure, PowerMeasure, parse_result)
from blueprint_smith.harness.verdict import NO_FUEL_MAX, judge, out_of_fuel_ticks

FIXTURES = Path(__file__).parent / "fixtures" / "harness"
WINDOW = 3600
FUEL_MESSAGE = ("(needs none: the harness feeds fuel without limit, so the layout isn't delivering it)")


@dataclass(frozen=True)
class FakePort:  # duck-typed stand-in for generators.Port, as in test_harness_runner
    role: str
    item: str
    belt: str
    tile: tuple[int, int]
    direction: int
    rate: float


IRON_PORTS = [FakePort("input", "iron-ore", "transport-belt", (0, 0), 8, 15),
              FakePort("output", "iron-plate", "transport-belt", (6, 71), 8, 15)]


def machine(statuses: dict[str, int], name: str = "stone-furnace", at=(5.0, 5.0), **kw) -> MachineMeasure:
    working = (statuses.get("working", 0) + statuses.get("normal", 0)) / WINDOW
    return MachineMeasure(name, at, working, statuses, **kw)


def result(*machines: MachineMeasure, rate: float = 15.0, target: float = 15.0) -> HarnessResult:
    return HarnessResult(
        build=BuildStatus(0, 0, []), ticks={"warmup": 7200, "window": WINDOW},
        outputs=[OutputMeasure("iron-plate", target, round(rate * 60), rate, [rate / 2, rate / 2])],
        machines=list(machines), power=PowerMeasure(True, 0, 0), series=[], wall={}, raw={})


def burner(statuses: dict[str, int], **kw) -> MachineMeasure:
    return machine(statuses, burner=True, **kw)


def electric(statuses: dict[str, int], **kw) -> MachineMeasure:
    return machine(statuses, name="assembling-machine-2", at=(1.5, 5.5), burner=False, **kw)


# --- the no_fuel bar -----------------------------------------------------------------------------------------

def test_a_burner_that_ran_out_of_fuel_fails_and_is_named():
    v = judge(result(burner({"working": 3000, "no_fuel": 600})))
    assert not v.passed
    assert v.problems == [f"stone-furnace at (5, 5): out of fuel for 600 ticks, 16.7% of the window {FUEL_MESSAGE}"]


def test_a_fuelled_burner_passes():
    v = judge(result(burner({"working": WINDOW})))
    assert v.passed, v.problems
    assert "fuel: 1 burner machine(s), none out of fuel" in v.summary


def test_the_bar_allows_no_ticks_at_all():
    """Mutation: one tick of no_fuel turns a pass into a fail, so the bar is "any", not a share."""
    assert NO_FUEL_MAX == 0
    assert judge(result(burner({"working": WINDOW}))).passed
    v = judge(result(burner({"working": WINDOW - 1, "no_fuel": 1})))
    assert not v.passed
    assert v.problems == [f"stone-furnace at (5, 5): out of fuel for 1 ticks, 0.0% of the window {FUEL_MESSAGE}"]


def test_a_dry_burner_fails_even_when_the_output_bar_passes():
    """A layout that makes its rate from the machines that did get fuel still fails (rows 6-8 of the M2c plan)."""
    fed = burner({"working": WINDOW})
    dry = burner({"no_fuel": WINDOW}, at=(5.0, 11.0))
    assert judge(result(fed)).passed
    v = judge(result(fed, dry))
    assert v.problems == [f"stone-furnace at (5, 11): out of fuel for {WINDOW} ticks, 100.0% of the window "
                          f"{FUEL_MESSAGE}"]


def test_every_dry_burner_is_named():
    a = burner({"no_fuel": 100, "working": WINDOW - 100}, at=(5.0, 5.0))
    b = burner({"working": WINDOW}, at=(5.0, 11.0))
    c = machine({"no_fuel": 900, "working": WINDOW - 900}, name="steel-furnace", at=(5.0, 17.0), burner=True)
    v = judge(result(a, b, c))
    assert [p.split(":")[0] for p in v.problems] == ["stone-furnace at (5, 5)", "steel-furnace at (5, 17)"]
    assert "fuel: 3 burner machine(s), 2 out of fuel (judged)" in v.summary


def test_a_burner_feeding_only_machines_is_still_judged_on_fuel():
    """User, 2026-10-12 excuses blocking and growth for a machine feeding only machines. A K with no fuel stops, and
    its P can't make up for it (plan: the burner K under an electric P)."""
    k = burner({"working": WINDOW - 700, "no_fuel": 700}, unloads={"machine": 2})
    v = judge(result(k))
    assert len(v.problems) == 1 and "out of fuel for 700 ticks" in v.problems[0]


def test_no_fuel_comes_with_the_other_problems_not_instead_of_them():
    m = burner({"working": 1800, "full_output": 1500, "no_fuel": 300}, output_growth=9)
    v = judge(result(m, rate=10.0))
    assert len(v.problems) == 4
    assert any(p.startswith("output iron-plate: 10.00/s") for p in v.problems)
    assert any("output backing up" in p for p in v.problems)
    assert any("blocked on output" in p for p in v.problems)
    assert any("out of fuel for 300 ticks" in p for p in v.problems)


# --- machines that never need fuel ---------------------------------------------------------------------------

@pytest.mark.parametrize("statuses", [
    {"working": WINDOW},
    {"working": 3000, "no_power": 600},
    {"low_power": WINDOW},
    {"working": 2000, "item_ingredient_shortage": 1600},
    {"working": 3000, "full_output": 100, "no_recipe": 500},
])
def test_an_electric_machine_never_trips_the_bar(statuses):
    v = judge(result(electric(statuses)))
    assert v.passed, v.problems
    assert out_of_fuel_ticks(electric(statuses)) == 0
    assert not any(line.startswith("fuel:") for line in v.summary)  # nothing burns fuel here


def test_a_machine_reported_as_electric_is_exempt_whatever_its_statuses_say():
    """The mod says whether a machine takes fuel (burner false): the bar leans on that, not on a status name."""
    m = electric({"working": 3000, "no_fuel": 600})
    assert out_of_fuel_ticks(m) == 0
    assert judge(result(m)).passed
    assert not judge(result(replace(m, burner=True))).passed  # mutation: the same statuses on a burner fail


def test_a_result_that_doesnt_say_which_machines_burn_is_judged_on_the_statuses():
    """Results from before the mod reported `burner` (None) keep the status as the evidence."""
    dry = machine({"working": 3000, "no_fuel": 600})
    assert dry.burner is None
    assert not judge(result(dry)).passed
    assert judge(result(machine({"working": WINDOW}))).passed


def test_a_burner_idle_for_want_of_ingredients_or_power_passes():
    """Idle and unpowered time stay unjudged: only running out of fuel is."""
    for statuses in ({"working": 1800, "no_ingredients": 1800}, {"working": 1800, "item_ingredient_shortage": 1800},
                     {"working": 2400, "no_power": 1200}, {"no_ingredients": WINDOW}):
        v = judge(result(burner(statuses)))
        assert v.passed, (statuses, v.problems)


# --- the existing bars don't move ----------------------------------------------------------------------------

@pytest.mark.parametrize("ticks, passed", [(180, True), (181, False)])
def test_blocked_on_output_threshold_is_unchanged_on_a_fuelled_burner(ticks, passed):
    v = judge(result(burner({"working": WINDOW - ticks, "full_output": ticks})))
    assert v.passed is passed
    if not passed:
        assert v.problems == ["stone-furnace at (5, 5): blocked on output 5.0% of the window (needs <= 5%), mostly "
                              "full_output"]


@pytest.mark.parametrize("growth, passed", [(3, True), (4, False)])
def test_output_growth_bar_is_unchanged_on_a_fuelled_burner(growth, passed):
    assert judge(result(burner({"working": WINDOW}, output_growth=growth))).passed is passed


def test_output_bar_is_unchanged():
    v = judge(result(burner({"working": WINDOW}), rate=14.0))
    assert v.problems == ["output iron-plate: 14.00/s is 93.3% of the 15/s target (needs >= 98%)"]


def test_the_fixture_result_still_passes_and_reads_the_same():
    data = json.loads((FIXTURES / "iron_15.json").read_text())
    r = parse_result(data, IRON_PORTS)
    assert all(m.burner is None and m.handed_items is None and m.hands_to == [] for m in r.machines)
    v = judge(r)
    assert v.passed, v.problems
    assert not any(line.startswith("fuel:") for line in v.summary)


def test_mutation_the_fixture_fails_once_its_furnace_runs_dry():
    data = json.loads((FIXTURES / "iron_15.json").read_text())
    data["machines"][1].update(burner=True, statuses={"working": 3000, "no_fuel": 600})
    v = judge(parse_result(data, IRON_PORTS))
    assert not v.passed
    assert len(v.problems) == 1 and "electric-furnace at (3.5, 4.5): out of fuel for 600 ticks" in v.problems[0]


def test_shares_fall_back_on_the_tallied_ticks_when_the_window_is_unknown():
    r = replace(result(burner({"working": 900, "no_fuel": 100})), ticks={"warmup": -1, "window": -1})
    assert judge(r).problems == [f"stone-furnace at (5, 5): out of fuel for 100 ticks, 10.0% of the window "
                                 f"{FUEL_MESSAGE}"]


# --- the new result keys --------------------------------------------------------------------------------------

def hands_data() -> dict:
    """A K (a stone furnace) between two P, as the mod writes it: machines sorted by y then x, `to` counted from 1."""
    return {"build": {}, "outputs": [], "ticks": {"warmup": 600, "window": 7200}, "machines": [
        {"name": "stone-furnace", "position": [5, 5], "working": 1, "burner": True, "handed_items": 38,
         "unloads": {"machine": 2},
         "hands_to": [{"to": 2, "inserters": 1, "items": 19}, {"to": 3, "inserters": 1, "items": 19}]},
        {"name": "assembling-machine-2", "position": [1.5, 5.5], "working": 0.05, "burner": False, "handed_items": 9,
         "unloads": {"belt": 1}, "hands_to": {}},
        {"name": "assembling-machine-2", "position": [8.5, 5.5], "working": 0.05, "burner": False, "handed_items": 9,
         "unloads": {"belt": 1}, "hands_to": []}]}


def test_the_pairing_keys_are_parsed_with_targets_counted_from_zero():
    k, p1, p2 = parse_result(hands_data()).machines
    assert (k.burner, p1.burner, p2.burner) == (True, False, False)
    assert k.handed_items == 38 and p1.handed_items == p2.handed_items == 9
    assert k.hands_to == [Handoff(1, 1, 19), Handoff(2, 1, 19)]
    assert p1.hands_to == p2.hands_to == []  # an empty table written as {} or [] both mean none
    r = parse_result(hands_data())
    assert [r.machines[h.to].position for h in k.hands_to] == [(1.5, 5.5), (8.5, 5.5)]


def test_a_machines_use_is_its_items_per_second():
    k = parse_result(hands_data()).machines[0]
    assert k.handed_rate(7200) == pytest.approx(0.3167, abs=1e-4)
    assert k.handed_rate(0) is None
    assert MachineMeasure("x", (0, 0), 0, {}).handed_rate(7200) is None  # not reported


def test_a_result_without_the_pairing_keys_still_parses():
    data = hands_data()
    for m in data["machines"]:
        for key in ("burner", "handed_items", "hands_to"):
            m.pop(key)
    assert parse_result(data).machines == [
        MachineMeasure("stone-furnace", (5.0, 5.0), 1.0, {}, unloads={"machine": 2}),
        MachineMeasure("assembling-machine-2", (1.5, 5.5), 0.05, {}, unloads={"belt": 1}),
        MachineMeasure("assembling-machine-2", (8.5, 5.5), 0.05, {}, unloads={"belt": 1})]


@pytest.mark.parametrize("to", [0, 4, -1])
def test_a_hand_off_to_a_machine_the_result_lacks_is_malformed(to):
    data = hands_data()
    data["machines"][0]["hands_to"] = [{"to": to, "inserters": 1, "items": 1}]
    with pytest.raises(HarnessError, match="hands_to names machine"):
        parse_result(data)


def test_the_new_keys_leave_existing_ones_alone():
    """Only keys were added: a result parses to the same values for every field that already existed."""
    k = parse_result(hands_data()).machines[0]
    assert (k.name, k.position, k.working, k.unloads, k.unload_hand) == ("stone-furnace", (5.0, 5.0), 1.0,
                                                                          {"machine": 2}, None)
    assert runner.RESULT_VERSION == 1
