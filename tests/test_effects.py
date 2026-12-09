import os
import re
from pathlib import Path

import pytest
from draftsman.blueprintable import Blueprint
from draftsman.entity import new_entity

from blueprint_smith import checks, effects, machines, ratios
from blueprint_smith.effects import Beacon, Module
from blueprint_smith.errors import SpecError
from blueprint_smith.harness import server

L = "legendary"
EM = "electromagnetic-plant"
PROD3 = [Module("productivity-module-3", L)] * 5
SPEED_BEACON = Beacon([Module("speed-module-3", L)] * 2, L)


def em_circuits(n_beacons, recipe="electronic-circuit", research="none"):
    return effects.machine_rates(EM, recipe, quality=L, modules=PROD3, beacons=[SPEED_BEACON] * n_beacons, research=research)


# The plan's table. 2.0 rounding: each beacon sends trunc(250% x 2.5) = 625%, the plant gets
# round_half_up(N x 625% x profile[N]) once. N=2: 883.875% -> 884% (unrounded maths gives 45.44375 and 249.94/s).
# LuaEntity.crafting_speed on the 2.0.77 headless server read 32.5, 45.45 and 63.75, and the plants made 178.7,
# 250.0 and 350.6 circuits/s.
@pytest.mark.parametrize("n, speed, per_second", [(1, 32.5, 178.75), (2, 45.45, 249.975), (4, 63.75, 350.625)])
def test_legendary_plant_table(n, speed, per_second):
    r = em_circuits(n)
    assert r.crafting_speed == pytest.approx(speed, abs=1e-9)
    assert r.productivity == pytest.approx(1.75)
    assert r.products == {"electronic-circuit": pytest.approx(per_second, abs=1e-9)}
    assert r.ingredients == {"iron-plate": pytest.approx(per_second / 2.75), "copper-cable": pytest.approx(3 * per_second / 2.75)}


def test_240_circuits_a_second_back_to_plates():
    circuits = em_circuits(2).demand(240)
    assert circuits.crafts_per_second == pytest.approx(87.27, abs=0.01)
    assert circuits.ingredients == {"iron-plate": pytest.approx(87.27, abs=0.01), "copper-cable": pytest.approx(261.8, abs=0.1)}
    cable = em_circuits(1, "copper-cable").demand(circuits.ingredients["copper-cable"])
    assert cable.crafts_per_second == pytest.approx(47.6, abs=0.01)
    assert cable.ingredients == {"copper-plate": pytest.approx(47.6, abs=0.01)}
    assert em_circuits(2).machines_for(240) == 1
    assert em_circuits(1).machines_for(240) == 2


# Effects read with LuaEntity.effects from normal plants on the 2.0.77 headless server (2026-10-11).
S1 = [Module("speed-module-2", "epic"), Module("speed-module", "uncommon")]  # 57% + 26% speed, 60% + 50% consumption
S2 = [Module("speed-module-3", "uncommon")] * 2
S4 = [Module("speed-module-2", "rare")]


@pytest.mark.parametrize("beacon, n, speed, consumption", [
    (Beacon(S1), 1, 1.24, 1.65),  # 83% x 1.5 = 124.5 -> truncated
    (Beacon(S1, "epic"), 1, 1.74, 2.30),  # 110% x float32(2.1) = 230.99998 -> 230
    (Beacon(S4, "epic"), 1, 1.00, 1.25),  # 60% x float32(2.1) -> 125, 48% x 2.1 = 100.8 -> 100
    (Beacon(S2, "epic"), 1, 2.73, 2.94),  # 140% x float32(2.1) rounds to 294.0 in float32
    (Beacon(S1, "rare"), 2, 2.22, 2.96),  # sent 157% / 209%, then 2 x 0.7071 rounded once
    (Beacon(S1), 3, 2.15, 2.86),
    (Beacon(S2, "uncommon"), 2, 3.13, 3.37),
    (Beacon(S2, L), 5, 7.27, 7.83),
    (Beacon([Module("efficiency-module")]), 3, 0.0, -0.78),  # -77.9 rounds half up to -78
    (Beacon([Module("efficiency-module")] * 2), 4, 0.0, -0.80),  # floored
])
def test_beacon_rounding_matches_the_engine(beacon, n, speed, consumption):
    e = effects.machine_effects(EM, beacons=[beacon] * n)
    assert (e.speed, e.consumption, e.productivity) == (pytest.approx(speed), pytest.approx(consumption), pytest.approx(0.5))


def test_mixed_qualities_match_the_engine():
    # A rare plant with 3 epic productivity-2 and 2 rare beacons of S2: crafting speed 13.408 on the server
    r = effects.machine_rates(EM, "electronic-circuit", quality="rare", modules=[("productivity-module-2", "epic")] * 3,
                              beacons=[Beacon(S2, "rare")] * 2)
    assert (r.effects.speed, r.effects.consumption, r.productivity) == (pytest.approx(3.19), pytest.approx(5.56), pytest.approx(0.83))
    assert r.crafting_speed == pytest.approx(13.408)


def test_quality_scales_bonuses_not_penalties():
    assert effects.module_effects(("productivity-module-3", L)) == effects.Effects(
        speed=pytest.approx(-0.15), productivity=pytest.approx(0.25), consumption=pytest.approx(0.8), pollution=pytest.approx(0.1))
    assert effects.module_effects(("speed-module-3", L)) == effects.Effects(
        speed=pytest.approx(1.25), consumption=pytest.approx(0.7), quality=pytest.approx(-0.25))
    assert effects.module_effects(("efficiency-module", L)).consumption == pytest.approx(-0.75)  # a reduction is a bonus
    # each module truncates to whole percent: 4% x 1.9 = 7.6% -> 7%, 25 x 2.5 = 62.5 -> 62 (shown as 6.2% quality)
    assert effects.module_effects(("productivity-module", "epic")).productivity == pytest.approx(0.07)
    assert effects.module_effects(("quality-module-3", L)).quality == pytest.approx(0.62)
    assert effects.machine_effects(EM, modules=[("productivity-module", "epic")] * 5).productivity == pytest.approx(0.85)


def test_quality_multiplies_crafting_speed():
    speeds = [effects.machine_rates(EM, "electronic-circuit", quality=q).crafting_speed for q in ("normal", "uncommon", "rare", "epic", L)]
    assert speeds == pytest.approx([2, 2.6, 3.2, 3.8, 5])


def test_productivity_is_capped_at_300_percent():
    assert em_circuits(4, "processing-unit", research={"processing-unit-productivity": 10}).productivity == pytest.approx(2.75)
    capped = em_circuits(4, "processing-unit", research={"processing-unit-productivity": 20})
    assert capped.productivity == pytest.approx(3.0)
    assert capped.effects.productivity == pytest.approx(1.75)  # the machine's own effects leave research out
    assert capped.products == {"processing-unit": pytest.approx(capped.crafts_per_second * 4)}


def test_power_measured_on_the_server():
    # electric network statistics on the 2.0.77 headless server: plant 17 066.7 kW, legendary beacon 80 kW
    r = em_circuits(1)
    assert r.drain == pytest.approx(2e6 / 30)
    assert r.power == pytest.approx(2e6 * 8.5 + 2e6 / 30)
    assert effects.beacon_power(SPEED_BEACON) == pytest.approx(80e3)
    assert effects.beacon_power({"quality": "rare"}) == pytest.approx(320e3)
    assert effects.machine_rates(EM, "electronic-circuit").power == pytest.approx(2e6 + 2e6 / 30)  # quality doesn't change it


def test_consumption_floor():
    beacons = [Beacon([Module("efficiency-module")] * 2)] * 4  # -180% before the floor
    r = effects.machine_rates(EM, "electronic-circuit", beacons=beacons)
    assert r.effects.consumption == pytest.approx(-0.8)
    assert r.power == pytest.approx(2e6 * 0.2 + 2e6 / 30)  # 466.7 kW on the server


def test_research():
    none, every = effects.research_bonuses("none"), effects.research_bonuses("all")
    assert none == effects.Research()
    assert every.recipe_productivity["steel-plate"] == pytest.approx(0.1)
    assert "electronic-circuit" not in every.recipe_productivity and "copper-cable" not in every.recipe_productivity
    assert (every.belt_stack_size_bonus, every.inserter_stack_size_bonus, every.bulk_inserter_capacity_bonus) == (3, 3, 11)
    assert effects.research_bonuses({"steel-plate-productivity": 5}).recipe_productivity == {
        "steel-plate": pytest.approx(0.5), "casting-steel": pytest.approx(0.5)}
    # F14: steel furnaces made 11 crafts instead of 10 with everything researched
    steel = effects.machine_rates("electric-furnace", "steel-plate", research="all")
    assert steel.products["steel-plate"] == pytest.approx(ratios.crafts_per_second("electric-furnace", "steel-plate") * 1.1)
    assert em_circuits(2, research="all").products == em_circuits(2).products


@pytest.mark.parametrize("machine, recipe", [
    ("electric-furnace", "iron-plate"),
    ("electric-furnace", "steel-plate"),
    ("electric-furnace", "stone-brick"),
    ("stone-furnace", "copper-plate"),
    ("assembling-machine-3", "iron-gear-wheel"),
    (EM, "electronic-circuit"),
    (EM, "copper-cable"),
])
def test_without_effects_matches_ratios_exactly(machine, recipe):
    r = effects.machine_rates(machine, recipe)
    product = recipe if recipe in r.products else next(iter(r.products))
    if machine == EM:  # the plant's base +50% is the only difference
        assert r.productivity == 0.5
        assert r.crafts_per_second * ratios.recipe_info(recipe)["amount"] == ratios.crafts_per_second(machine, recipe)
    else:
        assert r.products[product] == ratios.crafts_per_second(machine, recipe)
        for rate in (0.1, 7.5, 7.6, 30):
            assert r.machines_for(rate) == ratios.machines_for_rate(machine, recipe, rate)
    assert r.ingredients == ratios.ingredients_per_second(machine, recipe)


def test_beacons_from_draftsman_entities():
    beacon = new_entity("beacon", tile_position=(0, 0), quality=L)
    beacon.request_modules("speed-module-3", (0, 1), L)
    plant = new_entity(EM, tile_position=(3, 0), quality=L, recipe="electronic-circuit")
    plant.request_modules("productivity-module-3", range(5), L)
    as_dict = {"name": "beacon", "quality": L, "modules": [{"name": "speed-module-3", "quality": L}] * 2}
    assert effects.modules_of(plant) == PROD3
    assert effects.entity_rates(plant, beacons=[beacon, beacon]) == em_circuits(2)
    assert effects.machine_rates(EM, "electronic-circuit", quality=L, modules=PROD3, beacons=[as_dict] * 2) == em_circuits(2)


def test_unknown_names_raise_spec_errors():
    with pytest.raises(SpecError, match="crafting machine"):
        effects.machine_rates("transport-belt", "electronic-circuit")
    with pytest.raises(SpecError, match="recipe"):
        effects.machine_rates(EM, "no-such-recipe")
    with pytest.raises(SpecError, match="can't craft"):
        effects.machine_rates("electric-furnace", "electronic-circuit")
    with pytest.raises(SpecError, match="module"):
        effects.machine_rates(EM, "electronic-circuit", modules=["speed-module-9"])
    with pytest.raises(SpecError, match="quality"):
        effects.machine_rates(EM, "electronic-circuit", quality="mythic")
    with pytest.raises(SpecError, match="quality"):
        Module("speed-module", "mythic")
    with pytest.raises(SpecError, match="beacon"):
        Beacon(name="substation")
    with pytest.raises(SpecError, match="technology"):
        effects.research_bonuses({"electronic-circuit-productivity": 1})
    with pytest.raises(SpecError, match="level"):
        effects.research_bonuses({"stack-inserter": 2})
    with pytest.raises(SpecError, match="research"):
        effects.research_bonuses("some")


def _lua_data_dir():
    # the headless server's data sits beside its binary (factorio/bin/x64/factorio), wherever $BPS_FACTORIO_SERVER
    # puts it: CI's runner has no home directory to find the cache in
    headless = Path(os.environ.get(server.ENV_VAR) or server.DEFAULT_SERVER).parents[2] / "data"
    for d in (Path.home() / ".local/share/Steam/steamapps/common/Factorio/data", headless):
        if (d / "space-age/prototypes/technology.lua").is_file():
            return d
    pytest.skip("Factorio Lua data isn't installed")


def test_technology_table_matches_the_lua_data():
    kinds = {"change-recipe-productivity": "recipe", "belt-stack-size-bonus": "belt",
             "inserter-stack-size-bonus": "inserter", "bulk-inserter-capacity-bonus": "bulk"}
    found = {}
    for path in ("base/prototypes/technology.lua", "space-age/prototypes/technology.lua"):
        src = (_lua_data_dir() / path).read_text()
        for m in re.finditer(r'type = "([a-z-]+)",\s*(?:recipe = "([^"]+)",\s*)?(?:change|modifier) = ([0-9.]+)', src):
            if m[1] in kinds:
                tech = re.findall(r'\n    name = "([^"]+)"', src[:m.start()])[-1]
                found.setdefault(tech, []).append((kinds[m[1]], m[2], float(m[3])))
    assert {t: sorted(fx, key=str) for t, fx in found.items()} == {
        t: sorted(fx, key=str) for t, fx in effects.TECHNOLOGIES.items()}


# --- M2c piece A: furnaces, burners, module choice by recipe, and the K throttle (docs/m2c-plan.md) ----------------
EF, STONE, STEEL, A3 = "electric-furnace", "stone-furnace", "steel-furnace", "assembling-machine-3"


def furnace(name=EF, quality=L, modules=2):
    e = new_entity(name, tile_position=(0, 0), quality=quality)
    if modules:
        e.request_modules("productivity-module-3", range(modules), quality)
    return e


def test_a_furnace_entity_picks_its_recipe_from_what_it_is_fed():
    """F13: a blueprint furnace has no recipe, so the caller names the item it's fed; `entity_rates` used to raise."""
    e = furnace()
    beacons = [SPEED_BEACON] * 3
    iron = effects.entity_rates(e, beacons=beacons, research="all", item="iron-ore")
    steel = effects.entity_rates(e, beacons=beacons, research="all", item="iron-plate")
    assert (iron.recipe, steel.recipe) == ("iron-plate", "steel-plate")
    assert iron == effects.machine_rates(EF, "iron-plate", quality=L, modules=[Module("productivity-module-3", L)] * 2,
                                         beacons=beacons, research="all")
    # 3 legendary beacons: speed 5 x (1 + 3 x 625% x 0.5774 rounded - 2 x 15%), prod +50%, +10% steel research
    assert steel.productivity == pytest.approx(0.6)
    assert iron.productivity == pytest.approx(0.5)
    assert steel.products["steel-plate"] == pytest.approx(steel.crafts_per_second * 1.6)
    assert steel.ingredients == {"iron-plate": pytest.approx(5 * steel.crafts_per_second)}
    assert steel.crafts_per_second == pytest.approx(steel.crafting_speed / 16)


def test_a_furnace_with_no_item_still_has_no_recipe():
    with pytest.raises(SpecError, match="furnace needs"):
        effects.entity_rates(furnace())
    with pytest.raises(SpecError, match="no furnace recipe"):
        effects.entity_rates(furnace(), item="iron-gear-wheel")
    plant = new_entity(EM, tile_position=(0, 0))
    with pytest.raises(SpecError, match="has no recipe set"):
        effects.entity_rates(plant, item="iron-ore")  # only a furnace picks its recipe from what it is fed
    assert effects.entity_rates(new_entity(EM, tile_position=(0, 0), recipe="copper-cable")).recipe == "copper-cable"


@pytest.mark.parametrize("name, speed", [(STONE, 1), (STEEL, 2)])
def test_a_burner_draws_fuel_not_electricity(name, speed):
    """Plan: "burner fuel as items/s, and a power figure for burners that isn't electric-sized": no electric power
    or drain, 90 kW of heat from 0.0225 coal/s while it works, whatever its quality."""
    for quality in ("normal", L):
        r = effects.machine_rates(name, "steel-plate", quality=quality, research="all")
        assert (r.power, r.drain) == (0.0, 0.0)
        assert r.fuel_power == pytest.approx(90e3)
        assert r.fuel == {"coal": pytest.approx(0.0225)}
        assert r.crafting_speed == pytest.approx(speed * effects.quality_multiplier(quality))
        assert r.fuel["coal"] == pytest.approx(machines.fuel_rate(name, quality, "coal"))
    assert effects.machine_rates(name, "steel-plate", fuel="solid-fuel").fuel == {"solid-fuel": pytest.approx(0.0075)}
    assert effects.machine_rates(name, "steel-plate", fuel="solid-fuel").fuel_power == pytest.approx(90e3)


def test_a_burner_furnace_entity_and_its_fuel():
    r = effects.entity_rates(furnace(STEEL, L, modules=0), item="iron-plate", research="all", beacons=[SPEED_BEACON] * 4)
    assert r.recipe == "steel-plate" and r.crafting_speed == pytest.approx(5)  # no slots, no beacon effects (F24)
    assert r.products["steel-plate"] == pytest.approx(5 / 16 * 1.1)  # steel research +10%
    assert r.fuel == {"coal": pytest.approx(0.0225)} and r.power == 0
    with pytest.raises(SpecError, match="isn't a fuel"):
        effects.entity_rates(furnace(STEEL, L, modules=0), item="iron-plate", fuel="iron-plate")
    with pytest.raises(SpecError, match="can't burn"):
        effects.machine_rates(STONE, "iron-plate", fuel="nutrients")


def test_electric_machines_have_no_fuel_and_ignore_the_fuel_argument():
    for name in (EM, EF, A3):
        recipe = {EM: "copper-cable", EF: "iron-plate", A3: "iron-gear-wheel"}[name]
        r = effects.machine_rates(name, recipe)
        assert r.fuel == {} and r.fuel_power == 0.0 and r.power > 0
        assert effects.machine_rates(name, recipe, fuel="not-a-fuel") == r


def test_the_electric_furnace_matches_prototype_power():
    r = effects.machine_rates(EF, "iron-plate")
    assert (r.power, r.drain) == (pytest.approx(180e3 + 6e3), pytest.approx(6e3))


# the standard fit: prod-3 in every slot where the recipe takes productivity, speed-3 where it refuses (F25)
@pytest.mark.parametrize("machine, recipe, module, slots", [
    (EM, "electronic-circuit", "productivity-module-3", 5),
    (A3, "iron-gear-wheel", "productivity-module-3", 4),
    (A3, "automation-science-pack", "productivity-module-3", 4),
    (A3, "pipe", "speed-module-3", 4),  # the recipe refuses productivity
    (A3, "pipe-to-ground", "speed-module-3", 4),
    (A3, "transport-belt", "speed-module-3", 4),
    ("assembling-machine-2", "iron-gear-wheel", "productivity-module-3", 2),
    ("assembling-machine-2", "pipe", "speed-module-3", 2),
    (EF, "iron-plate", "productivity-module-3", 2),
    (EF, "steel-plate", "productivity-module-3", 2),
    ("foundry", "transport-belt", "speed-module-3", 4),  # pressing refuses it; the base +50% stays (F21)
])
def test_machine_modules_pick_productivity_unless_the_recipe_refuses_it(machine, recipe, module, slots):
    fit = effects.machine_modules(machine, recipe, L)
    assert fit == (Module(module, L),) * slots
    e = new_entity(machine, tile_position=(0, 0), quality=L, **({"recipe": recipe} if machine != EF else {}))
    e.request_modules(fit[0].name, range(slots), L)
    bp = Blueprint()
    bp.entities.append(e)
    assert checks.module_validity(bp) == []  # the game accepts it (F25)
    assert effects.modules_of(e) == list(fit)


@pytest.mark.parametrize("machine, recipe", [("assembling-machine-1", "iron-gear-wheel"), (STONE, "steel-plate"),
                                              (STEEL, "iron-plate")])
def test_slotless_machines_get_no_modules_instead_of_a_key_error(machine, recipe):
    assert effects.machine_modules(machine, recipe, L) == ()
    r = effects.standard_rates(machine, recipe, L, beacons=4)
    assert r.effects == effects.Effects() and r.productivity == pytest.approx(0.1 if recipe == "steel-plate" else 0.0)


def test_a_refused_productivity_module_is_what_module_validity_flags():
    """Mutation: pipe-to-ground in an assembler with the productivity-3 a naive fit would use fails the game's rule
    (F25), where the fit `machine_modules` picks passes."""
    e = new_entity(A3, tile_position=(0, 0), quality=L, recipe="pipe-to-ground")
    e.request_modules("productivity-module-3", range(4), L)
    bp = Blueprint()
    bp.entities.append(e)
    assert any("productivity not allowed" in p for p in checks.module_validity(bp))


def test_machine_modules_reject_a_recipe_the_machine_cannot_craft():
    with pytest.raises(SpecError, match="can't craft"):
        effects.machine_modules(EF, "iron-gear-wheel", L)
    with pytest.raises(SpecError, match="quality"):
        effects.machine_modules(A3, "iron-gear-wheel", "mythic")


@pytest.mark.parametrize("n", [0, 1, 2, 4, 5])
@pytest.mark.parametrize("recipe", ["electronic-circuit", "copper-cable"])
def test_the_standard_rates_are_the_plants_when_the_machine_is_the_plant(n, recipe):
    """The standard fit generalises `beaconed.plant`: for the electromagnetic plant it is the same call."""
    assert effects.standard_rates(EM, recipe, L, n) == em_circuits(n, recipe, research="all")


def test_standard_beacon_is_a_legendary_beacon_of_speed_3():
    assert effects.standard_beacon(L) == SPEED_BEACON
    assert effects.standard_beacon() == Beacon([Module("speed-module-3")] * 2)
    assert len(effects.standard_beacon("rare").modules) == 2


# the K throttle (plan finding 2): one K hands to two P
def test_a_furnace_k_under_two_p_runs_them_at_75_percent_with_modules_and_beacons():
    for beacons in (0, 3, 4):
        k = effects.standard_rates(EF, "iron-plate", L, beacons)
        p = effects.standard_rates(EF, "steel-plate", L, beacons)
        assert effects.throttle(k, p, "iron-plate") == pytest.approx(0.75)  # the pair is 133% used
        pair = 2 * p.products["steel-plate"] * effects.throttle(k, p, "iron-plate")
        assert pair == pytest.approx(1.5 * p.products["steel-plate"])


def test_without_modules_a_furnace_k_runs_two_p_at_50_percent():
    """F12: one iron furnace makes exactly what one steel furnace eats, so two are 200% used."""
    k, p = effects.machine_rates(EF, "iron-plate"), effects.machine_rates(EF, "steel-plate")
    assert k.products["iron-plate"] == pytest.approx(p.ingredients["iron-plate"])
    assert effects.throttle(k, p, "iron-plate") == pytest.approx(0.5)
    assert effects.throttle(k, p, "iron-plate", feeds=1) == 1.0  # an odd row's last P
    assert effects.throttle(k, [p], "iron-plate") == 1.0


@pytest.mark.parametrize("machine", [STONE, STEEL])
def test_burner_furnace_pairs_run_at_50_percent(machine):
    k = effects.standard_rates(machine, "iron-plate", L)
    p = effects.standard_rates(machine, "steel-plate", L)
    assert effects.throttle(k, p, "iron-plate") == pytest.approx(0.5)


def test_pipe_to_ground_over_pipe_throttle_is_0_05():
    """Plan row 5: a pipe assembler makes 1 pipe a craft, pipe-to-ground eats 10, so 2 P use 20 x a K's output."""
    k = effects.standard_rates(A3, "pipe", L, 4)
    p = effects.standard_rates(A3, "pipe-to-ground", L, 4)
    assert effects.throttle(k, p, "pipe") == pytest.approx(0.05)
    assert effects.throttle(k, p, "pipe", feeds=1) == pytest.approx(0.1)


def test_throttle_with_different_p_counts_sums_what_each_eats():
    k = effects.standard_rates(A3, "pipe", L, 3)
    slow, fast = (effects.standard_rates(A3, "pipe-to-ground", L, n) for n in (3, 4))
    both = effects.throttle(k, [slow, fast], "pipe")
    assert both == pytest.approx(k.products["pipe"] / (slow.ingredients["pipe"] + fast.ingredients["pipe"]))
    assert effects.throttle(k, [slow, slow], "pipe") == pytest.approx(effects.throttle(k, slow, "pipe"))
    assert effects.throttle(k, fast, "pipe") < effects.throttle(k, slow, "pipe")


def test_throttle_never_exceeds_1_and_scales_with_the_k():
    k = effects.standard_rates(EM, "copper-cable", L, 4)
    p = effects.standard_rates(EM, "advanced-circuit", L, 4)
    assert effects.throttle(k, p, "copper-cable") == 1.0  # a cable plant has plenty (the red block)
    weak = effects.machine_rates(EM, "copper-cable")  # mutation: a K with no modules or beacons falls short
    assert effects.throttle(weak, p, "copper-cable") == pytest.approx(weak.products["copper-cable"] / (2 * p.ingredients["copper-cable"]))
    assert effects.throttle(weak, p, "copper-cable") < 1.0


def test_throttle_rejects_a_mismatched_pair():
    k = effects.standard_rates(EF, "iron-plate", L, 3)
    p = effects.standard_rates(EF, "steel-plate", L, 3)
    with pytest.raises(SpecError, match="doesn't make"):
        effects.throttle(k, p, "steel-plate")
    with pytest.raises(SpecError, match="doesn't eat"):
        effects.throttle(k, k, "iron-plate")
    with pytest.raises(SpecError, match="no P"):
        effects.throttle(k, [], "iron-plate")


# inserter rates by the item's stack size (measured in tests/test_harness_m2c_primitives.py)
def test_stack_inserter_rates_follow_the_items_stack_size():
    table = effects.LEGENDARY_STACK_INSERTER_BY_STACK
    for size in (1, 5, 10):
        for link in ("belt_to_machine", "machine_to_machine", "machine_to_belt"):
            assert effects.stack_inserter_rate(link, size) == table[size][link]
    # 16 and up is the hand the F28-F30 rates were measured with, whatever the stack size (20, 100, 200, 100000...)
    for size in (16, 20, 100, 200, 100000):
        for link, rate in effects.LEGENDARY_STACK_INSERTER.items():
            assert effects.stack_inserter_rate(link, size) == rate
    # no item stacks to 2-4 or 6-9 or 11-15: a size in between takes the next one down, since rates grow with it
    assert effects.stack_inserter_rate("machine_to_belt", 7) == table[5]["machine_to_belt"]
    assert effects.stack_inserter_rate("machine_to_belt", 15) == table[10]["machine_to_belt"]
    assert effects.stack_inserter_rate("machine_to_belt", 3) == table[1]["machine_to_belt"]
    # a mixed belt of small stacks isn't measured: it moves what a one-item belt does
    assert effects.stack_inserter_rate("mixed_belt_to_machine", 5) == table[5]["belt_to_machine"]
    assert effects.stack_inserter_rate("mixed_belt_to_machine", 50) == effects.LEGENDARY_STACK_INSERTER["mixed_belt_to_machine"]


def test_long_inserter_rates_follow_the_items_stack_size():
    assert effects.long_inserter_rate(1) == effects.long_inserter_rate(3) == 3.33
    assert effects.long_inserter_rate(4) == effects.long_inserter_rate(5) == effects.long_inserter_rate(100) == 13.33
    assert effects.long_inserter_rate(100) == effects.LEGENDARY_LONG_INSERTER["belt_to_machine"]


@pytest.mark.parametrize("bad", [0, -1, 1.5, "5", None, True])
def test_stack_sizes_must_be_whole_numbers(bad):
    with pytest.raises(SpecError, match="stack size"):
        effects.stack_inserter_rate("machine_to_belt", bad)
    with pytest.raises(SpecError, match="stack size"):
        effects.long_inserter_rate(bad)


def test_unknown_inserter_links_raise():
    with pytest.raises(SpecError, match="link"):
        effects.stack_inserter_rate("belt_to_belt", 10)
