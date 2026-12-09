"""M2c piece A: how inserter rates depend on the item's stack size, and the solver's furnaces, burners and 3x3
assemblers against the headless server (docs/m2c-plan.md, "Measurements before trust"; F28-F30 in docs/techniques.md).

An inserter's hand holds at most the item's stack size, so a legendary stack inserter (hand 16) moves fewer items a
swing of a car (stack 1), a locomotive (5) or a steam engine (10). F28-F30 were measured into and out of electromagnetic
plants with items that stack to 100 or more: here the same links are measured with a 3x3 assembler 3 and a
furnace-type machine, at stack sizes 1, 5, 10 and 100, plus a K feeding two P by direct insertion (plan finding 2: the
K throttle). Probes script-feed or drain the machines around the link under test so that link is the only bottleneck,
as in tests/test_harness_primitives.py. Every case runs twice, to show the numbers repeat within 2%.

Skipped when no headless server is installed.
"""
from concurrent.futures import ThreadPoolExecutor

import pytest
from draftsman.blueprintable import Blueprint
from draftsman.constants import Direction
from draftsman.data import items
from draftsman.entity import new_entity

from blueprint_smith import checks, effects, harness, machines, ratios
from blueprint_smith.generators import Port
from blueprint_smith.harness import Probe
from blueprint_smith.pipeline import origin

pytestmark = pytest.mark.harness

L, BELT, INSERTER, LONG = "legendary", "turbo-transport-belt", "stack-inserter", "long-handed-inserter"
A3, EF, RECYCLER = "assembling-machine-3", "electric-furnace", "recycler"
SPEED, PROD = "speed-module-3", "productivity-module-3"
WARMUP, WINDOW = 600, 3600
JOBS = 6  # four agents share the machine while this is written; the suite is not run in a loop
RATES = effects.LEGENDARY_STACK_INSERTER


def machine(name, at, recipe=None, module=SPEED, direction=None, **kwargs):
    """A legendary machine with its module slots full of `module` and a role tag (draftsman keeps tags in the string,
    and the game must accept a blueprint that carries them: the build status below has to stay clean)."""
    extra = {} if recipe is None else {"recipe": recipe}
    if direction is not None:
        extra["direction"] = direction
    e = new_entity(name, tile_position=at, quality=L, tags={"bps_role": "probe"}, **extra, **kwargs)
    if slots := e.prototype.get("module_slots", 0):  # assembler 1 and the burner furnaces have none
        e.request_modules(module, range(slots), quality=L)
    return e


def beacon(at):
    e = new_entity("beacon", tile_position=at, quality=L)
    e.request_modules(SPEED, (0, 1), quality=L)
    return e


def inserter(at, direction, name=INSERTER):
    """An inserter (stack by default) at `at` picking up from `direction` (F7)."""
    return new_entity(name, tile_position=at, direction=direction, quality=L)


def belts(x, ys, direction=8):
    return [new_entity(BELT, tile_position=(x, y), direction=direction) for y in ys]


def blueprint(*entities, substations=((-5, -5),)) -> Blueprint:
    bp = Blueprint()
    for e in entities:
        bp.entities.append(e)
    for at in substations:
        bp.entities.append(new_entity("substation", tile_position=at))
    bp.generate_power_connections(only_axis=True)
    assert [p for check in checks.ALL_CHECKS for p in check(bp)] == []
    return bp


def tile(bp, x, y):
    """A tile in the frame ports and probes use: relative to the blueprint's top-left."""
    ox, oy = origin(bp)
    return x - ox, y - oy


# a 3x3 machine at (0, 0) with 4 beacons, none in the way of an inserter at (3, 1) or a belt at x=4
BEACONS_3X3 = [(-3, 0), (-3, 3), (0, -3), (0, 3)]


# --- cases: stack size ----------------------------------------------------------------------------------------
# The items each stack size is measured with. An output case makes the item in an assembler 3 far faster than one
# inserter takes it; an input case sinks it in a recycler (a furnace-type machine that eats any item in a fraction of a
# second), the only machine that can eat a car or a locomotive fast enough to show the inserter's limit.
# stack size -> (recipe the assembler makes, the items its probe feeds, the item a recycler eats)
STACKS = {
    1: ("light-armor", ("iron-plate",), "car"),
    5: ("cargo-wagon", ("iron-gear-wheel", "iron-plate", "steel-plate"), "locomotive"),
    10: ("display-panel", ("iron-plate", "electronic-circuit"), "steam-engine"),
    100: ("pipe", ("iron-plate",), "iron-gear-wheel"),
}
assert all(items.raw[eats]["stack_size"] == size for size, (_, _, eats) in STACKS.items())


def a3_to_belt(size):
    """An assembler 3 (4 beacons, speed modules) makes the item far faster than 1 inserter takes it, onto a belt."""
    recipe, feed, _ = STACKS[size]
    made = effects.machine_rates(A3, recipe, quality=L, modules=[(SPEED, L)] * 4, beacons=[effects.standard_beacon(L)] * 4,
                                 research="all")
    item = next(iter(made.products))
    bp = blueprint(machine(A3, (0, 0), recipe), *map(beacon, BEACONS_3X3), inserter((3, 1), Direction.WEST),
                   *belts(4, range(8)))
    assert items.raw[item]["stack_size"] == size
    return bp, [Port("output", item, BELT, tile(bp, 4, 7), 8, 240, 4)], [Probe(tile(bp, 1, 1), feed)]


def belt_to_recycler(size):
    """A full belt of the item (x=3, flowing south, dead end) -> 1 inserter -> a recycler eating it far faster."""
    item = STACKS[size][2]
    bp = blueprint(machine(RECYCLER, (0, 0), direction=Direction.NORTH), *map(beacon, [(-3, 0), (-3, 3), (-1, -3), (0, 4)]),
                   inserter((2, 1), Direction.EAST), *belts(3, range(-2, 5)))
    return bp, [Port("input", item, BELT, tile(bp, 3, -2), 8, 240, min(4, size))], [Probe(tile(bp, 0, 1), (), drain=True)]


def a3_to_recycler(size):
    """An assembler 3 making the item (4 beacons, speed modules) -> 1 inserter -> a recycler eating it far faster."""
    recipe, feed, _ = STACKS[size]
    item = {1: "light-armor", 5: "cargo-wagon", 10: "display-panel"}[size]
    assert recipe == item and items.raw[item]["stack_size"] == size
    bp = blueprint(machine(A3, (0, 0), recipe), machine(RECYCLER, (4, 0), direction=Direction.NORTH),
                   *map(beacon, BEACONS_3X3), *map(beacon, [(7, 0), (7, 3), (4, -3), (4, 4)]),
                   inserter((3, 1), Direction.WEST), substations=((-5, -5), (6, -5)))
    return bp, [], [Probe(tile(bp, 1, 1), feed), Probe(tile(bp, 4, 1), (), drain=True)]


def long_to_recycler(size):
    """A full belt of the item 2 tiles out (x=6, nothing at x=5) -> 1 long-handed inserter -> a recycler eating it far faster."""
    item = STACKS[size][2]
    bp = blueprint(machine(RECYCLER, (0, 0), direction=Direction.EAST),  # 4 wide: the inserter's drop (2.2 in) lands inside
                   *map(beacon, [(0, -3), (3, -3), (0, 2), (3, 2), (-3, -1), (-3, 2)]), inserter((4, 0), Direction.EAST, LONG),
                   *belts(6, range(-2, 5)))
    return bp, [Port("input", item, BELT, tile(bp, 6, -2), 8, 240, min(4, size))], [Probe(tile(bp, 0, 0), (), drain=True)]


# --- cases: a 3x3 assembler 3 ----------------------------------------------------------------------------------
def belt_to_a3():
    """A full stacked belt of iron plate (x=4) -> 1 inserter -> an assembler 3 making pipes far faster than it."""
    bp = blueprint(machine(A3, (0, 0), "pipe"), *map(beacon, BEACONS_3X3), inserter((3, 1), Direction.EAST),
                   *belts(4, range(-2, 4)))
    return bp, [Port("input", "iron-plate", BELT, tile(bp, 4, -2), 8, 240, 4)], [Probe(tile(bp, 1, 1), (), drain=True)]


def mixed_belt_to_a3():
    """Iron plate and copper cable side-loaded from opposite sides onto one stacked belt (F3: x=4, flowing south, dead
    end), so each lane carries one item -> 1 inserter -> an assembler 3 making circuits far faster than it."""
    bp = blueprint(machine(A3, (0, 0), "electronic-circuit"), *map(beacon, BEACONS_3X3), inserter((3, 1), Direction.EAST),
                   *belts(4, range(-6, 4)), *belts(2, [-6], 4), *belts(3, [-6], 4), *belts(5, [-6], 12), *belts(6, [-6], 12))
    ports = [Port("input", "iron-plate", BELT, tile(bp, 2, -6), 4, 240, 4),
             Port("input", "copper-cable", BELT, tile(bp, 6, -6), 12, 240, 4)]
    return bp, ports, [Probe(tile(bp, 1, 1), (), drain=True)]


def a3_to_a3():
    """A cable assembler 3 (4 beacons) -> 1 inserter -> a circuit assembler 3 (4 beacons), both faster than it."""
    bp = blueprint(machine(A3, (0, 0), "copper-cable"), machine(A3, (4, 0), "electronic-circuit"),
                   *map(beacon, BEACONS_3X3), *map(beacon, [(7, 0), (7, 3), (4, -3), (4, 3)]),
                   inserter((3, 1), Direction.WEST), substations=((-5, -5), (6, -5)))
    return bp, [], [Probe(tile(bp, 1, 1), ("copper-plate",)), Probe(tile(bp, 5, 1), ("iron-plate",), drain=True)]


# --- cases: furnaces, burners and a K feeding two P ---------------------------------------------------------------
def belt_to_furnace():
    """A full stacked belt of iron ore (x=4) -> 1 inserter -> an electric furnace (productivity modules, 4 beacons)."""
    bp = blueprint(machine(EF, (0, 0), module=PROD), *map(beacon, BEACONS_3X3), inserter((3, 1), Direction.EAST),
                   *belts(4, range(-2, 4)))
    return bp, [Port("input", "iron-ore", BELT, tile(bp, 4, -2), 8, 240, 4)], [Probe(tile(bp, 1, 1), (), drain=True)]


def pair(product, middle, k_feed, p_feed, module):
    """One K between two P, handing over by direct insertion, a beacon band 2 tiles below as in the plant array: P (3x3 at
    x=0), K (x=4), P (x=8), beacons at y=5 every 3 tiles. The K is fed and each P drained by script. Each P gets 3
    beacons and the K 4."""
    p_args = {"recipe": product} if product else {}
    k_args = {"recipe": middle} if middle else {}
    machines = [machine(A3 if product else EF, (x, 0), module=module, **(k_args if x == 4 else p_args)) for x in (0, 4, 8)]
    bp = blueprint(*machines, *map(beacon, [(x, 5) for x in (-3, 0, 3, 6, 9, 12)]),
                   inserter((3, 1), Direction.EAST), inserter((7, 1), Direction.WEST), substations=((4, 3),))
    probes = [Probe(tile(bp, 1, 1), p_feed, drain=True), Probe(tile(bp, 5, 1), k_feed),
              Probe(tile(bp, 9, 1), p_feed, drain=True)]
    return bp, [], probes


def burners():
    """One beacon in reach of a stone furnace, a steel furnace, an electric furnace and an assembler 1 (F24: only the
    furnace takes its effects). The burners get coal from a belt; every machine is script-fed and drained."""
    bp = blueprint(machine("stone-furnace", (0, 0)), machine("steel-furnace", (5, 0)), machine(EF, (2, 3), module=PROD),
                   machine("assembling-machine-1", (5, 3), "iron-gear-wheel"), beacon((2, 0)),
                   inserter((0, -1), Direction.NORTH), inserter((5, -1), Direction.NORTH),
                   *belts(-1, [-2], 4), *belts(0, [-2], 4), *belts(1, [-2], 4), *belts(2, [-2], 4), *belts(3, [-2], 4),
                   *belts(4, [-2], 4), *belts(5, [-2], 4), *belts(6, [-2], 4), substations=((8, -3),))
    return bp, [Port("input", "coal", BELT, tile(bp, -1, -2), 4, 240, 1)], [
        Probe(tile(bp, 0, 0), ("iron-plate",), drain=True), Probe(tile(bp, 5, 0), ("iron-plate",), drain=True),
        Probe(tile(bp, 3, 4), ("iron-ore",), drain=True), Probe(tile(bp, 6, 4), ("iron-plate",), drain=True)]


def foundry():
    """A foundry (4 speed modules) pressing belts from script-fed plates and gears."""
    bp = blueprint(machine("foundry", (0, 0), "transport-belt"))
    return bp, [], [Probe(tile(bp, 2, 2), ("iron-plate", "iron-gear-wheel"), drain=True)]


CASES = {
    **{f"a3>belt stack {s}": (lambda s=s: a3_to_belt(s)) for s in STACKS},
    **{f"belt>recycler stack {s}": (lambda s=s: belt_to_recycler(s)) for s in STACKS},
    **{f"a3>recycler stack {s}": (lambda s=s: a3_to_recycler(s)) for s in (1, 5, 10)},
    **{f"long>recycler stack {s}": (lambda s=s: long_to_recycler(s)) for s in (1, 5, 100)},
    "belt>a3": belt_to_a3,
    "mixed>a3": mixed_belt_to_a3,
    "a3>a3": a3_to_a3,
    "belt>furnace": belt_to_furnace,
    "furnace pair": lambda: pair(None, None, ("iron-ore",), (), PROD),
    "pipe pair": lambda: pair("pipe-to-ground", "pipe", ("iron-plate",), ("iron-plate",), SPEED),
    "burners": burners,
    "foundry": foundry,
}


# --- running them ---------------------------------------------------------------------------------------------
def need_server():
    try:
        harness.find_server()
    except harness.HarnessUnavailable as e:
        pytest.skip(f"no headless server: {e}")


@pytest.fixture(scope="module")
def runs() -> dict[str, tuple[Blueprint, list[harness.HarnessResult]]]:
    need_server()
    jobs = {name: make() for name, make in CASES.items()}
    # serially: draftsman records warnings process-wide, and each case runs twice at once below
    strings = {name: bp.to_string() for name, (bp, _, _) in jobs.items()}

    def go(key):
        _, ports, probes = jobs[key[0]]
        return key, harness.run(strings[key[0]], ports, probes=probes, research="all", warmup_ticks=WARMUP,
                                window_ticks=WINDOW)

    keys = [(name, i) for name in jobs for i in range(2)]
    with ThreadPoolExecutor(JOBS) as ex:
        done = dict(ex.map(go, keys))
    return {name: (jobs[name][0], [done[name, 0], done[name, 1]]) for name in jobs}


SECONDS = WINDOW / 60


def only_working(statuses):
    return statuses == {"working": WINDOW}


def centre(bp, e):
    """A machine's centre in the frame the harness reports positions in (relative to the blueprint's top-left)."""
    ox, oy = origin(bp)
    return e.position.x - ox, e.position.y - oy


def measured(result, bp, e):
    return next(m for m in result.machines if m.position == pytest.approx(centre(bp, e)))


def rates_of(bp, e, **kwargs):
    """The solver's rates for `e` under the beacons `checks.beacon_targets` finds reaching it, everything researched."""
    return effects.entity_rates(e, beacons=checks.beacon_targets(bp).get(e, []), research="all", **kwargs)


def machines_of(bp, *names):
    return sorted((e for e in bp.entities if e.name in names), key=lambda e: (e.position.x, e.position.y))


@pytest.mark.parametrize("name", CASES)
def test_measurements_repeat_within_2_percent(runs, name):
    _, (a, b) = runs[name]
    assert a.build == b.build == harness.BuildStatus(0, 0, [])
    for x, y in zip(a.inserters, b.inserters, strict=True):
        assert x.rate == pytest.approx(y.rate, rel=0.02)
    for x, y in zip(a.machines, b.machines, strict=True):
        assert x.crafts == pytest.approx(y.crafts, rel=0.02)


@pytest.mark.parametrize("name", CASES)
def test_machine_tags_reach_the_game_through_the_string(runs, name):
    """Plan: roles come from entity tags. draftsman keeps them in the string, and the clean build above (every ghost
    built, no errors) shows the game accepts a blueprint that carries them."""
    bp, (r, _) = runs[name]
    back = Blueprint.from_string(bp.to_string())
    crafters = [e for e in back.entities if e.prototype.get("type") in ("assembling-machine", "furnace")]
    assert crafters and all(dict(e.tags) == {"bps_role": "probe"} for e in crafters)
    assert len(r.machines) == len(crafters)


# --- the stack size of the item an inserter moves ----------------------------------------------------------------
@pytest.mark.parametrize("size", STACKS)
def test_the_output_rate_by_stack_size(runs, size):
    """An assembler 3 makes the item faster than 1 inserter drops it (its output stays full), so the inserter is what's
    measured. The hand reads 16 whatever the item: it's the item's stack size that caps what a swing takes."""
    _, (r, _) = runs[f"a3>belt stack {size}"]
    (i,) = r.inserters
    (m,) = r.machines
    (o,) = r.outputs
    want = effects.stack_inserter_rate("machine_to_belt", size)
    assert i.rate == pytest.approx(want, rel=0.02)
    assert (i.quality, i.hand) == (L, effects.FULL_STACK)
    assert m.statuses.get("full_output", 0) > 0.2 * WINDOW
    assert o.lane_rates == pytest.approx([want, 0], rel=0.02, abs=0.5)  # the far lane only (F1)
    assert per_second(m.crafts) == pytest.approx(i.rate, rel=0.02)  # one item a craft
    if size == 100:
        assert want == RATES["machine_to_belt"]


def per_second(n):
    return n / SECONDS


@pytest.mark.parametrize("size", STACKS)
def test_the_belt_to_machine_rate_by_stack_size(runs, size):
    """A recycler (a furnace-type machine) eats the item in a fraction of a second, so it waits on the inserter."""
    _, (r, _) = runs[f"belt>recycler stack {size}"]
    (i,) = r.inserters
    (m,) = r.machines
    assert i.rate == pytest.approx(effects.stack_inserter_rate("belt_to_machine", size), rel=0.02)
    assert only_working(i.statuses)
    assert m.statuses.get("no_ingredients", 0) > 0.5 * WINDOW
    assert per_second(m.crafts) == pytest.approx(i.rate, rel=0.02)  # one item a craft


@pytest.mark.parametrize("size", [1, 5, 10])
def test_the_machine_to_machine_rate_by_stack_size(runs, size):
    _, (r, _) = runs[f"a3>recycler stack {size}"]
    (i,) = r.inserters
    k, eater = r.machines
    assert i.rate == pytest.approx(effects.stack_inserter_rate("machine_to_machine", size), rel=0.02)
    assert only_working(i.statuses)
    assert k.statuses.get("full_output", 0) > 0.2 * WINDOW  # supply to spare
    assert eater.statuses.get("no_ingredients", 0) > 0.5 * WINDOW  # room to spare
    assert per_second(eater.crafts) == pytest.approx(i.rate, rel=0.02)


@pytest.mark.parametrize("size", [1, 5, 100])
def test_the_long_handed_rate_by_stack_size(runs, size):
    """Its hand is 4 (1 + 3 researched), so a stack of 5 changes nothing and only a car (stack 1) slows it."""
    _, (r, _) = runs[f"long>recycler stack {size}"]
    (i,) = r.inserters
    (m,) = r.machines
    assert i.rate == pytest.approx(effects.long_inserter_rate(size), rel=0.02)
    assert (i.name, i.quality, i.hand) == (LONG, L, 4)
    assert only_working(i.statuses)
    assert m.statuses.get("no_ingredients", 0) > 0.5 * WINDOW
    if size >= 4:
        assert i.rate == pytest.approx(effects.LEGENDARY_LONG_INSERTER["belt_to_machine"], rel=0.02)  # F29, on a recycler


def test_rates_only_grow_with_the_stack_size():
    """What lets `stack_inserter_rate` take the next size down for one in between."""
    for link in ("belt_to_machine", "machine_to_machine", "machine_to_belt"):
        rates = [effects.LEGENDARY_STACK_INSERTER_BY_STACK[s][link] for s in sorted(effects.LEGENDARY_STACK_INSERTER_BY_STACK)]
        assert rates == sorted(rates) and len(set(rates)) == len(rates)
        assert rates[-1] < effects.LEGENDARY_STACK_INSERTER[link]
    assert set(STACKS) - {100} == set(effects.LEGENDARY_STACK_INSERTER_BY_STACK)  # every measured size has its case


def test_every_stack_size_in_the_game_is_a_measured_one_or_a_full_hand():
    """So no item takes the in-between guess: sizes are 1, 5, 10 and then 20 and up."""
    small = {i["stack_size"] for i in items.raw.values() if i["stack_size"] < effects.FULL_STACK}
    assert small == set(effects.LEGENDARY_STACK_INSERTER_BY_STACK)


# --- a 3x3 assembler 3 and a furnace take what an electromagnetic plant does ---------------------------------------
def test_an_assembler_3_takes_what_a_plant_does(runs):
    """F28 and F30 were measured into and out of electromagnetic plants; the 3x3 assembler 3 gets the same rates."""
    _, (r, _) = runs["belt>a3"]
    (i,) = r.inserters
    assert i.rate == pytest.approx(RATES["belt_to_machine"], rel=0.02)
    assert only_working(i.statuses)
    assert r.machines[0].statuses.get("item_ingredient_shortage", 0) > 0.2 * WINDOW

    _, (r, _) = runs["mixed>a3"]
    (i,) = r.inserters
    (m,) = r.machines
    assert i.rate == pytest.approx(RATES["mixed_belt_to_machine"], rel=0.02)
    assert only_working(i.statuses) and m.statuses.get("item_ingredient_shortage", 0) > 0.5 * WINDOW
    assert 4 * per_second(m.crafts) == pytest.approx(i.rate, rel=0.02)  # 1 plate and 3 cables a craft

    _, (r, _) = runs["a3>a3"]
    (i,) = r.inserters
    cable, circuit = r.machines
    assert i.rate == pytest.approx(RATES["machine_to_machine"], rel=0.02)
    assert cable.statuses.get("full_output", 0) > 0.5 * WINDOW and circuit.statuses.get("item_ingredient_shortage", 0) > 0.5 * WINDOW
    assert 2 * per_second(cable.crafts) == pytest.approx(i.rate, rel=0.02)

    assert effects.stack_inserter_rate("machine_to_belt", 100) == RATES["machine_to_belt"]  # a3>belt stack 100 above


def test_the_solver_matches_an_electric_furnace_with_beacons(runs):
    """`entity_rates` used to raise for a furnace. An electric furnace (productivity modules, 4 beacons) smelting ore: the
    engine's speed and productivity agree to 1e-6 and its output to 1%, and one inserter keeps it fed (F13)."""
    bp, (r, _) = runs["belt>furnace"]
    (furnace,) = machines_of(bp, EF)
    want = rates_of(bp, furnace, item="iron-ore")
    (m,) = r.machines
    (i,) = r.inserters
    assert want.recipe == "iron-plate" and len(checks.beacon_targets(bp)[furnace]) == 4
    assert m.crafting_speed == pytest.approx(want.crafting_speed, rel=1e-6)
    assert m.productivity == pytest.approx(want.effects.productivity, rel=1e-6)
    assert only_working(m.statuses)
    assert per_second(m.crafts) == pytest.approx(want.products["iron-plate"], rel=0.01)
    assert i.rate == pytest.approx(want.ingredients["iron-ore"], rel=0.02)  # it eats an ore a craft
    assert i.rate < 0.5 * RATES["belt_to_machine"]  # a furnace this fast is still far slower than the inserter


@pytest.mark.parametrize("name, k_item, p_item, product", [
    ("furnace pair", "iron-ore", "iron-plate", "steel-plate"),
    ("pipe pair", "iron-plate", "pipe", "pipe-to-ground"),
])
def test_one_k_feeding_two_p_runs_them_at_the_throttle(runs, name, k_item, p_item, product):
    """Plan finding 2: a K that two P between them eat more than it makes (the furnace pair is 129% used, the pipe pair
    1800%) is the limit, so the K never blocks and the pair makes what `effects.throttle` says: the K's whole output
    goes into the P's. Checked here for furnaces and 3x3 assemblers at the solver's beacon counts."""
    bp, (r, _) = runs[name]
    first, middle, last = machines_of(bp, A3, EF)
    k_rates = rates_of(bp, middle, item=k_item)
    p_rates = [rates_of(bp, p, item=p_item) for p in (first, last)]
    share = effects.throttle(k_rates, p_rates, p_item)
    assert share < 1
    k, *ps = (measured(r, bp, e) for e in (middle, first, last))
    amount = ratios.recipe_info(product)["amount"]
    for m, want in zip((k, *ps), (k_rates, *p_rates), strict=True):
        assert m.crafting_speed == pytest.approx(want.crafting_speed, rel=1e-6)
    assert only_working(k.statuses)  # never blocked: the P's take all it makes
    assert per_second(k.crafts) == pytest.approx(k_rates.products[p_item], rel=0.01)
    # the P's together: share x what they'd make flat out. Productivity and the steel research are in both sides.
    assert amount * sum(per_second(m.crafts) for m in ps) == pytest.approx(
        share * sum(w.products[product] for w in p_rates), rel=0.015)
    # and each P gets about half of the K's output, whichever is faster (the inserters take turns)
    for m, want in zip(ps, p_rates, strict=True):
        crafts = per_second(m.crafts) / (1 + want.productivity)  # base crafts: products_finished counts the bonus ones
        assert crafts * want.ingredients[p_item] / want.crafts_per_second == pytest.approx(k_rates.products[p_item] / 2, rel=0.03)


def test_burners_and_assembler_1_take_no_beacon_effects(runs):
    """F24, on the server: one beacon reaches a stone furnace, a steel furnace, an assembler 1 and an electric furnace,
    and only the electric furnace speeds up. The burners run on coal from a belt without ever running out."""
    bp, (r, _) = runs["burners"]
    stone, steel, assembler, electric = (machines_of(bp, n)[0] for n in
                                         ("stone-furnace", "steel-furnace", "assembling-machine-1", EF))
    assert [len(checks.beacon_targets(bp).get(e, [])) for e in (stone, steel, assembler, electric)] == [0, 0, 0, 1]
    for e, speed in ((stone, 2.5), (steel, 5.0), (assembler, 1.25)):  # legendary x2.5 of 1, 2 and 0.5
        m = measured(r, bp, e)
        assert m.crafting_speed == pytest.approx(speed, rel=1e-6)
        assert m.productivity == 0
        assert only_working(m.statuses)  # no no_fuel, no starvation
    stone_rates = effects.entity_rates(stone, research="all", item="iron-plate")
    steel_rates = effects.entity_rates(steel, research="all", item="iron-plate")
    assert (stone_rates.crafting_speed, steel_rates.crafting_speed) == (2.5, 5.0)
    assert per_second(measured(r, bp, stone).crafts) == pytest.approx(stone_rates.products["steel-plate"], rel=0.03)
    assert per_second(measured(r, bp, steel).crafts) == pytest.approx(steel_rates.products["steel-plate"], rel=0.03)
    m = measured(r, bp, electric)
    want = rates_of(bp, electric, item="iron-ore")
    assert m.crafting_speed == pytest.approx(want.crafting_speed, rel=1e-6) and m.productivity == pytest.approx(0.5)
    assert per_second(m.crafts) == pytest.approx(want.products["iron-plate"], rel=0.01)
    a1 = effects.entity_rates(assembler, beacons=[beacon((2, 0))])  # even handed the beacon, the solver ignores it
    assert a1.crafting_speed == pytest.approx(1.25) and a1.effects == effects.Effects()
    assert per_second(measured(r, bp, assembler).crafts) == pytest.approx(a1.products["iron-gear-wheel"], rel=0.01)


def test_the_foundrys_base_productivity_shows_in_its_crafts(runs):
    """Plan Risks: "whether its +50% base productivity shows in products_finished stays unverified" for belts, which
    refuse productivity modules (F21). It does: 180 crafts a second where the speed gives 120."""
    bp, (r, _) = runs["foundry"]
    (foundry_entity,) = machines_of(bp, "foundry")
    want = rates_of(bp, foundry_entity)
    (m,) = r.machines
    assert want.productivity == 0.5 and want.crafting_speed == pytest.approx(60)  # 4 x 2.5 x (1 + 4 x 125%)
    assert m.crafting_speed == pytest.approx(want.crafting_speed, rel=1e-6)
    assert m.productivity == pytest.approx(0.5)
    assert only_working(m.statuses)
    assert per_second(m.crafts) == pytest.approx(want.crafts_per_second * 1.5, rel=0.01) == pytest.approx(180, rel=0.01)
    assert 2 * per_second(m.crafts) == pytest.approx(want.products["transport-belt"], rel=0.01)  # 2 belts a craft


@pytest.mark.xfail(strict=True, raises=KeyError, reason="the harness result has no fuel counts, so a burner's coal use can't be measured "
                   "without a change to harness/mod/control.lua and runner.py (piece B's files)")
def test_a_burners_fuel_use_is_measured(runs):
    """machines.fuel_rate says a working stone or steel furnace burns 0.0225 coal/s (90 kW over coal's 4 MJ), from
    prototype data. Measuring it needs the fuel inventory in the result: the fuel inserters here only top the 5-coal
    stack up, so over a 60 s window they drop nothing (0 moved). Fails strictly once a `fuel` field is reported."""
    _, (r, _) = runs["burners"]
    burner = next(m for m in r.raw["machines"] if m["name"] == "stone-furnace")
    assert burner["fuel"]["burnt"] / SECONDS == pytest.approx(machines.fuel_rate("stone-furnace", L, "coal"), rel=0.02)
