"""M2c scope (docs/m2c-plan.md, piece C): which (product recipe, in-block intermediate) pairs a plant array can build.

A pair is a product recipe P and one of its ingredient items K, the intermediate: K is made by a K plant beside the P
plants and handed over by direct insertion (P > K < P). Everything here is read from the game's prototype data (draftsman's
copy, the same source as `ratios` and `effects`), so a data change moves the pair set and fails `tests/test_scope.py`
against `tests/fixtures/m2c_pairs.json`.

In scope (the user's 2026-12-08 narrowings: Nauvis only, deterministic item recipes, no spoilage):
- The product recipe is a visible recipe that belts can carry: items in, one item out (no fluids), exactly one result with
  a fixed amount (no probability, no extra output), no item that spoils, and usable on Nauvis (its surface conditions hold
  on Nauvis: no Gleba soils or bacteria, no Fulgora lightning rod, no space-platform recipe).
- K is one of its ingredient items, made by a recipe from ONE item (the "far" item: cable from copper plate, gears, pipe and
  iron sticks from iron plate, steel from iron plate, iron plate from iron ore). That recipe obeys the same rules.
  A smelting K needs no recipe of its own: a furnace picks it from its input item (F13).
- The product's other ingredients, the "near" items, number 0 to 2 (one lane each on the near belt).
- Some non-fluid electric machine (`ELECTRIC_MACHINES`) can craft each of the two recipes. The burner furnaces are listed
  too, but only a request that names one uses them, so they don't decide scope.

Counts on 2.0.77 + Space Age, derived from the data and pinned in the tests. They reproduce the plan's recon, with two
numbers that depend on how the plan's sentence is read (both pinned, and `tests/test_scope.py` says which reading):
- 162 pairs over 107 product recipes: 63 recipes with one eligible intermediate, 33 with two, 11 with three.
- 18 candidates the "literal rule" admits but this scope drops (`excluded_pairs()`). The literal rule is the plan's scope
  rule without its Nauvis, determinism and spoilage clauses: a visible item recipe an electric machine crafts, with K among
  the results of a one-ingredient recipe of any shape. What it admits and the scope drops: Gleba soils, bacteria and
  nutrients, Fulgora's lightning rod, a space-platform science pack, and K recipes with a probabilistic or second result.
  (A literal rule that wants a single result for K too would give 12.)
- 18 pairs where K's far item is also a near item, so one item rides both belts (`shared_item`).
- 11 pairs that need more than 64 K per P (`heavy_k`, static-only): cargo-wagon via steel is 320.
- 50 pairs are steel from iron plate. 55 have a raw far item (iron ore, copper ore or stone) and 53 of those are smelted
  from it (`smelted_from_raw`, the plan's "53"); the other 2 make a stone furnace from stone in an assembler.
- 25 (P machine, K machine) combinations occur among the electric machines; 931 builds over all pairs and machines.
"""
import functools
import math
from collections import defaultdict
from dataclasses import dataclass

from draftsman.data import entities, items, planets, recipes

from .errors import SpecError

# The machines a plant array can run, in the order the plan's machine table lists them. Piece A's `machines.capable` will
# replace `capable` below; this lookup is the same prototype data (crafting categories), kept here so scope stands alone.
ELECTRIC_MACHINES = (
    "assembling-machine-1", "assembling-machine-2", "assembling-machine-3",
    "electromagnetic-plant", "electric-furnace", "foundry",
)
BURNER_MACHINES = ("stone-furnace", "steel-furnace")  # only when a request names one

RAW_ITEMS = ("iron-ore", "copper-ore", "stone")  # what the plan calls "ore": a raw input a smelting K can start from
MAX_NEAR = 2  # the near belt has two lanes, one item each
MAX_K_PER_P = 64  # beyond this many K machines per P machine a harness proof can't be built (static-only)

# Surface property defaults (data/base/prototypes/planet/surface-property.lua, 2.0.77), which a planet's own
# `surface_properties` override. Nauvis overrides only day-night-cycle, so it has magnetic-field 90: an electromagnetic
# plant's recipe (min 99) can't be crafted there.
_SURFACE_DEFAULTS = {"gravity": 10, "pressure": 1000, "magnetic-field": 90, "solar-power": 100, "day-night-cycle": 300}

# reason codes, in `ScopeError.reasons` and `ExcludedPair.reasons`
UNKNOWN, HIDDEN, FLUID = "unknown-recipe", "hidden", "fluid"
SEVERAL, PROBABILISTIC, SPOILAGE, SURFACE = "several-results", "probabilistic", "spoilage", "surface"
NO_MACHINE, NOT_INGREDIENT, NO_INTERMEDIATE, MANY_NEAR = "no-machine", "not-an-ingredient", "no-intermediate", "many-near"


class ScopeError(SpecError):
    """A product or intermediate the plant array doesn't cover. `reasons` holds every reason code that applies."""

    def __init__(self, message: str, reasons: tuple[str, ...] = ()):
        self.reasons = reasons
        super().__init__(message)

    def __reduce__(self):  # keep `reasons` when the error crosses a process boundary
        return type(self), (str(self), self.reasons)


@dataclass(frozen=True)
class Pair:
    """One (product recipe, in-block intermediate) pair in scope. Names are prototype names (recipes and items)."""
    product: str  # the item the product recipe makes, which a request's "item" names
    recipe: str  # the product recipe (named like its item for all 162 pairs)
    product_amount: int  # items one craft makes
    intermediate: str  # K's item: an ingredient of the product, made in the block by K plants
    intermediate_amount: int  # K items one product craft eats
    intermediate_recipe: str  # the recipe K crafts; a furnace picks it from `far` (F13)
    far: str  # K's one ingredient item: what rides the far belt
    near: tuple[str, ...]  # the product's other ingredient items (0 to 2): one lane each on the near belt
    product_category: str  # the recipes' crafting categories
    intermediate_category: str
    product_machines: tuple[str, ...]  # the electric machines that can craft the recipe, in `ELECTRIC_MACHINES` order
    intermediate_machines: tuple[str, ...]
    product_burners: tuple[str, ...]  # the burner furnaces that can (only smelting recipes), for a request that names one
    intermediate_burners: tuple[str, ...]
    k_per_p: float  # K machines per P machine at equal crafting speed, no modules or productivity
    smelted: bool  # K's recipe is a smelting one: a furnace K picks it from its input (F13)
    shared_item: bool  # `far` is also a near item: the same item rides both belts (plan finding 8)
    raw_input: bool  # `far` is a raw item (`RAW_ITEMS`)
    smelted_from_raw: bool  # `smelted` and `raw_input`: an ore or stone answers it
    steel_from_plate: bool  # K is steel made from iron plate
    heavy_k: bool  # `k_per_p` is over `MAX_K_PER_P`: static-only

    @property
    def key(self) -> tuple[str, str]:
        return self.recipe, self.intermediate


@dataclass(frozen=True)
class ExcludedPair:
    """A candidate the literal rule admits but the scope drops, with why (`reasons`: the codes of both its recipes)."""
    recipe: str
    intermediate: str
    intermediate_recipe: str
    reasons: tuple[str, ...]


# --- machines -----------------------------------------------------------------------------------------------
def capable(machine: str, recipe: str) -> bool:
    """Whether `machine` can craft `recipe` by prototype data: its crafting categories hold the recipe's category (a furnace
    also has one input slot). Same signature as piece A's `machines.capable`."""
    proto = entities.raw.get(machine) if isinstance(machine, str) else None
    if proto is None or "crafting_categories" not in proto:
        raise SpecError(f"unknown crafting machine {machine!r}")
    r = recipes.raw.get(recipe) if isinstance(recipe, str) else None
    if r is None:
        raise SpecError(f"unknown recipe {recipe!r}")
    if r.get("category", "crafting") not in proto["crafting_categories"]:
        return False
    if proto["type"] == "furnace":
        return (len(_ingredients(r)) <= proto.get("source_inventory_size", 1)
                and len(_results(r)) <= proto.get("result_inventory_size", 1))
    return True


def _machines(machines: tuple[str, ...], recipe: str) -> tuple[str, ...]:
    return tuple(m for m in machines if capable(m, recipe))


# --- recipe rules -------------------------------------------------------------------------------------------
def _nauvis() -> dict[str, float]:
    return {**_SURFACE_DEFAULTS, **planets.raw["nauvis"].get("surface_properties", {})}


def _spoils(item: str) -> bool:
    proto = items.raw.get(item) or {}
    return bool(proto.get("spoil_ticks") or proto.get("spoil_result"))


def _ingredients(r: dict) -> list[dict]:
    return r.get("ingredients") or []  # the parameter recipes have none


def _results(r: dict) -> list[dict]:
    return r.get("results") or []


def _item_only(r: dict) -> bool:
    return all(x.get("type", "item") == "item" for x in (*_ingredients(r), *_results(r)))


def _plausible(name: str) -> bool:
    """The literal rule's recipe test: visible, items in and out, and some electric machine crafts it."""
    r = recipes.raw[name]
    return (not r.get("hidden") and bool(_ingredients(r)) and bool(_results(r)) and _item_only(r)
            and any(capable(m, name) for m in ELECTRIC_MACHINES))


def _unmet_surface(r: dict) -> list[str]:
    nauvis = _nauvis()
    out = []
    for c in r.get("surface_conditions") or []:
        value = nauvis.get(c["property"], _SURFACE_DEFAULTS.get(c["property"], 0))
        low, high = c.get("min", -math.inf), c.get("max", math.inf)
        if not low <= value <= high:
            want = f"{low:g}" if low == high else f"{low:g}..{high:g}"
            out.append(f"{c['property']} {want} (Nauvis has {value:g})")
    return out


def _problems(name: str) -> list[tuple[str, str]]:
    """Why recipe `name` can't be a product or an intermediate: (reason code, sentence) for each rule it breaks."""
    r = recipes.raw[name]
    out = []
    if r.get("hidden"):
        out.append((HIDDEN, f"recipe {name!r} is hidden (the game doesn't offer it)"))
    fluids = sorted({x["name"] for x in (*_ingredients(r), *_results(r)) if x.get("type", "item") == "fluid"})
    if fluids:
        out.append((FLUID, f"recipe {name!r} uses {', '.join(fluids)}: belts carry items only, so fluids are a later milestone"))
    results = _results(r)
    if len(results) != 1:
        out.append((SEVERAL, f"recipe {name!r} makes {len(results)} results; the array needs exactly one"))
    if any(x.get("probability", 1) != 1 or "amount" not in x or x.get("extra_count_fraction") for x in results):
        out.append((PROBABILISTIC, f"recipe {name!r} has a probabilistic result, and an array needs an exact rate"))
    spoiling = sorted({x["name"] for x in (*_ingredients(r), *results) if x.get("type", "item") == "item" and _spoils(x["name"])})
    if spoiling:
        out.append((SPOILAGE, f"recipe {name!r} involves {', '.join(spoiling)}, which spoils; spoilage isn't modelled"))
    unmet = _unmet_surface(r)
    if unmet:
        out.append((SURFACE, f"recipe {name!r} can't be crafted on Nauvis: it needs {'; '.join(unmet)}"))
    if not any(capable(m, name) for m in ELECTRIC_MACHINES):
        out.append((NO_MACHINE, f"no electric machine here ({', '.join(ELECTRIC_MACHINES)}) crafts category "
                                f"{r.get('category', 'crafting')!r}, which recipe {name!r} needs"))
    return out


def _time(r: dict) -> float:
    return r.get("energy_required", 0.5)


# --- the pairs ----------------------------------------------------------------------------------------------
@functools.cache
def _plausible_recipes() -> tuple[str, ...]:
    return tuple(n for n in sorted(recipes.raw) if _plausible(n))


@functools.cache
def _producers() -> dict[str, tuple[str, ...]]:
    """Item -> the visible item recipes with one ingredient that have it among their results (any shape)."""
    out: dict[str, list[str]] = defaultdict(list)
    for n in _plausible_recipes():
        if len(_ingredients(recipes.raw[n])) == 1:
            for res in _results(recipes.raw[n]):
                if n not in out[res["name"]]:
                    out[res["name"]].append(n)
    return {item: tuple(names) for item, names in out.items()}


def _candidates() -> list[tuple[str, str, str, tuple[str, ...]]]:
    """The literal rule: (product recipe, K item, K recipe, near items) over visible item recipes an electric machine can
    craft, where K's recipe has one ingredient and K among its results (any shape), and the product has 0 to 2 near items."""
    out = []
    for n in _plausible_recipes():
        names = [i["name"] for i in recipes.raw[n]["ingredients"]]
        for k in names:
            near = tuple(x for x in names if x != k)
            if len(near) <= MAX_NEAR:
                out += [(n, k, kr, near) for kr in _producers().get(k, ())]
    return out


def _make_pair(recipe: str, k: str, k_recipe: str, near: tuple[str, ...]) -> Pair:
    r, kr = recipes.raw[recipe], recipes.raw[k_recipe]
    need = next(i["amount"] for i in r["ingredients"] if i["name"] == k)
    far = kr["ingredients"][0]["name"]
    k_per_p = round(need / kr["results"][0]["amount"] * _time(kr) / _time(r), 4)
    smelted = kr.get("category") == "smelting"
    return Pair(
        product=r["results"][0]["name"], recipe=recipe, product_amount=r["results"][0]["amount"],
        intermediate=k, intermediate_amount=need, intermediate_recipe=k_recipe, far=far, near=near,
        product_category=r.get("category", "crafting"), intermediate_category=kr.get("category", "crafting"),
        product_machines=_machines(ELECTRIC_MACHINES, recipe), intermediate_machines=_machines(ELECTRIC_MACHINES, k_recipe),
        product_burners=_machines(BURNER_MACHINES, recipe), intermediate_burners=_machines(BURNER_MACHINES, k_recipe),
        k_per_p=k_per_p, smelted=smelted, shared_item=far in near, raw_input=far in RAW_ITEMS,
        smelted_from_raw=smelted and far in RAW_ITEMS, steel_from_plate=k_recipe == "steel-plate" and far == "iron-plate",
        heavy_k=k_per_p > MAX_K_PER_P,
    )


@functools.cache
def _scan() -> tuple[tuple[Pair, ...], tuple[ExcludedPair, ...]]:
    pairs, excluded = [], []
    for recipe, k, k_recipe, near in _candidates():
        problems = _problems(recipe) + _problems(k_recipe)
        if problems:
            codes = tuple(sorted({c for c, _ in problems}))
            excluded.append(ExcludedPair(recipe, k, k_recipe, codes))
        else:
            pairs.append(_make_pair(recipe, k, k_recipe, near))
    return tuple(sorted(pairs, key=lambda p: p.key)), tuple(sorted(excluded, key=lambda e: (e.recipe, e.intermediate)))


def eligible_pairs() -> tuple[Pair, ...]:
    """Every (product recipe, intermediate item) pair in scope, sorted by recipe then intermediate. Each is unique by
    `Pair.key`. Cached: after patching the prototype data (a test), call `clear_caches()`."""
    return _scan()[0]


def excluded_pairs() -> tuple[ExcludedPair, ...]:
    """The candidates the literal rule admits but the scope drops, each with its reason codes (surface, spoilage,
    probabilistic, several-results)."""
    return _scan()[1]


def clear_caches() -> None:
    """Forget what was read from the prototype data (for tests that patch it)."""
    for cached in (_scan, _plausible_recipes, _producers):
        cached.cache_clear()


def machine_combinations(*, burners: bool = False) -> frozenset[tuple[str, str]]:
    """The (P machine, K machine) combinations some pair can run: the plan's 25 for the electric machines. With
    `burners`, the stone and steel furnaces count as machines too."""
    out = set()
    for p in eligible_pairs():
        p_machines = p.product_machines + (p.product_burners if burners else ())
        k_machines = p.intermediate_machines + (p.intermediate_burners if burners else ())
        out |= {(pm, km) for pm in p_machines for km in k_machines}
    return frozenset(out)


# --- requests -----------------------------------------------------------------------------------------------
def _lines(problems: list[tuple[str, str]]) -> str:
    return "; ".join(text for _, text in problems)


def _explain(product: str, intermediate: str) -> list[tuple[str, str]]:
    """Every reason (code, sentence) `intermediate` can't be `product`'s in-block intermediate; empty if it can."""
    if not isinstance(product, str) or product not in recipes.raw:
        return [(UNKNOWN, f"unknown recipe {product!r}")]
    out = _problems(product)
    r = recipes.raw[product]
    names = [i["name"] for i in _ingredients(r) if i.get("type", "item") == "item"]
    if intermediate not in names:
        return out + [(NOT_INGREDIENT, f"{intermediate!r} isn't an ingredient item of {product!r} (it takes {', '.join(names) or 'no items'})")]
    near = [x for x in names if x != intermediate]
    if len(near) > MAX_NEAR:
        out.append((MANY_NEAR, f"{product!r} with {intermediate!r} in the block has {len(near)} other ingredients "
                               f"({', '.join(near)}); the near belt has two lanes, so 3+ near items are a later milestone"))
    makers = _producers().get(intermediate, ())
    if not makers:
        own = recipes.raw.get(intermediate)
        how = (f"it is made from {len(_ingredients(own))} items ({', '.join(i['name'] for i in _ingredients(own))})"
               if own and not own.get("hidden") and len(_ingredients(own)) != 1 else "no recipe makes it from a single item")
        out.append((NO_INTERMEDIATE, f"{intermediate!r} can't be the in-block intermediate: {how}, and the array's K plants "
                                     "take one item"))
    elif all(_problems(n) for n in makers):
        out += [(c, f"the intermediate's {t}") for c, t in _problems(makers[0])]
    return out


def check_in_scope(product: str, intermediate: str) -> Pair:
    """The pair for product recipe `product` with in-block intermediate item `intermediate`, or a `ScopeError` (a
    `SpecError`) saying every rule it breaks. The generator calls this on a request's `item` and `intermediate`."""
    for pair in eligible_pairs():
        if pair.key == (product, intermediate):
            return pair
    problems = _explain(product, intermediate)
    if not problems:  # can't happen: `_explain` is the scan's own rules, one pair at a time (a test pins it)
        raise ScopeError(f"{product!r} with intermediate {intermediate!r} isn't in the pair list", (UNKNOWN,))
    raise ScopeError(f"{product!r} with intermediate {intermediate!r} is out of the plant array's scope: {_lines(problems)}",
                     tuple(dict.fromkeys(c for c, _ in problems)))


def pairs_for(product: str) -> tuple[Pair, ...]:
    """Every in-scope intermediate for `product`, sorted by intermediate; a `ScopeError` if there are none."""
    found = tuple(p for p in eligible_pairs() if p.recipe == product)
    if found:
        return found
    if not isinstance(product, str) or product not in recipes.raw:
        raise ScopeError(f"unknown recipe {product!r}", (UNKNOWN,))
    problems = _problems(product)
    if not problems:
        for item in [i["name"] for i in _ingredients(recipes.raw[product])]:
            problems += [(c, f"{item}: {t}") for c, t in _explain(product, item)]
    codes = tuple(dict.fromkeys(c for c, _ in problems)) or (NO_INTERMEDIATE,)
    raise ScopeError(f"{product!r} has no intermediate the plant array can build: {_lines(problems) or 'it has no ingredients'}", codes)
