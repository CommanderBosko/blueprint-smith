"""M2c piece B on the real headless server: a burner that isn't fuelled fails the run (user, 2026-12-08, amending P2),
a fuelled one passes, and each machine reports which machine it handed its output to.

Hand-made blueprints, in tile coordinates (x right, y down; an inserter's `direction` is the side it picks up from):

  twin  two stone furnaces, each with its own ore belt, coal belt and output inserter, on one shared output belt.
        Both fuelled, or only the first: the output bar is met either way, so only the fuel bar can tell.
  pair  a stone furnace K handing iron plates to two gear assemblers P either side of it (a burner K under electric
        P), ore and coal from the north, gears out to one belt on the south. With coal, and without.

Skipped when no headless server is installed. Cases run in parallel.
"""
from concurrent.futures import ThreadPoolExecutor

import pytest
from draftsman.blueprintable import Blueprint
from draftsman.entity import new_entity

from blueprint_smith import checks, harness
from blueprint_smith.generators import Port
from blueprint_smith.harness.runner import Handoff
from blueprint_smith.pipeline import origin

pytestmark = pytest.mark.harness

BELT = "transport-belt"
N, E, S, W = 0, 4, 8, 12
WARMUP, WINDOW = 1800, 7200  # the window spans about 19 gears or 37 plates, so crafts don't alias with it


def blueprint(*entities) -> Blueprint:
    bp = Blueprint()
    for e in entities:
        bp.entities.append(e)
    assert [p for check in checks.ALL_CHECKS for p in check(bp)] == []
    return bp


def tile(bp, x, y):
    """A tile in the frame ports use: relative to the blueprint's top-left."""
    ox, oy = origin(bp)
    return x - ox, y - oy


def belts(x, y, n, direction):
    dx, dy = {E: (1, 0), S: (0, 1)}[direction]
    return [new_entity(BELT, tile_position=(x + i * dx, y + i * dy), direction=direction) for i in range(n)]


def twin():
    """Rows at y=0 and y=6: ore belt (y), coal belt (y+1) -> 2 inserters -> furnace (4, y) -> inserter -> the shared
    output belt down x=7. One furnace makes 0.3125 plates/s, so a target of 0.28 needs only one of them."""
    entities = [new_entity("substation", tile_position=(8, 3)), *belts(7, 0, 8, S)]
    for y in (0, 6):
        entities += [*belts(0, y, 3, E), *belts(0, y + 1, 3, E),
                     new_entity("inserter", tile_position=(3, y), direction=W),
                     new_entity("inserter", tile_position=(3, y + 1), direction=W),
                     new_entity("stone-furnace", tile_position=(4, y)),
                     new_entity("inserter", tile_position=(6, y), direction=W)]
    bp = blueprint(*entities)
    assert origin(bp) == (0, 0)
    ports = {"ore0": Port("input", "iron-ore", BELT, tile(bp, 0, 0), E, 15),
             "coal0": Port("input", "coal", BELT, tile(bp, 0, 1), E, 15),
             "ore1": Port("input", "iron-ore", BELT, tile(bp, 0, 6), E, 15),
             "coal1": Port("input", "coal", BELT, tile(bp, 0, 7), E, 15),
             "out": Port("output", "iron-plate", BELT, tile(bp, 7, 7), S, 0.28)}
    return bp, ports


def pair(second_link: bool = True):
    """P (0,0) <- inserter <- K (4,0) -> inserter -> P (7,0), K fed ore (x=4) and coal (x=5) from belts to the north,
    each P's gears out by an inserter onto the belt along y=4. K makes 0.3125 plates/s: 0.156 gears/s. Without
    `second_link` the inserter from K to the second P is missing."""
    def gears(x):
        return new_entity("assembling-machine-2", tile_position=(x, 0), recipe="iron-gear-wheel")

    bp = blueprint(
        gears(0), new_entity("inserter", tile_position=(3, 1), direction=E),
        new_entity("stone-furnace", tile_position=(4, 0)),
        *([new_entity("inserter", tile_position=(6, 1), direction=W)] if second_link else []), gears(7),
        new_entity("inserter", tile_position=(4, -1), direction=N),
        new_entity("inserter", tile_position=(5, -1), direction=N), *belts(4, -4, 3, S), *belts(5, -4, 3, S),
        new_entity("inserter", tile_position=(1, 3), direction=N),
        new_entity("inserter", tile_position=(8, 3), direction=N), *belts(1, 4, 9, E),
        new_entity("substation", tile_position=(2, -3)))
    ports = {"ore": Port("input", "iron-ore", BELT, tile(bp, 4, -4), S, 15),
             "coal": Port("input", "coal", BELT, tile(bp, 5, -4), S, 15),
             "out": Port("output", "iron-gear-wheel", BELT, tile(bp, 9, 4), E, 0.14)}
    return bp, ports


def keep(ports: dict[str, Port], *drop: str) -> list[Port]:
    return [v for k, v in ports.items() if k not in drop]


def cases() -> dict[str, tuple[Blueprint, list[Port]]]:
    """name -> (blueprint, the ports to run it with: a coal port left out means that belt is never fed)"""
    t, t_ports = twin()
    p, p_ports = pair()
    p1, p1_ports = pair(second_link=False)
    return {
        "twin fuelled": (t, keep(t_ports)),
        "twin one dry": (t, keep(t_ports, "coal1")),
        "pair fuelled": (p, keep(p_ports)),
        "pair no coal": (p, keep(p_ports, "coal")),
        "pair one link": (p1, keep(p1_ports)),
    }


def need_server():
    try:
        harness.find_server()
    except harness.HarnessUnavailable as e:
        pytest.skip(f"no headless server: {e}")


@pytest.fixture(scope="module")
def runs() -> dict[str, tuple[harness.HarnessResult, harness.Verdict]]:
    need_server()
    jobs = cases()
    strings = {name: bp.to_string() for name, (bp, _) in jobs.items()}  # serially: draftsman warns process-wide

    def go(name):
        r = harness.run(strings[name], jobs[name][1], warmup_ticks=WARMUP, window_ticks=WINDOW)
        return name, r, harness.judge(r)

    with ThreadPoolExecutor(len(jobs)) as ex:
        return {name: (r, v) for name, r, v in ex.map(go, jobs)}


def at(r, x, y):
    (m,) = [m for m in r.machines if m.position == (x, y)]
    return m


# --- fuel --------------------------------------------------------------------------------------------------

def test_fuelled_burners_pass_and_report_that_they_burn(runs):
    r, v = runs["twin fuelled"]
    assert r.build == harness.BuildStatus(0, 0, [])
    assert v.passed, v.problems
    first, second = at(r, 5.0, 1.0), at(r, 5.0, 7.0)
    for m in (first, second):
        assert (m.name, m.burner) == ("stone-furnace", True)
        assert m.statuses == {"working": WINDOW}  # no no_fuel, no idle
    assert r.outputs[0].produced_rate == pytest.approx(0.625, rel=0.02)  # both furnaces make plates
    assert "fuel: 2 burner machine(s), none out of fuel" in v.summary


def test_a_burner_without_fuel_fails_the_run_though_the_output_bar_is_met(runs):
    """The second furnace's coal belt has no port, so it never gets fuel. The first alone makes 0.3125/s, over the
    0.28/s target, so the output bar passes: the no_fuel bar is what fails the run (and names the furnace)."""
    r, v = runs["twin one dry"]
    assert r.outputs[0].produced_rate == pytest.approx(0.3125, rel=0.02)
    assert r.outputs[0].produced_rate / r.outputs[0].target >= 0.98
    fed, dry = at(r, 5.0, 1.0), at(r, 5.0, 7.0)
    assert fed.statuses == {"working": WINDOW} and fed.burner is True
    assert dry.statuses == {"no_fuel": WINDOW} and dry.burner is True
    assert not v.passed
    assert v.problems == [f"stone-furnace at (5, 7): out of fuel for {WINDOW} ticks, 100.0% of the window "
                          f"(needs none: the harness feeds fuel without limit, so the layout isn't delivering it)"]
    assert "fuel: 2 burner machine(s), 1 out of fuel (judged)" in v.summary


def test_electric_machines_report_no_burner_and_never_trip_the_bar(runs):
    for name in ("pair fuelled", "pair no coal"):
        r, v = runs[name]
        p1, p2 = at(r, 1.5, 5.5), at(r, 8.5, 5.5)
        for p in (p1, p2):
            assert (p.name, p.burner) == ("assembling-machine-2", False)
            assert "no_fuel" not in p.statuses
        assert not any("assembling-machine-2" in problem and "fuel" in problem for problem in v.problems)


def test_a_k_with_no_fuel_fails_the_pair_and_is_named(runs):
    r, v = runs["pair no coal"]
    k = at(r, 5.0, 5.0)
    assert k.statuses == {"no_fuel": WINDOW}
    assert (k.handed_items, k.hands_to) == (0, [Handoff(1, 1, 0), Handoff(2, 1, 0)])
    assert not v.passed
    assert f"stone-furnace at (5, 5): out of fuel for {WINDOW} ticks, 100.0% of the window (needs none: the harness " \
           f"feeds fuel without limit, so the layout isn't delivering it)" in v.problems
    assert r.outputs[0].produced_rate == 0  # and the P starve, so the output bar fails with it
    assert any(p.startswith("output iron-gear-wheel: 0.00/s is 0.0%") for p in v.problems)


# --- pairing -----------------------------------------------------------------------------------------------

def test_a_fuelled_k_and_its_two_p_pass(runs):
    r, v = runs["pair fuelled"]
    assert r.build == harness.BuildStatus(0, 0, [])
    assert v.passed, v.problems
    k = at(r, 5.0, 5.0)
    assert k.statuses == {"working": WINDOW} and k.burner is True
    assert "fuel: 1 burner machine(s), none out of fuel" in v.summary


def test_a_k_reports_which_machines_it_handed_its_plates_to(runs):
    r, _ = runs["pair fuelled"]
    k, p1, p2 = at(r, 5.0, 5.0), at(r, 1.5, 5.5), at(r, 8.5, 5.5)
    assert k.unloads == {"machine": 2}  # unchanged
    assert [r.machines[h.to].position for h in k.hands_to] == [p1.position, p2.position]
    assert [h.inserters for h in k.hands_to] == [1, 1]
    # K crafted 0.3125 plates/s for 120 s: 37.5 plates, each handed on, to the two P in turn
    assert k.crafts == pytest.approx(37.5, abs=0.5)
    assert sum(h.items for h in k.hands_to) == k.handed_items
    assert k.handed_items == pytest.approx(k.crafts, abs=2)
    for h in k.hands_to:
        assert h.items == pytest.approx(k.handed_items / 2, abs=2)  # an even share each
    assert k.handed_rate(WINDOW) == pytest.approx(0.3125, rel=0.06)


def test_a_p_that_unloads_onto_a_belt_lists_no_machine(runs):
    r, _ = runs["pair fuelled"]
    p1, p2 = at(r, 1.5, 5.5), at(r, 8.5, 5.5)
    k = at(r, 5.0, 5.0)
    for p in (p1, p2):
        assert p.unloads == {"belt": 1}
        assert p.hands_to == []
        assert p.handed_items == pytest.approx(k.handed_items / 2 / 2, abs=1.5)  # 2 plates a gear
    assert p1.handed_items + p2.handed_items == pytest.approx(r.outputs[0].count, abs=2)  # what reached the sink


def test_mutation_a_k_without_its_second_link_hands_to_one_p_only(runs):
    """Remove the inserter from K to the second P: the pairing follows the inserters, not the layout's intent."""
    r, v = runs["pair one link"]
    k, p1, p2 = at(r, 5.0, 5.0), at(r, 1.5, 5.5), at(r, 8.5, 5.5)
    assert v.passed, v.problems  # the one P eats all the K makes
    assert k.unloads == {"machine": 1}
    assert [(r.machines[h.to].position, h.inserters) for h in k.hands_to] == [(p1.position, 1)]
    assert k.hands_to[0].items == k.handed_items == pytest.approx(37.5, abs=2)
    assert (p2.handed_items, p2.crafts) == (0, 0) and p2.statuses == {"item_ingredient_shortage": WINDOW}


def test_every_pairing_key_is_in_the_raw_result_and_the_old_ones_stay(runs):
    r, _ = runs["pair fuelled"]
    raw_k = next(m for m in r.raw["machines"] if m["name"] == "stone-furnace")
    assert {"burner", "handed_items", "hands_to", "unloads", "unload_hand", "crafts", "statuses"} <= set(raw_k)
    assert raw_k["hands_to"] == [{"to": 2, "inserters": 1, "items": raw_k["hands_to"][0]["items"]},
                                 {"to": 3, "inserters": 1, "items": raw_k["hands_to"][1]["items"]}]
    assert r.raw["version"] == 1
