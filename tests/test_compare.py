"""The M2c comparison report (blueprint_smith.compare): the arithmetic on stand-in harness results, and one real row."""
import math
from types import SimpleNamespace as NS

import pytest

from blueprint_smith import compare as cmp
from blueprint_smith.cli import main
from blueprint_smith.harness.runner import MachineMeasure

WINDOW = 3600  # ticks, 60 s


def machine(name="assembling-machine-3", recipe="iron-gear-wheel", speed=2.5, handed=None, unloads=None, productivity=0.0,
            **more):
    """A measured machine: a K when it unloads only into machines."""
    return MachineMeasure(name=name, position=(0, 0), working=1.0, statuses={}, recipe=recipe, crafting_speed=speed,
                          productivity=productivity, unloads=unloads or {}, handed_items=handed, **more)


def k(handed, **more):
    return machine(handed=handed, unloads={"machine": 1}, **more)


def p(**more):
    return machine("assembling-machine-3", "automation-science-pack", unloads={"belt": 1}, handed=0, **more)


def test_a_capacity_is_the_crafting_speed_with_productivity_over_the_recipe_time():
    # a gear wheel takes 0.5 s and makes 1
    assert cmp.capacity(machine(speed=2.5)) == pytest.approx(5.0)
    assert cmp.capacity(machine(speed=2.5, productivity=0.2)) == pytest.approx(6.0)
    assert cmp.capacity(machine(recipe=None)) is None
    assert cmp.capacity(machine(speed=None)) is None
    # a recipe that makes 2 per craft: copper cable takes 0.5 s
    assert cmp.capacity(machine(recipe="copper-cable", speed=1.0)) == pytest.approx(4.0)


def test_a_k_is_used_by_what_it_handed_on_over_what_it_can_make():
    uses = cmp.k_uses([k(handed=150), p(), k(handed=300)], WINDOW)  # 2.5/s and 5/s of a 5/s machine
    assert [round(u.use, 3) for u in uses] == [0.5, 1.0]
    assert [u.machine for u in uses] == ["assembling-machine-3"] * 2


def test_a_machine_that_reports_nothing_is_left_out():
    assert cmp.k_uses([k(handed=None), machine(handed=0, unloads={"machine": 1}, recipe=None)], WINDOW) == ()


def test_one_k_feeding_many_costs_the_machines_at_the_k_count_scaled_by_the_overhead():
    """4 P and 4 K of 9 tiles each (72 of machines) in a 144-tile block: overhead 2. The Ks handed on 6/s of a 5/s
    machine, so 2 serve; the estimate is (36 + 18) x 2."""
    uses = tuple(cmp.KUse("assembling-machine-3", 1.5, 5.0, 0.3) for _ in range(4))
    assert cmp.estimate_one_k_feeds_many(144, "assembling-machine-3", "assembling-machine-3", 4, 4, uses) == (2, 108)


def test_a_k_over_its_capacity_counts_for_its_capacity():
    """A K-limited block reads a little over 100% (hands are lumpy); it still needs the K it has, not one more."""
    uses = tuple(cmp.KUse("assembling-machine-3", 5.3, 5.0, 1.06) for _ in range(6))
    assert cmp.estimate_one_k_feeds_many(500, "assembling-machine-3", "assembling-machine-3", 6, 6, uses)[0] == 6


def test_at_least_one_k_is_always_needed():
    uses = (cmp.KUse("assembling-machine-3", 0.01, 5.0, 0.002),)
    assert cmp.estimate_one_k_feeds_many(100, "assembling-machine-3", "assembling-machine-3", 1, 1, uses)[0] == 1


def _found(machines_measured, tiles=144, width=12, height=12, spec=None):
    ev = NS(result=NS(machines=machines_measured), window_ticks=WINDOW)
    return NS(winner=NS(spec=spec or {"item": "x"}, evaluation=ev, tiles=tiles, width=width, height=height), notes=[])


def test_a_row_reports_the_winner_and_its_k_use():
    r = cmp.row("a row", {"item": "x"}, _found([p()] * 4 + [k(handed=150)] * 4))
    assert (r.passed, r.p_count, r.k_count, r.tiles) == (True, 4, 4, 144)
    assert (r.use_min, r.use_mean, r.use_max) == (pytest.approx(0.5),) * 3
    assert r.k_needed == math.ceil(4 * 2.5 / 5.0) and r.estimate_tiles == round((36 + 18) * 144 / 72)


def test_a_request_with_no_winner_is_reported_as_such():
    r = cmp.row("a row", {"item": "x"}, NS(winner=None, notes=["why"]))
    assert not r.passed and r.notes == ("why",)
    assert "| a row | no winner |" in cmp.render([r])


def test_the_table_has_a_line_a_row():
    rows = [cmp.row("one", {}, _found([p(), k(handed=150)])), cmp.row("two", {}, NS(winner=None, notes=[]))]
    lines = cmp.render(rows).splitlines()
    assert len(lines) == 4 and lines[2].startswith("| one | assembling-machine-3 over assembling-machine-3 | 12x12 = 144 |")
    assert "50% / 50% / 50%" in lines[2]


def test_compare_runs_each_request_through_the_runner_it_is_given():
    seen = []

    def run(request):
        seen.append(request)
        return _found([p(), k(handed=150)])

    rows = cmp.compare({"a": {"item": "a"}, "b": {"item": "b"}}, run=run)
    assert seen == [{"item": "a"}, {"item": "b"}] and [r.name for r in rows] == ["a", "b"]


def test_the_proof_table_has_the_done_test_and_every_row():
    assert list(cmp.REQUESTS) == ["done test", "done test, gears in the block"] + [f"row {i}" for i in range(1, 9)] + [
        "mixed sizes"]


def test_an_unknown_row_is_a_usage_error(capsys):
    assert main(["compare", "row 99"]) == 2
    assert "unknown row" in capsys.readouterr().err


@pytest.mark.harness
def test_row_1_in_the_real_harness():
    """Row 1 is the quickest (assembler 1s, 2/s): its K are used about a quarter, so one K feeds roughly two."""
    (r,) = cmp.compare({"row 1": cmp.REQUESTS["row 1"]})
    assert r.passed and (r.p_count, r.k_count) == (8, 4)
    assert 0.15 < r.use_mean < 0.5
    assert r.k_needed is not None and 1 <= r.k_needed < r.k_count
