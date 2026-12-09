"""plant_array (M2b, docs/red-circuits-plan.md): the generic beaconed plant array built for red circuits. Its layout,
ports and beacon counts, the sizing behind its defaults and notes, the optimiser's variants, one near item (green
circuits) as well as two, the flow check with a mutation per technique, and harness runs of the default red block,
an under-sized one and the optimiser's pick."""
import math
import types
from concurrent.futures import ThreadPoolExecutor

import pytest
from draftsman.constants import Direction
from draftsman.entity import new_entity

from blueprint_smith import checks, effects, generators, harness
from blueprint_smith import optimise as opt
from blueprint_smith.errors import BuildError, SpecError
from blueprint_smith.evaluate import evaluate
from blueprint_smith.generators import plant_array as pa
from blueprint_smith.harness.verdict import BLOCKED, feeds_only_machines, share
from blueprint_smith.pipeline import build

SPEC = {"type": "plant_array"}
REQUEST = {"item": "advanced-circuit", "rate": 240}
RED, CABLE = "advanced-circuit", "copper-cable"
N, E, S, W = Direction.NORTH, Direction.EAST, Direction.SOUTH, Direction.WEST


def _at(e) -> tuple[int, int]:
    return e.tile_position.x, e.tile_position.y


def _plants(bp, recipe) -> list:
    return sorted((e for e in bp.entities if e.name == pa.PLANT and e.recipe == recipe), key=lambda e: (_at(e)[1], _at(e)[0]))


def test_the_default_red_block_builds_clean():
    r = build(SPEC)
    assert opt.footprint(r.blueprint) == (42 + 3, 21)  # and the output's lane balancer (P4)
    assert [_at(e) for e in _plants(r.blueprint, RED)] == [(0, 0), (10, 0), (14, 0), (24, 0),
                                                           (0, 11), (10, 11), (14, 11), (24, 11)]
    assert [_at(e) for e in _plants(r.blueprint, CABLE)] == [(5, 0), (19, 0), (5, 11), (19, 11)]
    assert not [n for n in r.notes if n.startswith("WARNING")]


def test_ports_are_stacked_at_the_west_and_east_edges():
    ports = {p.item: p for p in build(SPEC).ports}
    assert {(item, p.role, p.tile, p.direction, p.stack) for item, p in ports.items()} == {
        ("copper-plate", "input", (0, 0), int(E), 4),
        ("electronic-circuit", "input", (0, 3), int(E), 4),
        ("plastic-bar", "input", (0, 6), int(E), 4),
        (RED, "output", (41 + 3, 10), int(E), 4),  # the end of the output's lane balancer (P4)
    }
    assert ports[RED].rate == 240
    # what the block eats at 240/s: 2 green and 2 plastic a craft, 4 cable from 1 copper per 2 (both at +175%)
    assert ports["electronic-circuit"].rate == pytest.approx(240 * 2 / 2.75)
    assert ports["plastic-bar"].rate == pytest.approx(240 * 2 / 2.75)
    assert ports["copper-plate"].rate == pytest.approx(240 * 4 / 2.75 / 2 / 2.75)


def test_beacon_counts_match_the_beacon_reach_check():
    """The sizing counts each plant's beacons from the geometry; checks.beacon_targets must agree (F24)."""
    bp = build(SPEC).blueprint
    targets = checks.beacon_targets(bp)
    assert [len(targets[e]) for e in _plants(bp, RED)] == [4, 4, 4, 5] * 2
    assert [len(targets[e]) for e in _plants(bp, CABLE)] == [4, 4] * 2
    products, middles = pa.beacon_counts(pa.row_layout(4), east_beacon=True)
    assert products == {0: 4, 10: 4, 14: 4, 24: 5} and middles == {5: 4, 19: 4}


def test_the_default_is_sized_by_the_solver_and_the_measured_rates():
    r = build(SPEC)
    assert "beacons per product plant, west to east: 4, 4, 4, 5; each row can make 120.27/s and delivers " \
           "120.00/s (120/s wanted)" in r.notes
    names = {e.name for e in r.blueprint.entities}
    assert {pa.LONG, pa.SPLITTER, pa.UNDERGROUND, pa.POLE} <= names
    inserters = [e for e in r.blueprint.entities if e.name in (pa.INSERTER, pa.LONG)]
    by_row = {}
    for e in inserters:
        by_row.setdefault((e.name, _at(e)[1]), []).append(_at(e)[0])
    assert by_row[(pa.INSERTER, -1)] == [1, 10, 15, 24]  # 1 near inserter a red plant (87.47/s, F30)
    assert by_row[(pa.LONG, -1)] == [5, 6, 19, 20]  # 2 long-handed a cable plant (2 x 13.33/s, F29)
    # 1 output inserter a red plant: the lane reset (T12) leaves each a half-empty lane at worst
    assert by_row[(pa.INSERTER, 4)] == [3, 12, 17, 27]
    assert sorted(x for (name, y), xs in by_row.items() if 0 <= y <= 3 for x in xs) == [4, 9, 18, 23]


def test_the_lane_reset_leaves_one_output_inserter_room():
    """Without the reset the last plant would drop onto a lane its row had filled to 73%, where one inserter gets
    21.69/s (T7). With it (T12) the fullest drop is onto a lane a quarter full: 60.56/s for 32.54/s."""
    notes = build({**SPEC, "output_inserters": 1}).notes
    assert ("advanced-circuit plant -> output lane (free slots on the filling lane): 1 stack inserter(s) carry "
            "60.56/s for 32.54/s") in notes
    assert not [n for n in notes if n.startswith("WARNING")]
    assert pa.reset_after(pa.row_layout(4)) == 2 and pa.reset_after(pa.row_layout(1)) == 0


def test_one_near_item_builds_green_circuits():
    r = build({**SPEC, "item": "electronic-circuit", "rate": 120})
    assert {p.item for p in r.ports if p.role == "input"} == {"copper-plate", "iron-plate"}
    tiles = {_at(e): e for e in r.blueprint.entities}
    assert pa.M_X + 1 not in {x for (x, y) in tiles if y == pa.IN_Y and tiles[(x, y)].name == pa.BELT}
    assert len([e for e in r.blueprint.entities if e.name == pa.SPLITTER]) == 2 + 1  # and the output's (P4)


def test_green_circuits_at_a_full_belt_are_left_to_the_circuit_block():
    """One green plant makes 350/s: any row would sit blocked on a full lane, so the array offers no variant."""
    assert pa.variants({"item": "electronic-circuit", "rate": 240}) == []
    assert any("would sit blocked on output" in n
               for n in build({**SPEC, "item": "electronic-circuit", "rate": 240}).notes)


def test_variants_are_the_solver_approved_inserter_counts():
    found = pa.variants(REQUEST)
    assert found and all(v["plants_per_row"] == 4 and v["east_beacon"] for v in found)
    assert {v["output_inserters"] for v in found} == {1, 2}
    assert {v["far_inserters"] for v in found} == {2, 3, 4}
    default = {**SPEC, "item": RED, "rate": 240, "plants_per_row": 4, "east_beacon": True, "near_inserters": 1,
               "hand_inserters": 1, "far_inserters": 2, "output_inserters": 1}
    assert default in found
    for v in found[:3]:
        build(v)


@pytest.mark.parametrize("request_", [
    {"item": "iron-ore", "rate": 10}, {"item": RED, "rate": 0}, {"item": RED, "rate": 241},
    {"item": RED, "rate": True},
])
def test_no_variants_for_what_it_cannot_make(request_):
    assert pa.variants(request_) == []


@pytest.mark.parametrize("bad", [
    {"item": "iron-ore"}, {"rate": 0}, {"rate": 300}, {"plants_per_row": 9}, {"east_beacon": "yes"},
    {"near_inserters": 3}, {"far_inserters": 0}, {"output_inserters": 3}, {"quality": "shiny"},
])
def test_spec_errors(bad):
    with pytest.raises(SpecError):
        build({**SPEC, **bad})


# --- the geometry is size-generic (M2c E1) -----------------------------------------------------------------

ASM3, FOUNDRY, FURNACE, STONE, STEEL = ("assembling-machine-3", "foundry", "electric-furnace", "stone-furnace",
                                        "steel-furnace")
PAIRS = {"EM/EM": pa.GEO, "asm3/asm3": pa.Geo(ASM3, ASM3), "foundry/foundry": pa.Geo(FOUNDRY, FOUNDRY),
         "stone/stone": pa.Geo(STONE, STONE), "asm3/steel": pa.Geo(ASM3, STEEL), "EM/asm3": pa.Geo(pa.PLANT, ASM3)}


def test_machine_sizes_come_from_prototype_data():
    assert {m: pa.tiles(m) for m in (pa.PLANT, ASM3, "assembling-machine-1", FURNACE, FOUNDRY, STONE, STEEL)} == {
        pa.PLANT: (4, 4), ASM3: (3, 3), "assembling-machine-1": (3, 3), FURNACE: (3, 3), FOUNDRY: (5, 5),
        STONE: (2, 2), STEEL: (2, 2)}


def test_the_default_geometry_is_the_red_blocks():
    g = pa.GEO
    assert (g.wp, g.hp, g.wk, g.hk) == (4, 4, 4, 4)
    assert (g.out_in_y, g.out_y, g.band_y, g.mirror_y, g.out_b_y, g.merge_y, g.m_b_y) == (4, 5, 6, 14, 9, 7, 10)
    assert g.counts == (("near_inserters", 2), ("hand_inserters", 2), ("far_inserters", 4), ("output_inserters", 2))
    row = pa.row_layout(4)
    assert (row.products, row.intermediates, row.end) == ((0, 10, 14, 24), (5, 19), 28)
    assert row.gaps == ((4, 5, 0), (9, 5, 10), (18, 19, 14), (23, 19, 24))
    assert pa.pole_columns(row) == [0, 4, 9, 18, 23, 29]
    assert (pa.row_layout(1).products, pa.row_layout(1).intermediates, pa.row_layout(1).end) == ((5,), (0,), 9)


@pytest.mark.parametrize("machine, band_y, mirror_y", [(ASM3, 5, 12), (pa.PLANT, 6, 14), (FOUNDRY, 7, 16)])
def test_everything_under_the_machines_hangs_off_the_product_height(machine, band_y, mirror_y):
    """The output row, the beacon band and the mirror line follow P's height (docs/m2c-plan.md, Layout)."""
    g = pa.Geo(machine, machine)
    assert (g.band_y, g.mirror_y) == (band_y, mirror_y)
    assert (g.out_in_y, g.out_y) == (g.hp, g.hp + 1)
    assert g.out_b_y == g.mirror_y - g.out_y and g.merge_y == (g.out_y + g.out_b_y) // 2
    assert g.mirror(g.mirror(3, 2), 2) == 3 and g.mirror(0, g.hp) == g.mirror_y - (g.hp - 1)


def test_the_row_pattern_follows_the_two_widths():
    """K at x + Wp + 1, the second P at x + Wp + Wk + 2, gaps either side of K, an odd tail of Wk + Wp + 1."""
    row = pa.row_layout(3, pa.Geo(ASM3, ASM3))
    assert (row.products, row.intermediates, row.end) == ((0, 8, 15), (4, 11), 18)
    assert row.gaps == ((3, 4, 0), (7, 4, 8), (14, 11, 15))
    row = pa.row_layout(2, pa.Geo(pa.PLANT, ASM3))  # a 4-wide P over a 3-wide K
    assert (row.products, row.intermediates, row.end) == ((0, 9), (5,), 13)
    assert row.gaps == ((4, 5, 0), (8, 5, 9))


def test_beacon_counts_at_other_sizes_match_the_plan():
    """docs/m2c-plan.md finding 3: a 3x3 gets 3 or 4 beacons (5 with the east one), no machine gets 1, and a K
    shorter than its P gets none, because the band sits 2 tiles under P (F24)."""
    g = pa.Geo(ASM3, ASM3)
    row = pa.row_layout(4, g)
    products, middles = pa.beacon_counts(row, False, g)
    assert [products[p] for p in row.products] == [3, 4, 4, 4] and [middles[k] for k in row.intermediates] == [4, 3]
    products, middles = pa.beacon_counts(row, True, g)
    assert [products[p] for p in row.products] == [3, 4, 4, 5] and [middles[k] for k in row.intermediates] == [4, 3]
    for name in ("asm3/steel", "EM/asm3"):  # K one tile shorter than P
        geo = PAIRS[name]
        _, middles = pa.beacon_counts(pa.row_layout(4, geo), True, geo)
        assert set(middles.values()) == {0}, name
    for name, geo in PAIRS.items():
        for n in range(1, 9):
            for east in (False, True):
                counts = {*pa.beacon_counts(pa.row_layout(n, geo), east, geo)[0].values()}
                assert not counts & {1, 2}, (name, n, east)


@pytest.mark.parametrize("name", PAIRS)
def test_poles_stay_within_wire_reach_and_every_plant_has_room(name):
    geo = PAIRS[name]
    for n in range(1, 9):
        row = pa.row_layout(n, geo)
        poles = pa.pole_columns(row)
        assert all(b - a <= 9 for a, b in zip(poles, poles[1:])), (n, poles)
        # a burner K that takes its fuel from the near belt gives a column to that inserter, so a lone K at the west end of
        # a one-plant row (one usable column) has none left for its long-handed one: the generator refuses that row
        assert min(pa.room_counts(row, geo)) >= (0 if n == 1 and pa.k_takes_fuel_from_near(geo) else 1), n


def test_inserter_maxima_are_what_each_edge_can_hold():
    """Even rows hold 4 long-handed inserters a K; an odd row's lone K at the west end or the tail sits partly out
    of a pole's reach and holds 3. The maxima used to say 4 and silently placed 3."""
    assert [pa.room_counts(pa.row_layout(n)) for n in (1, 2, 3, 4)] == [
        (2, 2, 3, 2), (2, 2, 4, 2), (2, 2, 3, 2), (2, 2, 4, 2)]
    # 2x2 furnaces: K's top edge holds 2 columns, one of which goes to its fuel inserter from the near belt
    assert pa.room_counts(pa.row_layout(4, pa.Geo(STONE, STONE)), pa.Geo(STONE, STONE)) == (1, 2, 1, 1)
    assert pa.room_counts(pa.row_layout(1, pa.Geo(STONE, STONE)), pa.Geo(STONE, STONE)) == (1, 2, 0, 1)


def test_a_count_the_edge_cannot_hold_is_refused_and_no_variant_asks_for_it():
    spec = {**SPEC, "item": "electronic-circuit", "rate": 100, "plants_per_row": 1}
    with pytest.raises(SpecError, match="far_inserters"):
        build({**spec, "far_inserters": 4})
    found = pa.variants({"item": "electronic-circuit", "rate": 100})
    assert found and all(not (v["plants_per_row"] % 2 and v["far_inserters"] > 3) for v in found)
    for v in found[::25]:
        build(v)


def test_the_red_variant_set_is_the_same_size_as_before_the_geometry_was_generalised():
    assert len(pa.variants(REQUEST)) == 24


# --- the flow check: one mutation per technique ---------------------------------------------------------------

def _mutated(monkeypatch, mutate):
    orig = generators.REGISTRY["plant_array"]

    def wrapper(spec):
        entities, notes, ports = orig(spec)
        mutate(entities)
        return entities, notes, ports

    monkeypatch.setitem(generators.REGISTRY, "plant_array", wrapper)


def _drop(*tiles, name=pa.BELT):
    return lambda es: es.__setitem__(slice(None), [e for e in es if not (e.name == name and _at(e) in tiles)])


def _turn(tile, direction, name=pa.BELT):
    return lambda es: [setattr(e, "direction", direction) for e in es if e.name == name and _at(e) == tile]


def _add(name, tile, direction):
    return lambda es: es.append(new_entity(name, tile_position=tile, direction=direction))


def _priority(tile, priority):
    return lambda es: [setattr(e, "output_priority", priority) for e in es if e.name == pa.SPLITTER and _at(e) == tile]


def _swap(tile, name):
    def mutate(es):
        for i, e in enumerate(es):
            if _at(e) == tile and e.name in (pa.INSERTER, pa.LONG):
                es[i] = new_entity(name, tile_position=tile, direction=e.direction)
    return mutate


@pytest.mark.parametrize("mutate, message", [
    # T8: plastic no longer side-loads row A's riser, so green would take both lanes
    (_drop((-1, -1)), "row A: no belt at (-1, -1) side-loading the riser from the east"),
    # T8: a belt feeding the riser from behind turns the T into a straight belt
    (_add(pa.BELT, (-2, 0), N), "row A: a belt feeds the riser at (-2, -1) from behind"),
    # T8, row B: plastic no longer side-loads row B's riser under the band
    (_drop((-1, 10)), "row B: no belt at (-1, 10) side-loading the riser from the east"),
    # row B's merged near belt broken on its way down x=-2
    (_drop((-2, 12)), "row B: no belt at (-2, 12) flowing south from its riser to its near belt"),
    # T9: output B's turn-in is gone, so the merge tile curves and row B never joins
    (_drop((33, 8)), "no belt at (33, 8) bringing output B north into the merge"),
    (_turn((33, 6), E), "no belt at (33, 6) bringing output A south into the merge"),
    (_turn((33, 7), S), "no belt at (33, 7) flowing east for both outputs to side-load"),
    (_turn((33, 5), E), "must turn output A south into the merge"),
    (_turn((33, 9), E), "must turn output B north into the merge"),
    # T12: the lane reset without priority splits evenly, so half the far lane stays full
    (_priority((13, 4), "none"), "row A: the lane reset turbo-splitter at (13.5, 5.0) must prioritise its inserter-side"),
    (_priority((13, 9), "left"), "row B: the lane reset turbo-splitter at (13.5, 10.0) must prioritise its inserter-side"),
    # T12: the priority half has no way back onto the output belt
    (_drop((14, 4)), "row A: no belt at (14, 4) flowing south to side-load the lane reset's priority half"),
    # T12: no lane reset at all
    (_drop((13, 9), name=pa.SPLITTER), "row B: 0 lane reset splitters on its output belt at y=9, not 1"),
    # an output inserter turned round unloads output A into a red plant
    (_turn((3, 4), S, name=pa.INSERTER), "moves items from output belt to product plant"),
    # a hand-off gap without its inserters: the first red plant of each row gets no cable
    (_drop((4, 0), (4, 14), name=pa.INSERTER), "has no inserter moving items from intermediate plant to product plant"),
    # T10: a stack inserter can't reach over the near belt; it feeds the cable plant from the near belt instead
    (_swap((5, -1), pa.INSERTER), "moves items from near belt to intermediate plant"),
    (_turn((3, -2), W), "on the near belt must flow east"),
])
def test_broken_layout_is_rejected(monkeypatch, mutate, message):
    _mutated(monkeypatch, mutate)
    with pytest.raises(BuildError) as err:
        build(SPEC)
    assert any(message in p for p in err.value.problems), err.value.problems


def test_the_unmutated_wrapper_builds(monkeypatch):
    _mutated(monkeypatch, lambda es: None)
    build(SPEC)


# --- any machine and intermediate (M2c E2) --------------------------------------------------------------------

SCIENCE = "automation-science-pack"
SCI = {"type": "plant_array", "item": SCIENCE, "rate": 240}
A3 = "assembling-machine-3"
A3_GEO = pa.Geo(A3, A3)


def _modules(e) -> set[str]:
    return {m.name for m in effects.modules_of(e)}


def test_the_done_test_builds_as_the_plan_sized_it():
    """docs/m2c-plan.md: science at 240/s is 8 assembler 3 a row (16 P) with 3-5 beacons each, gears in K, 245.4/s."""
    r = build(SCI)
    assert "8 automation-science-pack plants and 4 iron-gear-wheel plants per row, 2 rows" in r.notes
    assert ("beacons per product plant, west to east: 3, 4, 4, 4, 4, 3, 3, 4; each row can make 122.70/s and "
            "delivers 120.00/s (120/s wanted)") in r.notes
    assert not [n for n in r.notes if n.startswith("WARNING")]
    assert {(p.item, p.role, p.stack) for p in r.ports} == {("iron-plate", "input", 4), ("copper-plate", "input", 4),
                                                           (SCIENCE, "output", 4)}
    plants = [e for e in r.blueprint.entities if e.name == A3]
    assert len(plants) == 24 and {e.recipe for e in plants} == {SCIENCE, "iron-gear-wheel"}
    assert all(_modules(e) == {"productivity-module-3"} for e in plants)  # both recipes take productivity
    assert {tuple(sorted(_modules(e))) for e in r.blueprint.entities if e.name == pa.BEACON} == {("speed-module-3",)}


def test_row_2_builds_with_assembler_2_for_both_machines():
    """Plan row 2: science at 57/s in assembler 2s is 4 a row, 57.5/s (3 a row makes under 43)."""
    request = {"item": SCIENCE, "rate": 57, "product_machine": "assembling-machine-2",
               "intermediate_machine": "assembling-machine-2"}
    found = pa.skeletons(request)
    assert [(s.spec["plants_per_row"], s.spec["east_beacon"], round(s.bound, 2)) for s in found][:2] == [
        (4, False, 57.51), (4, True, 59.17)]
    r = build(found[0].spec)
    assert "4 automation-science-pack plants and 2 iron-gear-wheel plants per row, 2 rows" in r.notes
    plants = [e for e in r.blueprint.entities if e.name == "assembling-machine-2"]
    assert len(plants) == 12 and all(len(effects.modules_of(e)) == 2 for e in plants)  # its two slots, filled


def test_a_recipe_that_refuses_productivity_gets_speed_modules():
    """F25: a productivity module in a machine whose recipe refuses it is ejected, so the plants get speed-3 (boiler
    and pipe both refuse it)."""
    r = build({"type": "plant_array", "item": "boiler", "intermediate": "pipe", "rate": 4})
    plants = [e for e in r.blueprint.entities if e.name == A3]
    assert {e.recipe for e in plants} == {"boiler", "pipe"}
    assert all(_modules(e) == {"speed-module-3"} for e in plants)


def test_an_item_that_stacks_to_five_slows_the_output_inserters():
    """F31: a flamethrower stacks to 5, and a legendary stack inserter drops 21.83/s of those onto a belt, not 80."""
    r = build({"type": "plant_array", "item": "flamethrower", "rate": 4})
    assert any("flamethrower plant -> output lane" in n and "carry 21.83/s" in n for n in r.notes), r.notes
    assert any("carry 80.00/s" in n or "carry 87.47/s" in n for n in build(SCI).notes)
    assert pa.Recipe("car", "engine-unit", ("steel-plate",), "steel-plate", "engine-unit").lane == 30  # a stack of 1
    assert pa.Recipe(SCIENCE, "iron-gear-wheel", ("copper-plate",), "iron-plate", "iron-gear-wheel").lane == 120


def test_the_roles_are_tags_the_string_never_carries():
    r = build(SCI)
    assert not [e for e in r.blueprint.entities if e.tags]
    assert '"tags"' not in str(r.blueprint.to_dict())


def test_check_flow_needs_the_role_tags(monkeypatch):
    _mutated(monkeypatch, lambda es: [setattr(e, "tags", {}) for e in es])
    with pytest.raises(BuildError) as err:
        build(SPEC)
    assert any("plants tagged as its product and as its intermediate" in p for p in err.value.problems)


@pytest.mark.parametrize("spec, message", [
    ({"item": "iron-gear-wheel", "rate": 2}, None),  # its only intermediate is smelted: a furnace K (E5)
    ({"item": "wooden-chest"}, "wooden-chest"),  # not an item the scope covers
    ({"item": SCIENCE, "intermediate": "copper-plate"}, None),  # smelted: a furnace K (E5)
    ({"item": SCIENCE, "intermediate": "stone"}, "isn't an intermediate"),
    ({"item": SCIENCE, "product_machine": pa.PLANT}, "no machines in"),  # the EM plant can't craft it
    ({"item": SCIENCE, "product_machine": "assembling-machine-2", "intermediate_machine": A3}, None),  # builds
    ({"item": RED, "product_machine": pa.PLANT, "intermediate_machine": A3}, None),  # 4x4 P over 3x3 K: E6
    ({"item": RED, "product_machine": A3, "intermediate_machine": pa.PLANT}, "no taller than P"),  # K would hit the output
    ({"item": SCIENCE, "product_machine": "electric-furnace"}, "no machines in"),
    ({"item": SCIENCE, "product_machine": "stone-furnace"}, "no machines in"),
    ({"item": SCIENCE, "product_machine": "no-such-machine"}, "no machines in"),
])
def test_machine_and_intermediate_choices(spec, message):
    if message is None:
        build({"type": "plant_array", "rate": 2, **spec})
        return
    with pytest.raises(SpecError, match=message):
        build({"type": "plant_array", "rate": 2, **spec})


def test_skeletons_build_and_expand_into_the_solver_approved_tuples():
    skeletons = pa.skeletons({"item": SCIENCE, "rate": 240})
    assert all(s.bound >= 0.98 * 240 for s in skeletons)
    gears = [s for s in skeletons if s.spec.get("intermediate", "iron-gear-wheel") == "iron-gear-wheel"]
    copper = [s for s in skeletons if s.spec.get("intermediate") == "copper-plate"]  # smelted in an electric furnace K
    assert len(gears) == 4 and copper and len(gears) + len(copper) == len(skeletons)
    assert {s.spec.get("intermediate_machine", A3) for s in gears} == {A3, "assembling-machine-2"}
    assert {pa._parse(s.spec).geo.intermediate for s in copper} == {"electric-furnace"}  # K defaults to the one that can
    for s in skeletons:
        build(s.spec)  # the representative builds
        tunings = pa.expand(s)
        assert tunings and all(t.spec["near_inserters"] == t.counts[0] and t.spec["output_inserters"] == t.counts[3]
                               for t in tunings)
    default = gears[0].spec
    assert default.keys() == {"type", "item", "rate", "plants_per_row", "east_beacon", "near_inserters",
                              "hand_inserters", "far_inserters", "output_inserters"}  # no machine keys: the defaults


def test_the_optimiser_asks_the_plant_array_in_stages_and_the_circuit_block_alone_for_green():
    from blueprint_smith import generators
    assert "plant_array" in generators.SKELETONS and "plant_array" in generators.EXPANDERS
    assert pa.skeletons({"item": "iron-ore", "rate": 10}) == []  # nothing a recipe makes
    assert pa.skeletons({"item": SCIENCE, "rate": 10_000}) == []
    assert pa.skeletons({"item": SCIENCE, "rate": 240, "type": "circuit_block"}) == []
    assert pa.skeletons({"item": "no-such-item", "rate": 10}) == []


def _science_tiles():
    row = pa.row_layout(8, A3_GEO)
    poles = pa.pole_columns(row)
    merge_x = max(row.end + 3, pa.band(row, A3_GEO)[-1] + pa.BEACON_SIZE)
    rx = pa.output_plan(row, poles, 1, A3_GEO)[1]
    return row, poles, merge_x, rx


def test_the_lane_reset_finds_room_between_3_wide_plants():
    """Two output inserters a 3-wide plant leave no 2 free columns beside them, so the plant before the reset takes
    its leftmost columns; the red 4-wide block never needs that."""
    row, poles, _, _ = _science_tiles()
    for n_out in (1, 2):
        plan, rx = pa.output_plan(row, poles, n_out, A3_GEO)
        assert rx is not None and rx not in poles and rx + 1 not in poles
        assert not {rx, rx + 1} & {x for xs in plan.values() for x in xs}
    assert pa.room_counts(row, A3_GEO)[3] == 2
    red, red_poles = pa.row_layout(4), pa.pole_columns(pa.row_layout(4))
    assert pa.output_plan(red, red_poles, 2)[0][10] == [11, 12] and pa.output_plan(red, red_poles, 2)[1] == 13


@pytest.mark.parametrize("what", ["turn-in B", "lane reset B", "riser side-load", "output inserter turned"])
def test_broken_science_layout_is_rejected(monkeypatch, what):
    """The flow check holds for 3x3 machines and one near item (T8, T9, T12), by mutation."""
    row, poles, merge_x, rx = _science_tiles()
    g = A3_GEO
    first = sorted(row.products)[0]
    out_x = pa.output_plan(row, poles, 1, g)[0][first][0]
    mutate, message = {
        "turn-in B": (_drop((merge_x, g.merge_y + 1)),
                      f"no belt at ({merge_x}, {g.merge_y + 1}) bringing output B north into the merge"),
        "lane reset B": (_drop((rx, g.out_b_y), name=pa.SPLITTER),
                         f"row B: 0 lane reset splitters on its output belt at y={g.out_b_y}, not 1"),
        "riser side-load": (_drop((pa.M_X - 1, pa.IN_Y)), "row A: no belt at (-3, -1) side-loading the riser from the west"),
        "output inserter turned": (_turn((out_x, g.out_in_y), S, name=pa.INSERTER),
                                   "moves items from output belt to product plant"),
    }[what]
    _mutated(monkeypatch, mutate)
    with pytest.raises(BuildError) as err:
        build(SCI)
    assert any(message in p for p in err.value.problems), err.value.problems


# --- two near items at any plant height, one item on both belts (M2c E4) ---------------------------------------

A3 = "assembling-machine-3"
A1, EF = "assembling-machine-1", "electric-furnace"
POLE = {"type": "plant_array", "item": "big-electric-pole", "rate": 30, "intermediate": "copper-cable",
        "product_machine": A3, "intermediate_machine": A3}  # two near items (iron stick, steel plate) at 3x3
PIPE = {"type": "plant_array", "item": "pipe-to-ground", "rate": 40, "product_machine": A3, "intermediate_machine": A3}
FOUNDRY5 = pa.Geo("foundry", "foundry")  # 5x5 over 5x5: front-end geometry only, nothing builds it yet
ARROW = {0: "^", 4: ">", 8: "v", 12: "<"}

# docs/m2c-frontend-preview.md, as the generator lays it west of the plants: x = -8..-1, rows from the far input down
# to the far belt's turn into row B (the row belts that start at x = -6 and -1 are laid with the rows). C is the new
# tight shape (3-tall plants, two near items); red's is the confirmed one; 5-tall plants add filler belts.
FRONT_ENDS = {
    "C, tight: 3x3, two near items": (pa.Geo(A3, A3), 2, """
>S......
.Sv...>.
..D.S>^<
>>>>Sv.^
.....DS^
>>>>>>Sv
..U..U.v
..v..D.D
..v.....
..v.....
..v.....
..v..U.U
..v..>v<
..v...v.
..v...v.
..v...v.
..v...v.
..v...>.
........
"""),
    "red, wide: 4x4, two near items": (pa.GEO, 2, """
>S......
.Sv...>.
..D..>^<
>>>>S^.^
....Sv.^
.....D.^
>>>>>>S^
..U..USv
..v..D.D
..v.....
..v.....
..v.....
..v..U.U
..v..>v<
..v...v.
..v...v.
..v...v.
..v...v.
..v...v.
..v...>.
........
"""),
    "5x5, two near items": (FOUNDRY5, 2, """
>S......
.Sv...>.
..D..>^<
>>>>S^.^
....Sv.^
.....D.^
>>>>>>S^
..U..USv
..v..v.v
..v..D.D
..v.....
..v.....
..v.....
..v..U.U
..v..>v<
..v...v.
..v...v.
..v...v.
..v...v.
..v...v.
..v...v.
..v...>.
........
"""),
    "A: 3x3, one near item": (pa.Geo(A3, A3), 1, """
>S......
.Sv...>.
..D..>^.
>>>>S^..
..U.Sv..
..v..v..
..v..v..
..v..D..
..v.....
..v.....
..v.....
..v..U..
..v..>v.
..v...v.
..v...v.
..v...v.
..v...v.
..v...>.
........
"""),
    "B: band, no near item, 3x3": (pa.Geo(EF, EF), 0, """
>S......
.Sv.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
........
"""),
    "E: band-less, one near item, 3x3": (pa.Geo(A1, A1), 1, """
>S......
.Sv...>.
..D..>^.
>>>>S^..
..U.Sv..
..v..v..
..v..v..
..v..v..
..v..v..
..v..v..
..v..v..
..v..v..
..v..>v.
..v...>.
........
"""),
    "band-less, two near items, 3x3 (the tight shape without its tunnels)": (pa.Geo(A1, A1), 2, """
>S......
.Sv...>.
..D.S>^<
>>>>Sv.^
.....DS^
>>>>>>Sv
..U..U.v
..v..v.v
..v..v.v
..v..v.v
..v..v.v
..v..v.v
..v..>v<
..v...>.
........
"""),
    "band-less, no near item": (pa.Geo(A1, A1), 0, """
>S......
.Sv.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
..v.....
........
"""),
    "5x5, one near item": (FOUNDRY5, 1, """
>S......
.Sv...>.
..D..>^.
>>>>S^..
..U.Sv..
..v..v..
..v..v..
..v..v..
..v..v..
..v..D..
..v.....
..v.....
..v.....
..v..U..
..v..>v.
..v...v.
..v...v.
..v...v.
..v...v.
..v...v.
..v...v.
..v...>.
........
"""),
    # Row 8's far merge (the ore and the far-mode coal meet after two columns), and rows 6 and 7's coal as the only
    # near item. The fuel belt's first row is above the far belt's, so the far-mode picture starts one row higher.
    "D, far merge: 3x3 over 2x2, two near items and far fuel": (pa.Geo(A3, "steel-furnace"), 2, """
>v......
.>S.....
>^Sv..>.
...DS>^<
>>>>Sv.^
.....DS^
>>>>>>Sv
...U.U.v
...v.D.D
...v....
...v....
...v....
...v.U.U
...v.>v<
...v..v.
...v..v.
...v..v.
...v..v.
...v..>.
........
"""),
    "F, near fuel: 2x2 furnaces, band-less, coal the only near item": (pa.Geo("stone-furnace", "stone-furnace"), 1, """
>S......
.Sv...>.
..D..>^.
>>>>S^..
..U.Sv..
..v..v..
..v..v..
..v..v..
..v..v..
..v..v..
..v..>v.
..v...>.
........
"""),
}


def _front_picture(geo, n_near) -> str:
    grid = {}
    for e in pa.front_end(geo, n_near):
        x, y = _at(e)
        if e.name == pa.BELT:
            grid[(x, y)] = ARROW[int(e.direction)]
        elif e.name == pa.UNDERGROUND:
            grid[(x, y)] = "D" if e.io_type == "input" else "U"
        elif e.name == pa.SPLITTER:
            grid[(x, y)] = grid[(x, y + 1)] = "S"
    rows = range(pa.FAR_Y - (geo.fuel_mode == "far"), geo.mirror(pa.FAR_Y) + 1)
    return "\n".join("".join(grid.get((x, y), ".") for x in range(pa.PORT_X, 0)) for y in rows)


@pytest.mark.parametrize("name", FRONT_ENDS)
def test_the_front_end_is_the_approved_drawing(name):
    """E3's drawings (approved by the user 2026-12-09), tile for tile; red's is the confirmed in-game layout."""
    geo, n_near, picture = FRONT_ENDS[name]
    assert _front_picture(geo, n_near) == picture.strip("\n")


def test_only_plants_under_4_tall_take_the_tight_shape():
    assert [pa._tight(g, 2) for g in (pa.Geo(A3, A3), pa.GEO, FOUNDRY5)] == [True, False, False]
    assert not pa._tight(pa.Geo(A3, A3), 1)
    assert [pa.front_rows(g, 2) for g in (pa.Geo(A3, A3), pa.GEO)] == [(0, 2), (0, 3)]


def test_two_near_items_are_built_at_3_and_4_tall():
    (pair,) = [p for p in pa._pairs("big-electric-pole", "copper-cable")]
    assert {(g.product, g.intermediate) for g in pa._geos(pair)} >= {(pa.PLANT, pa.PLANT), (A3, A3)}


def test_two_near_items_at_3x3_build_clean_and_arrive_two_rows_apart():
    r = build(POLE)
    assert not [n for n in r.notes if n.startswith("WARNING")]
    ys = {p.item: p.tile[1] for p in r.ports if p.role == "input"}
    assert (ys["iron-stick"] - ys["copper-plate"], ys["steel-plate"] - ys["iron-stick"]) == (3, 2)
    red = {p.item: p.tile[1] for p in build(SPEC).ports if p.role == "input"}
    assert (red["electronic-circuit"] - red["copper-plate"], red["plastic-bar"] - red["electronic-circuit"]) == (3, 3)


def test_one_item_on_both_belts_has_a_port_and_a_rate_for_each():
    """Plan finding 8, row 5: pipe-to-ground eats 5 iron plates a craft and its pipe plants 1 each per pipe, so the
    two iron plate belts carry different rates, and each gets its own port and its own panel."""
    r = build(PIPE)
    plates = [p for p in r.ports if p.role == "input" and p.item == "iron-plate"]
    assert len(plates) == 2 and plates[0].tile != plates[1].tile
    assert sorted(p.rate for p in plates) == pytest.approx([100.0, 200.0], rel=0.01)  # P's 5 a craft; K's 10 pipes a craft
    panels = [e for e in r.blueprint.entities if e.name == "display-panel" and e.icon and e.icon.name == "iron-plate"]
    assert len(panels) == 2
    assert all(len(effects.modules_of(e)) == 4 for e in r.blueprint.entities if e.name == A3)
    assert {m.name for e in r.blueprint.entities if e.name == A3 for m in effects.modules_of(e)} == {"speed-module-3"}


def test_the_sizing_knows_what_limits_pipe_to_ground():
    """The plan's row 5 quotes the machines' capacity (134.6/s at 5 a row). The K's three long-handed inserters carry
    40 iron plates/s, which is 8 products/s a K: 48/s from 6 K, measured at 48.00/s in the harness."""
    sk = pa.skeletons({"item": "pipe-to-ground", "rate": 40, "product_machine": A3, "intermediate_machine": A3})
    assert [(s.spec["plants_per_row"], round(s.bound, 1)) for s in sk][:2] == [(5, 48.0), (5, 48.0)]
    assert pa.skeletons({"item": "pipe-to-ground", "rate": 130, "product_machine": A3, "intermediate_machine": A3}) == []


# the new trace in check_flow follows each input belt from the west edge, by mutation: tight 3x3 and wide 4x4
TIGHT_MUTATIONS = [
    (_drop((-3, 0)), "near input 1 at (-8, 0): nothing at (-3, 0) to take the items from (-4, 0)"),  # south branch
    (_drop((-1, 3)), "near input 2 at (-8, 2): nothing at (-1, 3) to take the items from (-1, 2)"),
    (_drop((-3, 8), name=pa.UNDERGROUND), "the underground at (-3, 4) has no exit within reach"),  # tunnel exit
    (_drop((-1, 4), name=pa.UNDERGROUND), "near input 2 at (-8, 2): nothing at (-1, 4)"),  # tunnel entrance
    (_drop((-6, 3), name=pa.UNDERGROUND), "the underground at (-6, -1) has no exit within reach"),  # the far hop
    (_turn((-6, 8), E), "the far input at (-8, -3): nothing at (-5, 8)"),  # row B's far column turned away
    (_turn((-3, -1), W), "near input 1 at (-8, 0): the belt at (-4, -1) doesn't take the items coming from (-3, -1)"),
    (_drop((-8, 2)), "the array needs its far input at (-8, -3) and 2 near input(s) at x=-8"),
]
WIDE_MUTATIONS = [
    (_drop((-3, 1)), "near input 1 at (-8, 0): nothing at (-3, 1) to take the items from (-4, 0)"),
    (_drop((-1, 4)), "near input 2 at (-8, 3): nothing at (-1, 4) to take the items from (-2, 3)"),
    (_drop((-1, 9), name=pa.UNDERGROUND), "the underground at (-1, 5) has no exit within reach"),
    (_drop((-6, 4), name=pa.UNDERGROUND), "the underground at (-6, -1) has no exit within reach"),
]


@pytest.mark.parametrize("mutate, message", TIGHT_MUTATIONS)
def test_a_broken_tight_front_end_is_rejected(monkeypatch, mutate, message):
    _mutated(monkeypatch, mutate)
    with pytest.raises(BuildError) as err:
        build(POLE)
    assert any(message in p for p in err.value.problems), err.value.problems


@pytest.mark.parametrize("mutate, message", WIDE_MUTATIONS)
def test_a_broken_wide_front_end_is_rejected(monkeypatch, mutate, message):
    _mutated(monkeypatch, mutate)
    with pytest.raises(BuildError) as err:
        build(SPEC)
    assert any(message in p for p in err.value.problems), err.value.problems


def test_the_unmutated_tight_wrapper_builds(monkeypatch):
    _mutated(monkeypatch, lambda es: None)
    build(POLE)


def test_an_underground_entrance_fed_from_the_side_is_rejected():
    """A belt turning into an underground entrance from the side fills one lane only, so the trace refuses it."""
    from draftsman.blueprintable import Blueprint
    bp = Blueprint()
    bp.entities.append(new_entity(pa.BELT, tile_position=(pa.PORT_X, pa.FAR_Y), direction=E))
    bp.entities.append(new_entity(pa.UNDERGROUND, tile_position=(pa.PORT_X + 1, pa.FAR_Y), direction=S, io_type="input"))
    bp.entities.append(new_entity(pa.UNDERGROUND, tile_position=(pa.PORT_X + 1, pa.FAR_Y + 3), direction=S, io_type="output"))
    problems = pa._front_end_problems(bp, pa.GEO, 0)
    assert any("doesn't take the items coming from" in p for p in problems), problems
    bp.entities[1].direction = E  # fed from behind it is fine: the entrance itself is no longer the problem
    assert not any("doesn't take" in p for p in pa._front_end_problems(bp, pa.GEO, 0))



# --- the harness (real server; skipped without one) ---------------------------------------------------------

HARNESS_SPECS = {"default": SPEC, "two output inserters": {**SPEC, "output_inserters": 2}}


@pytest.fixture(scope="module")
def runs():
    try:
        harness.find_server()
    except harness.HarnessUnavailable as e:
        pytest.skip(f"no headless server: {e}")
    built = {name: build(spec) for name, spec in HARNESS_SPECS.items()}  # serially: build records warnings process-wide
    with ThreadPoolExecutor(len(built)) as ex:
        return dict(zip(built, ex.map(lambda b: evaluate(b, research="all"), built.values())))


@pytest.mark.harness
def test_the_default_red_block_fills_a_stacked_turbo_belt(runs):
    ev = runs["default"]
    assert ev.verdict.passed, "\n".join(ev.verdict.problems)
    (o,) = ev.result.outputs
    assert o.produced_rate >= 0.98 * 240
    assert o.lane_rates == pytest.approx([120, 120], rel=0.02)
    reds = [m for m in ev.result.machines if m.recipe == RED]
    cables = [m for m in ev.result.machines if m.recipe == CABLE]
    assert len(reds) == 8 and len(cables) == 4
    assert all(feeds_only_machines(m) for m in cables) and not any(feeds_only_machines(m) for m in reds)
    # the lane reset (T12) leaves no red plant waiting on a full lane: 1.1% blocked at most without it
    assert max(share(m, BLOCKED, ev.window_ticks) for m in reds) <= 0.01


@pytest.mark.harness
def test_two_output_inserters_a_plant_also_pass(runs):
    """T7, T12: the user's in-game copy had 2 a plant before they found 1 enough (2026-10-12)."""
    ev = runs["two output inserters"]
    assert ev.verdict.passed, "\n".join(ev.verdict.problems)
    (o,) = ev.result.outputs
    assert o.lane_rates == pytest.approx([120, 120], rel=0.02)


@pytest.mark.harness
def test_one_output_inserter_swings_by_less_than_its_hand(runs):
    """A red plant's result slots swing with its stack inserter's 16-item hand: the growth bar allows for it, and
    the default's growth stays within it (it read 4-7 items, not building, over 6x the window)."""
    ev = runs["default"]
    reds = [m for m in ev.result.machines if m.recipe == RED]
    assert all(m.unload_hand == 16 for m in reds)
    assert max(m.output_growth for m in reds) <= 16


@pytest.mark.harness
def test_the_optimiser_picks_a_passing_red_block(runs):  # `runs` only to skip without a server
    found = opt.optimise(REQUEST)
    assert found.winner is not None
    assert found.winner.spec["type"] == "plant_array"
    assert found.winner.evaluation.verdict.passed


# --- no near items, furnaces and blocks with no beacons (M2c E5) -----------------------------------------------------
STEELS = {"type": "plant_array", "item": "steel-plate", "rate": 36, "product_machine": EF,
         "intermediate_machine": EF}  # plan row 3: no near item, furnaces both, a band
FIRST = {"type": "plant_array", "item": SCIENCE, "rate": 2, "product_machine": A1,
         "intermediate_machine": A1}  # plan row 1: assembler 1 takes no beacons, so no band
ENGINE = {"type": "plant_array", "item": "engine-unit", "rate": 48, "intermediate": "steel-plate",
          "product_machine": A3, "intermediate_machine": EF}  # plan row 4: two near items, a furnace K
BARE_TWO = {**POLE, "rate": 2, "product_machine": A1, "intermediate_machine": A1}  # two near items, no band


def test_a_furnace_plant_carries_no_recipe_and_is_found_by_its_tags():
    """F13: a furnace picks its recipe from what is put in, so the generator tags what each plant is and check_flow reads
    the tags; the pipeline strips them again, so the string holds no trace."""
    raw, _, _ = pa.plant_array(STEELS)
    plants = [e for e in raw if e.name == EF]
    assert {e.tags["bps_role"] for e in plants} == {"product", "intermediate"}
    assert {e.tags["bps_recipe"] for e in plants} == {"steel-plate", "iron-plate"}
    assert not any(getattr(e, "recipe", None) for e in plants)
    r = build(STEELS)
    built = [e for e in r.blueprint.entities if e.name == EF]
    assert len(built) == len(plants) == 12 and not any(e.tags for e in r.blueprint.entities)
    # both recipes take productivity, so productivity-3 fills the two slots
    assert {m.name for e in built for m in effects.modules_of(e)} == {"productivity-module-3"}
    assert all(len(effects.modules_of(e)) == 2 for e in built)


def test_no_near_item_means_one_input_and_no_near_belts_or_inserters():
    raw, notes, ports = pa.plant_array(STEELS)
    assert [(p.role, p.item) for p in ports] == [("input", "iron-ore"), ("output", "steel-plate")]
    geo = pa.Geo(EF, EF)
    assert not [e for e in raw if e.name == pa.BELT and _at(e)[1] in (pa.NEAR_Y, geo.mirror(pa.NEAR_Y))
                and _at(e)[0] >= pa.M_X]  # no near belts (the far column crosses their rows at x = -6)
    assert not [e for e in raw if e.name == pa.BELT and _at(e)[0] in (pa.M_X, pa.M_X - 1, pa.M_X + 1)
                and pa.NEAR_Y <= _at(e)[1] <= geo.mirror(pa.NEAR_Y)]  # no risers, no side-loading belts
    assert not [n for n in notes if "near belt" in n or n.startswith("WARNING")]
    assert not [e for e in raw if e.name == pa.INSERTER and math.floor(e.pickup_position.y) in (pa.NEAR_Y, geo.mirror(pa.NEAR_Y))]


def test_a_spec_cannot_ask_for_near_inserters_when_there_is_no_near_item():
    with pytest.raises(SpecError, match="has none"):
        build({**STEELS, "near_inserters": 1})


def test_a_block_with_no_beacons_shares_one_output_belt():
    """Drawing E: assembler 1 takes no beacons (F24), so there's no band, no east merge and no lane reset; row A's
    inserters drop on the shared belt's far lane and row B's on its near one."""
    geo = pa.Geo(A1, A1)
    assert not geo.banded and geo.out_b_y == geo.out_y == geo.merge_y == 4
    raw, notes, ports = pa.plant_array(FIRST)
    assert not [e for e in raw if e.name == pa.BEACON] and not [e for e in raw if e.name == pa.SPLITTER and _at(e)[0] > 0]
    belt = sorted(_at(e)[0] for e in raw if e.name == pa.BELT and _at(e)[1] == geo.out_y and _at(e)[0] >= 0)
    assert belt == list(range(belt[0], belt[-1] + 1))  # one unbroken belt
    outs = [e for e in raw if e.name == pa.INSERTER and math.floor(e.drop_position.y) == geo.out_y]
    assert {_at(e)[1] for e in outs} == {geo.out_in_y, geo.mirror(geo.out_in_y)}  # one inserter row each side
    (out,) = [p for p in ports if p.role == "output"]
    assert out.tile == (belt[-1], geo.out_y) and belt[-1] == max(_at(e)[0] for e in outs)  # it ends at the last inserter
    assert any("no beacons" in n for n in notes) and not [n for n in notes if n.startswith("WARNING")]
    build(FIRST)  # the pipeline's own ends (panels, the output's lane balancer) fit after it


def test_a_beaconless_block_has_no_east_pole_or_east_beacon():
    row = pa.row_layout(4, pa.Geo(A1, A1))
    assert pa.pole_columns(row, pa.Geo(A1, A1))[-1] < row.end and pa.pole_columns(row, pa.Geo(A3, A3))[-1] == row.end + 1
    with pytest.raises(SpecError, match="takes beacons"):
        build({**FIRST, "east_beacon": True})


def test_a_bare_spec_keeps_its_old_meaning_and_smelted_intermediates_are_asked_for():
    """Before furnaces could be built a bare science spec meant gears; it still does. The optimiser tries every pair."""
    pair, geo = pa._choose(SCIENCE)
    assert (pair.intermediate, geo) == ("iron-gear-wheel", pa.Geo(A3, A3))
    pair, geo = pa._choose(SCIENCE, "copper-plate")
    assert (pair.intermediate, geo) == ("copper-plate", pa.Geo(A3, EF))
    pair, geo = pa._choose("iron-gear-wheel")  # its only intermediate is smelted: a furnace K, an assembler P
    assert (pair.intermediate, geo.intermediate) == ("iron-plate", EF)
    assert pa._choose("steel-plate")[1] == pa.Geo(EF, EF)


def test_two_near_items_with_a_furnace_k_build_at_3x3():
    """Plan row 4: engine units from gears and pipes beside a steel-plate furnace."""
    r = build(ENGINE)
    inputs = {p.item: p for p in r.ports if p.role == "input"}
    assert set(inputs) == {"iron-plate", "iron-gear-wheel", "pipe"}
    assert len({p.tile for p in inputs.values()}) == 3 and {p.tile[0] for p in inputs.values()} == {0}  # three belts, west edge
    assert not [n for n in r.notes if n.startswith("WARNING")]
    assert {e.name for e in r.blueprint.entities if e.name in (A3, EF)} == {A3, EF}


def test_two_near_items_without_a_band_build_with_straight_runs():
    build(BARE_TWO)
    raw, _, _ = pa.plant_array(BARE_TWO)
    assert not [e for e in raw if e.name == pa.BEACON]
    # the only undergrounds are the two hops (far item, first near item) at the top, none under a band
    assert sorted(_at(e) for e in raw if e.name == pa.UNDERGROUND) == [(-6, -1), (-6, 3), (-3, 1), (-3, 3)]


BARE_MUTATIONS = [
    (_drop((-3, 5)), "near input 1 at (-8, 0): nothing at (-3, 5) to take the items from (-3, 4)"),
    (_drop((-1, 5)), "near input 2 at (-8, 2): nothing at (-1, 5) to take the items from (-1, 4)"),
    (_drop((-6, 7), name=pa.BELT), "the far input at (-8, -3): nothing at (-6, 7) to take the items from (-6, 6)"),
]


@pytest.mark.parametrize("mutate, message", BARE_MUTATIONS)
def test_a_broken_beaconless_front_end_is_rejected(monkeypatch, mutate, message):
    _mutated(monkeypatch, mutate)
    with pytest.raises(BuildError) as err:
        build(BARE_TWO)
    assert any(message in p for p in err.value.problems), err.value.problems


NO_NEAR_MUTATIONS = [
    (_drop((-6, 5)), "the far input at (-8, -3): nothing at (-6, 5) to take the items from (-6, 4)"),
    (_turn((-6, 8), E), "the far input at (-8, -3): nothing at (-5, 8)"),
    (_add(pa.BELT, (-8, 0), E), "the array needs its far input at (-8, -3) and 0 near input(s) at x=-8"),
]


@pytest.mark.parametrize("mutate, message", NO_NEAR_MUTATIONS)
def test_a_broken_front_end_with_no_near_item_is_rejected(monkeypatch, mutate, message):
    _mutated(monkeypatch, mutate)
    with pytest.raises(BuildError) as err:
        build(STEELS)
    assert any(message in p for p in err.value.problems), err.value.problems


def test_a_turned_belt_on_the_shared_output_is_rejected(monkeypatch):
    geo = pa.Geo(A1, A1)
    _mutated(monkeypatch, _turn((6, geo.out_y), S))
    with pytest.raises(BuildError) as err:
        build(FIRST)
    assert any("on the output belt must flow east" in p for p in err.value.problems), err.value.problems


def test_a_furnace_block_with_a_missing_hand_off_is_rejected(monkeypatch):
    """The role tags are what check_flow reads for a furnace: without its hand-off inserters a steel plant has no
    iron plates coming in."""
    raw, _, _ = pa.plant_array(STEELS)
    hands = [e for e in raw if e.name == pa.INSERTER and 0 <= _at(e)[1] < 3 and math.floor(e.pickup_position.x) != math.floor(e.drop_position.x)]
    assert hands
    _mutated(monkeypatch, lambda es: es.__setitem__(slice(None), [e for e in es if e not in hands]))
    with pytest.raises(BuildError) as err:
        build(STEELS)
    assert any("has no inserter moving items from intermediate plant to product plant" in p for p in err.value.problems)


# --- a K shorter than its P (M2c E6) ----------------------------------------------------------------------------------
MIXED = {"type": "plant_array", "item": RED, "rate": 20, "product_machine": pa.PLANT, "intermediate_machine": A3}


def test_a_shorter_k_is_top_aligned_and_runs_unbeaconed():
    """The band sits 2 tiles under P (F24), so a K one row shorter is out of reach of every beacon (plan finding 11)."""
    geo = pa.Geo(pa.PLANT, A3)
    assert (geo.hp, geo.hk) == (4, 3)
    row = pa.row_layout(3, geo)
    p_beacons, k_beacons = pa.beacon_counts(row, False, geo)
    assert all(n >= 3 for n in p_beacons.values()) and set(k_beacons.values()) == {0}
    raw, _, _ = pa.plant_array(MIXED)
    ks = [e for e in raw if e.name == A3]
    assert ks and {_at(e)[1] for e in ks if _at(e)[1] < 10} == {0}  # row A's K start on row A's first row
    assert {m.name for e in ks for m in effects.modules_of(e)} == {"productivity-module-3"}
    build(MIXED)


def test_the_band_drops_beacons_that_reach_nothing():
    """When the row starts with a K that isn't beaconed, the west beacon would reach no machine."""
    geo = pa.Geo(pa.PLANT, A3)
    one = pa.row_layout(1, geo)  # K first, then P
    assert one.intermediates[0] < one.products[0] and pa.WEST_BEACON_X not in pa.band(one, geo)
    red = pa.row_layout(4)  # red keeps its whole band: every 3 tiles until the last P has 4
    assert pa.band(red) == list(range(pa.WEST_BEACON_X, max(red.products) + pa.GEO.wp - 1 + 3 + 1, pa.BEACON_SIZE))
    # and a P that takes none leaves only the beacons beside the K, with no east beacon
    geo = pa.Geo(A1, A3)
    assert not geo.east_ok and all(any(pa._reaches(bx, geo.band_y, k, 0, A3) for k in pa.row_layout(4, geo).intermediates)
                                   for bx in pa.band(pa.row_layout(4, geo), geo))
    with pytest.raises(SpecError, match="takes beacons"):
        build({"type": "plant_array", "item": SCIENCE, "rate": 2, "product_machine": A1, "intermediate_machine": A3,
               "east_beacon": True})


@pytest.mark.parametrize("pair", [
    (pa.PLANT, A3), (A3, EF), (A1, EF), (A3, A1),
    ("foundry", A3),
])
def test_mixed_machine_rows_build_clean(pair):
    product, middle = pair
    item = {pa.PLANT: RED, A3: SCIENCE, A1: SCIENCE, "foundry": "fast-transport-belt"}[product]
    spec = {"type": "plant_array", "item": item, "rate": 1, "product_machine": product, "intermediate_machine": middle}
    if middle == EF:  # a smelting K: copper plate for science, steel for the engine
        spec["intermediate"] = "copper-plate"
    r = build(spec)
    assert not [n for n in r.notes if n.startswith("WARNING: the block delivers")]


def test_a_mixed_row_with_a_missing_hand_off_is_rejected(monkeypatch):
    raw, _, _ = pa.plant_array(MIXED)
    hands = [e for e in raw if e.name == pa.INSERTER and 0 <= _at(e)[1] < 3 and math.floor(e.pickup_position.x) != math.floor(e.drop_position.x)]
    assert hands
    _mutated(monkeypatch, lambda es: es.__setitem__(slice(None), [e for e in es if e not in hands]))
    with pytest.raises(BuildError) as err:
        build(MIXED)
    assert any("has no inserter moving items from intermediate plant to product plant" in p for p in err.value.problems)


# --- fuel for burner furnaces (M2c E7) --------------------------------------------------------------------------------
STONE = "stone-furnace"
STEELF = "steel-furnace"
ROW6 = {"type": "plant_array", "item": "steel-plate", "rate": 1, "intermediate": "iron-plate", "product_machine": STONE,
        "intermediate_machine": STONE}
ROW8 = {"type": "plant_array", "item": "low-density-structure", "rate": 2, "intermediate": "steel-plate",
        "product_machine": A3, "intermediate_machine": STEELF}


def _top_inserters(raw, pick_y):
    """The inserters on the top edge that pick up from belt row `pick_y` (NEAR_Y or FAR_Y), by tile."""
    return sorted(_at(e) for e in raw if e.name in (pa.INSERTER, pa.LONG) and _at(e)[1] == pa.IN_Y
                  and math.floor(e.pickup_position.y) == pick_y)


def test_burner_furnaces_have_a_fuel_mode_by_which_machine_burns():
    assert [pa.Geo(p, k).fuel_mode for p, k in ((STONE, STONE), (STONE, EF), (A3, STEELF), (A3, A3), (EF, EF))] == [
        "near", "near", "far", None, None]


def test_a_spec_may_name_a_fuel_only_where_something_burns_and_only_a_real_one():
    with pytest.raises(SpecError, match="'fuel' is for burner machines"):
        build({**ROW6, "product_machine": EF, "intermediate_machine": EF, "fuel": "coal"})
    with pytest.raises(SpecError, match="isn't a fuel"):
        build({**ROW6, "fuel": "iron-plate"})
    r = build({**ROW6, "fuel": "solid-fuel"})
    assert "solid-fuel" in [p.item for p in r.ports if p.role == "input"]
    assert "coal" not in [p.item for p in r.ports]


def test_a_burner_over_a_machine_that_takes_beacons_is_refused():
    """E3's refusal: a burner P takes no beacons, so a block of it has no band for a K that does. Every burner is a 2x2
    furnace, so the height rule (K no taller than P) turns such a K away first; the refusal is the rule's own, checked
    here for the day a machine that takes beacons is as small."""
    pair = types.SimpleNamespace(near=())
    for burner in (STONE, STEELF):
        assert "takes no beacons and burns fuel, so a block of it has no beacon band for electric-furnace" in \
            pa._refusal(pair, burner, EF)
        assert pa._refusal(pair, burner, STEELF) is None
    assert pa._refusal(pair, EF, STONE) is None
    with pytest.raises(SpecError, match="K no taller than P"):
        build({**ROW6, "intermediate_machine": EF})


def test_a_burner_that_would_need_two_near_items_besides_its_fuel_is_refused():
    """E3's other refusal: the fuel is a near item, and the near belts carry two at most. No vanilla furnace recipe has a
    second near item, so this is checked on the rule itself."""
    two = types.SimpleNamespace(near=("a", "b"))
    assert "can't carry two near items" in pa._refusal(two, STONE, STONE)
    assert pa._refusal(two, A3, A3) is None
    assert pa._refusal(types.SimpleNamespace(near=("a",)), STONE, STONE) is None


def test_near_fuel_rides_its_own_belt_and_the_furnaces_take_it_through_an_ordinary_inserter():
    """Rows 6 and 7 (drawing F): the fuel is the only near item. Each furnace P takes it with one inserter, and each
    furnace K with one beside its long-handed one (ore from the far belt)."""
    raw, notes, ports = pa.plant_array(ROW6)
    assert [(p.item, p.tile) for p in ports if p.role == "input"] == [("iron-ore", (-8, -3)), ("coal", (-8, 0))]
    coal = [p for p in ports if p.item == "coal"][0]
    assert coal.rate == pytest.approx(0.36)  # 16 stone furnaces at 90 kW each, 4 MJ a piece
    near = _top_inserters(raw, pa.NEAR_Y)
    far = _top_inserters(raw, pa.FAR_Y)
    ks = sorted(_at(e) for e in raw if e.name == STONE and e.tags["bps_role"] == "intermediate" and _at(e)[1] == 0)
    ps = sorted(_at(e) for e in raw if e.name == STONE and e.tags["bps_role"] == "product" and _at(e)[1] == 0)
    assert len(far) == len(ks) == 3 and len(near) == len(ps) + len(ks) == 8
    assert all(any(k[0] <= x < k[0] + 2 for x in (n[0] for n in near)) for k in ks)  # a fuel inserter on every K
    assert all(any(p[0] <= n[0] < p[0] + 2 for n in near) for p in ps)
    assert "coal on the near belt, 0.360/s with every burner working" in notes
    assert not [n for n in notes if n.startswith("near belt") or "WARNING" in n]


def test_far_fuel_shares_the_far_belt_and_no_inserter_takes_it_from_the_near_belt_for_k():
    """Row 8 (drawing D): only K burns, so its coal rides the far belt's second lane. K's inserters are all long-handed."""
    raw, notes, ports = pa.plant_array(ROW8)
    assert [(p.item, p.tile) for p in ports if p.role == "input"][:2] == [("coal", (-8, -4)), ("iron-plate", (-8, -2))]
    assert pa.k_takes_fuel_from_near(pa.Geo(A3, STEELF)) is False
    ks = [e for e in raw if e.name == STEELF]
    assert ks and all(e.tags["bps_role"] == "intermediate" for e in ks)
    near_feeders = [(_at(e)) for e in raw if e.name == pa.INSERTER and _at(e)[1] == pa.IN_Y]
    assert not [x for x, y in near_feeders if any(_at(k)[0] <= x < _at(k)[0] + 2 for k in ks)]
    assert "coal on the far belt's second lane, 0.135/s with every burner working" in notes


def test_every_input_gets_a_label_and_the_fuel_input_is_one_of_them():
    for spec, n in ((ROW6, 2), (ROW8, 4)):
        r = build(spec)
        panels = [e for e in r.blueprint.entities if e.name == "display-panel"]
        assert len(panels) == n == len([p for p in r.ports if p.role == "input"])


@pytest.mark.parametrize("mutate, message", [
    # T8's twin for the far merge: the merge tile gone, so neither belt has anything to side-load
    (_drop((-7, -3)), "no belt at (-7, -3) flowing east for the far item and the fuel to side-load"),
    # the fuel no longer comes down into the merge from the north, so it can't take the north lane
    (_turn((-7, -4), E), "no belt at (-7, -4) bringing the fuel south into the far merge: each needs its own lane"),
    # the far item no longer comes up from the south
    (_turn((-7, -2), E), "no belt at (-7, -2) bringing the far item north into the far merge: each needs its own lane"),
    # a belt behind the merge tile would turn the side-loads into a straight run that fills one lane
    (_add(pa.BELT, (-8, -3), E), "the array needs its far input at (-8, -2), its fuel input at (-8, -4) and 2 near input(s)"),
    (_drop((-8, -4)), "the array needs its far input at (-8, -2), its fuel input at (-8, -4) and 2 near input(s)"),
])
def test_a_broken_far_merge_is_rejected(monkeypatch, mutate, message):
    _mutated(monkeypatch, mutate)
    with pytest.raises(BuildError) as err:
        build(ROW8)
    assert any(message in p for p in err.value.problems), err.value.problems


def _drop_inserter(tile):
    return lambda es: es.__setitem__(slice(None), [e for e in es if not (e.name == pa.INSERTER and _at(e) == tile)])


@pytest.mark.parametrize("mutate, message", [
    (_drop_inserter((4, -1)), "stone-furnace at (4.0, 1.0) has no inserter moving items from near belt to intermediate plant"),
    (_drop_inserter((1, -1)), "stone-furnace at (1.0, 1.0) has no inserter moving items from near belt to product plant"),
    # a long-handed inserter on K's fuel tile would pick from the far belt, which carries ore
    (_swap((4, -1), pa.LONG), "stone-furnace at (4.0, 1.0) has no inserter moving items from near belt to intermediate plant"),
    (_turn((4, -1), S, name=pa.INSERTER), "stack-inserter at (4.5, -0.5) moves items from intermediate plant to near belt"),
    (_drop((-3, 0)), "near input 1 at (-8, 0): nothing at (-3, 0) to take the items from (-4, 0)"),
])
def test_a_burner_that_cannot_get_its_fuel_is_rejected(monkeypatch, mutate, message):
    _mutated(monkeypatch, mutate)
    with pytest.raises(BuildError) as err:
        build(ROW6)
    assert any(message in p for p in err.value.problems), err.value.problems


def test_a_long_handed_drop_on_the_far_edge_of_a_2x2_furnace_counts_as_a_hit():
    """A long-handed inserter drops 1.7 tiles in, exactly where a 2x2 furnace's collision box ends; float error decided
    whether it hit. One tile further out is still a miss."""
    from draftsman.blueprintable import Blueprint

    def wiring(furnace_y):
        bp = Blueprint()
        bp.entities.append("turbo-transport-belt", tile_position=(0, -3), direction=Direction.EAST)
        bp.entities.append(pa.LONG, tile_position=(0, -1), direction=Direction.NORTH)
        bp.entities.append(STONE, tile_position=(0, furnace_y))
        return checks.inserter_wiring(bp)
    assert wiring(0) == []
    assert any("has nothing at its drop position" in p for p in wiring(2))


def test_a_furnace_line_is_measured_over_30_cycles_and_an_assembler_line_over_the_minimum():
    """Furnaces craft in step, so their output comes in bursts and a short window misreads it (plan row 7 read 1.95/s
    for a steady 2.06/s over 10 cycles). An assembler line keeps the window it had: a longer one only shows a block that
    makes slightly more than its output belt carries backing up on the belt."""
    from blueprint_smith.evaluate import FURNACE_WINDOW_CYCLES, TICKS, timing
    furnace = build(ROW6)
    assert timing(furnace.blueprint, furnace.ports)[1] == FURNACE_WINDOW_CYCLES * 16 * TICKS  # stone furnaces, 16 s a steel
    science = build({**SCI, "plants_per_row": 8, "intermediate": "iron-gear-wheel", "far_inserters": 2})
    assert timing(science.blueprint, science.ports) == (2 * 60 * TICKS, 60 * TICKS)


def test_a_single_burner_pair_per_row_has_no_room_for_k_to_take_both_ore_and_fuel():
    """A lone K at the west end of a one-plant row has one usable column: its long-handed inserter or its fuel
    inserter, not both. The spec is refused, and no variant offers it."""
    with pytest.raises(SpecError, match="no room on the plants' edges for 'far_inserters'"):
        build({**ROW6, "plants_per_row": 1})
    assert 1 not in {v["plants_per_row"] for v in pa.variants({"item": "steel-plate", "rate": 1, "intermediate": "iron-plate",
                                                              "product_machine": STONE, "intermediate_machine": STONE})}
