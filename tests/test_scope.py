"""M2c piece C (docs/m2c-plan.md): the scope of the plant array, read from the prototype data.

The pair list is pinned in fixtures/m2c_pairs.json, so a data change (a game update, a new draftsman data dump) fails
here before it reaches a generator. The numbers the plan quotes are pinned as numbers too, each with the plan's own figure
beside it where they differ. Every rule has a reject test on the real data and a mutation test: patch one recipe or item so
a pair that is in scope breaks the rule, and assert the pair leaves scope with that reason.

After an intended change: `BPS_UPDATE_SNAPSHOTS=1 .venv/bin/pytest -q tests/test_scope.py` rewrites the fixture; then check
the pinned numbers below against docs/m2c-plan.md.
"""
import copy
import dataclasses
import json
import os
import pickle
from pathlib import Path

import pytest
from draftsman.data import entities, items, recipes

from blueprint_smith import scope
from blueprint_smith.errors import SpecError
from blueprint_smith.scope import ScopeError

FIXTURE = Path(__file__).parent / "fixtures" / "m2c_pairs.json"
UPDATE = "BPS_UPDATE_SNAPSHOTS"
MAX_LINES = 25
HINT = ("\nthe prototype data or the scope rules moved; if intended, rerun with BPS_UPDATE_SNAPSHOTS=1 and check the numbers "
        "pinned in tests/test_scope.py against docs/m2c-plan.md")
EM = "electromagnetic-plant"


@pytest.fixture(autouse=True)
def _fresh_scope():
    """`scope` caches what it reads; the mutation tests patch the data, so clear before and after (after the patch is undone)."""
    scope.clear_caches()
    yield
    scope.clear_caches()


def pairs() -> dict[tuple[str, str], scope.Pair]:
    return {p.key: p for p in scope.eligible_pairs()}


# --- the fixture ---------------------------------------------------------------------------------------------
def _counts() -> dict:
    p = scope.eligible_pairs()
    return {
        "pairs": len(p), "recipes": len({x.recipe for x in p}), "excluded": len(scope.excluded_pairs()),
        "shared_item": sum(x.shared_item for x in p), "heavy_k": sum(x.heavy_k for x in p),
        "steel_from_plate": sum(x.steel_from_plate for x in p), "raw_input": sum(x.raw_input for x in p),
        "smelted_from_raw": sum(x.smelted_from_raw for x in p),
        "machine_combinations": len(scope.machine_combinations()),
        "machine_combinations_with_burners": len(scope.machine_combinations(burners=True)),
        "builds": sum(len(x.product_machines) * len(x.intermediate_machines) for x in p),
    }


def snapshot() -> dict:
    def record(obj) -> dict:
        return json.loads(json.dumps(dataclasses.asdict(obj)))

    return {"counts": _counts(), "pairs": [record(p) for p in scope.eligible_pairs()],
            "excluded": [record(x) for x in scope.excluded_pairs()]}


def render(snap: dict) -> str:
    """The fixture's text: the counts on one line and each pair on its own, so a diff reads pair by pair."""
    def rows(records: list[dict]) -> str:
        return ",\n".join("  " + json.dumps(r) for r in records)

    return ('{\n "counts": ' + json.dumps(snap["counts"]) + ',\n "pairs": [\n' + rows(snap["pairs"])
            + '\n ],\n "excluded": [\n' + rows(snap["excluded"]) + "\n ]\n}\n")


def diff(expected: dict, actual: dict) -> list[str]:
    out = []
    if expected["counts"] != actual["counts"]:
        out.append(f"counts: pinned {expected['counts']}, now {actual['counts']}")
    for section, key in (("pairs", lambda r: (r["recipe"], r["intermediate"])),
                         ("excluded", lambda r: (r["recipe"], r["intermediate"], r["intermediate_recipe"]))):
        old, new = ({key(r): r for r in snap[section]} for snap in (expected, actual))
        out += [f"{section}: {k} left" for k in sorted(old.keys() - new.keys())]
        out += [f"{section}: {k} joined" for k in sorted(new.keys() - old.keys())]
        out += [f"{section}: {k} changed {[f for f in old[k] if old[k][f] != new[k].get(f)]}"
                for k in sorted(old.keys() & new.keys()) if old[k] != new[k]]
    return out


def test_pairs_match_the_fixture():
    snap = snapshot()
    if os.environ.get(UPDATE):
        FIXTURE.write_text(render(snap))
        return
    problems = diff(json.loads(FIXTURE.read_text()), snap)
    assert not problems, "\n".join(problems[:MAX_LINES]) + HINT
    assert FIXTURE.read_text() == render(snap), "the fixture's layout drifted from render()" + HINT


def test_the_diff_names_what_moved():
    """Mutation test of the fixture check itself: a pair gone, a field changed and a pair added all show up."""
    expected = snapshot()
    actual = copy.deepcopy(expected)
    gone = actual["pairs"].pop(0)
    actual["pairs"][0]["near"] = ["x"]
    actual["pairs"].append({**gone, "intermediate": "new-item"})
    out = diff(expected, actual)
    assert len(out) == 3
    assert any("left" in line and gone["recipe"] in line for line in out)
    assert any("joined" in line and "new-item" in line for line in out)
    assert any("changed ['near']" in line for line in out)


# --- the plan's numbers (docs/m2c-plan.md), re-derived from the data ---------------------------------------------
def test_pairs_and_recipes():
    """The plan: 162 (product, intermediate) pairs over 107 recipes, 44 of them with 2-3 intermediates."""
    p = scope.eligible_pairs()
    per_recipe = {}
    for x in p:
        per_recipe[x.recipe] = per_recipe.get(x.recipe, 0) + 1
    assert len(p) == 162
    assert len(per_recipe) == 107
    assert sum(1 for n in per_recipe.values() if n in (2, 3)) == 44
    assert sorted(set(per_recipe.values())) == [1, 2, 3]
    assert [sum(1 for n in per_recipe.values() if n == k) for k in (1, 2, 3)] == [63, 33, 11]


def test_the_literal_rule_admits_18_pairs_the_scope_drops():
    """The plan's 18 "Nauvis reasons" (Gleba soils, bacteria and nutrients, Fulgora's lightning rod, a space-platform
    recipe, probabilistic and multi-result recipes). They are what a one-item K recipe of any shape admits and the scope
    drops, and each has its reasons."""
    x = scope.excluded_pairs()
    assert len(x) == 18
    by_recipe = {}
    for e in x:
        by_recipe.setdefault(e.recipe, []).append(e)
    assert sorted((r, len(v)) for r, v in by_recipe.items()) == [
        ("artificial-jellynut-soil", 5), ("artificial-yumako-soil", 5), ("copper-bacteria", 1), ("iron-bacteria", 1),
        ("lightning-rod", 3), ("nutrients-from-spoilage", 2), ("space-science-pack", 1)]
    assert all(e.reasons and set(e.reasons) <= {scope.SURFACE, scope.SPOILAGE, scope.PROBABILISTIC, scope.SEVERAL} for e in x)
    assert {e.reasons for e in by_recipe["lightning-rod"]} == {(scope.SURFACE,)}
    assert {e.reasons for e in by_recipe["space-science-pack"]} == {(scope.SURFACE,)}
    assert not {(e.recipe, e.intermediate) for e in x} & set(pairs())


def test_the_same_item_on_both_belts():
    """The plan, finding 8: 18 pairs, among them the transport belt, inserter, steam engine, pipe-to-ground and car."""
    shared = [p for p in scope.eligible_pairs() if p.shared_item]
    assert len(shared) == 18
    assert {"transport-belt", "inserter", "steam-engine", "pipe-to-ground", "car"} <= {p.recipe for p in shared}
    assert all(p.far in p.near for p in shared)
    assert all(p.far not in p.near for p in scope.eligible_pairs() if not p.shared_item)


def test_the_pairs_needing_over_64_k_per_p_are_11():
    """The plan, finding 5: 11 static-only pairs; cargo-wagon via steel is 320."""
    heavy = {p.key: p.k_per_p for p in scope.eligible_pairs() if p.heavy_k}
    assert len(heavy) == 11
    assert heavy[("cargo-wagon", "steel-plate")] == 320
    assert set(heavy) == {
        ("big-electric-pole", "steel-plate"), ("cargo-wagon", "steel-plate"), ("heat-exchanger", "copper-plate"),
        ("heat-pipe", "steel-plate"), ("heavy-armor", "steel-plate"), ("locomotive", "steel-plate"),
        ("rail-ramp", "steel-plate"), ("rail-support", "steel-plate"), ("roboport", "steel-plate"),
        ("steel-chest", "steel-plate"), ("substation", "steel-plate")}
    assert all(p.k_per_p > scope.MAX_K_PER_P for p in scope.eligible_pairs() if p.heavy_k)
    assert max(p.k_per_p for p in scope.eligible_pairs() if not p.heavy_k) <= scope.MAX_K_PER_P


def test_steel_and_raw_inputs():
    """The plan, finding 9: 50 pairs are steel from iron plate; "53 pairs can be answered with a raw input (iron ore,
    copper ore or stone)". Re-derived: 55 pairs have a raw far item, but 2 of them make a stone furnace from stone, in an
    assembler; the 53 are the ones a furnace K smelts from the ore. Both are pinned."""
    p = scope.eligible_pairs()
    assert sum(x.steel_from_plate for x in p) == 50
    assert all(x.intermediate == "steel-plate" and x.far == "iron-plate" for x in p if x.steel_from_plate)
    assert sum(x.raw_input for x in p) == 55
    assert sum(x.smelted_from_raw for x in p) == 53
    assert {x.key for x in p if x.raw_input and not x.smelted_from_raw} == {
        ("boiler", "stone-furnace"), ("burner-mining-drill", "stone-furnace")}
    assert {x.far for x in p if x.smelted_from_raw} == {"iron-ore", "copper-ore", "stone"}
    assert scope.RAW_ITEMS == ("iron-ore", "copper-ore", "stone")  # the plan's "iron ore, copper ore or stone"


def test_machine_combinations():
    """The plan: 25 (P machine, K machine) combinations occur; 162 pairs make 931 builds over every capable combination."""
    combos = scope.machine_combinations()
    assert len(combos) == 25
    assert all(a in scope.ELECTRIC_MACHINES and b in scope.ELECTRIC_MACHINES for a, b in combos)
    assert sum(len(p.product_machines) * len(p.intermediate_machines) for p in scope.eligible_pairs()) == 931
    assert len(scope.machine_combinations(burners=True)) == 43  # not in the plan: the burner furnaces as P and K too
    assert combos < scope.machine_combinations(burners=True)


def test_the_electromagnetic_plant_and_the_foundry():
    """The plan, findings 1, 10 and 12: ten recipes an EM plant can make, and only copper cable can be its K; the
    foundry's only item recipes are the six pressing ones."""
    p = scope.eligible_pairs()
    assert sorted({x.recipe for x in p if EM in x.product_machines}) == [
        "accumulator", "advanced-circuit", "big-electric-pole", "copper-cable", "discharge-defense-equipment",
        "electronic-circuit", "medium-electric-pole", "small-electric-pole", "solar-panel", "substation"]
    assert {x.intermediate_recipe for x in p if EM in x.intermediate_machines} == {"copper-cable"}
    foundry = [n for n, r in recipes.raw.items() if not r.get("hidden") and r.get("ingredients")
               and scope._item_only(r) and scope.capable("foundry", n)]
    assert sorted(foundry) == ["fast-splitter", "fast-transport-belt", "fast-underground-belt", "splitter", "transport-belt",
                               "underground-belt"]
    assert {recipes.raw[n]["category"] for n in foundry} == {"pressing"}


def test_stack_sizes_of_the_products():
    """The plan's risks: 7 of the product items are stack 1 (the car, the four armors, ...); 17 more are 5 or 10."""
    products = sorted({p.product for p in scope.eligible_pairs()})
    size = {n: items.raw[n]["stack_size"] for n in products}
    one = [n for n in products if size[n] == 1]
    assert len(one) == 7
    assert {"car", "heavy-armor", "light-armor", "modular-armor", "power-armor"} <= set(one)
    assert sum(size[n] in (5, 10) for n in products) == 17


def test_pipe_to_ground_over_pipe_refuses_productivity():
    """The plan's row 5: neither recipe takes productivity modules (F25), so the speed-3 fallback is the one proven."""
    for name in ("pipe-to-ground", "pipe"):
        assert not recipes.raw[name].get("allow_productivity")
    for name in ("automation-science-pack", "iron-gear-wheel", "steel-plate", "engine-unit", "low-density-structure"):
        assert recipes.raw[name].get("allow_productivity")


# --- the pairs the milestone names ---------------------------------------------------------------------------------
def test_the_red_and_green_circuit_pairs():
    p = pairs()
    red, green = p[("advanced-circuit", "copper-cable")], p[("electronic-circuit", "copper-cable")]
    assert (red.far, red.near) == ("copper-plate", ("electronic-circuit", "plastic-bar"))
    assert (green.far, green.near) == ("copper-plate", ("iron-plate",))
    for pair in (red, green):
        assert EM in pair.product_machines and EM in pair.intermediate_machines
        assert not pair.smelted and not pair.shared_item and not pair.heavy_k


def test_the_science_pack_has_two_intermediates():
    """The done test's request: gears from iron plate, or copper plate smelted from ore (a furnace K)."""
    found = scope.pairs_for("automation-science-pack")
    assert [p.intermediate for p in found] == ["copper-plate", "iron-gear-wheel"]
    copper, gears = found
    assert (gears.far, gears.near, gears.k_per_p, gears.smelted) == ("iron-plate", ("copper-plate",), 0.1, False)
    assert (copper.far, copper.near, copper.k_per_p, copper.smelted) == ("copper-ore", ("iron-gear-wheel",), 0.64, True)
    assert copper.intermediate_machines == ("electric-furnace",)
    assert copper.intermediate_burners == ("stone-furnace", "steel-furnace")


PROOF = [  # the plan's proof requests: (row, product, intermediate, P machine, K machine)
    ("1", "automation-science-pack", "iron-gear-wheel", "assembling-machine-1", "assembling-machine-1"),
    ("2", "automation-science-pack", "iron-gear-wheel", "assembling-machine-2", "assembling-machine-2"),
    ("3", "steel-plate", "iron-plate", "electric-furnace", "electric-furnace"),
    ("4", "engine-unit", "steel-plate", "assembling-machine-3", "electric-furnace"),
    ("5", "pipe-to-ground", "pipe", "assembling-machine-3", "assembling-machine-3"),
    ("6", "steel-plate", "iron-plate", "stone-furnace", "stone-furnace"),
    ("7", "steel-plate", "iron-plate", "steel-furnace", "steel-furnace"),
    ("8", "low-density-structure", "steel-plate", "assembling-machine-3", "steel-furnace"),
]


@pytest.mark.parametrize("row, product, intermediate, p_machine, k_machine", PROOF, ids=[r[0] for r in PROOF])
def test_each_proof_request_is_in_scope_with_its_machines(row, product, intermediate, p_machine, k_machine):
    pair = scope.check_in_scope(product, intermediate)
    assert p_machine in pair.product_machines + pair.product_burners
    assert k_machine in pair.intermediate_machines + pair.intermediate_burners
    assert scope.capable(p_machine, product) and scope.capable(k_machine, pair.intermediate_recipe)
    assert not pair.heavy_k


def test_proof_pairs_cover_what_the_plan_says_they_cover():
    p = pairs()
    steel = p[("steel-plate", "iron-plate")]  # rows 3, 6, 7: no near items, furnace roles, steel from ore
    assert steel.near == () and steel.product_category == steel.intermediate_category == "smelting"
    assert steel.far == "iron-ore" and steel.smelted_from_raw and steel.k_per_p == 1.0  # F12: one furnace feeds one
    assert steel.product_machines == ("electric-furnace",) and steel.product_burners == ("stone-furnace", "steel-furnace")
    engine = p[("engine-unit", "steel-plate")]  # row 4: two near items
    assert engine.near == ("iron-gear-wheel", "pipe") and engine.steel_from_plate and engine.intermediate_amount == 1
    structure = p[("low-density-structure", "steel-plate")]  # row 8: two near items, a steel K
    assert structure.near == ("copper-plate", "plastic-bar") and structure.intermediate_amount == 2
    pipe = p[("pipe-to-ground", "pipe")]  # row 5: iron plate on both belts, 2 products a craft
    assert (pipe.far, pipe.near, pipe.shared_item, pipe.product_amount) == ("iron-plate", ("iron-plate",), True, 2)
    belt = p[("transport-belt", "iron-gear-wheel")]
    assert belt.shared_item and belt.product_machines[-1] == "foundry" and belt.product_category == "pressing"


# --- invariants over every pair ---------------------------------------------------------------------------------
def test_pairs_are_sorted_and_unique():
    keys = [p.key for p in scope.eligible_pairs()]
    assert keys == sorted(keys) and len(keys) == len(set(keys))


def test_every_pair_obeys_the_scope_rule():
    for p in scope.eligible_pairs():
        r, kr = recipes.raw[p.recipe], recipes.raw[p.intermediate_recipe]
        names = [i["name"] for i in r["ingredients"]]
        assert p.recipe == p.product == r["results"][0]["name"] and len(r["results"]) == 1, p.key
        assert p.intermediate in names and p.intermediate not in p.near, p.key
        assert list(p.near) == [n for n in names if n != p.intermediate] and len(p.near) <= scope.MAX_NEAR, p.key
        assert [i["name"] for i in kr["ingredients"]] == [p.far] and len(kr["results"]) == 1, p.key
        assert kr["results"][0]["name"] == p.intermediate and p.far != p.intermediate, p.key
        for recipe in (r, kr):
            assert all(x["type"] == "item" for x in recipe["ingredients"] + recipe["results"]), p.key
            assert all(x.get("probability", 1) == 1 and not x.get("extra_count_fraction") for x in recipe["results"]), p.key
            assert not recipe.get("hidden") and not recipe.get("surface_conditions"), p.key
        assert p.product_machines and p.intermediate_machines, p.key
        assert all(items.raw[i].get("spoil_ticks") is None for i in (*names, p.product, p.far)), p.key


def test_pair_fields_agree_with_the_data():
    for p in scope.eligible_pairs():
        r, kr = recipes.raw[p.recipe], recipes.raw[p.intermediate_recipe]
        assert p.product_category == r.get("category", "crafting") and p.intermediate_category == kr.get("category", "crafting")
        assert p.product_amount == r["results"][0]["amount"]
        assert p.intermediate_amount == next(i["amount"] for i in r["ingredients"] if i["name"] == p.intermediate)
        assert p.product_machines == tuple(m for m in scope.ELECTRIC_MACHINES if scope.capable(m, p.recipe))
        assert p.intermediate_machines == tuple(m for m in scope.ELECTRIC_MACHINES if scope.capable(m, p.intermediate_recipe))
        assert p.product_burners == tuple(m for m in scope.BURNER_MACHINES if scope.capable(m, p.recipe))
        assert p.smelted == (p.intermediate_category == "smelting")
        assert bool(p.intermediate_burners) == p.smelted and bool(p.product_burners) == (p.product_category == "smelting")
        assert p.shared_item == (p.far in p.near) and p.raw_input == (p.far in scope.RAW_ITEMS)
        assert p.heavy_k == (p.k_per_p > scope.MAX_K_PER_P)
        # K machines per P machine at equal speed: K items one craft eats, over K's output a second, over P's craft time
        want = p.intermediate_amount / kr["results"][0]["amount"] * kr.get("energy_required", 0.5) / r.get("energy_required", 0.5)
        assert p.k_per_p == pytest.approx(want, abs=1e-4)


def test_a_furnace_product_has_no_near_items():
    """A furnace has one input slot: the only furnace product is steel from iron plate, and it has nothing but K."""
    furnace = [p for p in scope.eligible_pairs() if p.product_category == "smelting"]
    assert [p.key for p in furnace] == [("steel-plate", "iron-plate")]
    assert all(p.near == () for p in furnace)


def test_the_machine_lists_come_from_prototype_data():
    assert all(entities.raw[m]["energy_source"]["type"] == "electric" for m in scope.ELECTRIC_MACHINES)
    assert all(entities.raw[m]["energy_source"]["type"] == "burner" for m in scope.BURNER_MACHINES)
    assert all(m not in scope.ELECTRIC_MACHINES for m in scope.BURNER_MACHINES)


# --- capable ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("machine, recipe, expected", [
    (EM, "copper-cable", True), (EM, "iron-gear-wheel", False),
    ("assembling-machine-1", "iron-gear-wheel", True), ("assembling-machine-1", "rocket-fuel", False),
    ("electric-furnace", "steel-plate", True), ("electric-furnace", "iron-gear-wheel", False),
    ("foundry", "transport-belt", True), ("foundry", "iron-gear-wheel", False),
    ("stone-furnace", "iron-plate", True), ("steel-furnace", "copper-cable", False),
])
def test_capable_follows_the_crafting_categories(machine, recipe, expected):
    assert scope.capable(machine, recipe) is expected


def test_capable_rejects_unknown_names():
    with pytest.raises(SpecError, match="unknown crafting machine"):
        scope.capable("iron-chest", "iron-plate")
    with pytest.raises(SpecError, match="unknown recipe"):
        scope.capable("electric-furnace", "no-such-recipe")


def test_a_furnace_takes_one_ingredient(monkeypatch):
    """Mutation: a smelting recipe with two ingredients no longer fits a furnace's one input slot."""
    assert scope.capable("electric-furnace", "steel-plate")
    patch(monkeypatch, "steel-plate", lambda r: r["ingredients"].append({"type": "item", "name": "coal", "amount": 1}))
    assert not scope.capable("electric-furnace", "steel-plate")
    assert not scope.capable("assembling-machine-3", "steel-plate")  # smelting isn't an assembler category


# --- the reject tests, on real data ---------------------------------------------------------------------------------
def rejected(product: str, intermediate: str) -> ScopeError:
    with pytest.raises(ScopeError) as caught:
        scope.check_in_scope(product, intermediate)
    assert isinstance(caught.value, SpecError)
    return caught.value


def test_the_error_survives_pickling():
    err = rejected("lightning-rod", "steel-plate")
    again = pickle.loads(pickle.dumps(err))
    assert (str(again), again.reasons, type(again)) == (str(err), err.reasons, ScopeError)


def test_a_fluid_recipe_is_rejected():
    err = rejected("plastic-bar", "coal")
    assert scope.FLUID in err.reasons
    assert "petroleum-gas" in str(err) and "fluid" in str(err)
    assert scope.FLUID in rejected("concrete", "stone-brick").reasons  # water on a product that has a one-item K


def test_spoilage_is_rejected():
    err = rejected("artificial-yumako-soil", "nutrients")
    assert scope.SPOILAGE in err.reasons and "spoils" in str(err)
    assert "nutrients" in str(err)


def test_a_probabilistic_or_multi_result_intermediate_is_rejected():
    """Yumako processing makes yumako seed at 2% and mash: a K that is neither exact nor single."""
    err = rejected("copper-bacteria", "yumako-mash")
    assert scope.PROBABILISTIC in err.reasons and scope.SEVERAL in err.reasons
    assert "probabilistic" in str(err) and "yumako-processing" in str(err)


@pytest.mark.parametrize("product, intermediate, word", [
    ("lightning-rod", "steel-plate", "magnetic-field"),   # Fulgora
    ("artificial-yumako-soil", "landfill", "pressure"),   # Gleba
    ("space-science-pack", "iron-plate", "gravity"),      # the space platform
])
def test_a_recipe_not_usable_on_nauvis_is_rejected(product, intermediate, word):
    err = rejected(product, intermediate)
    assert scope.SURFACE in err.reasons
    assert word in str(err) and "Nauvis" in str(err)


def test_the_surface_reason_stands_alone_for_fulgora_and_space():
    assert rejected("lightning-rod", "steel-plate").reasons == (scope.SURFACE,)
    assert rejected("space-science-pack", "iron-plate").reasons == (scope.SURFACE,)


def test_an_intermediate_made_from_several_items_is_rejected():
    """Electronic circuits take iron plate and cable: no one-item K for advanced circuits' circuit ingredient."""
    err = rejected("advanced-circuit", "electronic-circuit")
    assert err.reasons == (scope.NO_INTERMEDIATE,)
    assert "2 items" in str(err) and "iron-plate" in str(err)


def test_a_raw_item_cannot_be_the_intermediate():
    err = rejected("iron-plate", "iron-ore")
    assert err.reasons == (scope.NO_INTERMEDIATE,)
    assert "no recipe makes it from a single item" in str(err)


def test_three_near_items_are_rejected():
    err = rejected("chemical-plant", "steel-plate")
    assert err.reasons == (scope.MANY_NEAR,)
    assert "3 other ingredients" in str(err) and "electronic-circuit" in str(err)


def test_an_ingredient_that_is_not_one_is_rejected():
    err = rejected("pipe-to-ground", "steel-plate")
    assert err.reasons == (scope.NOT_INGREDIENT,) and "isn't an ingredient" in str(err)


def test_an_unknown_or_hidden_product_is_rejected():
    assert rejected("no-such-recipe", "iron-plate").reasons == (scope.UNKNOWN,)
    assert scope.HIDDEN in rejected("loader", "iron-gear-wheel").reasons
    assert rejected(None, "iron-plate").reasons == (scope.UNKNOWN,)


def test_no_machine_is_rejected():
    """A recipe only a non-listed machine crafts: the refinery's, say (fluids too, so pick an item-only mutation below)."""
    assert scope.NO_MACHINE in rejected("advanced-oil-processing", "iron-plate").reasons


def test_every_rejected_pair_has_a_reason_and_every_pair_in_scope_passes():
    """check_in_scope and the pair list are one rule: over every recipe and ingredient, it passes exactly the pairs."""
    keys = set(pairs())
    for name, r in recipes.raw.items():
        for ingredient in {i["name"] for i in r.get("ingredients") or []}:
            if (name, ingredient) in keys:
                assert scope.check_in_scope(name, ingredient).key == (name, ingredient)
            else:
                with pytest.raises(ScopeError) as caught:
                    scope.check_in_scope(name, ingredient)
                assert caught.value.reasons, (name, ingredient)


def test_pairs_for_rejects_a_product_with_no_intermediate():
    assert [p.key for p in scope.pairs_for("steel-plate")] == [("steel-plate", "iron-plate")]
    assert [p.intermediate for p in scope.pairs_for("pipe-to-ground")] == ["iron-plate", "pipe"]
    err = pytest.raises(ScopeError, scope.pairs_for, "iron-plate").value
    assert scope.NO_INTERMEDIATE in err.reasons and "iron-ore" in str(err)
    # every ingredient of a chemical plant leaves 3 near items (the circuit also has two ingredients itself)
    assert pytest.raises(ScopeError, scope.pairs_for, "chemical-plant").value.reasons == (scope.MANY_NEAR, scope.NO_INTERMEDIATE)
    assert scope.FLUID in pytest.raises(ScopeError, scope.pairs_for, "plastic-bar").value.reasons
    assert pytest.raises(ScopeError, scope.pairs_for, "nope").value.reasons == (scope.UNKNOWN,)


# --- mutation tests: break one thing in the data, and the pair must leave scope for that reason -----------------------
def patch(monkeypatch, name: str, mutate) -> None:
    """Replace recipe `name` with a mutated copy for the test, and make `scope` read the data again."""
    r = copy.deepcopy(recipes.raw[name])
    mutate(r)
    monkeypatch.setitem(recipes.raw, name, r)
    scope.clear_caches()


def patch_item(monkeypatch, name: str, **changes) -> None:
    monkeypatch.setitem(items.raw, name, {**items.raw[name], **changes})
    scope.clear_caches()


def add(r: dict, section: str, **entry) -> None:
    r[section].append({"type": "item", "amount": 1, **entry})


# the product-side mutations, on pipe-to-ground over pipe (two near-slot-free ingredients, an ordinary in-scope pair)
PRODUCT_MUTATIONS = {
    scope.FLUID: lambda r: r["ingredients"].append({"type": "fluid", "name": "water", "amount": 10}),
    scope.PROBABILISTIC: lambda r: r["results"][0].update(probability=0.5),
    "extra output": lambda r: r["results"][0].update(extra_count_fraction=0.25),
    "no fixed amount": lambda r: r["results"][0].pop("amount"),
    scope.SEVERAL: lambda r: add(r, "results", name="stone"),
    scope.SURFACE: lambda r: r.update(surface_conditions=[{"property": "pressure", "min": 2000, "max": 2000}]),
    scope.HIDDEN: lambda r: r.update(hidden=True),
    scope.NO_MACHINE: lambda r: r.update(category="chemistry"),
    scope.MANY_NEAR: lambda r: (add(r, "ingredients", name="copper-plate"), add(r, "ingredients", name="stone")),
}


@pytest.mark.parametrize("reason", PRODUCT_MUTATIONS)
def test_a_product_that_breaks_a_rule_leaves_scope(monkeypatch, reason):
    assert ("pipe-to-ground", "pipe") in pairs()
    patch(monkeypatch, "pipe-to-ground", PRODUCT_MUTATIONS[reason])
    assert ("pipe-to-ground", "pipe") not in pairs()
    assert not [p for p in scope.eligible_pairs() if p.recipe == "pipe-to-ground"]
    err = rejected("pipe-to-ground", "pipe")
    expected = {"extra output": scope.PROBABILISTIC, "no fixed amount": scope.PROBABILISTIC}.get(reason, reason)
    assert expected in err.reasons, (reason, err.reasons)


def test_a_second_near_item_is_still_in_scope(monkeypatch):
    """The other side of the near-item bar: 2 near items stay in, 3 leave."""
    patch(monkeypatch, "pipe-to-ground", lambda r: add(r, "ingredients", name="copper-plate"))
    assert scope.check_in_scope("pipe-to-ground", "pipe").near == ("iron-plate", "copper-plate")


def test_a_satisfied_surface_condition_or_certain_result_changes_nothing(monkeypatch):
    before = scope.eligible_pairs()
    patch(monkeypatch, "pipe-to-ground", lambda r: (r.update(surface_conditions=[{"property": "pressure", "min": 100}]),
                                                    r["results"][0].update(probability=1)))
    assert scope.eligible_pairs() == before


@pytest.mark.parametrize("reason, mutate", [
    (scope.PROBABILISTIC, lambda r: r["results"][0].update(probability=0.5)),
    (scope.SURFACE, lambda r: r.update(surface_conditions=[{"property": "gravity", "max": 0}])),
    (scope.SEVERAL, lambda r: add(r, "results", name="stone")),
])
def test_an_intermediate_recipe_that_breaks_a_rule_leaves_scope(monkeypatch, reason, mutate):
    """The same rules hold for K's recipe (here, pipe's): its pairs go, and the error names the recipe."""
    keys_with_pipe = {k for k, p in pairs().items() if p.intermediate == "pipe"}
    assert keys_with_pipe
    patch(monkeypatch, "pipe", mutate)
    assert not {k for k, p in pairs().items() if p.intermediate == "pipe"}
    err = rejected("pipe-to-ground", "pipe")
    assert reason in err.reasons and "the intermediate's recipe 'pipe'" in str(err)


def test_an_intermediate_with_two_ingredients_leaves_scope(monkeypatch):
    patch(monkeypatch, "pipe", lambda r: add(r, "ingredients", name="stone"))
    err = rejected("pipe-to-ground", "pipe")
    assert err.reasons == (scope.NO_INTERMEDIATE,) and "2 items" in str(err)


def test_a_fluid_intermediate_recipe_leaves_scope(monkeypatch):
    patch(monkeypatch, "pipe", lambda r: r["ingredients"].append({"type": "fluid", "name": "water", "amount": 1}))
    assert scope.NO_INTERMEDIATE in rejected("pipe-to-ground", "pipe").reasons
    assert not [p for p in scope.eligible_pairs() if p.intermediate == "pipe"]


def test_a_spoiling_item_takes_its_recipes_out(monkeypatch):
    """Spoilage anywhere in a pair's two recipes drops it: the product, its ingredients, K's ingredient."""
    assert scope.check_in_scope("automation-science-pack", "iron-gear-wheel")
    patch_item(monkeypatch, "copper-plate", spoil_ticks=60, spoil_result="stone")
    err = rejected("automation-science-pack", "iron-gear-wheel")
    assert scope.SPOILAGE in err.reasons and "copper-plate" in str(err)
    patch_item(monkeypatch, "iron-plate", spoil_ticks=60)  # K's own ingredient: the gear recipe
    assert scope.SPOILAGE in rejected("automation-science-pack", "iron-gear-wheel").reasons
    assert not [p for p in scope.eligible_pairs() if "iron-plate" in (p.far, p.intermediate) or "copper-plate" in (p.far, p.intermediate)]


def test_a_spoil_result_alone_counts(monkeypatch):
    patch_item(monkeypatch, "pipe", spoil_result="stone")
    assert scope.SPOILAGE in rejected("pipe-to-ground", "pipe").reasons


def test_a_planet_condition_is_read_against_nauvis(monkeypatch):
    """Nauvis has magnetic-field 90, so a recipe that needs 99 leaves scope and one that needs 90 does not."""
    patch(monkeypatch, "pipe-to-ground", lambda r: r.update(surface_conditions=[{"property": "magnetic-field", "min": 99}]))
    err = rejected("pipe-to-ground", "pipe")
    assert "magnetic-field" in str(err) and "Nauvis has 90" in str(err)
    patch(monkeypatch, "pipe-to-ground", lambda r: r.update(surface_conditions=[{"property": "magnetic-field", "min": 90, "max": 90}]))
    assert scope.check_in_scope("pipe-to-ground", "pipe")


def test_the_new_pair_after_a_data_change_is_found(monkeypatch):
    """Mutation of the other direction: a recipe that gains a one-item intermediate gains the pair."""
    keys = set(pairs())
    patch(monkeypatch, "iron-gear-wheel", lambda r: r.update(ingredients=[{"type": "item", "name": "copper-plate", "amount": 2}]))
    assert ("automation-science-pack", "iron-gear-wheel") in pairs()
    assert pairs()[("automation-science-pack", "iron-gear-wheel")].far == "copper-plate"
    # the gear recipe itself, now made from copper plate, moves one pair; nothing else does
    assert set(pairs()) - keys == {("iron-gear-wheel", "copper-plate")}
    assert keys - set(pairs()) == {("iron-gear-wheel", "iron-plate")}
    assert scope.check_in_scope("automation-science-pack", "iron-gear-wheel").shared_item
