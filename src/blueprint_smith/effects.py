"""Effect-aware machine rates: quality, modules, beacons and research, matched to Factorio 2.0.77.

`machine_rates()` is the entry point. Beacons are passed in as data (the ones whose reach covers the machine);
this module does no geometry. With no modules, normal quality and no research it agrees exactly with `ratios`.
"""
import math
import struct
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from draftsman.data import entities, modules as module_data, qualities, recipes

from . import machines, ratios
from .errors import SpecError

FIELDS = ("speed", "productivity", "consumption", "pollution", "quality")
_GOOD_SIGN = {"speed": 1, "productivity": 1, "quality": 1, "consumption": -1, "pollution": -1}
# Lowest possible sum of each effect, in percent (prototype docs, `Effect`).
_FLOOR = {"speed": -80, "consumption": -80, "pollution": -80, "productivity": 0, "quality": 0}

# --- 2.0 rounding -------------------------------------------------------------------------------------------
# 2.0 keeps every effect as int16 hundredths ("EffectValue: precision is ignored beyond two decimals", prototype
# docs); staff say 2.1 drops this. The three steps below were fitted to LuaEntity.effects read on the 2.0.77
# headless server: 476 values from 119 electromagnetic plants (every beacon quality, 1-6 beacons, mixed module
# qualities), all matched, as did LuaItemPrototype.get_module_effects for every module and quality. Measured
# crafting and power agreed too. Everything here is in percent; set ROUND_2_0 = False for unrounded (2.1-style) maths.
ROUND_2_0 = True


def _f32(x: float) -> float:
    return struct.unpack("f", struct.pack("f", x))[0]


def _pct(value: float) -> float:
    """A prototype EffectValue in percent ("0.567 results in 0.56")."""
    if not ROUND_2_0:
        return value * 100
    return math.trunc(value * 100 + math.copysign(1e-6, value))


def _module_pct(base_pct: float, multiplier: float) -> float:
    """One module's effect at a quality: the bonus x quality multiplier, truncated to whole percent."""
    return math.trunc(base_pct * multiplier) if ROUND_2_0 else base_pct * multiplier


def _beacon_pct(modules_pct: float, effectivity: float) -> float:
    """What one beacon sends: its modules' summed percent x distribution effectivity, in float32, truncated."""
    return math.trunc(_f32(_f32(modules_pct) * _f32(effectivity))) if ROUND_2_0 else modules_pct * effectivity


def _received_pct(total: float) -> float:
    """What the machine gets: the sum over its beacons of sent x profile[N], rounded half up once."""
    return math.floor(total + 0.5) if ROUND_2_0 else total


# --- research -----------------------------------------------------------------------------------------------
# From data/base/prototypes/technology.lua and data/space-age/prototypes/technology.lua (2.0.77): draftsman 3.3.1
# has no technology data. Each entry is (bonus kind, recipe or None, amount per level). The productivity
# technologies are infinite; "all" researches every technology once, like LuaForce.research_all_technologies()
# (checked on the headless server: steel-plate +10%, belt stack +3, inserter stack +3, bulk capacity +11).
# Nothing boosts electronic-circuit or copper-cable.
_RECIPE, _BELT, _INSERTER, _BULK = "recipe", "belt", "inserter", "bulk"
TECHNOLOGIES: dict[str, tuple[tuple[str, str | None, float], ...]] = {
    "asteroid-productivity": tuple((_RECIPE, r, 0.1) for r in (
        "carbonic-asteroid-crushing", "oxide-asteroid-crushing", "metallic-asteroid-crushing",
        "advanced-carbonic-asteroid-crushing", "advanced-oxide-asteroid-crushing", "advanced-metallic-asteroid-crushing")),
    "processing-unit-productivity": ((_RECIPE, "processing-unit", 0.1),),
    "scrap-recycling-productivity": ((_RECIPE, "scrap-recycling", 0.1),),
    "steel-plate-productivity": ((_RECIPE, "steel-plate", 0.1), (_RECIPE, "casting-steel", 0.1)),
    "low-density-structure-productivity": ((_RECIPE, "low-density-structure", 0.1), (_RECIPE, "casting-low-density-structure", 0.1)),
    "plastic-bar-productivity": ((_RECIPE, "plastic-bar", 0.1), (_RECIPE, "bioplastic", 0.1)),
    "rocket-fuel-productivity": ((_RECIPE, "rocket-fuel", 0.1), (_RECIPE, "rocket-fuel-from-jelly", 0.1), (_RECIPE, "ammonia-rocket-fuel", 0.1)),
    "rocket-part-productivity": ((_RECIPE, "rocket-part", 0.1),),
    "stack-inserter": ((_BELT, None, 1),),
    "transport-belt-capacity-1": ((_BELT, None, 1),),
    "transport-belt-capacity-2": ((_BELT, None, 1), (_INSERTER, None, 1)),
    "inserter-capacity-bonus-2": ((_INSERTER, None, 1), (_BULK, None, 1)),
    "inserter-capacity-bonus-7": ((_INSERTER, None, 1), (_BULK, None, 2)),
    "bulk-inserter": ((_BULK, None, 1),),
    "inserter-capacity-bonus-1": ((_BULK, None, 1),),
    "inserter-capacity-bonus-3": ((_BULK, None, 1),),
    "inserter-capacity-bonus-4": ((_BULK, None, 1),),
    "inserter-capacity-bonus-5": ((_BULK, None, 2),),
    "inserter-capacity-bonus-6": ((_BULK, None, 2),),
}
INFINITE_TECHNOLOGIES = frozenset(t for t, fx in TECHNOLOGIES.items() if fx[0][0] == _RECIPE)


@dataclass(frozen=True)
class Research:
    recipe_productivity: Mapping[str, float] = field(default_factory=dict)  # recipe -> bonus (0.1 = +10%)
    belt_stack_size_bonus: int = 0  # a belt slot holds 1 + this
    inserter_stack_size_bonus: int = 0  # non-bulk inserters
    bulk_inserter_capacity_bonus: int = 0


def research_bonuses(research: str | Mapping[str, int] | Research = "none") -> Research:
    """`"none"`, `"all"` (every technology once), or explicit levels `{technology: level}` (finite ones take 0 or 1)."""
    if isinstance(research, Research):
        return research
    if research == "none":
        levels = {}
    elif research == "all":
        levels = dict.fromkeys(TECHNOLOGIES, 1)
    elif isinstance(research, Mapping):
        levels = dict(research)
    else:
        raise SpecError(f'research must be "none", "all" or {{technology: level}}, got {research!r}')
    recipe: dict[str, float] = {}
    totals = Counter()
    for tech, level in levels.items():
        if tech not in TECHNOLOGIES:
            raise SpecError(f"unknown or irrelevant technology {tech!r}; known: {', '.join(sorted(TECHNOLOGIES))}")
        if not isinstance(level, int) or level < 0 or (level > 1 and tech not in INFINITE_TECHNOLOGIES):
            raise SpecError(f"{tech} can't be at level {level!r}")
        for kind, target, amount in TECHNOLOGIES[tech]:
            if kind == _RECIPE:
                recipe[target] = recipe.get(target, 0) + amount * level
            else:
                totals[kind] += amount * level
    return Research({r: round(v, 10) for r, v in recipe.items() if v}, totals[_BELT], totals[_INSERTER], totals[_BULK])


# --- inputs -------------------------------------------------------------------------------------------------
_check_quality = machines.check_quality


def quality_level(quality: str) -> int:
    return qualities.raw[_check_quality(quality)].get("level", 0)


def quality_multiplier(quality: str) -> float:
    """QualityPrototype::default_multiplier: crafting speed and module bonuses (1 + 0.3 x level; legendary 2.5)."""
    q = qualities.raw[_check_quality(quality)]
    return q.get("default_multiplier", 1 + 0.3 * q.get("level", 0))


@dataclass(frozen=True)
class Module:
    name: str
    quality: str = "normal"

    def __post_init__(self):
        if self.name not in module_data.raw:
            raise SpecError(f"unknown module {self.name!r}")
        _check_quality(self.quality)


@dataclass(frozen=True)
class Beacon:
    """A beacon affecting the machine. `modules` accepts what `machine_rates(modules=...)` does."""
    modules: tuple = ()
    quality: str = "normal"
    name: str = "beacon"

    def __post_init__(self):
        if entities.raw.get(self.name, {}).get("type") != "beacon":
            raise SpecError(f"unknown beacon {self.name!r}")
        _check_quality(self.quality)
        object.__setattr__(self, "modules", tuple(_module(m) for m in self.modules))


def _module(m) -> Module:
    if isinstance(m, Module):
        return m
    if isinstance(m, str):
        return Module(m)
    if isinstance(m, Mapping):
        return Module(m.get("name"), m.get("quality", "normal"))
    if isinstance(m, tuple) and len(m) == 2:
        return Module(*m)
    raise SpecError(f"can't read a module from {m!r}")


def modules_of(entity) -> list[Module]:
    """The modules a draftsman entity requests (its `item_requests`), one `Module` per module item."""
    out = []
    for plan in getattr(entity, "item_requests", None) or ():
        name, quality = plan.id.name, plan.id.quality or "normal"
        if name in module_data.raw:
            slots = getattr(plan.items, "in_inventory", None) or ()
            out += [Module(name, quality)] * sum(p.count for p in slots)
    return out


def _beacon(b) -> Beacon:
    if isinstance(b, Beacon):
        return b
    if isinstance(b, Mapping):
        return Beacon(tuple(b.get("modules", ())), b.get("quality", "normal"), b.get("name", "beacon"))
    if hasattr(b, "item_requests") and hasattr(b, "name"):
        return Beacon(tuple(modules_of(b)), getattr(b, "quality", None) or "normal", b.name)
    raise SpecError(f"can't read a beacon from {b!r}")


# --- effects ------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Effects:
    """Effect sums as fractions (0.25 = +25%). `quality` is the raw value, before QualityPrototype::next_probability."""
    speed: float = 0.0
    productivity: float = 0.0
    consumption: float = 0.0
    pollution: float = 0.0
    quality: float = 0.0


def _as_effects(pct: Mapping[str, float]) -> Effects:
    return Effects(**{f: pct.get(f, 0) / 100 for f in FIELDS})


def _module_effect_pct(m: Module) -> dict[str, float]:
    mult = quality_multiplier(m.quality)
    out = {}
    for f, v in (module_data.raw[m.name].get("effect") or {}).items():
        out[f] = _module_pct(_pct(v), mult if v * _GOOD_SIGN[f] > 0 else 1)  # bonuses scale, penalties don't
    return out


def module_effects(module) -> Effects:
    """One module at its quality, like LuaItemPrototype::get_module_effects."""
    return _as_effects(_module_effect_pct(_module(module)))


_crafter = machines.prototype


def _effect_pct(proto: dict, modules: Iterable, beacons: Iterable) -> dict[str, float]:
    receiver = proto.get("effect_receiver") or {}
    total = Counter({f: _pct(v) for f, v in (receiver.get("base_effect") or {}).items()})
    modules, beacons = [_module(m) for m in modules], [_beacon(b) for b in beacons]
    if receiver.get("uses_module_effects", True):
        for m in modules:
            total.update(_module_effect_pct(m))
    if receiver.get("uses_beacon_effects", True) and beacons:
        same_type = Counter(b.name for b in beacons)
        sent = Counter()
        for b in beacons:
            bp = entities.raw[b.name]
            n = same_type[b.name] if bp.get("beacon_counter", "total") == "same_type" else len(beacons)
            profile = bp.get("profile") or [1]
            effectivity = bp.get("distribution_effectivity", 1) + bp.get("distribution_effectivity_bonus_per_quality_level", 0) * quality_level(b.quality)
            carried = Counter()
            for m in b.modules:
                carried.update(_module_effect_pct(m))
            for f, v in carried.items():
                sent[f] += _beacon_pct(v, effectivity) * profile[min(n, len(profile)) - 1]
        total.update({f: _received_pct(v) for f, v in sent.items()})
    return {f: max(total.get(f, 0), _FLOOR[f]) for f in FIELDS}


def machine_effects(machine: str, *, modules: Iterable = (), beacons: Iterable = ()) -> Effects:
    """The effects a machine shows (LuaEntity::effects): its base effect, modules and beacons, floored; no research.

    `beacons` are the beacons whose reach covers the machine, each a `Beacon`, a mapping
    `{"name", "quality", "modules"}` or a draftsman beacon entity. Their count picks the beacon profile entry.
    """
    return _as_effects(_effect_pct(_crafter(machine), modules, beacons))


# --- rates --------------------------------------------------------------------------------------------------
_watts = machines.watts


def _products(recipe: str) -> list[dict]:
    return [p for p in recipes.raw[recipe].get("results") or [] if p.get("type", "item") == "item"]


def _main_product(recipe: str, item: str | None) -> str:
    names = [p["name"] for p in _products(recipe)]
    if item is not None:
        if item not in names:
            raise SpecError(f"{recipe} doesn't make {item!r} (it makes {', '.join(names) or 'no items'})")
        return item
    if recipe in names:
        return recipe
    if len(set(names)) == 1:
        return names[0]
    raise SpecError(f"{recipe} makes {', '.join(names) or 'no items'}; say which item")


def _per_craft(recipe: str, productivity: float) -> dict[str, float]:
    out: dict[str, float] = {}
    for p in _products(recipe):
        amount = p["amount"] if "amount" in p else (p.get("amount_min", 0) + p.get("amount_max", 0)) / 2
        amount *= p.get("probability", 1)
        extra = max(0, amount - p.get("ignored_by_productivity", 0)) * productivity
        out[p["name"]] = out.get(p["name"], 0) + amount + extra
    return out


@dataclass(frozen=True)
class Demand:
    crafts_per_second: float
    ingredients: dict[str, float]  # item ingredients/s; fluids don't ride belts


def recipe_demand(recipe: str, items_per_second: float, *, productivity: float = 0.0, item: str | None = None) -> Demand:
    """Crafts/s and item ingredients/s to make `items_per_second` of `item` (default: the recipe's main product)."""
    info = ratios.recipe_info(recipe)
    crafts = items_per_second / _per_craft(recipe, productivity)[_main_product(recipe, item)]
    return Demand(crafts, {i["name"]: crafts * i.get("amount", 1) for i in info["ingredients"] if i.get("type", "item") == "item"})


@dataclass(frozen=True)
class MachineRates:
    machine: str
    quality: str
    recipe: str
    effects: Effects  # as the machine shows them (no research)
    productivity: float  # what's applied: effects + research, capped at the recipe's maximum (+300%)
    crafting_speed: float
    crafts_per_second: float
    products: dict[str, float]  # item products/s, productivity included
    ingredients: dict[str, float]  # item ingredients/s
    power: float  # electric watts while working: energy_usage x (1 + consumption, floored at -80%) + drain; 0 for a burner
    drain: float  # electric watts, always drawn
    # burners only: heat in watts the fuel supplies while working (what an electric machine's `power` would be), and
    # the fuel item's rate in items/s. Both are 0 / empty for an electric machine.
    fuel_power: float = 0.0
    fuel: dict[str, float] = field(default_factory=dict)

    def demand(self, items_per_second: float, item: str | None = None) -> Demand:
        return recipe_demand(self.recipe, items_per_second, productivity=self.productivity, item=item)

    def machines_for(self, items_per_second: float, item: str | None = None) -> int:
        """Machines needed for `items_per_second` of `item` (default: the main product), like `ratios.machines_for_rate`."""
        return max(1, math.ceil(items_per_second / self.products[_main_product(self.recipe, item)] - 1e-9))


def machine_rates(
    machine: str,
    recipe: str,
    *,
    quality: str = "normal",
    modules: Iterable = (),
    beacons: Iterable = (),
    research: str | Mapping[str, int] | Research = "none",
    fuel: str = "coal",
) -> MachineRates:
    """Rates for one `machine` of `quality` crafting `recipe` with `modules`, the `beacons` reaching it, and `research`.

    Modules are `Module`s, names (normal quality), `(name, quality)` pairs or `{"name", "quality"}` mappings.
    Beacons: see `machine_effects`. Validity (allowed effects, slot counts) is the checks' job, not this one's.
    A burner (stone or steel furnace) draws no electricity: its `power` is 0 and its fuel use is in `fuel_power` and
    `fuel` (items/s of `fuel`, which it must be able to burn). `fuel` is ignored for electric machines.
    """
    proto = _crafter(machine)
    info = ratios.recipe_info(recipe)
    if not machines.capable(machine, recipe):
        categories = proto.get("crafting_categories", [])
        raise SpecError(
            f"{machine} can't craft {recipe!r} (category {info['category']!r}; it crafts {', '.join(categories)})"
        )
    pct = _effect_pct(proto, modules, beacons)
    bonus = research_bonuses(research).recipe_productivity.get(recipe, 0)
    cap = recipes.raw[recipe].get("maximum_productivity", 3.0) * 100
    productivity = min(pct["productivity"] + _pct(bonus), cap) / 100

    speed_mult = (proto.get("crafting_speed_quality_multiplier") or {}).get(quality) or quality_multiplier(quality)
    crafting_speed = proto["crafting_speed"] * speed_mult * (1 + pct["speed"] / 100)
    crafts = crafting_speed / info["time"]

    usage = machines.energy_usage(machine, quality)
    source = proto.get("energy_source") or {}
    drain = 0.0
    if source.get("type") == "electric":
        drain = _watts(source["drain"]) if "drain" in source else usage / 30
    burner = source.get("type") == "burner"
    heat = machines.fuel_power(machine, quality, fuel, consumption=pct["consumption"] / 100) if burner else 0.0
    return MachineRates(
        machine=machine,
        quality=quality,
        recipe=recipe,
        effects=_as_effects(pct),
        productivity=productivity,
        crafting_speed=crafting_speed,
        crafts_per_second=crafts,
        products={name: crafts * n for name, n in _per_craft(recipe, productivity).items()},
        ingredients={i["name"]: crafts * i.get("amount", 1) for i in info["ingredients"] if i.get("type", "item") == "item"},
        power=0.0 if burner else usage * (1 + pct["consumption"] / 100) + drain,
        drain=drain,
        fuel_power=heat,
        fuel={fuel: heat / machines.fuel_energy(fuel)} if burner else {},
    )


def entity_rates(entity, *, beacons: Iterable = (), research: str | Mapping[str, int] | Research = "none",
                 item: str | None = None, fuel: str = "coal") -> MachineRates:
    """`machine_rates` for a draftsman crafting-machine entity: its name, quality, recipe and module requests.

    A furnace has no recipe in a blueprint (F13): it picks one from what it's fed, so name that `item` (iron ore for
    iron plate, iron plate for steel). A recipe the entity does carry wins. `fuel` is what a burner burns.
    """
    recipe = getattr(entity, "recipe", None)
    if not recipe and item is not None and entity.prototype.get("type") == "furnace":
        recipe = machines.furnace_recipe(item)
    if not recipe:
        raise SpecError(f"{entity.name} has no recipe set" + (" (a furnace needs `item`, what it's fed)" if entity.prototype.get("type") == "furnace" else ""))
    return machine_rates(entity.name, recipe, quality=getattr(entity, "quality", None) or "normal",
                         modules=modules_of(entity), beacons=beacons, research=research, fuel=fuel)


def beacon_power(beacon) -> float:
    """Watts one beacon draws: energy_usage x QualityPrototype::beacon_power_usage_multiplier (legendary 1/6)."""
    b = _beacon(beacon)
    return _watts(entities.raw[b.name]["energy_usage"]) * qualities.raw[b.quality].get("beacon_power_usage_multiplier", 1)


# --- the standard fit ---------------------------------------------------------------------------------------
PRODUCTIVITY_MODULE, SPEED_MODULE = "productivity-module-3", "speed-module-3"


def machine_modules(machine: str, recipe: str, quality: str = "normal") -> tuple[Module, ...]:
    """The standard fit for `machine` crafting `recipe`, one module per slot, all at `quality`: productivity-3
    where the recipe takes productivity, speed-3 where it refuses (F25: a refused productivity module is ejected). A
    machine with no slots (assembler 1, the burner furnaces) gets none."""
    info = machines.info(machine)
    if not machines.capable(machine, recipe):
        raise SpecError(f"{machine} can't craft {recipe!r}")
    allowed = _crafter(machine).get("allowed_effects", ())
    r = recipes.raw[recipe]
    if "productivity" in allowed and r.get("allow_productivity", False):
        module = PRODUCTIVITY_MODULE
    elif "speed" in allowed and r.get("allow_speed", True):
        module = SPEED_MODULE
    else:
        return ()
    return (Module(module, _check_quality(quality)),) * info.module_slots


def standard_beacon(quality: str = "normal") -> Beacon:
    """A beacon full of speed-3, all at `quality`."""
    return Beacon((Module(SPEED_MODULE, _check_quality(quality)),) * entities.raw["beacon"]["module_slots"], quality)


def standard_rates(machine: str, recipe: str, quality: str = "normal", beacons: int = 0, *,
                   research: str | Mapping[str, int] | Research = "all", fuel: str = "coal") -> MachineRates:
    """Rates for `machine` on `recipe` with the standard fit (`machine_modules`) under `beacons` standard beacons, at
    `quality`, everything researched unless `research` says otherwise. Beacons a machine doesn't take (F24) do nothing.
    This generalises `beaconed.plant`, which is this for the electromagnetic plant."""
    return machine_rates(machine, recipe, quality=quality, modules=machine_modules(machine, recipe, quality),
                         beacons=[standard_beacon(quality)] * beacons, research=research, fuel=fuel)


def throttle(k_rates: MachineRates, p_rates: MachineRates | Sequence[MachineRates], item: str, *, feeds: int = 2) -> float:
    """The share of full speed the product machines (P) can run at when one intermediate machine (K) hands `item` to
    all of them by direct insertion (plan finding 2): min(1, K's output of `item` / what the P's eat of it at full
    speed). A pair is 2 x P at full speed x this, so 2 furnaces eating what one makes run at 50%.

    `p_rates` is one P's rates, standing for `feeds` identical P's (default 2, a K between two); or the rates of each
    P the K feeds when they differ (different beacon counts) or only one is left (an odd row's last P): then `feeds`
    is ignored. `k_rates.products` counts productivity; `p_rates.ingredients` doesn't, so the P's own productivity
    makes no difference here."""
    ps = [p_rates] * feeds if isinstance(p_rates, MachineRates) else list(p_rates)
    if not ps:
        raise SpecError("a K that feeds no P has no throttle")
    if item not in k_rates.products:
        raise SpecError(f"{k_rates.machine} on {k_rates.recipe} doesn't make {item!r}")
    wants = sum(p.ingredients.get(item, 0.0) for p in ps)
    if not wants:
        raise SpecError(f"{ps[0].machine} on {ps[0].recipe} doesn't eat {item!r}")
    return min(1.0, k_rates.products[item] / wants)


# --- inserters ---------------------------------------------------------------------------------------------
# Items/s one legendary stack inserter moves with everything researched (hand 16, belt stack 4), measured on the
# headless 2.0.77 server (F28; tests/test_harness_primitives.py holds these to the harness). The plan's wiki
# figures had no belt-to-machine number for stacked belts. Onto a belt an inserter drops on the far lane only
# (F1), and a stacked turbo lane carries 120/s, so a second inserter on the same lane adds only the 40/s left.
LEGENDARY_STACK_INSERTER = {
    "belt_to_machine": 87.47,  # from a full stacked turbo belt
    # from a full stacked turbo belt with one item per lane (green | plastic into a red plant): the total of both
    # items, the same as from a one-item belt (F30)
    "mixed_belt_to_machine": 87.47,
    "machine_to_machine": 120.0,
    "machine_to_belt": 80.0,  # onto an empty stacked turbo lane
}
# Items/s one legendary long-handed inserter moves with everything researched (hand 1 + 3 = 4, one belt stack) from a
# full stacked turbo belt 2 tiles out into a machine, measured on the headless 2.0.77 server (F29). Inserters on the
# same machine edge add up.
LEGENDARY_LONG_INSERTER = {"belt_to_machine": 13.33}

# An inserter's hand holds at most the item's stack size, so the rates above are for items that stack to 16 or more (every
# item but the few that stack to 1, 5 or 10, mostly products: cars, armour, wagons, machines). Measured the same way on a
# 3x3 assembler 3 and a furnace-type machine, by the item's stack size (F31; tests/test_harness_m2c_primitives.py). The
# rate is not the hand times a fixed swing rate: a stack of 5 swings slower than a stack of 10 (the swing waits on the
# belt or the machine). No item stacks to 2-4 or 6-9, and rates only grow with the stack size, so a size between
# measured ones takes the next one down.
LEGENDARY_STACK_INSERTER_BY_STACK = {
    1: {"belt_to_machine": 7.5, "machine_to_machine": 7.5, "machine_to_belt": 7.5},
    5: {"belt_to_machine": 33.33, "machine_to_machine": 25.0, "machine_to_belt": 21.83},
    10: {"belt_to_machine": 60.0, "machine_to_machine": 75.0, "machine_to_belt": 53.33},
}
# the long-handed inserter's hand is 4, so only an item that stacks to 1-3 slows it, and none stacks to 2 or 3
LEGENDARY_LONG_INSERTER_BY_STACK = {1: {"belt_to_machine": 3.33}}
FULL_STACK = 16  # a stack inserter's hand with everything researched: an item stacking to this much moves at LEGENDARY_STACK_INSERTER


def _stack_size(stack_size: int) -> int:
    if isinstance(stack_size, bool) or not isinstance(stack_size, int) or stack_size < 1:
        raise SpecError(f"an item's stack size is a whole number from 1, got {stack_size!r}")
    return stack_size


def stack_inserter_rate(link: str, stack_size: int) -> float:
    """Items/s one legendary stack inserter moves on `link` ("belt_to_machine", "mixed_belt_to_machine",
    "machine_to_machine" or "machine_to_belt") for an item that stacks to `stack_size`: the measured rate for the
    largest measured size not above it, or `LEGENDARY_STACK_INSERTER` from 16 up. A mixed belt of items that stack to
    under 16 isn't measured (no recipe takes two such items from a belt): it moves what one item's belt does."""
    if link not in LEGENDARY_STACK_INSERTER:
        raise SpecError(f"unknown inserter link {link!r}; known: {', '.join(LEGENDARY_STACK_INSERTER)}")
    if _stack_size(stack_size) >= FULL_STACK:
        return LEGENDARY_STACK_INSERTER[link]
    measured = LEGENDARY_STACK_INSERTER_BY_STACK[max(s for s in LEGENDARY_STACK_INSERTER_BY_STACK if s <= stack_size)]
    return measured["belt_to_machine" if link == "mixed_belt_to_machine" else link]


def long_inserter_rate(stack_size: int) -> float:
    """Items/s one legendary long-handed inserter moves from a full belt 2 tiles out for an item that stacks to
    `stack_size`: its hand is 4, so only a stack of 1-3 slows it."""
    if _stack_size(stack_size) >= 4:
        return LEGENDARY_LONG_INSERTER["belt_to_machine"]
    return LEGENDARY_LONG_INSERTER_BY_STACK[1]["belt_to_machine"]
