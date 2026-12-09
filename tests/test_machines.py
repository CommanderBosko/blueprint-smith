"""M2c piece A: the machine table and the plan's figures (docs/m2c-plan.md), pinned.

`machines.py` gives each machine's facts from prototype data. The proof requests' smallest passing arrays and capacities
come from a test-local copy of the plant array's geometry (`row_layout`, `band`, `_reaches`) with the machine sizes as
parameters, because `generators/plant_array.py` isn't size-parametrised yet. The copy is checked first against the
generator's own functions (they agree for the 4x4 plant at every row length) and against `checks.beacon_targets`, the
in-game-confirmed model of beacon reach (F24) for every size the plan uses. A figure that stops reproducing means the
plan or the solver changed: don't bend the test to match.
"""
import pytest
from draftsman.blueprintable import Blueprint
from draftsman.data import entities, recipes
from draftsman.entity import new_entity

from blueprint_smith import checks, effects, machines, ratios
from blueprint_smith.errors import SpecError
from blueprint_smith.generators import plant_array

L = "legendary"
A1, A2, A3 = "assembling-machine-1", "assembling-machine-2", "assembling-machine-3"
EM, EF, FOUNDRY = "electromagnetic-plant", "electric-furnace", "foundry"
STONE, STEEL = "stone-furnace", "steel-furnace"
POLE = "medium-electric-pole"


# --- the machine table ------------------------------------------------------------------------------------------
# docs/m2c-plan.md, "Machines (prototype data, 2.0.77)": name -> (size, module slots, speed, base productivity,
# takes beacons, burner)
TABLE = {
    A1: (3, 0, 0.5, 0.0, False, False),
    A2: (3, 2, 0.75, 0.0, True, False),
    A3: (3, 4, 1.25, 0.0, True, False),
    EM: (4, 5, 2, 0.5, True, False),
    EF: (3, 2, 2, 0.0, True, False),
    FOUNDRY: (5, 4, 4, 0.5, True, False),
    STONE: (2, 0, 1, 0.0, False, True),
    STEEL: (2, 0, 2, 0.0, False, True),
}


@pytest.mark.parametrize("name", TABLE)
def test_machine_table(name):
    size, slots, speed, base, beacons, burner = TABLE[name]
    got = machines.info(name)
    assert (got.width, got.height) == (size, size)
    assert (got.module_slots, got.crafting_speed, got.base_productivity) == (slots, speed, base)
    assert (got.takes_beacons, got.burner) == (beacons, burner)
    assert got.categories == tuple(entities.raw[name]["crafting_categories"])


def test_the_table_covers_every_supported_machine():
    assert set(TABLE) == set(machines.SUPPORTED) == {*machines.ELECTRIC, *machines.BURNER}
    assert all(machines.info(m).burner for m in machines.BURNER)
    assert not any(machines.info(m).burner for m in machines.ELECTRIC)


def test_burners_draw_90_kw_of_heat_and_quality_multiplies_speed_by_2_5():
    for name in machines.BURNER:
        assert machines.energy_usage(name) == 90e3
        assert machines.energy_usage(name, L) == 90e3  # quality doesn't change what a crafting machine uses (F22)
    assert effects.quality_multiplier(L) == 2.5
    assert effects.machine_rates(STEEL, "iron-plate", quality=L).crafting_speed == pytest.approx(2 * 2.5)


@pytest.mark.parametrize("name", TABLE)
def test_beacon_eligibility_agrees_with_the_beacon_reach_check(name):
    """`takes_beacons` is what `checks.beacon_targets` (confirmed in-game, F24) decides for a machine with a beacon
    right beside it."""
    machine = new_entity(name, tile_position=(0, 0))
    beacon = new_entity("beacon", tile_position=(machine.tile_width + 1, 0))
    bp = Blueprint()
    bp.entities.append(machine)
    bp.entities.append(beacon)
    reached = {m.name: bs for m, bs in checks.beacon_targets(bp).items()}
    assert bool(reached.get(name)) == machines.info(name).takes_beacons


def test_unknown_machines_raise_spec_errors():
    for bad in ("transport-belt", "no-such-machine", None, ["assembling-machine-3"]):
        with pytest.raises(SpecError, match="crafting machine"):
            machines.info(bad)
    with pytest.raises(SpecError, match="recipe"):
        machines.capable(A3, "no-such-recipe")
    with pytest.raises(SpecError, match="recipe"):
        machines.capable(A3, None)


# --- what a machine can craft ------------------------------------------------------------------------------------
@pytest.mark.parametrize("machine, recipe, can", [
    (A1, "iron-gear-wheel", True),
    (A1, "electronic-circuit", True),
    (A1, "sulfur", False),  # chemistry
    (A3, "low-density-structure", True),
    (A3, "iron-plate", False),  # smelting
    (A3, "copper-cable", True),
    (EM, "copper-cable", True),
    (EM, "iron-gear-wheel", False),
    (EF, "iron-plate", True),
    (EF, "steel-plate", True),
    (EF, "iron-gear-wheel", False),
    (STONE, "steel-plate", True),
    (STEEL, "copper-plate", True),
    (STEEL, "electronic-circuit", False),
    (FOUNDRY, "transport-belt", True),  # pressing
    (FOUNDRY, "iron-gear-wheel", False),
])
def test_capable_follows_crafting_categories(machine, recipe, can):
    assert machines.capable(machine, recipe) is can


def test_capable_agrees_with_what_the_solver_accepts():
    for machine in machines.SUPPORTED:
        for recipe in ("iron-gear-wheel", "steel-plate", "copper-cable", "transport-belt", "iron-plate"):
            if machines.capable(machine, recipe):
                effects.machine_rates(machine, recipe)
            else:
                with pytest.raises(SpecError, match="can't craft"):
                    effects.machine_rates(machine, recipe)


def test_the_foundrys_fluid_free_recipes_are_the_six_pressing_ones():
    """Plan finding 1: why the foundry has no harness proof, and which recipes it has statically."""
    free = {r for r in recipes.raw if machines.capable(FOUNDRY, r) and machines.fluid_free(r)}
    assert free == {"transport-belt", "fast-transport-belt", "underground-belt", "fast-underground-belt", "splitter",
                    "fast-splitter"}
    assert {recipes.raw[r]["category"] for r in free} == {"pressing"}
    assert not machines.fluid_free("casting-iron")  # molten metal
    assert machines.fluid_free("iron-gear-wheel") and not machines.fluid_free("sulfur")


def test_only_a_copper_cable_intermediate_can_be_an_em_plant():
    """Plan finding 10: a K taller than its P can't be built, and the 4x4 plant is the only taller machine."""
    one_item = [r for r in recipes.raw if machines.capable(EM, r) and machines.fluid_free(r)
                and len(recipes.raw[r]["ingredients"]) == 1]
    assert one_item == ["copper-cable"]


@pytest.mark.parametrize("item, recipe", [
    ("iron-ore", "iron-plate"),
    ("copper-ore", "copper-plate"),
    ("iron-plate", "steel-plate"),  # F13: plates make steel
    ("stone", "stone-brick"),
    ("lithium", "lithium-plate"),
])
def test_a_furnace_picks_its_recipe_from_its_input(item, recipe):
    assert machines.furnace_recipe(item) == recipe
    assert machines.capable(EF, recipe) and machines.capable(STONE, recipe)


def test_furnace_recipe_rejects_what_no_furnace_takes():
    for bad in ("iron-gear-wheel", "steel-plate", "no-such-item", None):
        with pytest.raises(SpecError, match="no furnace recipe"):
            machines.furnace_recipe(bad)


# --- fuel ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", machines.BURNER)
@pytest.mark.parametrize("quality", ["normal", L])
def test_a_burner_uses_0_0225_coal_a_second_while_crafting(name, quality):
    """Plan: "coal is 0.0225/s per working furnace" (90 kW over coal's 4 MJ)."""
    assert machines.fuel_rate(name, quality, "coal") == pytest.approx(0.0225)
    assert machines.fuel_rate(name, quality) == machines.fuel_rate(name, quality, "coal")
    assert machines.fuel_rate(name, quality, "solid-fuel") == pytest.approx(0.0075)  # 12 MJ
    assert machines.fuel_rate(name, quality, "wood") == pytest.approx(0.045)  # 2 MJ


def test_a_row_of_five_product_and_three_intermediate_furnaces_peaks_near_0_18_coal_a_second():
    assert (5 + 3) * machines.fuel_rate(STONE, L, "coal") == pytest.approx(0.18)


def test_fuel_errors():
    with pytest.raises(SpecError, match="isn't a burner"):
        machines.fuel_rate(EF, L, "coal")
    with pytest.raises(SpecError, match="isn't a burner"):
        machines.fuel_rate(A3, L, "coal")
    with pytest.raises(SpecError, match="isn't a fuel"):
        machines.fuel_rate(STONE, L, "iron-plate")
    with pytest.raises(SpecError, match="isn't a fuel"):
        machines.fuel_rate(STONE, L, "no-such-item")
    with pytest.raises(SpecError, match="can't burn"):
        machines.fuel_rate(STONE, L, "nutrients")  # a fuel, but not a chemical one
    with pytest.raises(SpecError, match="quality"):
        machines.energy_usage(A3, "mythic")
    assert machines.watts("2000kW") == 2e6 and machines.joules("1.21GJ") == 1.21e9
    with pytest.raises(SpecError, match="power"):
        machines.watts("4MJ")


# --- draftsman round-trips the tags the generator will put on each plant (plan: roles by entity tag) -------------
@pytest.mark.parametrize("name", TABLE)
def test_entity_tags_survive_the_blueprint_string(name):
    bp = Blueprint()
    tagged = new_entity(name, tile_position=(0, 0), tags={"bps_role": "intermediate", "n": 3})
    plain = new_entity(name, tile_position=(8, 0))
    bp.entities.append(tagged)
    bp.entities.append(plain)
    back = Blueprint.from_string(bp.to_string())
    assert [dict(e.tags) for e in back.entities] == [{"bps_role": "intermediate", "n": 3}, {}]
    assert [e.name for e in back.entities] == [name, name]


# --- the plan's geometry, with sizes as parameters -------------------------------------------------------------
BEACON, BEACON_SIZE, WEST_BEACON_X = "beacon", 3, -3


def row_layout(n, wp, wk):
    """plant_array.row_layout with the product width `wp` and intermediate width `wk` as parameters: (P columns, K
    columns, gaps as (column, K, P), the column past the row)."""
    products, intermediates, gaps = [], [], []
    x = 0
    for i in range(0, n, 2):
        if i + 1 < n:
            products += [x, x + wp + wk + 2]
            intermediates.append(x + wp + 1)
            gaps += [(x + wp, x + wp + 1, x), (x + wp + wk + 1, x + wp + 1, x + wp + wk + 2)]
            x += 2 * wp + wk + 2
        else:  # an odd last one is K > P
            intermediates.append(x)
            products.append(x + wk + 1)
            gaps.append((x + wk, x, x + wk + 1))
            x += wk + wp + 1
    return products, intermediates, gaps, x


def band(products, wp):
    last = max(products) + wp - 1 + 3
    return list(range(WEST_BEACON_X, last + 1, BEACON_SIZE))


def reaches(bx, by, px, machine):
    """plant_array._reaches with the machine's own collision box and size, for a machine in the top row (y 0)."""
    d = entities.raw[BEACON]["supply_area_distance"]
    (x1, y1), (x2, y2) = entities.raw[machine]["collision_box"]
    info = machines.info(machine)
    cx, cy = info.width / 2, info.height / 2
    return (px + cx + x1 < bx + BEACON_SIZE + d and px + cx + x2 > bx - d
            and by - d < cy + y2 and by + BEACON_SIZE + d > cy + y1)


def band_y(hp):
    return hp + 2  # OUT_IN_Y = hp, OUT_Y = hp + 1, then the band (plan, "Layout")


def beacon_counts(n, east, p_machine, k_machine):
    """(beacons reaching each P, each K, the layout) of one row. With neither machine taking beacons there is no
    band (the band-less end stage) and no east beacon."""
    p, k = machines.info(p_machine), machines.info(k_machine)
    products, intermediates, gaps, end = row_layout(n, p.width, k.width)
    layout = (products, intermediates, gaps, end)
    if not (p.takes_beacons or k.takes_beacons):
        return dict.fromkeys(products, 0), dict.fromkeys(intermediates, 0), layout
    beacons = [(x, band_y(p.height)) for x in band(products, p.width)] + ([(end, 0)] if east else [])

    def count(x, machine):
        if not machines.info(machine).takes_beacons:
            return 0
        return sum(reaches(bx, by, x, machine) for bx, by in beacons)

    return ({x: count(x, p_machine) for x in products}, {x: count(x, k_machine) for x in intermediates}, layout)


def capacity(p_machine, product, k_machine, middle, item, n, east, quality=L):
    """Products/s both rows make at their geometry's beacon counts, each K throttled by what it hands its P's
    (`effects.throttle`): the plan's "K-aware capacity", before inserters and lanes. Also each K's throttle."""
    p_beacons, k_beacons, (_, _, gaps, _) = beacon_counts(n, east, p_machine, k_machine)
    fed = {}
    for _, k, p in gaps:
        fed.setdefault(k, []).append(p)
    row, throttles = 0.0, []
    for k, ps in fed.items():
        k_rates = effects.standard_rates(k_machine, middle, quality, k_beacons[k])
        p_rates = [effects.standard_rates(p_machine, product, quality, p_beacons[p]) for p in ps]
        t = effects.throttle(k_rates, p_rates, item)
        throttles.append(t)
        row += t * sum(r.products[product] for r in p_rates)
    return 2 * row, throttles


@pytest.mark.parametrize("n", range(1, 9))
@pytest.mark.parametrize("east", [False, True])
def test_the_helper_reproduces_the_generators_geometry_for_the_4x4_plant(n, east):
    """Every row length the generator offers: layout, beacon band and beacon counts are the generator's own."""
    row = plant_array.row_layout(n)
    products, intermediates, gaps, end = row_layout(n, 4, 4)
    assert (products, intermediates, gaps, end) == (list(row.products), list(row.intermediates), list(row.gaps), row.end)
    assert band(products, 4) == plant_array.band(row)
    ours = beacon_counts(n, east, EM, EM)
    assert ours[:2] == plant_array.beacon_counts(row, east)


def test_the_helper_reproduces_the_red_block_exactly():
    """EM/EM, 4 a row, east beacon: beacons 4, 4, 4, 5 and 240.53/s (F19; the game's 240.5)."""
    p_beacons, k_beacons, _ = beacon_counts(4, True, EM, EM)
    assert list(p_beacons.values()) == [4, 4, 4, 5]
    assert list(k_beacons.values()) == [4, 4]
    made, throttles = capacity(EM, "advanced-circuit", EM, "copper-cable", "copper-cable", 4, True)
    assert throttles == [1.0, 1.0]  # a cable plant has plenty for its two red plants
    assert made == pytest.approx(240.53, abs=0.005)


@pytest.mark.parametrize("p_machine, k_machine, n, east", [
    (A3, A3, 8, False), (A3, A3, 8, True), (A3, A3, 7, True),  # done test, row 5
    (A2, A2, 4, False), (A2, A2, 3, True),  # row 2
    (EF, EF, 4, True), (EF, EF, 3, False),  # row 3
    (A3, EF, 4, False), (A3, EF, 3, True),  # row 4
    (A3, STEEL, 5, True), (A3, STEEL, 4, False),  # row 8: K shorter by 1, never beaconed
    (FOUNDRY, FOUNDRY, 4, True),  # 5x5 over 5x5
    (EM, A3, 4, True),  # 4x4 over 3x3: the K is shorter and unbeaconed
])
def test_the_helper_agrees_with_the_beacon_reach_check_at_every_size(p_machine, k_machine, n, east):
    """Build one row's machines and band as real entities and count what `checks.beacon_targets` (F24, in-game
    confirmed) says reaches each. Mutation: a band one tile too low reaches fewer machines."""
    p, k = machines.info(p_machine), machines.info(k_machine)

    def build(shift=0):
        products, intermediates, _, end = row_layout(n, p.width, k.width)
        bp = Blueprint()
        for x in products:
            bp.entities.append(new_entity(p_machine, tile_position=(x, 0)))
        for x in intermediates:
            bp.entities.append(new_entity(k_machine, tile_position=(x, 0)))
        for x in band(products, p.width):
            bp.entities.append(new_entity(BEACON, tile_position=(x, band_y(p.height) + shift)))
        if east:
            bp.entities.append(new_entity(BEACON, tile_position=(end, 0)))
        got = {(m.tile_position.x, m.name): len(bs) for m, bs in checks.beacon_targets(bp).items()}
        return products, intermediates, got

    products, intermediates, got = build()
    p_beacons, k_beacons, _ = beacon_counts(n, east, p_machine, k_machine)
    for x in products:
        assert got.get((x, p_machine), 0) == p_beacons[x], f"{p_machine} at {x}"
    for x in intermediates:
        assert got.get((x, k_machine), 0) == k_beacons[x], f"{k_machine} at {x}"
    if p.takes_beacons:  # mutation: move the band down 2 and a P loses reach (the 2-tile gap is the limit)
        _, _, lowered = build(shift=2)
        assert sum(lowered.get((x, p_machine), 0) for x in products) < sum(p_beacons.values())


def test_layout_rows_at_4_wide_are_todays_constants():
    """Plan, "Row pattern from the two widths": K at x + Wp + 1, second P at x + Wp + Wk + 2, gaps at x + Wp and
    x + Wp + Wk + 1, step 2 Wp + Wk + 2, odd tail step Wk + Wp + 1: 5, 10, 4, 9, 14 and 9 at 4-wide."""
    products, intermediates, gaps, end = row_layout(2, 4, 4)
    assert (intermediates, products, [g for g, _, _ in gaps], end) == ([5], [0, 10], [4, 9], 14)
    assert row_layout(1, 4, 4)[3] == 9
    assert row_layout(3, 4, 4)[3] == 14 + 9


@pytest.mark.parametrize("hp, band_at, mirror", [(4, 6, 14), (3, 5, 12), (5, 7, 16)])
def test_the_vertical_stack_follows_the_products_height(hp, band_at, mirror):
    """Plan, "Vertical stack from P's height": a band at Hp + 2 and the mirror at 2 (Hp + 3): 4x4 is today's 6 and
    14, 3x3 gives 5 and 12, 5x5 gives 7 and 16."""
    assert band_y(hp) == band_at
    assert 2 * (hp + 3) == mirror
    # the generator's own geometry (E1) agrees: a machine of that height gives the same band and mirror
    geo = plant_array.Geo(*({3: (A3, A3), 4: (EM, EM), 5: (FOUNDRY, FOUNDRY)}[hp]))
    assert (geo.hp, geo.band_y, geo.mirror_y, geo.out_in_y, geo.out_y) == (hp, band_at, mirror, hp, hp + 1)


@pytest.mark.parametrize("width, too_far", [(4, False), (3, False), (5, True)])
def test_a_5_wide_pair_leaves_poles_out_of_wire_reach(width, too_far):
    """Plan, "Poles": poles sit at 0, every hand-off gap and the row's end. A 5-wide pair leaves 11 tiles between
    neighbouring pairs' poles, past the medium pole's wire reach of 9; 4-wide leaves 9."""
    reach = entities.raw[POLE]["maximum_wire_distance"]
    assert reach == 9
    _, _, gaps, end = row_layout(4, width, width)
    poles = sorted({0, *(g for g, _, _ in gaps), end + 1})
    widest = max(b - a for a, b in zip(poles, poles[1:], strict=False))
    assert (widest > reach) is too_far
    assert widest == {4: 9, 3: 7, 5: 11}[width]


# --- the proof requests: smallest passing array and capacity ---------------------------------------------------
# docs/m2c-plan.md, "Proof requests". name -> (product machine, product, intermediate machine, intermediate, the item
# handed over, rate, plants a row, the capacity the plan quotes there and its decimal places, the most any smaller
# count makes). The plan quotes the capacity with no east beacon; with it every count makes the same or a little more.
# A row's lane window: the rate must fill a lane (a row's half of it is at least 98% of 120/s) without the row topping
# 120 / 0.95 = 126.3/s, or plant_array.blocks() rejects it.
PROOF = {
    "done: science, assembler 3 for both": (A3, "automation-science-pack", A3, "iron-gear-wheel", "iron-gear-wheel",
                                            240, 8, 245.4, 1, 221.05),
    "1: science, assembler 1": (A1, "automation-science-pack", A1, "iron-gear-wheel", "iron-gear-wheel", 2.0, 4, 2.0, 1, 1.5),
    "2: science, assembler 2": (A2, "automation-science-pack", A2, "iron-gear-wheel", "iron-gear-wheel", 57, 4, 57.5, 1,
                                42.66),
    "3: steel from plate, electric furnaces": (EF, "steel-plate", EF, "iron-plate", "iron-plate", 36, 4, 37.1, 1, 33.0),
    "4: engine units, assembler 3 over furnace": (A3, "engine-unit", EF, "steel-plate", "steel-plate", 48, 4, 49.4, 1,
                                                  42.525),
    "5: pipe-to-ground over pipe, assembler 3": (A3, "pipe-to-ground", A3, "pipe", "pipe", 130, 5, 134.6, 1, 92.5),
    "6: steel from plate, stone furnaces": (STONE, "steel-plate", STONE, "iron-plate", "iron-plate", 1.0, 5, 1.03, 2, 0.69),
    "7: steel from plate, steel furnaces": (STEEL, "steel-plate", STEEL, "iron-plate", "iron-plate", 2.0, 5, 2.06, 2, 1.375),
    "8: low density structure, assembler 3 over steel furnace": (A3, "low-density-structure", STEEL, "steel-plate",
                                                                 "steel-plate", 2.0, 5, 2.17, 2, 1.44),
}
MARGIN = 0.98
LANE = ratios.belt_lane_capacity("turbo-transport-belt") * 4  # a stacked turbo lane: 120/s


@pytest.mark.parametrize("name", PROOF)
def test_each_proof_request_needs_its_planned_array(name):
    p, product, k, middle, item, rate, n, planned, places, below = PROOF[name]
    rounding = 0.5 * 10 ** -places + 1e-9  # the plan rounds its figures
    made = {east: capacity(p, product, k, middle, item, n, east)[0] for east in (False, True)}
    assert made[False] == pytest.approx(planned, abs=rounding)
    assert made[True] >= made[False] - 1e-9
    for east, c in made.items():  # every variant at this count passes the 98% bar...
        assert c >= MARGIN * rate, f"east {east}: {c:.3f}/s against {MARGIN * rate:.3f}"
    smaller = [capacity(p, product, k, middle, item, m, east)[0] for m in range(1, n) for east in (False, True)]
    assert max(smaller) < MARGIN * rate  # ...and no smaller count does, east beacon or not
    assert max(smaller) == pytest.approx(below, abs=rounding + 0.01)  # the plan's "(k a row makes up to ...)"
    assert n >= 4  # "4+ product machines a row"


def test_the_done_tests_two_rows_fit_the_lane_window():
    """Plan finding 4: 8 a row sits at the cap, 122.7/s a row in a 117.6-126.3 window; 9 a row would block."""
    low, high = MARGIN * LANE, LANE / 0.95
    assert (low, high) == pytest.approx((117.6, 126.3), abs=0.05)
    args = (A3, "automation-science-pack", A3, "iron-gear-wheel", "iron-gear-wheel")
    rows = {east: capacity(*args, 8, east)[0] / 2 for east in (False, True)}
    assert rows[False] == pytest.approx(122.7, abs=0.005)
    assert all(low <= r <= high for r in rows.values())
    assert min(capacity(*args, 9, east)[0] / 2 for east in (False, True)) > high


def test_the_done_tests_beacon_and_input_figures():
    """Plan: 3-5 beacons on each P and 3-4 on each K at 8 a row, and copper 120/s with iron 120/s going in."""
    p_all, k_all = set(), set()
    for east in (False, True):
        p_beacons, k_beacons, _ = beacon_counts(8, east, A3, A3)
        p_all |= set(p_beacons.values())
        k_all |= set(k_beacons.values())
    assert (min(p_all), max(p_all)) == (3, 5) and (min(k_all), max(k_all)) == (3, 4)
    science = effects.standard_rates(A3, "automation-science-pack", L, 4)
    gears = effects.standard_rates(A3, "iron-gear-wheel", L, 4)
    pack_demand = science.demand(240)
    assert pack_demand.ingredients["copper-plate"] == pytest.approx(120)
    assert gears.demand(pack_demand.ingredients["iron-gear-wheel"]).ingredients["iron-plate"] == pytest.approx(120)


def test_the_briefs_solver_figures():
    """docs/m2c-brief.md: 16.1/s a science assembler 3 with 4 beacons, 83/s a gear assembler with 1."""
    assert effects.standard_rates(A3, "automation-science-pack", L, 4).products["automation-science-pack"] == pytest.approx(16.1, abs=0.05)
    assert effects.standard_rates(A3, "iron-gear-wheel", L, 1).products["iron-gear-wheel"] == pytest.approx(83, abs=0.2)


def test_row_3_runs_its_product_furnaces_at_70_to_75_percent():
    """Plan row 3: "the throttle (P at about 70-75%)": each P's share of its unthrottled output, on average."""
    for east in (False, True):
        p_beacons, _, _ = beacon_counts(4, east, EF, EF)
        full = 2 * sum(effects.standard_rates(EF, "steel-plate", L, nb).products["steel-plate"] for nb in p_beacons.values())
        share = capacity(EF, "steel-plate", EF, "iron-plate", "iron-plate", 4, east)[0] / full
        assert 0.70 <= share <= 0.75


def test_the_burner_rows_throttle_every_pair_to_half():
    """Plan finding 2 and rows 6-7: without modules a furnace makes exactly what one steel furnace eats, so under two
    P it's 200% used and they run at 50%; only an odd row's last K, feeding one P, keeps up."""
    for furnace in (STONE, STEEL):
        for n, lone in ((4, 0), (5, 1)):
            _, throttles = capacity(furnace, "steel-plate", furnace, "iron-plate", "iron-plate", n, False)
            assert sorted(throttles) == [0.5] * (len(throttles) - lone) + [1.0] * lone


def test_rows_5_and_8_are_heavily_k_limited():
    """Plan Risks: throttles of 0.03-0.05, so the P's are mostly idle (unjudged): they prove geometry, speed-3 and fuel."""
    _, five = capacity(A3, "pipe-to-ground", A3, "pipe", "pipe", 4, True)
    assert 0.04 <= min(five) and max(five) <= 0.055
    _, eight = capacity(A3, "low-density-structure", STEEL, "steel-plate", "steel-plate", 4, True)
    assert 0.03 <= min(eight) and max(eight) <= 0.035


def test_low_density_structure_cannot_force_four_plants_a_row():
    """Plan finding 13: 9.52 copper/s a product (prod +100% and +10% research), so a lane (240/s over both rows) caps it
    near 25.2/s, and 3 plants a row already reach 25.15/s."""
    ldse = effects.standard_rates(A3, "low-density-structure", L, 4)
    copper_each = ldse.ingredients["copper-plate"] / ldse.products["low-density-structure"]
    assert copper_each == pytest.approx(9.52, abs=0.005)
    assert 240 / copper_each == pytest.approx(25.2, abs=0.005)
    assert capacity(A3, "low-density-structure", EF, "steel-plate", "steel-plate", 3, True)[0] == pytest.approx(25.15, abs=0.005)


def test_row_5_has_no_productivity_to_take_and_the_same_item_on_both_belts():
    """Plan finding 14 and row 5: neither pipe nor pipe-to-ground takes productivity, so both machines get speed-3, and
    both need iron plate: pipe-to-ground's near item and pipe's far one."""
    for recipe in ("pipe", "pipe-to-ground"):
        assert not recipes.raw[recipe].get("allow_productivity", False)
        assert {m.name for m in effects.machine_modules(A3, recipe, L)} == {"speed-module-3"}
    plates = {i["name"] for i in recipes.raw["pipe-to-ground"]["ingredients"]} - {"pipe"}
    assert plates == {"iron-plate"} == {i["name"] for i in recipes.raw["pipe"]["ingredients"]}
