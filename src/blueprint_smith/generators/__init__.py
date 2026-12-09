"""Generator registry. A generator takes a spec dict and returns (entities, notes, ports).

For the optimiser a generator offers its candidates one of two ways:
- `variants(request)`: complete specs, every one built and ranked (circuit_block, the furnace columns). These are
  the "bespoke" generators.
- `skeletons(request)` and `expand(skeleton)` (M2c, docs/m2c-plan.md "Optimiser (D)"): the staged search for a
  generic generator whose variant count would be too many to build. See `Skeleton` and `Tuning`.
"""
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from ..errors import SpecError


@dataclass(frozen=True)
class Port:
    """Where items enter or leave a blueprint, so the harness knows where to feed and measure it.
    Generators give `tile` in their own tile coordinates; `pipeline.build` makes it relative to the
    blueprint's top-left tile (the minimum tile_position over all entities)."""

    role: str  # "input" | "output"
    item: str  # e.g. "iron-ore"
    belt: str  # belt prototype at the port, sets the loader tier
    tile: tuple[int, int]  # the belt tile at the edge: first tile of an input belt, last tile of an output belt
    direction: int  # flow direction of that belt (N=0 E=4 S=8 W=12)
    rate: float  # input: informational (fed at full belt rate); output: the target items/s
    # items per belt slot, 1-4 (above 1 needs belt stacking researched). The harness feeds an input above 1 by
    # script, since loaders can't stack; an output drains through its loader at any stack.
    stack: int = 1


@dataclass(frozen=True)
class Skeleton:
    """One layout family of a generic generator, for the optimiser's staged search: every spec option but the
    inserter counts (for the plant array: P machine, K machine, intermediate, plants per row, east beacon).

    The optimiser drops a skeleton whose `bound` is under 98% of the rate without building it, builds the
    representative of each of the rest, ranks them by footprint then power, and `expand`s only the best into its
    inserter-count tuples.
    - `spec`: a complete spec that builds, with one representative tuple of inserter counts. Give every skeleton of
      a generator the same rule for it, as many inserters as fit, so their power ranks compare like with like.
      A skeleton whose representative doesn't build is rejected whole.
    - `bound`: the most items/s of the request's item the skeleton can deliver, as the solver estimates it with as
      many inserters as fit (the plants decide), and no safety margin. The same bar `variants` uses.
    Inserter counts must not change the footprint: the optimiser ranks skeletons by their representative's, and notes
    any tuning of a different size."""

    spec: dict
    bound: float


@dataclass(frozen=True)
class Tuning:
    """One inserter-count tuple of a skeleton, from `expand`."""

    spec: dict  # complete, like a variant: the skeleton's spec with these counts
    counts: tuple[int, ...]  # inserters per link, in an order fixed for the skeleton (fewer is cheaper)


Generator = Callable[[dict], tuple[list, list[str], list[Port]]]
Check = Callable[[object], list[str]]  # blueprint -> problems
# request -> candidate specs for the optimiser. A request is {"item": name, "rate": items/s} plus any overrides the
# generator accepts (e.g. "quality"). Yield nothing for an item the generator doesn't make. Yield only specs the solver
# says could pass the harness (bottleneck at or above its 98% output bar, without a safety margin), since the
# optimiser may run every one of them.
Variants = Callable[[dict], Iterable[dict]]
# request -> the skeletons the generator could build for it, each with its solver bound. A request may carry the
# overrides `product_machine`, `intermediate_machine`, `intermediate`, `quality` and `fuel`, and `type`, which names a
# generator. Yield nothing for an item the generator doesn't make. Offer a burner machine only when the request names
# it (the optimiser also drops one the request doesn't name). When a bespoke generator (variants alone) answers the
# request, the optimiser never asks: a skeleton generator answers only a request that names its type.
Skeletons = Callable[[dict], Iterable[Skeleton]]
# skeleton -> its inserter-count tuples whose solver bound still reaches 98% of the rate. The optimiser keeps only
# the Pareto-minimal ones (no other has fewer or equal inserters on every link), so a generator may yield them all.
Expand = Callable[[Skeleton], Iterable[Tuning]]
REGISTRY: dict[str, Generator] = {}
# Layout-specific checks (e.g. "inserters move ore -> furnace"); keyed by type so they survive wrapping a generator.
CHECKS: dict[str, tuple[Check, ...]] = {}
VARIANTS: dict[str, Variants] = {}
SKELETONS: dict[str, Skeletons] = {}
EXPANDERS: dict[str, Expand] = {}
# technology state the harness needs for this type ("none" or "all"): M2 blocks need belt stacking and hand size
RESEARCH: dict[str, str] = {}


def register(name: str, checks: tuple[Check, ...] = (), variants: Variants | None = None, research: str = "none",
             skeletons: Skeletons | None = None, expand: Expand | None = None):
    """Register a generator. `skeletons` and `expand` come as a pair; with them the optimiser searches the type in
    stages and ignores its `variants` (kept for callers that want the complete specs)."""
    if research not in ("none", "all"):
        raise ValueError(f"research must be 'none' or 'all', got {research!r}")
    if (skeletons is None) != (expand is None):
        raise ValueError("skeletons and expand go together: the first lists the skeletons, the second tunes one")

    def deco(fn: Generator) -> Generator:
        REGISTRY[name] = fn
        CHECKS[name] = checks
        RESEARCH[name] = research
        for table, hook in ((VARIANTS, variants), (SKELETONS, skeletons), (EXPANDERS, expand)):
            if hook is not None:
                table[name] = hook
        return fn

    return deco


def get(name: str) -> Generator:
    try:
        return REGISTRY[name]
    except KeyError:
        raise SpecError(f"unknown blueprint type {name!r}; available: {sorted(REGISTRY)}") from None


from . import circuit_block, plant_array, smelting_column, steel_column  # noqa: E402,F401  (register themselves)
