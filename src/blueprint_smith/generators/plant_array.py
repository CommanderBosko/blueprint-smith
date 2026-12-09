"""Plant array (M2b, docs/red-circuits-plan.md): a beaconed array of product plants (P), each handed an
intermediate by direct insertion from an intermediate plant (K) beside it, in two mirrored rows around one shared
beacon row. Generic over the recipe: the product's other ingredients (one or two "near" items) come in on one belt
per row, one item per lane, and the intermediate's single ingredient (the "far" item) on a belt one row further out,
reached by long-handed inserters. Red circuits are the first recipe: green | plastic near, copper far, cable between.
Layout approved by the user 2026-10-12.

The default red block, 42x21 before the pipeline's ends (input labels, P3; the output's lane balancer, P4: 45x21
with it). S splitter, u/n underground entrance/exit, i stack inserter, L long-handed inserter, | medium pole,
B beacon; belt arrows are their flow.

          x -8      -1 0         1         2         3
             87654321012345678901234567890123456789012 3
y -3         >S>>>>>>>>>>>>>>>>>>>>>>>>>>>.............   row A's far belt (copper), to its last L
y -2         .Sv...>>>>>>>>>>>>>>>>>>>>>>>>>>>.........   row A's near belt (green | plastic), to its last i
y -1         ..u..>^<|i..|LL..|i....i..|LL..|i....|....
y  0         >>>>S^.^PPPPiKKKKiPPPPPPPPiKKKKiPPPPBBB...   K hands cable to the P either side; the east beacon
y  1         ....Sv.^PPPP.KKKK.PPPPPPPP.KKKK.PPPPBBB...   gives the last P a 5th
y  2         .....u.^PPPP.KKKK.PPPPPPPP.KKKK.PPPPBBB...
y  3         >>>>>>S^PPPP.KKKK.PPPPPPPP.KKKK.PPPP......
y  4         ..n..nSv|..i|....|..iSv..i|....|...i.|....   1 output inserter a P; the lane reset S, v (T12)
y  5         ..v..u.u...>>>>>>>>>>S>>>>>>>>>>>>>>>>>>>v   output A: row A on its south lane (F1)
y  6         ..v..BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBv   the shared beacon row: 4 per plant (F24)
y  7         ..v..BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB>   the port at x=33: both outputs side-load it (T9)
y  8         ..v..BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB^
y  9         ..v..n.n...>>>>>>>>>>S>>>>>>>>>>>>>>>>>>>^   output B: row B on its north lane
y 10         ..v..>v<|..i|....|..iS^..i|....|...i.|....   row B's riser M, right under the band
y 11..17     row B: rows -3..4 mirrored about y=7, its near belt fed down x=-2 from M

The west front end (x -8..-1) splits each input belt between the rows. Copper (port at y=-3) splits at once: row
A's far belt runs on east, and row B's comes down x=-6, hopping under both near items' belts in one go. Green
(port at y=0) splits at x=-4 to run up and down x=-3; plastic (port at y=3) runs under green's hop and splits at
x=-2 to run up and down x=-1. Row A's near belt starts at a one-tile riser M at (-2, -1) that green side-loads
from the west and plastic from the east, so each item gets one lane (F3); M has nothing behind it. Row B's risers
hop under the beacon row's west beacon, which gives the first P its 4th, and meet at row B's M at (-2, 10) as
they surface; one belt runs down x=-2 to row B's near belt. The copper hop and row B's early merge are the user's,
from their in-game copy (2026-10-12).

Every inserter's blueprint `direction` is the side it picks up from (F7). Each output belt carries its row on the
lane next to the beacons. Halfway along, a lane reset (T12, the user's, 2026-10-12) moves that lane onto the other
one with a priority splitter and a side-load, so the row's last plants find an empty lane. At the east end both
outputs run past the band, turn in, and side-load the middle
belt at y=7 from opposite sides: one row a lane, no undergrounds (F3, T9; the user's, 2026-10-12). Medium poles sit
in the inserter rows over each hand-off gap and at both row ends. Sizing comes from the solver (effects.py), each
plant's beacons counted from the geometry (F24), and the measured legendary inserter rates (F28-F30).
"""
import functools
import itertools
import math
from dataclasses import dataclass

from draftsman.constants import Direction
from draftsman.data import entities, items, recipes
from draftsman.entity import new_entity

from .. import checks, effects, machines, ratios, scope
from ..errors import SpecError
from . import Port, Skeleton, Tuning, register
from .beaconed import BEACON, BELT, INSERTER, LANE, MARGIN, PLANT, SPEED, STACK, Link, count, modules

LONG, POLE = "long-handed-inserter", "medium-electric-pole"
SPLITTER, UNDERGROUND = "turbo-splitter", "turbo-underground-belt"
NORTH, EAST, SOUTH, WEST = Direction.NORTH, Direction.EAST, Direction.SOUTH, Direction.WEST
# the intermediate a request that doesn't name one gets, for the recipes with a long-standing default; every other
# product takes the first one the scope offers that this stage can build
INTERMEDIATES = {"advanced-circuit": "copper-cable", "electronic-circuit": "copper-cable"}
# the machines this stage builds arrays from, in the order a spec that names none prefers: they take modules and
# beacons, and craft by recipe. P and K must be the same size (mixed rows come with E6); furnaces, burners and the
# foundry come later
BUILT = (PLANT, "assembling-machine-3", "assembling-machine-2", "assembling-machine-1", "electric-furnace", "foundry",
         "stone-furnace", "steel-furnace")  # the burners last: a spec that names none never gets one
FUEL = "coal"  # a burner's default fuel (the spec key `fuel`)
# a plant's tags, for the generator's own checks: furnaces carry no recipe (F13), so what a machine is can't be read
# from its prototype. The pipeline drops them from the string (pipeline.GENERATOR_TAG)
ROLE, RECIPE_TAG = "bps_role", "bps_recipe"

# row A's input bands, which don't depend on the machines; what hangs under them does (see Geo)
FAR_Y, NEAR_Y, IN_Y, ROW_Y = -3, -2, -1, 0
BEACON_SIZE = 3
PORT_X = -8  # every input port's tile column: the front end's west edge
M_X = -2  # the one-tile riser where the near items meet; its start is at (M_X, IN_Y)
WEST_BEACON_X = -3  # the band's first beacon sits over the front end's risers
# a full lane's share of a plant's time it can spend blocked before the machine bar fails it (P2)
BLOCKED_MAX = 0.05


@functools.cache
def tiles(machine: str) -> tuple[int, int]:
    """A machine's footprint in tiles, (width, height), from its prototype's collision box."""
    (x1, y1), (x2, y2) = entities.raw[machine]["collision_box"]
    return math.ceil(x2 - x1 - 1e-6), math.ceil(y2 - y1 - 1e-6)


@dataclass(frozen=True)
class Geo:
    """The array's tile geometry for a pair of machines, P (product) and K (intermediate), top-aligned in row A with
    row B mirrored about `mirror_y`. The x spacing comes from the two widths (`row_layout`), and everything under
    the machines (the output row, its belt, the beacon band and the mirror) hangs off P's height. The default is the
    red block's, 4x4 plants all round, so the 4x4 constants are the ones the confirmed layouts were built with."""
    product: str = PLANT
    intermediate: str = PLANT

    @property
    def wp(self) -> int:
        return tiles(self.product)[0]

    @property
    def hp(self) -> int:
        return tiles(self.product)[1]

    @property
    def wk(self) -> int:
        return tiles(self.intermediate)[0]

    @property
    def hk(self) -> int:
        return tiles(self.intermediate)[1]

    @property
    def out_in_y(self) -> int:  # the output inserters' row, right under P
        return self.hp

    @property
    def out_y(self) -> int:  # row A's output belt
        return self.hp + 1

    @property
    def banded(self) -> bool:
        """Whether a beacon band is laid: only when P or K takes beacon effects (F24: assembler 1 and the burner
        furnaces don't). Without one the two rows share a single output belt (E3, drawing E)."""
        return machines.info(self.product).takes_beacons or machines.info(self.intermediate).takes_beacons

    @property
    def east_ok(self) -> bool:
        """Whether the east beacon (beside the row's last plant, always a P) can reach anything."""
        return machines.info(self.product).takes_beacons

    @property
    def fuel_mode(self) -> str | None:
        """How fuel reaches the burners: "near" when P burns (fuel is one more near item, and a burner K takes it from
        the near belt too), "far" when only K does (fuel takes the far belt's second lane, merged before its splitter), None
        when nothing burns. A burner P can't use far mode: its long-handed inserters would deliver the far item too."""
        if machines.info(self.product).burner:
            return "near"
        return "far" if machines.info(self.intermediate).burner else None

    @property
    def band_y(self) -> int:  # the beacon band's top row
        return self.hp + 2

    @property
    def mirror_y(self) -> int:
        return 2 * (self.hp + 3) if self.banded else 2 * (self.hp + 1)

    @property
    def out_b_y(self) -> int:  # row B's output belt
        return self.mirror_y - self.out_y

    @property
    def merge_y(self) -> int:  # the beacon row's middle, where both outputs side-load one belt (T9); band-less: the belt
        return (self.out_y + self.out_b_y) // 2

    @property
    def m_b_y(self) -> int:  # row B's riser, where its near items surface from under the band (band-less: its row)
        return self.mirror_y - (self.band_y - 1) + 1 if self.banded else self.mirror(IN_Y)

    def mirror(self, y: int, height: int = 1) -> int:
        """Row A's y -> row B's (for an entity, its bottom tile maps to its top)."""
        return self.mirror_y - (y + height - 1)

    @property
    def counts(self) -> tuple[tuple[str, int], ...]:
        """(spec key, most) for each link's inserters: near and output along a P's edge (a pole may take a tile),
        hand-offs down a gap, long-handed ones along a K's top edge."""
        edge = min(2, self.wp - 1)
        return (("near_inserters", edge), ("hand_inserters", min(2, self.hp, self.hk)), ("far_inserters", self.wk),
                ("output_inserters", edge))

    @property
    def most(self) -> tuple[int, ...]:
        return tuple(high for _, high in self.counts)


GEO = Geo()


@dataclass(frozen=True)
class Row:
    """One row's x layout: product plants (P), intermediate plants (K) and the hand-off gaps between them."""
    products: tuple[int, ...]  # each P's left column, west to east
    intermediates: tuple[int, ...]  # each K's left column
    gaps: tuple[tuple[int, int, int], ...]  # (column, K's left column, P's left column) for each hand-off
    end: int  # first column east of the row

    @property
    def feeds(self) -> dict[int, tuple[int, ...]]:
        """K's left column -> the P columns it hands to."""
        out: dict[int, list[int]] = {}
        for _, k, p in self.gaps:
            out.setdefault(k, []).append(p)
        return {k: tuple(ps) for k, ps in out.items()}


def row_layout(n: int, geo: Geo = GEO) -> Row:
    """n product plants in pairs around an intermediate plant (P > K < P), pairs touching; an odd last one is
    K > P, so a P always ends the row. One tile of gap on each side of a K is the hand-off."""
    wp, wk = geo.wp, geo.wk
    products, intermediates, gaps = [], [], []
    x = 0
    for i in range(0, n, 2):
        if i + 1 < n:
            products += [x, x + wp + wk + 2]
            intermediates.append(x + wp + 1)
            gaps += [(x + wp, x + wp + 1, x), (x + wp + wk + 1, x + wp + 1, x + wp + wk + 2)]
            x += 2 * wp + wk + 2
        else:
            intermediates.append(x)
            products.append(x + wk + 1)
            gaps.append((x + wk, x, x + wk + 1))
            x += wp + wk + 1
    return Row(tuple(products), tuple(intermediates), tuple(gaps), x)


def band(row: Row, geo: Geo = GEO) -> list[int]:
    """The shared beacon row's columns: every 3 tiles from over the front end until the last P has 4 (F24), less any
    that reach no machine taking beacon effects (the first plant of a short row may be a K that is shorter than P, and
    a P that takes none has nothing beside it to reach)."""
    if not geo.banded:
        return []
    last = max(row.products) + geo.wp - 1 + 3  # a beacon may start 2 tiles of gap past a machine's east edge
    taking = [(x, m) for xs, m in ((row.products, geo.product), (row.intermediates, geo.intermediate))
              if machines.info(m).takes_beacons for x in xs]
    return [bx for bx in range(WEST_BEACON_X, last + 1, BEACON_SIZE)
            if any(_reaches(bx, geo.band_y, x, ROW_Y, m) for x, m in taking)]


def _reaches(bx: int, by: int, px: int, py: int, machine: str) -> bool:
    """A beacon at (bx, by) reaches the machine at (px, py): its footprint grown by its supply distance overlaps the
    machine's collision box (F24)."""
    d = entities.raw[BEACON]["supply_area_distance"]
    (x1, y1), (x2, y2) = entities.raw[machine]["collision_box"]
    w, h = tiles(machine)
    cx, cy = w / 2, h / 2
    return (px + cx + x1 < bx + BEACON_SIZE + d and px + cx + x2 > bx - d
            and py + cy + y1 < by + BEACON_SIZE + d and py + cy + y2 > by - d)


def beacon_counts(row: Row, east_beacon: bool, geo: Geo = GEO) -> tuple[dict[int, int], dict[int, int]]:
    """Beacons reaching each P and each K of row A (row B mirrors it): {left column: count}."""
    beacons = [(x, geo.band_y) for x in band(row, geo)] + ([(row.end, ROW_Y)] if east_beacon and geo.east_ok else [])

    def n(px, machine):
        return sum(_reaches(bx, by, px, ROW_Y, machine) for bx, by in beacons)

    return {p: n(p, geo.product) for p in row.products}, {k: n(k, geo.intermediate) for k in row.intermediates}


def pole_columns(row: Row, geo: Geo = GEO) -> list[int]:
    """Medium poles in every inserter row: over the hand-off gaps, at the row's west edge (reaching the band's west
    beacon) and just past its east end (the east beacons, so not in a band-less block), plus evenly spaced ones
    wherever two of those would be further apart than a wire reaches (wide pairs, where the seam between two pairs
    has no gap)."""
    reach = int(entities.raw[POLE]["maximum_wire_distance"])
    columns = sorted({0, *(g for g, _, _ in row.gaps), *((row.end + 1,) if geo.banded else ())})
    out = [columns[0]]
    for c in columns[1:]:
        steps = -(-(c - out[-1]) // reach)  # ceil
        out += [out[-1] + (c - out[-1]) * i // steps for i in range(1, steps)]
        out.append(c)
    return out


def _powered(columns: list[int]) -> set[int]:
    reach = int(entities.raw[POLE]["supply_area_distance"])  # 3 tiles either side of the pole's own column (F10)
    return {x for c in columns for x in range(c - reach, c + reach + 1)}


def inserter_columns(left: int, poles: list[int], width: int = GEO.wp) -> list[int]:
    """A plant's edge tiles an inserter can use: powered, and not a pole's tile."""
    powered = _powered(poles)
    return [x for x in range(left, left + width) if x in powered and x not in poles]


def room_counts(row: Row, geo: Geo = GEO, near_belt: bool = True) -> tuple[int, ...]:
    """`geo.most`, held to what each plant's edge can really take in this row: a pole takes a tile, and in an odd row
    the lone K at the west end (or the one at its tail) sits partly out of a pole's reach, so it holds one fewer
    long-handed inserter than the K between two poles. With no near belt there are no near inserters, and a burner K
    that takes its fuel from the near belt gives one of its columns to that inserter."""
    poles = pole_columns(row, geo)
    near = min(len(inserter_columns(p, poles, geo.wp)) for p in row.products)
    far = min(len(inserter_columns(k, poles, geo.wk)) for k in row.intermediates) - k_takes_fuel_from_near(geo)
    most = list(geo.most)
    most[0], most[2], most[3] = min(most[0], near) if near_belt else 0, max(0, min(most[2], far)), min(most[3], near)
    if reset_after(row, geo):  # the lane reset needs room beside the output inserters (T12)
        most[3] = max((k for k in range(1, most[3] + 1) if output_plan(row, poles, k, geo)[1] is not None), default=0)
    return tuple(most)


def reset_after(row: Row, geo: Geo = GEO) -> int:
    """How many of a row's P (west to east) unload before its lane reset (T12): half, rounded down. 0 means none,
    and a band-less block has none: each row fills a lane of its own."""
    return len(row.products) // 2 if geo.banded else 0


def output_plan(row: Row, poles: list[int], n_out: int, geo: Geo = GEO) -> tuple[dict[int, list[int]], int | None]:
    """Each P's output inserter columns (its rightmost usable ones), and the column of the lane reset's splitter (T12):
    the first x between the last output inserter before the reset and the first one after it where x and x + 1 are
    free in the output inserter row (the splitter's other half and the side-load belt). With plants too narrow to leave
    two free columns that way (3-wide, two inserters), the plant before the reset takes its leftmost columns instead.
    The column is None for a row too short to reset, or with no room."""
    cols = {p: inserter_columns(p, poles, geo.wp) for p in row.products}
    out = {p: c[-n_out:] for p, c in cols.items()}
    h = reset_after(row, geo)
    if h == 0:
        return out, None
    ps = sorted(row.products)

    def room():
        lo, hi = max(out[ps[h - 1]]) + 1, min(out[ps[h]]) - 1
        return next((x for x in range(lo, hi) if x not in poles and x + 1 not in poles), None)

    rx = room()
    if rx is None:
        out[ps[h - 1]] = cols[ps[h - 1]][:n_out]
        rx = room()
    return out, rx


def reset_column(row: Row, poles: list[int], n_out: int, geo: Geo = GEO) -> int | None:
    return output_plan(row, poles, n_out, geo)[1]


def stack_size(item: str) -> int:
    return items.raw[item]["stack_size"]


@dataclass(frozen=True)
class Recipe:
    product: str  # the product recipe, and the item it makes
    intermediate: str  # the in-block intermediate item, handed over by direct insertion
    near: tuple[str, ...]  # the product's other ingredients, on the near belt (one per lane)
    far: str  # the intermediate's one ingredient, on the far belt
    intermediate_recipe: str  # the recipe that makes the intermediate (its item's name, unless a furnace picks it)

    @property
    def lane(self) -> float:
        """Items/s one lane of the output belt carries: a stacked turbo lane, or less for a product that stacks to
        fewer than the belt's stack."""
        return ratios.belt_lane_capacity(BELT) * min(STACK, stack_size(self.product))


def _recipe(pair: scope.Pair) -> Recipe:
    return Recipe(pair.product, pair.intermediate, pair.near, pair.far, pair.intermediate_recipe)


def near_items(recipe: Recipe, geo: Geo, fuel: str | None) -> tuple[str, ...]:
    """The items on the near belts, in order: the product's other ingredients, then a burner P's fuel."""
    return recipe.near + ((fuel,) if geo.fuel_mode == "near" and fuel else ())


def has_near(recipe: Recipe, geo: Geo) -> bool:
    return bool(recipe.near) or geo.fuel_mode == "near"


def k_takes_fuel_from_near(geo: Geo) -> bool:
    """A burner K beside a burner P takes its fuel from the near belt, with an ordinary inserter on its top edge."""
    return geo.fuel_mode == "near" and machines.info(geo.intermediate).burner


def _refusal(pair: scope.Pair, p: str, k: str) -> str | None:
    """Why the pair P over K can't be built with this recipe, from E3's approved refusals (docs/m2c-frontend-preview.md),
    or None."""
    ip, ik = machines.info(p), machines.info(k)
    if ip.burner and ik.takes_beacons:
        return f"{p} takes no beacons and burns fuel, so a block of it has no beacon band for {k}"
    if ip.burner and len(pair.near) == 2:
        return f"{p} takes its fuel from the near belt, which can't carry two near items as well"
    return None


def _geos(pair: scope.Pair, product_machine=None, intermediate_machine=None, why: list[str] | None = None) -> list[Geo]:
    """The machine pairs `pair` can be built with, in `BUILT`'s order, narrowed to the machines a request names: both
    craft their recipe, K is no taller than P (a taller K would run into the output rows; a shorter one is top-aligned
    and runs unbeaconed past one row, plan finding 11), and two near items need plants at least 3 tall."""
    out = []
    for p in BUILT:
        for k in BUILT:
            if product_machine not in (None, p) or intermediate_machine not in (None, k):
                continue
            if not (machines.capable(p, pair.recipe) and machines.capable(k, pair.intermediate_recipe)):
                continue
            ip, ik = machines.info(p), machines.info(k)
            if ik.height > ip.height:
                continue
            if refused := _refusal(pair, p, k):
                if why is not None:
                    why.append(refused)
                continue
            if len(pair.near) == 2 and ip.height < 3:  # the front end for two near items needs plants 3 tall or more
                continue
            out.append(Geo(p, k))
    return out


def _pairs(item, intermediate=None) -> list[scope.Pair]:
    """The pairs of `item` the scope offers (the intermediate named, if any), the default intermediate first, then
    the ones an assembler makes, then the smelted ones.
    SpecError for an item it doesn't cover; whether a machine pair builds one is `_geos`'s to say."""
    found = scope.pairs_for(item)
    if intermediate is not None:
        found = tuple(p for p in found if p.intermediate == intermediate)
        if not found:
            raise scope.ScopeError(f"{intermediate!r} isn't an intermediate a plant array can make {item!r} from", ())
    default = INTERMEDIATES.get(item)
    # the default is the long-standing one, else one an assembler makes: a bare spec keeps meaning what it meant before
    # furnaces could be built, and a smelted intermediate is asked for by name (the optimiser tries every pair)
    return sorted(found, key=lambda p: (p.intermediate != default,
                                        "smelting" in machines.recipe_categories(p.intermediate_recipe)))


def _choose(item, intermediate=None, product_machine=None, intermediate_machine=None) -> tuple[scope.Pair, Geo]:
    """The pair and machines a spec builds: the first buildable pair with a machine pair, and that pair's first."""
    tried, why = [], []
    for pair in _pairs(item, intermediate):
        geos = _geos(pair, product_machine, intermediate_machine, why)
        if geos:
            return pair, geos[0]
        tried.append(pair.intermediate)
    named = ", ".join(f"{k}={v!r}" for k, v in (("product_machine", product_machine),
                                                 ("intermediate_machine", intermediate_machine)) if v)
    raise SpecError(f"no machines in {', '.join(BUILT)} build {item!r} from {', '.join(tried)}"
                    + (f" with {named}" if named else "") + " (P and K must be able to craft, and K no taller than P)"
                    + ("; refused: " + "; ".join(dict.fromkeys(why)) if why else ""))


def recipe_for(item, intermediate=None) -> Recipe:
    return _recipe(_choose(item, intermediate)[0])


def _rates(machine: str, recipe: str, quality: str, beacons: int) -> effects.MachineRates:
    return effects.standard_rates(machine, recipe, quality, beacons)


@dataclass(frozen=True)
class Sizing:
    products: dict[int, effects.MachineRates]  # each P of a row (by left column) at its beacon count
    intermediates: dict[int, effects.MachineRates]  # each K
    capacity: float  # products/s one row's plants can make, before its lane caps it
    row: float  # products/s one row can deliver: the least of its plants, links and its output lane
    links: tuple[Link, ...]  # the tightest instance of each link, per row
    bound: float  # the most products/s the block can deliver (both rows), with no safety margin
    lane: float  # items/s one lane of the output belt carries


def sizing(rate: float, quality: str, recipe: Recipe, row: Row, east_beacon: bool, n_near: int, n_hand: int,
           n_far: int, n_out: int, geo: Geo = GEO) -> Sizing:
    """The block's link math at `rate` products/s, shared by the notes and `variants` so they can't drift. Each row
    carries half the rate. A P's near link carries n_near x 87.47/s of both near items (F30) and its hand-off from K
    n_hand x 120/s (F28); a K's far link carries n_far x 13.33/s (F29) and scales the P's it feeds by that and its
    own capacity. An item that stacks to under 16 slows its inserters (F31, `effects.stack_inserter_rate`). Output
    inserters drop only into free slots (F1, T7): a P's n_out inserters carry n_out x 80/s (F28) times the share of
    its lane still free when the lane reaches it. The lane reset (T12) empties the far lane after the first
    `reset_after` P, so the last P before it and the last P of the row need the most. The row delivers its plants in
    lane order, west to east, up to the 120/s lane its whole output belt side-loads (T9)."""
    near_in = (effects.stack_inserter_rate("mixed_belt_to_machine", min(stack_size(i) for i in recipe.near))
               if recipe.near else 0.0)
    hand = effects.stack_inserter_rate("machine_to_machine", stack_size(recipe.intermediate))
    far_in = effects.long_inserter_rate(stack_size(recipe.far))
    belt_out = effects.stack_inserter_rate("machine_to_belt", stack_size(recipe.product))
    lane = recipe.lane
    p_beacons, k_beacons = beacon_counts(row, east_beacon, geo)
    products = {p: _rates(geo.product, recipe.product, quality, n) for p, n in p_beacons.items()}
    middles = {k: _rates(geo.intermediate, recipe.intermediate_recipe, quality, n) for k, n in k_beacons.items()}
    made = {p: m.products[recipe.product] for p, m in products.items()}

    def need(p, out):  # the P at `p`'s ingredients/s for `out` products/s
        return products[p].demand(out).ingredients

    capped = {}
    for p in row.products:
        ins = need(p, made[p])
        near = sum(ins[i] for i in recipe.near)
        capped[p] = min(made[p], made[p] * n_hand * hand / ins[recipe.intermediate],
                        made[p] * n_near * near_in / near if near else made[p])
    for k, ps in row.feeds.items():
        wants = sum(need(p, capped[p])[recipe.intermediate] for p in ps)
        far = middles[k].demand(wants).ingredients[recipe.far] if wants else 0.0
        scale = min(1.0, middles[k].products[recipe.intermediate] / wants if wants else 1.0,
                    n_far * far_in / far if far else 1.0)
        for p in ps:
            capped[p] *= scale

    def room(upstream):  # products/s a P's output inserters can drop onto a lane already carrying `upstream`
        return n_out * belt_out * max(0.0, 1 - upstream / lane)

    order = sorted(row.products)
    segment = {p: int(i >= reset_after(row, geo) > 0) for i, p in enumerate(order)}  # 0 before the lane reset, 1 after
    delivered = far = 0.0  # the row's total, and what's on the far lane the inserters drop onto
    for i, p in enumerate(order):
        if i and segment[p] != segment[order[i - 1]]:
            far = 0.0  # the reset moved it all to the near lane
        took = min(capped[p], room(far), lane - delivered)
        delivered, far = delivered + took, far + took
    capacity = sum(made.values())

    half = rate / 2
    share = {p: half * made[p] / capacity for p in row.products}  # a P's part of its row's demand
    # on the far lane upstream of p, since the lane reset
    before = {p: sum(share[q] for q in row.products if q < p and segment[q] == segment[p]) for p in row.products}
    tight_out = min(row.products, key=lambda p: room(before[p]) / share[p])
    tight_p = max(row.products, key=lambda p: made[p])  # every P has the same inserters: the busiest is tightest
    ins = need(tight_p, share[tight_p])

    def far_need(k):
        return middles[k].demand(sum(need(p, share[p])[recipe.intermediate] for p in row.feeds[k])).ingredients[recipe.far]

    k = max(row.feeds, key=far_need)
    links = (
        Link(f"near belt -> {recipe.product} plant", n_near, n_near * near_in, MARGIN, sum(ins[i] for i in recipe.near)),
        Link(f"{recipe.intermediate} plant -> {recipe.product} plant", n_hand, n_hand * hand, MARGIN,
             ins[recipe.intermediate]),
        Link(f"far belt -> {recipe.intermediate} plant", n_far, n_far * far_in, MARGIN, far_need(k)),
        Link(f"{recipe.product} plant -> output lane (free slots on the filling lane)", n_out, room(before[tight_out]),
             MARGIN, share[tight_out]),
        Link("one row's plants -> its output lane", len(row.products), lane, 1.0, half),
    )
    return Sizing(products, middles, capacity, delivered, links, 2 * delivered, lane)


def _rate_ok(rate, lane: float = LANE) -> bool:
    return not isinstance(rate, bool) and isinstance(rate, (int, float)) and 0 < rate <= 2 * lane


def blocks(rate: float, s: Sizing) -> bool:
    """Whether a row's plants would sit blocked on output past the machine bar: they can make more than a full lane
    takes, and the rate asks for a full lane."""
    return rate / 2 >= MARGIN * s.lane and s.capacity * (1 - BLOCKED_MAX) > s.lane


def _layouts(rate: float, quality: str, recipe: Recipe, geo: Geo = GEO):
    """(plants per row, east beacon) for every layout whose plants alone could pass, smallest first."""
    for n in range(1, 9):
        row = row_layout(n, geo)
        for east in (False, True) if geo.east_ok else (False,):
            s = sizing(rate, quality, recipe, row, east, *room_counts(row, geo, has_near(recipe, geo)), geo=geo)  # as many as fit: the plants decide
            if s.bound >= MARGIN * rate - 1e-9 and not blocks(rate, s):
                yield n, east


COUNT_KEYS = tuple(key for key, _ in GEO.counts)  # the inserter-count spec keys, in link order


def _spec(request: dict, pair: scope.Pair, geo: Geo, n: int, east: bool, counts: tuple[int, ...]) -> dict:
    """A complete spec for `request`: only what differs from the defaults a spec gets without it (the intermediate
    and machines), so the red and green specs are the ones they always were."""
    spec = {"type": "plant_array", "item": request["item"], "rate": request["rate"], "plants_per_row": n,
            "east_beacon": east, **{k: c for k, c in zip(COUNT_KEYS, counts) if c}}  # no near items: no near inserters
    if "quality" in request:
        spec["quality"] = request["quality"]
    default_pair, default_geo = _choose(request["item"])
    if pair.intermediate != default_pair.intermediate:
        spec["intermediate"] = pair.intermediate
        default_geo = _choose(request["item"], pair.intermediate)[1]
    if geo != default_geo:
        spec["product_machine"], spec["intermediate_machine"] = geo.product, geo.intermediate
    if "fuel" in request and geo.fuel_mode:
        spec["fuel"] = request["fuel"]
    return spec


def skeletons(request: dict) -> list[Skeleton]:
    """The layouts the optimiser may try for `request` ({"item", "rate"}, optionally "quality" and the overrides
    "intermediate", "product_machine" and "intermediate_machine"): for every buildable intermediate and machine pair,
    each plants-per-row count and east beacon whose plants make 98% of the rate without blocking on a full lane (the
    two smallest counts that do), with as many inserters as fit and the solver's bound. Nothing for an item this type
    can't make or a rate outside (0, two lanes]; an unknown quality raises SpecError."""
    item, rate = request.get("item"), request.get("rate")
    if request.get("type") not in (None, "plant_array") or not isinstance(item, str):
        return []
    quality = request.get("quality", "legendary")
    effects.quality_level(quality)  # raises SpecError for an unknown quality
    try:
        pairs = _pairs(item, request.get("intermediate"))
    except SpecError:
        return []
    out = []
    for pair in pairs:
        recipe = _recipe(pair)
        if not _rate_ok(rate, recipe.lane):
            continue
        for geo in _geos(pair, request.get("product_machine"), request.get("intermediate_machine")):
            layouts = list(_layouts(rate, quality, recipe, geo))
            smallest = sorted({n for n, _ in layouts})[:2]
            for n, east in layouts:
                if n in smallest:
                    row = row_layout(n, geo)
                    most = room_counts(row, geo, has_near(recipe, geo))
                    bound = sizing(rate, quality, recipe, row, east, *most, geo=geo).bound
                    out.append(Skeleton(_spec(request, pair, geo, n, east, most), bound))
    return out


def expand(skeleton: Skeleton) -> list[Tuning]:
    """Every inserter-count tuple of `skeleton` whose `sizing` bound still makes 98% of its rate."""
    spec = skeleton.spec
    p = _parse(spec)
    out = []
    most = room_counts(p.row, p.geo, has_near(p.recipe, p.geo))
    for counts in itertools.product(*(range(1, high + 1) if high else (0,) for high in most)):
        if sizing(p.rate, p.quality, p.recipe, p.row, p.east, *counts, geo=p.geo).bound >= MARGIN * p.rate - 1e-9:
            out.append(Tuning({**spec, **{k: c for k, c in zip(COUNT_KEYS, counts) if c}}, counts))
    return out


def variants(request: dict) -> list[dict]:
    """The complete specs for `request` with the default intermediate and machines (the red and green blocks'): every
    inserter count per link whose `sizing` bound still makes 98%, for the two smallest plant counts that pass.
    The optimiser searches `skeletons` and `expand` instead, which also try other machines."""
    overrides = {"intermediate", "product_machine", "intermediate_machine"}
    return [t.spec for s in skeletons(request) if not overrides & s.spec.keys() for t in expand(s)]


@dataclass(frozen=True)
class Parsed:
    pair: scope.Pair
    recipe: Recipe
    geo: Geo
    rate: float
    quality: str
    n: int
    east: bool
    row: Row
    fuel: str | None = None  # what the burners burn: None when nothing does


def _fuel(spec: dict, geo: Geo, quality: str) -> str | None:
    """The fuel a spec's burners burn (coal unless the spec says), or None when neither machine burns; SpecError for a
    fuel a burner can't take, or fuel asked for where nothing burns."""
    burners = [m for m in (geo.product, geo.intermediate) if machines.info(m).burner]
    if not burners:
        if "fuel" in spec:
            raise SpecError(f"'fuel' is for burner machines, and neither {geo.product} nor {geo.intermediate} burns fuel")
        return None
    fuel = spec.get("fuel", FUEL)
    for m in burners:
        machines.fuel_power(m, quality, fuel)  # SpecError: not a fuel, or this machine can't burn it
    return fuel


def _parse(spec: dict) -> Parsed:
    """What a spec asks for, with the defaults filled in; SpecError for anything it can't build."""
    pair, geo = _choose(spec.get("item", "advanced-circuit"), spec.get("intermediate"), spec.get("product_machine"),
                        spec.get("intermediate_machine"))
    recipe = _recipe(pair)
    rate = spec.get("rate", 2 * recipe.lane)
    if not _rate_ok(rate, recipe.lane):
        raise SpecError(f"'rate' must be a number of {recipe.product}/s above 0 and at most {2 * recipe.lane:g} (a "
                        f"stacked {BELT}), got {rate!r}")
    quality = spec.get("quality", "legendary")
    effects.quality_level(quality)  # raises SpecError for an unknown quality
    smallest = next(_layouts(rate, quality, recipe, geo), (1, geo.east_ok))  # nothing passes: the smallest, with WARNINGs
    n = count(spec, "plants_per_row", smallest[0], 1, 8)
    east = spec.get("east_beacon", smallest[1] if n == smallest[0] else geo.east_ok)
    if not isinstance(east, bool):
        raise SpecError(f"'east_beacon' must be true or false, got {east!r}")
    if east and not geo.east_ok:
        raise SpecError(f"'east_beacon' needs a product plant that takes beacons, and {geo.product} doesn't")
    return Parsed(pair, recipe, geo, rate, quality, n, east, row_layout(n, geo), _fuel(spec, geo, quality))


# -- check_flow ----------------------------------------------------------------------------------------------------

FLOWS = {("near belt", "product plant"), ("far belt", "intermediate plant"),
         ("intermediate plant", "product plant"), ("product plant", "output belt")}
FUEL_FLOW = ("near belt", "intermediate plant")  # allowed only where a burner K takes its fuel from the near belt


def _belt_role(x: int, y: int, g: Geo) -> str | None:
    if y in (FAR_Y, g.mirror(FAR_Y)) and x > PORT_X + 1:
        return "far belt"
    if y in (NEAR_Y, g.mirror(NEAR_Y)) and x >= M_X:
        return "near belt"
    if y in (g.out_y, g.out_b_y) and x >= 0:
        return "output belt"
    return None


def _tag(e, key):
    return (e.tags or {}).get(key)


def _roles(bp) -> tuple[str | None, str | None]:
    """(product recipe, intermediate recipe), from the plants' role tags: a furnace carries no recipe, so what a
    plant is can't be read from its prototype (F13). None for a role with no plant, or with plants of two recipes."""
    got: dict[str, set] = {}
    for e in bp.entities:
        if _tag(e, ROLE):
            got.setdefault(_tag(e, ROLE), set()).add(_tag(e, RECIPE_TAG))

    def one(role):
        return next(iter(got[role])) if len(got.get(role, ())) == 1 else None

    return one("product"), one("intermediate")


def _geo(bp) -> Geo:
    """The machine pair a built block uses, read from its tagged plants."""
    names = {_tag(e, ROLE): e.name for e in bp.entities if _tag(e, ROLE)}
    return Geo(names.get("product", PLANT), names.get("intermediate", PLANT))


def _near_count(product: str, middle: str) -> int:
    """How many of the product recipe's ingredients the intermediate recipe doesn't make: the near items."""
    made = {r["name"] for r in recipes.raw[middle]["results"]}
    return sum(1 for i in recipes.raw[product]["ingredients"] if i["name"] not in made)


def _role(bp, pos, g: Geo, inserter) -> str | None:
    for e in checks.entities_at(bp, inserter, pos):
        kind = e.prototype.get("type")
        if _tag(e, ROLE):
            return f"{_tag(e, ROLE)} plant"
        if kind == "assembling-machine":
            return f"a {e.recipe} plant"
        if kind == "transport-belt":
            return _belt_role(math.floor(e.position.x), math.floor(e.position.y), g) or "a front-end belt"
    return None


def _where(e) -> str:
    return f"{e.name} at {tuple(e.global_position)}"


STEP = {NORTH: (0, -1), EAST: (1, 0), SOUTH: (0, 1), WEST: (-1, 0)}


def _front_end_problems(bp, g: Geo, near: int) -> list[str]:
    """Follow every input belt from the west edge, through belts, undergrounds and splitters, the way items would
    flow (E3's drawings): the far input must reach both rows' far belts and each near input both rows' near belts,
    the first entering each row's riser M from the west and the second from the east (F3, T8: a lane each), and no
    branch may dead-end, run into a belt facing it, side-load an underground entrance (that fills one lane only) or
    leave an underground without an exit in reach."""
    cells: dict[tuple[int, int], tuple] = {}
    for e in bp.entities:
        kind, at = e.prototype.get("type"), (e.tile_position.x, e.tile_position.y)
        if kind == "transport-belt":
            cells[at] = ("belt", e.direction, None)
        elif kind == "underground-belt":
            cells[at] = ("ug", e.direction, e.io_type)
        elif kind == "splitter" and e.direction == EAST:
            cells[at] = cells[(at[0], at[1] + 1)] = ("spl", EAST, at)
    reach = entities.raw[UNDERGROUND]["max_distance"]

    def step(at, d, k=1):
        return at[0] + STEP[d][0] * k, at[1] + STEP[d][1] * k

    def next_tiles(at):
        kind, d, extra = cells[at]
        if kind == "belt" or (kind == "ug" and extra == "output"):
            return [step(at, d)]
        if kind == "ug":
            for k in range(2, reach + 2):
                far = cells.get(step(at, d, k))
                if far and far[0] == "ug" and far[1] == d and far[2] == "output":
                    return [step(at, d, k)]
            return []
        return [(extra[0] + 1, extra[1]), (extra[0] + 1, extra[1] + 1)]  # a splitter's two outputs

    def accepts(src, at):
        kind, d, extra = cells[at]
        if kind == "belt":
            return step(at, d) != src  # anything but a belt facing straight back
        if kind == "ug":
            return extra == "input" and step(at, d, -1) == src  # fed from behind, never from the side
        return src == (at[0] - 1, at[1])

    def trace(start):
        sinks, path, seen, stack = set(), set(), set(), [start]
        while stack:
            at = stack.pop()
            if at in seen:
                continue
            seen.add(at)
            role = _belt_role(*at, g) if cells[at][0] == "belt" else None
            if role in ("far belt", "near belt"):
                sinks.add((role, "A" if at[1] in (FAR_Y, NEAR_Y) else "B"))
                path.add(at)
                continue
            path.add(at)
            ahead = next_tiles(at)
            if not ahead:
                return sinks, path, f"the underground at {at} has no exit within reach ({reach})"
            for n in ahead:
                if n not in cells:
                    return sinks, path, f"nothing at {n} to take the items from {at}"
                if cells[at][0] == "ug" and cells[at][2] == "input":
                    pass  # an entrance hands over to its exit, whatever lies between
                elif not accepts(at, n):
                    return sinks, path, f"the belt at {n} doesn't take the items coming from {at}"
                stack.append(n)
        return sinks, path, None

    starts = sorted(at for at, c in cells.items() if at[0] == PORT_X and c[0] == "belt")
    merge = g.fuel_mode == "far"  # the fuel comes in above the far item and joins it before the far splitter
    heads = [FAR_Y - 1, FAR_Y + 1] if merge else [FAR_Y]
    if [y for _, y in starts][:len(heads)] != heads or len(starts) != near + len(heads):
        return [f"the array needs its far input at {(PORT_X, heads[-1])}"
                + (f", its fuel input at {(PORT_X, heads[0])}" if merge else "")
                + f" and {near} near input(s) at x={PORT_X}, got {[at for at in starts]}"]
    problems = []
    for i, start in enumerate(starts):
        far_side = i < len(heads)
        name = ("the fuel input" if merge and i == 0 else "the far input") if far_side else f"near input {i - len(heads) + 1}"
        want = {("far belt", "A"), ("far belt", "B")} if far_side else {("near belt", "A"), ("near belt", "B")}
        sinks, path, trouble = trace(start)
        if trouble:
            problems.append(f"{name} at {start}: {trouble}")
        elif sinks != want:
            reached = ", ".join(sorted(f"row {row}'s {role}" for role, row in sinks)) or "nothing"
            problems.append(f"{name} at {start} must reach both rows' {'far' if i == 0 else 'near'} belts, got "
                            f"{reached}")
        elif not far_side:
            j = i - len(heads) + 1  # which near item
            side = M_X - 1 if j == 1 else M_X + 1
            for y in (IN_Y, g.m_b_y):
                if (side, y) not in path:
                    problems.append(f"{name} at {start} must side-load row {'A' if y == IN_Y else 'B'}'s riser from "
                                    f"the {'west' if j == 1 else 'east'} (via {(side, y)}): each near item needs its "
                                    f"own lane (F3)")
    if merge:  # the far item and the fuel take a lane each: side-loads from opposite sides of a belt with nothing behind
        mid = (PORT_X + 1, FAR_Y)
        c = cells.get(mid)
        if c is None or c[0] != "belt" or c[1] != EAST:
            problems.append(f"no belt at {mid} flowing east for the far item and the fuel to side-load")
        if (PORT_X, FAR_Y) in cells:
            problems.append(f"a belt at {(PORT_X, FAR_Y)} feeds the far merge from behind, so one item would cover both "
                            f"lanes")
        for dy, facing, what in ((-1, SOUTH, "the fuel"), (1, NORTH, "the far item")):
            f = cells.get((PORT_X + 1, FAR_Y + dy))
            if f is None or f[0] != "belt" or f[1] != facing:
                problems.append(f"no belt at {(PORT_X + 1, FAR_Y + dy)} bringing {what} {facing.name.lower()} into the "
                                f"far merge: each needs its own lane")
    return problems


def check_flow(bp) -> list[str]:
    """Inserters move near belt -> product plant, far belt -> intermediate plant, intermediate -> product plant and
    product plant -> output belt, and every plant has each move it needs. The row belts flow east. Each near belt
    starts at a riser M fed from both sides (one near item a lane, F3) with nothing behind it; row B's M runs down
    to its near belt unbroken. Halfway along each output belt a lane reset moves the far lane onto the near lane
    (T12). Both outputs turn in past the band's end and side-load one belt from opposite sides (F3, T9)."""
    problems = []
    product, middle = _roles(bp)
    if product is None or middle is None:
        return ["the array needs plants tagged as its product and as its intermediate, one recipe each"]
    g = _geo(bp)
    moves: dict[tuple, set] = {}
    plants = {}
    belts = {(e.tile_position.x, e.tile_position.y): e for e in bp.entities
             if e.prototype.get("type") == "transport-belt"}
    merge_x = max((x for (x, y) in belts if y == g.out_b_y), default=None) if g.banded else None
    near = _near_count(product, middle) + (g.fuel_mode == "near")  # a burner P's fuel rides its own near belt
    flows = FLOWS | ({FUEL_FLOW} if k_takes_fuel_from_near(g) else set())
    for e in bp.entities:
        kind = e.prototype.get("type")
        if _tag(e, ROLE):
            plants[(e.tile_position.x, e.tile_position.y)] = e
        elif kind == "inserter":
            picks, drops = e.pickup_position, e.drop_position
            move = (_role(bp, picks, g, e), _role(bp, drops, g, e))
            if move not in flows:
                problems.append(f"{_where(e)} moves items from {move[0] or 'nothing'} to {move[1] or 'nothing'}")
                continue
            for end, pos in (("in", drops), ("out", picks)):
                plant_role = move[1] if end == "in" else move[0]
                if plant_role.endswith("plant"):
                    target = checks.entities_at(bp, e, pos)[0]
                    moves.setdefault((target.tile_position.x, target.tile_position.y), set()).add((end, move))
        elif kind == "transport-belt":
            at = (e.tile_position.x, e.tile_position.y)
            role = _belt_role(*at, g)
            if at in ((merge_x, g.out_y), (merge_x, g.out_b_y)):  # each output's last tile turns in to the merge
                name, facing = ("output A", SOUTH) if at[1] == g.out_y else ("output B", NORTH)
                if e.direction != facing:
                    problems.append(f"{_where(e)} must turn {name} {facing.name.lower()} into the merge")
            elif role is not None and e.direction != EAST:
                problems.append(f"{_where(e)} on the {role} must flow east")
    needs = {"product": {("in", ("near belt", "product plant")), ("in", ("intermediate plant", "product plant")),
                         ("out", ("product plant", "output belt"))},
             "intermediate": {("in", ("far belt", "intermediate plant")),
                              ("out", ("intermediate plant", "product plant"))}}
    if not near:
        needs["product"].discard(("in", ("near belt", "product plant")))
    if k_takes_fuel_from_near(g):  # a burner K beside a burner P takes its fuel from the near belt too
        needs["intermediate"].add(("in", ("near belt", "intermediate plant")))
    for at, e in sorted(plants.items()):
        for end, (a, b) in sorted(needs.get(_tag(e, ROLE), set()) - moves.get(at, set())):
            problems.append(f"{_where(e)} has no inserter moving items from {a} to {b}")

    rows = {"A": (IN_Y, NORTH, 1), "B": (g.m_b_y, SOUTH, -1)} if near else {}
    for name, (y, up, behind) in rows.items():
        start = belts.get((M_X, y))
        if start is None or start.direction != up:
            problems.append(f"row {name}: no near-belt riser at {(M_X, y)} flowing {up.name.lower()} (the near items "
                            f"meet there)")
            continue
        back = belts.get((M_X, y + behind))
        if back is not None and back.direction == up:
            problems.append(f"row {name}: a belt feeds the riser at {(M_X, y)} from behind, so a near item would "
                            f"cover both lanes")
        feeders = [(M_X - 1, EAST), (M_X + 1, WEST)][:near]
        for x, facing in feeders:
            f = belts.get((x, y))
            if f is None or f.direction != facing:
                problems.append(f"row {name}: no belt at {(x, y)} side-loading the riser from the "
                                f"{'west' if facing == EAST else 'east'} (F3): each near item needs its own lane")

    for y in range(g.m_b_y + 1, g.mirror(NEAR_Y)) if near else ():
        b = belts.get((M_X, y))
        if b is None or b.direction != SOUTH:
            problems.append(f"row B: no belt at {(M_X, y)} flowing south from its riser to its near belt")

    # the lane reset (T12): a splitter on each output belt after half the row's P, prioritising its near-side half,
    # which turns back onto the output belt's near lane
    row_ps = sorted(x for (x, y), e in plants.items() if y == ROW_Y and _tag(e, ROLE) == "product")
    h = len(row_ps) // 2 if g.banded else 0  # a band-less block has no lane reset: each row fills a lane of its own
    splitters = [e for e in bp.entities if e.name == SPLITTER and e.direction == EAST]
    for name, (sy, oy, priority, side_y, facing) in {
            "A": (g.out_in_y, g.out_y, "left", g.out_in_y, SOUTH),
            "B": (g.out_b_y, g.out_b_y, "right", g.mirror(g.out_in_y), NORTH)}.items():
        found = [e for e in splitters if e.tile_position.y == sy and e.tile_position.x >= 0]
        if h == 0:
            continue
        if len(found) != 1:
            problems.append(f"row {name}: {len(found)} lane reset splitters on its output belt at y={oy}, not 1 "
                            f"(T12): without one, its last plants find the far lane full")
            continue
        (sp,) = found
        x = sp.tile_position.x
        if sp.output_priority != priority:
            problems.append(f"row {name}: the lane reset {_where(sp)} must prioritise its inserter-side output "
                            f"(output_priority={priority!r}), got {sp.output_priority!r}")
        side = belts.get((x + 1, side_y))
        if side is None or side.direction != facing:
            problems.append(f"row {name}: no belt at {(x + 1, side_y)} flowing {facing.name.lower()} to side-load the "
                            f"lane reset's priority half onto the near lane (T12)")
        upstream = sum(1 for px in row_ps if px + g.wp <= x + 1)
        if upstream != h:
            problems.append(f"row {name}: the lane reset at x={x} comes after {upstream} plants, not half the row ({h})")

    if merge_x is not None:
        mid = belts.get((merge_x, g.merge_y))
        if mid is None or mid.direction != EAST:
            problems.append(f"no belt at {(merge_x, g.merge_y)} flowing east for both outputs to side-load (T9)")
        for y, name, facing in ((g.merge_y - 1, "output A", SOUTH), (g.merge_y + 1, "output B", NORTH)):
            b = belts.get((merge_x, y))
            if b is None or b.direction != facing:
                problems.append(f"no belt at {(merge_x, y)} bringing {name} {facing.name.lower()} into the merge: "
                                f"without both, the merge tile curves and one row's lane is lost (T9)")
    return problems + _front_end_problems(bp, g, near)


# -- the generator -------------------------------------------------------------------------------------------------

# -- the west front end ---------------------------------------------------------------------------------------------
# docs/m2c-frontend-preview.md draws every case (approved 2026-12-09), and each is built: A (one near item), B (none), C
# (two, at any plant height), D (far-mode fuel merge), E (band-less) and F (fuel as the only near item).

def _tight(geo: Geo, n_near: int) -> bool:
    """Whether the front end takes its tight shape (drawing C): two near items beside plants 3 tall. There the
    second near belt would leave the first's hop coming out on the row the tunnel's entrance needs, so both near
    splitters are fed on their lower half and each south branch starts level with its feed. Plants 4 tall and over keep
    the wide shape the confirmed red block has."""
    return n_near == 2 and geo.hp < 4


def front_rows(geo: Geo, n_near: int) -> tuple[int, int]:
    """The rows the first and the second near item arrive on at PORT_X (the far item's is FAR_Y)."""
    return 0, (2 if _tight(geo, n_near) else 3)


def far_fx(geo: Geo) -> int:
    """The column row B's far branch comes down, and where row A's far belt starts: one east of its usual place when
    the far merge (drawing D) takes the first two columns."""
    return PORT_X + 2 + (geo.fuel_mode == "far")


def front_end(geo: Geo, n_near: int) -> list:
    """The belts, undergrounds and splitters west of the plants, for none, one or two near items.

    With far-mode fuel (drawing D) the far item and the fuel side-load one belt from opposite sides before the far
    splitter, the way two near items meet at M: the far item from the south, the fuel from the north, so each takes a
    lane. The splitter and everything after it move one column east.

    With none (drawing B) the far item splits at the top and row B's branch comes straight down. Without a band
    (drawing E) the near items' belts run straight down to row B instead of tunnelling under the band's west beacon.

    Risers M sit where the near items meet, one on each side so each takes a lane (T8): row A's at the top, row B's
    where its near items surface from under the band. The far item splits at the top; row A's far belt runs on east
    and row B's comes down x = PORT_X + 2, hopping under the near belts. Each near item splits once, and its branches
    run to the west side (first item) or the east side (second) of each M, row B's through a tunnel under the band's
    west beacon (the user's in-game copy, 2026-10-12)."""
    out: list = []
    tight = _tight(geo, n_near)
    two = n_near == 2
    g_y, p_y = front_rows(geo, n_near)
    gx, px = M_X - 1, M_X + 1
    band_end = geo.band_y - 1 if geo.banded else geo.m_b_y  # where the south branches stop: the tunnels' entrance row

    def belt(x, y, d, both=False):
        for my, md in ((y, d),) + (((geo.mirror(y), _flip(d)),) if both else ()):
            out.append(new_entity(BELT, tile_position=(x, my), direction=md))

    def underground(x, y, d, io):
        out.append(new_entity(UNDERGROUND, tile_position=(x, y), direction=d, io_type=io))

    def splitter(x, y):  # facing east, covers y and y + 1
        out.append(new_entity(SPLITTER, tile_position=(x, y), direction=EAST))

    fx = far_fx(geo)

    def far_head():  # where the far item enters and splits (with the fuel merged in first, in far mode)
        if geo.fuel_mode == "far":  # the far merge: far item up from the south, fuel down from the north, one lane each
            belt(PORT_X, FAR_Y + 1, EAST)
            belt(PORT_X + 1, FAR_Y + 1, NORTH)
            belt(PORT_X, FAR_Y - 1, EAST)
            belt(PORT_X + 1, FAR_Y - 1, SOUTH)
            belt(PORT_X + 1, FAR_Y, EAST)
            splitter(PORT_X + 2, FAR_Y)
        else:
            belt(PORT_X, FAR_Y, EAST)
            splitter(PORT_X + 1, FAR_Y)

    if not n_near:  # the far item alone: row B's branch comes straight down to its far belt
        far_head()
        for y in range(FAR_Y + 1, geo.mirror(FAR_Y)):
            belt(fx, y, SOUTH)
        return out
    # row A's riser at the top; row B's runs down to its near belt unbroken (one belt instead of one per item)
    belt(M_X, IN_Y, NORTH)
    belt(M_X, geo.m_b_y, SOUTH)
    for y in range(geo.m_b_y + 1, geo.mirror(NEAR_Y)):
        belt(M_X, y, SOUTH)
    belt(M_X, NEAR_Y, EAST, both=True)
    # the far item: split at the top; row B's branch hops under the near items' belts in one go
    far_head()
    hop_out = (p_y if two else g_y) + 1
    belt(fx, FAR_Y + 1, SOUTH)
    underground(fx, g_y - 1, SOUTH, "input")
    underground(fx, hop_out, SOUTH, "output")
    for y in range(hop_out + 1, geo.mirror(FAR_Y)):
        belt(fx, y, SOUTH)
    # the first near item: straight over the far item's hop, split at x = PORT_X + 4; its branches go up and down
    # x = gx to the west side of each M
    for x in range(PORT_X, PORT_X + 4):
        belt(x, g_y, EAST)
    top = g_y - 1 if tight else g_y  # the splitter's top row
    splitter(PORT_X + 4, top)
    for y in range(IN_Y + 1, top + 1):  # the north branch: up to M's row, then east into M's west side
        belt(gx, y, NORTH)
    belt(gx, IN_Y, EAST)
    if two:  # the south branch hops the second item's belt, then runs on to the tunnel
        for y in range(top + 1, p_y - 1):
            belt(gx, y, SOUTH)
        underground(gx, p_y - 1, SOUTH, "input")
        underground(gx, p_y + 1, SOUTH, "output")
        for y in range(p_y + 2, band_end):
            belt(gx, y, SOUTH)
    else:
        for y in range(top + 1, band_end):
            belt(gx, y, SOUTH)
    belt(gx, geo.m_b_y, EAST)
    for x in (gx, px) if two and geo.banded else (gx,) if geo.banded else ():  # the risers pass under the west beacon
        underground(x, band_end, SOUTH, "input")
        underground(x, geo.mirror(band_end), SOUTH, "output")
    if two:  # the second near item: straight over both hops, split at x = M_X; to the east side of each M
        for x in range(PORT_X, M_X):
            belt(x, p_y, EAST)
        top2 = p_y - 1 if tight else p_y
        splitter(M_X, top2)
        for y in range(IN_Y + 1, top2 + 1):
            belt(px, y, NORTH)
        belt(px, IN_Y, WEST)
        for y in range(top2 + 1, band_end):
            belt(px, y, SOUTH)
        belt(px, geo.m_b_y, WEST)
    return out


def _room(left: int, width: int, poles: list[int], need: int, what: str) -> list[int]:
    """A plant's usable edge columns, or a SpecError when fewer than `need` inserters fit (poles take tiles)."""
    cols = inserter_columns(left, poles, width)
    if len(cols) < need:
        raise SpecError(f"{what} at x={left} has room for {len(cols)} inserter(s) on an edge, not {need}")
    return cols


@register("plant_array", checks=(check_flow,), variants=variants, research="all", skeletons=skeletons, expand=expand)
def plant_array(spec: dict) -> tuple[list, list[str], list[Port]]:
    parsed = _parse(spec)
    recipe, geo, rate, quality, east, row = parsed.recipe, parsed.geo, parsed.rate, parsed.quality, parsed.east, parsed.row
    fuel = parsed.fuel

    # each link's default: the fewest inserters that carry its demand with the harness's margin, by `sizing`
    most = room_counts(row, geo, has_near(recipe, geo))
    picked = list(most)
    for i, ((key, _), high) in enumerate(zip(geo.counts, most)):
        if key == COUNT_KEYS[0] and not has_near(recipe, geo):  # no near belt, so no near inserters
            if key in spec:
                raise SpecError(f"{key!r} is for near items, and {recipe.product} has none")
            picked[i] = 0
            continue
        if not high:
            raise SpecError(f"no room on the plants' edges for {key!r} ({geo.product} over {geo.intermediate}, "
                            f"{parsed.n} a row): try another plants_per_row")
        for k in range(1, high + 1):
            link = sizing(rate, quality, recipe, row, east, *picked[:i], k, *picked[i + 1:], geo=geo).links[i]
            if link.carries * MARGIN >= link.demand - 1e-9:
                break
        picked[i] = count(spec, key, k, 1, high)
    n_near, n_hand, n_far, n_out = picked
    s = sizing(rate, quality, recipe, row, east, *picked, geo=geo)

    out: list = []

    def add(name, x, y, height=1, direction=None, both=True, **kw):
        """Place an entity in row A's coordinates and, with `both`, its mirror image in row B."""
        for my, d in ((y, direction),) + (((geo.mirror(y, height), _flip(direction)),) if both else ()):
            if d is not None:
                kw["direction"] = d
            out.append(new_entity(name, tile_position=(x, my), **kw))

    def belt(x, y, d, both=False):
        add(BELT, x, y, direction=d, both=both)

    def underground(x, y, d, io):
        out.append(new_entity(UNDERGROUND, tile_position=(x, y), direction=d, io_type=io))

    # plants, beacons and poles
    for x in row.products:
        add(geo.product, x, ROW_Y, geo.hp, quality=quality, tags={ROLE: "product", RECIPE_TAG: recipe.product},
            **_recipe_kw(geo.product, recipe.product))
    for x in row.intermediates:
        add(geo.intermediate, x, ROW_Y, geo.hk, quality=quality,
            tags={ROLE: "intermediate", RECIPE_TAG: recipe.intermediate_recipe},
            **_recipe_kw(geo.intermediate, recipe.intermediate_recipe))
    for x in band(row, geo):
        add(BEACON, x, geo.band_y, BEACON_SIZE, both=False, quality=quality)
    if east:
        add(BEACON, row.end, ROW_Y, BEACON_SIZE, quality=quality)
    for e in out:
        if e.name == BEACON:
            modules(e, SPEED, quality)
        elif fit := effects.machine_modules(e.name, _tag(e, RECIPE_TAG), quality):  # prod-3, or speed-3 where it's refused (F25)
            modules(e, fit[0].name, quality)
    poles = pole_columns(row, geo)
    for x in poles:
        add(POLE, x, IN_Y)
        add(POLE, x, geo.out_in_y)

    # inserters: near belt -> P, far belt -> K (long-handed), K -> P across each gap, P -> output belt
    near_xs, far_xs, out_xs = [], [], []
    for p in row.products:
        cols = _room(p, geo.wp, poles, max(n_near, n_out), "a product plant")
        near_xs += cols[:n_near]
    out_cols, rx = output_plan(row, poles, n_out, geo)
    out_xs = [x for p in row.products for x in out_cols[p]]
    fuel_xs = []  # a burner K beside a burner P takes its fuel from the near belt, on the column after its long ones
    for k in row.intermediates:
        cols = _room(k, geo.wk, poles, n_far + k_takes_fuel_from_near(geo), "an intermediate plant")
        far_xs += cols[:n_far]
        fuel_xs += cols[n_far:n_far + 1] if k_takes_fuel_from_near(geo) else []
    for x in near_xs + fuel_xs:
        add(INSERTER, x, IN_Y, direction=NORTH, quality=quality)
    for x in far_xs:
        add(LONG, x, IN_Y, direction=NORTH, quality=quality)
    for x in out_xs:
        add(INSERTER, x, geo.out_in_y, direction=NORTH, quality=quality)
    for g, k, _ in row.gaps:
        for y in range(ROW_Y, ROW_Y + n_hand):
            add(INSERTER, g, y, direction=EAST if k > g else WEST, quality=quality)

    # row belts: each starts where the front end hands over and ends at its last inserter (no idle belt, T5)
    merge_x = max(row.end + 3, band(row, geo)[-1] + BEACON_SIZE) if geo.banded else max(out_xs)
    for x in range(far_fx(geo), max(far_xs) + 1):
        belt(x, FAR_Y, EAST, both=True)
    for x in range(M_X + 1, max(near_xs + fuel_xs) + 1) if near_xs else ():
        belt(x, NEAR_Y, EAST, both=True)
    # the lane reset (T12, the user's, 2026-10-12): halfway along each output belt a splitter sends the far lane's
    # items out its near-side half, which turns back and side-loads them onto the near lane, so the far lane is
    # empty again for the row's last plants
    if not geo.banded:  # the rows share one output belt, row A's inserters on its south lane, row B's on its north
        for x in range(min(out_xs), merge_x + 1):
            belt(x, geo.out_y, EAST)
    for x in range(min(out_xs), merge_x) if geo.banded else ():
        if x != rx:
            belt(x, geo.out_y, EAST)
            belt(x, geo.out_b_y, EAST)
    if rx is not None:
        out.append(new_entity(SPLITTER, tile_position=(rx, geo.out_in_y), direction=EAST, output_priority="left"))
        out.append(new_entity(SPLITTER, tile_position=(rx, geo.out_b_y), direction=EAST, output_priority="right"))
        add(BELT, rx + 1, geo.out_in_y, direction=SOUTH)  # and its mirror image, flowing north

    # the east merge (T9): past the band's end both outputs turn in and side-load one belt from opposite sides
    if geo.banded:
        for y in range(geo.out_y, geo.merge_y):
            belt(merge_x, y, SOUTH)
        for y in range(geo.merge_y + 1, geo.out_b_y + 1):
            belt(merge_x, y, NORTH)
        belt(merge_x, geo.merge_y, EAST)

    belts = near_items(recipe, geo, fuel)  # on the near belts, first to last
    out += front_end(geo, len(belts))
    g_y, p_y = front_rows(geo, len(belts))

    notes = _notes(rate, recipe, row, east, s, quality, geo, fuel)
    near_rates, far_rate = block_inputs(rate, quality, recipe, geo)
    fuel_rate = fuel_demand(row, geo, quality, fuel) if fuel else 0.0
    far_y = FAR_Y + 1 if geo.fuel_mode == "far" else FAR_Y  # the far merge puts the fuel above the far item
    ports = [
        *([Port("input", fuel, BELT, (PORT_X, FAR_Y - 1), int(EAST), fuel_rate, _stack(fuel))]
          if geo.fuel_mode == "far" else []),
        Port("input", recipe.far, BELT, (PORT_X, far_y), int(EAST), far_rate, _stack(recipe.far)),
        *(Port("input", item, BELT, (PORT_X, y), int(EAST), r, _stack(item))
          for item, y, r in zip(belts, (g_y, p_y), near_rates + ((fuel_rate,) if geo.fuel_mode == "near" else ()))),
        Port("output", recipe.product, BELT, (merge_x, geo.merge_y), int(EAST), float(rate), _stack(recipe.product)),
    ]
    return out, notes, ports


def fuel_demand(row: Row, geo: Geo, quality: str, fuel: str) -> float:
    """Items/s of `fuel` the whole block burns when every burner works: both rows' plants of each burner kind."""
    return 2 * sum(len(plants) * machines.fuel_rate(m, quality, fuel)
                   for plants, m in ((row.products, geo.product), (row.intermediates, geo.intermediate))
                   if machines.info(m).burner)


def block_inputs(rate: float, quality: str, recipe: Recipe, geo: Geo = GEO) -> tuple[tuple[float, ...], float]:
    """Items/s of each near belt (in `recipe.near`'s order) and of the far belt the block eats at `rate` (beacons
    change speed, not productivity). By belt, not by item: one item can ride both."""
    product = _rates(geo.product, recipe.product, quality, 0).demand(rate).ingredients
    middle = _rates(geo.intermediate, recipe.intermediate_recipe, quality, 0).demand(product[recipe.intermediate]).ingredients
    return tuple(product[i] for i in recipe.near), middle[recipe.far]


def _stack(item: str) -> int:
    """Items per belt slot an item rides at: the belt's stack, or fewer for an item that stacks to less."""
    return min(STACK, stack_size(item))


def _recipe_kw(machine: str, recipe: str) -> dict:
    """An assembling machine is set to its recipe; a furnace has none and picks it from what's put in (F13)."""
    return {} if entities.raw[machine]["type"] == "furnace" else {"recipe": recipe}


def _flip(d):
    return {NORTH: SOUTH, SOUTH: NORTH}.get(d, d)


def _notes(rate, recipe, row, east, s: Sizing, quality, geo: Geo = GEO, fuel: str | None = None) -> list[str]:
    p_beacons, _ = beacon_counts(row, east, geo)
    cable = {k: m.products[recipe.intermediate] for k, m in s.intermediates.items()}
    notes = [
        f"{len(row.products)} {recipe.product} plants and {len(row.intermediates)} {recipe.intermediate} plants per "
        f"row, 2 rows",
        ("beacons per product plant, west to east: " + ", ".join(str(p_beacons[p]) for p in row.products)
         if geo.banded else "no beacons: neither machine takes them, and the rows share one output belt")
        + f"; each row can make {s.capacity:.2f}/s and delivers {s.row:.2f}/s ({rate / 2:g}/s wanted)",
        f"{recipe.intermediate} plants make at least {min(cable.values()):.2f}/s each",
    ]
    if fuel:
        where = "the near belt" if geo.fuel_mode == "near" else "the far belt's second lane"
        notes.append(f"{fuel} on {where}, {fuel_demand(row, geo, quality, fuel):.3f}/s with every burner working")
    if 2 * s.row < rate - 1e-9:
        notes.append(f"WARNING: the block delivers {2 * s.row:.2f}/s, under the {rate:g}/s target")
    if blocks(rate, s):
        notes.append(f"WARNING: a row can make {s.capacity:.2f}/s against a full lane's {s.lane:g}/s, so its plants "
                     f"would sit blocked on output past the machine bar ({BLOCKED_MAX:.0%})")
    for link in s.links:
        if not link.inserters and not link.demand:  # no near items: nothing to carry
            continue
        if link.name.startswith("near belt") and not recipe.near:  # the near belt carries only fuel
            continue
        kind = "long-handed" if link.name.startswith("far") else "stack"
        notes.append(f"{link.name}: {link.inserters} {kind} inserter(s) carry {link.carries:.2f}/s for "
                     f"{link.demand:.2f}/s")
        if link.carries * link.margin < link.demand - 1e-9:
            notes.append(f"WARNING: {link.name} carries {link.carries:.2f}/s, under {link.demand:.2f}/s"
                         + (f" with the harness's {MARGIN:.0%} margin" if link.margin < 1 else ""))
    if quality != "legendary":
        notes.append(f"inserter rates are measured for legendary inserters only; at {quality} the harness decides")
    notes.append("the harness runs this type with all research (registered research=\"all\"): stacking items on belts "
                 "and the inserters' hand sizes need it")
    return notes
