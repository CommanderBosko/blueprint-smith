"""What each crafting machine is, from prototype data (M2c piece A, docs/m2c-plan.md): its size, module slots, whether
beacons reach it, whether it burns fuel, what it can craft, and how much fuel a burner uses.

`info(name)` is the entry point. Nothing here knows about effects, modules or beacons: `effects` builds on this,
so this module must not import it.
"""
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import cache

from draftsman.data import entities, items, qualities, recipes
from draftsman.entity import new_entity

from .errors import SpecError

# The machines M2c builds arrays from. Electric ones are tried by default; the burners only when a request names one.
ELECTRIC = ("assembling-machine-1", "assembling-machine-2", "assembling-machine-3", "electromagnetic-plant",
            "electric-furnace", "foundry")
BURNER = ("stone-furnace", "steel-furnace")
SUPPORTED = ELECTRIC + BURNER

_UNITS = {"": 1, "k": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}


def _energy(text, unit: str) -> float:
    m = re.fullmatch(rf"\s*([0-9.eE+-]+)\s*([kMGT]?){unit}\s*", str(text))
    if not m:
        raise SpecError(f"can't read {'power' if unit == 'W' else 'energy'} {text!r}")
    return float(m[1]) * _UNITS[m[2]]


def watts(power) -> float:
    """A prototype power string ("180kW") in watts."""
    return _energy(power, "W")


def joules(energy) -> float:
    """A prototype energy string ("4MJ") in joules."""
    return _energy(energy, "J")


def check_quality(quality: str) -> str:
    if quality not in qualities.raw:
        raise SpecError(f"unknown quality {quality!r}; known: {', '.join(q for q in qualities.raw if q != 'quality-unknown')}")
    return quality


def prototype(machine: str) -> dict:
    """The raw prototype of a crafting machine (assembler, furnace, plant...). SpecError for anything else."""
    proto = entities.raw.get(machine) if isinstance(machine, str) else None
    if proto is None or "crafting_speed" not in proto:
        raise SpecError(f"unknown crafting machine {machine!r}")
    return proto


@dataclass(frozen=True)
class MachineInfo:
    width: int  # tiles
    height: int
    module_slots: int  # 0 for assembler 1 and the burner furnaces
    takes_beacons: bool  # beacons reach it and their effects apply (F24: not assembler 1 or the burner furnaces)
    burner: bool  # burns fuel instead of drawing electricity
    categories: tuple[str, ...]  # recipe categories it can craft
    crafting_speed: float  # base, at normal quality
    base_productivity: float  # +0.5 for the electromagnetic plant and the foundry


@cache
def _info(machine: str) -> MachineInfo:
    proto = prototype(machine)
    shape = new_entity(machine)  # draftsman's own size: the collision box rounded up to whole tiles
    receiver = proto.get("effect_receiver") or {}
    slots = proto.get("module_slots") or 0
    return MachineInfo(
        width=shape.tile_width,
        height=shape.tile_height,
        module_slots=slots,
        takes_beacons=bool(slots) and receiver.get("uses_beacon_effects", True),
        burner=(proto.get("energy_source") or {}).get("type") == "burner",
        categories=tuple(proto.get("crafting_categories", ())),
        crafting_speed=proto["crafting_speed"],
        base_productivity=(receiver.get("base_effect") or {}).get("productivity", 0.0),
    )


def info(machine: str) -> MachineInfo:
    """`machine`'s facts from prototype data. SpecError for a name that isn't a crafting machine."""
    prototype(machine)  # SpecError before the cache sees a bad name
    return _info(machine)


# --- what a machine can craft ----------------------------------------------------------------------------------
def recipe_categories(recipe: str) -> frozenset[str]:
    r = recipes.raw.get(recipe) if isinstance(recipe, str) else None
    if r is None:
        raise SpecError(f"unknown recipe {recipe!r}")
    return frozenset([r.get("category", "crafting"), *r.get("additional_categories", ())])


def capable(machine: str, recipe: str) -> bool:
    """Whether `machine` has a crafting category `recipe` is in. This says nothing about fluids: use `fluid_free`
    where a machine can't be piped (the foundry's metallurgy recipes need molten metal)."""
    return bool(recipe_categories(recipe) & set(info(machine).categories))


def fluid_free(recipe: str) -> bool:
    """Whether `recipe` takes and makes items only, so belts and inserters can serve it."""
    recipe_categories(recipe)  # SpecError for an unknown name
    r = recipes.raw[recipe]
    return all(x.get("type", "item") == "item" for x in (*r.get("ingredients", ()), *r.get("results", ())))


@cache
def _smelting() -> dict[str, tuple[str, ...]]:
    """Input item -> the smelting recipes that take only it."""
    out = defaultdict(list)
    for name, r in recipes.raw.items():
        ingredients = r.get("ingredients") or []
        if "smelting" in recipe_categories(name) and len(ingredients) == 1 and ingredients[0].get("type", "item") == "item":
            out[ingredients[0]["name"]].append(name)
    return {item: tuple(names) for item, names in out.items()}


def furnace_recipe(item: str) -> str:
    """The recipe a furnace picks for `item` as its input (F13: furnaces have no recipe of their own; ore makes plates,
    iron plates make steel). SpecError when no smelting recipe takes it, or more than one does."""
    names = _smelting().get(item, ())
    if not names:
        raise SpecError(f"no furnace recipe takes {item!r}")
    if len(names) > 1:
        raise SpecError(f"{item!r} smelts into more than one recipe ({', '.join(names)}); a furnace picks by what it was fed first")
    return names[0]


# --- power and fuel ---------------------------------------------------------------------------------------------
def energy_usage(machine: str, quality: str = "normal") -> float:
    """Watts `machine` draws while working, before any consumption effect: its `energy_usage`, scaled by quality
    only for the few machines whose prototype says so (F22: not crafting machines in general). A burner's is the
    heat it burns."""
    proto = prototype(machine)
    check_quality(quality)
    usage = watts(proto["energy_usage"])
    if proto.get("quality_affects_energy_usage"):
        q = qualities.raw[quality]
        usage *= (proto.get("energy_usage_quality_multiplier") or {}).get(quality) or q.get("crafting_machine_energy_usage_multiplier", 1)
    return usage


def fuel_energy(fuel: str) -> float:
    """Joules one `fuel` item holds (coal 4 MJ). SpecError if it isn't a fuel."""
    item = items.raw.get(fuel) if isinstance(fuel, str) else None
    if item is None or not item.get("fuel_value"):
        raise SpecError(f"{fuel!r} isn't a fuel")
    return joules(item["fuel_value"])


def fuel_power(machine: str, quality: str = "normal", fuel: str = "coal", *, consumption: float = 0.0) -> float:
    """Heat in watts that `fuel` supplies a burner while it works: its energy use (x (1 + `consumption`)) over the
    burner's effectivity. SpecError for a machine that doesn't burn, or fuel it can't take."""
    source = prototype(machine).get("energy_source") or {}
    if source.get("type") != "burner":
        raise SpecError(f"{machine} isn't a burner")
    fuel_energy(fuel)
    if items.raw[fuel].get("fuel_category") not in source.get("fuel_categories", ()):
        raise SpecError(f"{machine} can't burn {fuel!r} (it takes {', '.join(source.get('fuel_categories', ()))} fuel)")
    return energy_usage(machine, quality) * (1 + consumption) / source.get("effectivity", 1)


def fuel_rate(machine: str, quality: str = "normal", fuel: str = "coal") -> float:
    """Items/s of `fuel` a burner machine of `quality` uses while crafting: 0.0225 coal for a stone or steel furnace
    (90 kW over coal's 4 MJ). Fuel quality isn't modelled, and a burner takes no effects."""
    return fuel_power(machine, quality, fuel) / fuel_energy(fuel)
