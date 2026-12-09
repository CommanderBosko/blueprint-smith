"""The M2c comparison report (docs/m2c-plan.md, verification 9): for the done test and each row of the proof table, what
the optimiser built, how much of each K the block used, and what a block with one K feeding many P might cost.

The layout built here puts a K beside each pair of P, so a K that is mostly idle is area spent for nothing. The estimate
below is for the other layout the user may want, one K feeding several P (decided from this report, not built):
 - the K count it needs is the block's whole hand-off rate over one K's capacity, rounded up. Each K counts for no more
   than its capacity: a reading over 100% is the window's rounding (an inserter's hand is up to 16 items), and would
   otherwise add a K to a block that is simply K-limited;
 - the area is the machines' own area at that K count, times the overhead of the block just built (its footprint over its
   machines' area: belts, the band, the front end).
It is a rough number, not a design: a real layout of that kind has its own belts and hand-off geometry.

A K's use is the items per second it handed on over the harness window (`MachineMeasure.handed_rate`) over what it can
make: its crafting speed with beacons, modules and quality (as measured at the end of the window) times (1 + its
productivity) times the recipe's result, over the recipe's time.
"""
import math
from dataclasses import dataclass, field

from draftsman.data import recipes

from . import machines
from .harness.runner import MachineMeasure
from .harness.verdict import feeds_only_machines

SCIENCE = "automation-science-pack"
A1, A2, A3 = "assembling-machine-1", "assembling-machine-2", "assembling-machine-3"
EF = "electric-furnace"

# the done test and each row of docs/m2c-plan.md's proof table (tests/test_m2c_proof.py runs the same requests)
REQUESTS: dict[str, dict] = {
    "done test": {"item": SCIENCE, "rate": 240},
    "done test, gears in the block": {"item": SCIENCE, "rate": 240, "intermediate": "iron-gear-wheel"},
    "row 1": {"item": SCIENCE, "rate": 2, "product_machine": A1, "intermediate_machine": A1},
    "row 2": {"item": SCIENCE, "rate": 57, "product_machine": A2, "intermediate_machine": A2},
    "row 3": {"item": "steel-plate", "rate": 36, "intermediate": "iron-plate", "product_machine": EF,
              "intermediate_machine": EF},
    "row 4": {"item": "engine-unit", "rate": 48, "intermediate": "steel-plate", "product_machine": A3,
              "intermediate_machine": EF},
    "row 5": {"item": "pipe-to-ground", "rate": 40, "product_machine": A3, "intermediate_machine": A3},
    "row 6": {"item": "steel-plate", "rate": 1, "intermediate": "iron-plate", "product_machine": "stone-furnace",
              "intermediate_machine": "stone-furnace"},
    "row 7": {"item": "steel-plate", "rate": 2, "intermediate": "iron-plate", "product_machine": "steel-furnace",
              "intermediate_machine": "steel-furnace"},
    "row 8": {"item": "low-density-structure", "rate": 2, "intermediate": "steel-plate", "product_machine": A3,
              "intermediate_machine": "steel-furnace"},
    "mixed sizes": {"item": "advanced-circuit", "rate": 20, "product_machine": "electromagnetic-plant",
                    "intermediate_machine": A3},
}


def capacity(m: MachineMeasure) -> float | None:
    """Items per second `m` can make flat out, from what the harness measured; None when it didn't report enough."""
    if not (m.recipe and m.crafting_speed):
        return None
    recipe = recipes.raw[m.recipe]
    amount = recipe["results"][0].get("amount", 1)
    return m.crafting_speed * (1 + (m.productivity or 0.0)) * amount / recipe.get("energy_required", 0.5)


@dataclass(frozen=True)
class KUse:
    machine: str
    handed: float  # items/s it handed on
    capacity: float  # items/s it can make
    use: float


@dataclass(frozen=True)
class Row:
    name: str
    request: dict
    passed: bool
    spec: dict | None = None
    width: int = 0
    height: int = 0
    tiles: int = 0
    p_machine: str | None = None
    k_machine: str | None = None
    p_count: int = 0
    k_count: int = 0
    k_uses: tuple[KUse, ...] = ()
    # one K feeding many (an estimate, see the module docstring)
    k_needed: int | None = None
    estimate_tiles: int | None = None
    notes: tuple[str, ...] = field(default=())

    @property
    def use_min(self) -> float | None:
        return min((k.use for k in self.k_uses), default=None)

    @property
    def use_mean(self) -> float | None:
        return sum(k.use for k in self.k_uses) / len(self.k_uses) if self.k_uses else None

    @property
    def use_max(self) -> float | None:
        return max((k.use for k in self.k_uses), default=None)


def k_uses(machines_measured: list[MachineMeasure], window_ticks: int) -> tuple[KUse, ...]:
    """Each K's use. A K is a machine that unloads only into other machines (the verdict's own test for it)."""
    out = []
    for m in machines_measured:
        if not feeds_only_machines(m):
            continue
        handed, cap = m.handed_rate(window_ticks), capacity(m)
        if handed is None or not cap:
            continue
        out.append(KUse(m.name, handed, cap, handed / cap))
    return tuple(out)


def _area(machine: str) -> int:
    info = machines.info(machine)
    return info.width * info.height


def estimate_one_k_feeds_many(tiles: int, p_machine: str, k_machine: str, p_count: int, k_count: int,
                              uses: tuple[KUse, ...]) -> tuple[int, int]:
    """(K machines, footprint tiles) of a block of the same P with one K feeding many: K count is the block's whole
    hand-off over one K's capacity (the best of the K that were built), and the area is the machines' own area at that
    count times the overhead of the block that was built."""
    built_area = p_count * _area(p_machine) + k_count * _area(k_machine)
    overhead = tiles / built_area
    handed = sum(min(k.handed, k.capacity) for k in uses)
    k_needed = max(1, math.ceil(handed / max(k.capacity for k in uses) - 1e-9))
    return k_needed, round((p_count * _area(p_machine) + k_needed * _area(k_machine)) * overhead)


def row(name: str, request: dict, found) -> Row:
    """One report row from `optimise`'s result (anything with the same attributes will do)."""
    win = found.winner
    if win is None:
        return Row(name, request, False, notes=tuple(found.notes) or ("no variant passed the harness",))
    ev = win.evaluation
    measured = ev.result.machines
    ks = [m for m in measured if feeds_only_machines(m)]
    ps = [m for m in measured if not feeds_only_machines(m)]
    uses = k_uses(measured, ev.window_ticks)
    p_machine, k_machine = (ps[0].name if ps else None), (ks[0].name if ks else None)
    needed = tiles = None
    if uses and p_machine and k_machine:
        needed, tiles = estimate_one_k_feeds_many(win.tiles, p_machine, k_machine, len(ps), len(ks), uses)
    return Row(name, request, True, win.spec, win.width, win.height, win.tiles, p_machine, k_machine, len(ps), len(ks),
               uses, needed, tiles)


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0%}"


def render(rows: list[Row]) -> str:
    """The report as Markdown."""
    lines = ["| | P over K | built | P | K | K use (min / mean / max) | one K feeding many (K, tiles) |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        if not r.passed:
            lines.append(f"| {r.name} | no winner | | | | | {'; '.join(r.notes)} |")
            continue
        alone = "n/a"
        if r.k_needed is not None and r.estimate_tiles is not None:
            alone = f"{r.k_needed} K, {r.estimate_tiles} ({r.estimate_tiles / r.tiles:.0%})"
        lines.append(f"| {r.name} | {r.p_machine} over {r.k_machine} | {r.width}x{r.height} = {r.tiles} | {r.p_count} | "
                     f"{r.k_count} | {_pct(r.use_min)} / {_pct(r.use_mean)} / {_pct(r.use_max)} | {alone} |")
    return "\n".join(lines) + "\n"


def compare(requests: dict[str, dict] | None = None, *, run=None) -> list[Row]:
    """Run `optimise` in the harness on each request (the proof table by default) and report on its winner. `run`
    stands in for that, taking a request and returning what `optimise` does."""
    from .evaluate import evaluate
    from .optimise import optimise
    run = run or (lambda request: optimise(request, evaluator=evaluate))
    return [row(name, request, run(request)) for name, request in (requests or REQUESTS).items()]
