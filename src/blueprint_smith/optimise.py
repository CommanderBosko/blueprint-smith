"""Find the smallest blueprint for a request that passes the headless harness (M2 piece F).

A request is {"item": name, "rate": items/s} plus any overrides the generators accept (e.g. "quality"). Every
generator with variants proposes candidate specs (generators.VARIANTS); each is built and ranked by footprint
(bounding-box tiles, input and output belts included), then estimated power, then its JSON, so ties are stable.
The harness runs them best-first in parallel batches. Batches go in rank order, so once a batch holds a pass,
nothing ranked above the best pass is left unrun, and the search stops there (PROJECT_BRIEF v2).

A generic generator (M2c, docs/m2c-plan.md "Optimiser (D)") has too many variants to build, so it offers skeletons
instead (generators.Skeleton: every spec option but the inserter counts) and the search goes in stages:
1. drop each skeleton whose solver bound is under 98% of the rate, without building it;
2. build one representative per survivor, serially, and rank them like variants (footprint, power, JSON);
3. take the best skeleton, expand it into inserter-count tuples, keep the Pareto-minimal ones (fewest inserters
   per link) and run them as above, at most `skeleton_runs` of them. If none passes, the next skeleton goes.
This relies on inserter counts not changing the footprint, which is how the skeletons get ranked before expanding;
a tuning of another size is noted in `Optimised.notes`. A generator with `variants` alone (circuit_block, the
furnace columns) takes the old path: every variant built and ranked.

Precedence: a skeleton generator is asked only when no bespoke generator answers the request, or the request names
its type ({"type": "plant_array", ...}), which also leaves every other generator out. Otherwise a smaller generic block
would outrank circuit_block's 11x11 (the brief's regression rule). A burner machine (stone or steel furnace) in a
spec's `product_machine` or `intermediate_machine` is tried only when the request names that machine.
"""
import json
import math
import os
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from draftsman.data import entities, recipes

from . import checks, effects, generators
from .errors import BuildError, SpecError
from .evaluate import evaluate
from .pipeline import LABEL, BuildResult, build

TICKS = 60
MAX_JOBS = 8  # harness runs at once by default (capped by the CPU count); each run takes about 6 s
RATE_BAR = 0.98  # the harness's output bar (verdict.judge's rate_min): a skeleton's solver bound must reach it
SKELETON_RUNS = 16  # harness runs one skeleton may use before the search moves to the next (two full batches)
MACHINE_KEYS = ("product_machine", "intermediate_machine")  # spec keys that name a crafting machine
_PREFIX = {"": 1, "k": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}


@dataclass
class Candidate:
    spec: dict
    built: BuildResult
    width: int
    height: int
    tiles: int
    power: float  # watts, estimated by `power_estimate`; a tie-break only
    evaluation: object | None = None  # evaluate.Evaluation once the harness has run it

    @property
    def rank(self) -> tuple:
        return self.tiles, self.power, _key(self.spec)


@dataclass
class Optimised:
    winner: Candidate | None  # the best-ranked candidate that passed the harness
    # every spec that built, best-ranked first; evaluation is None for those never run. A staged search lists the
    # tunings of each skeleton it tried (so only those), the skeletons in rank order
    candidates: list[Candidate]
    rejected: list[tuple[object, str]]  # (spec, why it didn't build)
    runs: int  # harness runs
    # the staged search only (empty or 0 on the old path):
    skeletons: list[Candidate] = field(default_factory=list)  # each surviving skeleton's representative, best first
    offered: int = 0  # skeletons the generators offered
    dropped: int = 0  # of those, dropped without a build: a solver bound under 98%, or an unrequested burner
    tried: int = 0  # skeletons expanded and run (the winner's, and those before it that failed whole)
    notes: list[str] = field(default_factory=list)  # things the search couldn't rely on; the report prints them

    @property
    def variants(self) -> int:
        return len(self.candidates) + len(self.rejected)


def _key(spec) -> str:
    return json.dumps(spec, sort_keys=True, default=str)


def footprint(bp) -> tuple[int, int]:
    """(width, height) in whole tiles of the blueprint's bounding box: every entity, the input and output belts
    included (PROJECT_BRIEF v2), but not the input labels (P3). Collision boxes sit just inside their tiles, so
    the edges round outward."""
    boxes = [e.get_world_bounding_box() for e in bp.entities if e.name != LABEL]
    if not boxes:
        return 0, 0
    x1, y1 = min(b.top_left[0] for b in boxes), min(b.top_left[1] for b in boxes)
    x2, y2 = max(b.bot_right[0] for b in boxes), max(b.bot_right[1] for b in boxes)
    return math.ceil(x2 - 1e-6) - math.floor(x1 + 1e-6), math.ceil(y2 - 1e-6) - math.floor(y1 + 1e-6)


def _energy(text, unit: str) -> float:
    """'40kJ' -> 40000.0 with unit 'J'; '1kW' -> 1000.0 with unit 'W'."""
    m = re.fullmatch(rf"\s*([0-9.eE+-]+)\s*([kMGT]?){unit}\s*", str(text))
    if not m:
        raise SpecError(f"can't read energy {text!r}")
    return float(m[1]) * _PREFIX[m[2]]


def inserter_power(inserter) -> float:
    """An upper bound on the watts one inserter draws: its drain plus both hand motions running flat out every
    tick, 60 x (energy_per_rotation x rotation_speed + energy_per_movement x extension_speed). That's the game's
    "max consumption" (1.1's stack inserter: 20 kJ x (0.04 + 0.07) x 60 = 132 kW); 2.0's stack inserter gives
    337 kW. Quality is assumed to speed both motions like crafting speed (x2.5 legendary) at the same energy per
    motion, which still bounds it if quality speeds only one. A real inserter rests between swings, so it draws
    less. heating_energy is for frozen planets only, and a burner inserter burns fuel, not power (0 here)."""
    proto = inserter.prototype
    source = proto.get("energy_source") or {}
    if source.get("type") != "electric":
        return 0.0
    per_tick = (_energy(proto.get("energy_per_rotation", "0J"), "J") * proto.get("rotation_speed", 0)
                + _energy(proto.get("energy_per_movement", "0J"), "J") * proto.get("extension_speed", 0))
    speed = effects.quality_multiplier(getattr(inserter, "quality", None) or "normal")
    drain = _energy(source["drain"], "W") if "drain" in source else 0.0
    return drain + TICKS * per_tick * speed


def _machine_power(machine, beacons, research) -> float:
    if getattr(machine, "recipe", None):
        return effects.entity_rates(machine, beacons=beacons, research=research).power
    # A furnace carries no recipe in a blueprint. Its power doesn't depend on the recipe, so any it crafts will do.
    categories = machine.prototype.get("crafting_categories", [])
    quality = getattr(machine, "quality", None) or "normal"
    for name, recipe in recipes.raw.items():
        if recipe.get("category", "crafting") in categories:
            try:
                return effects.machine_rates(machine.name, name, quality=quality, modules=effects.modules_of(machine),
                                             beacons=beacons, research=research).power
            except SpecError:
                continue
    return 0.0


def power_estimate(bp, research: str = "none") -> float:
    """Watts the blueprint draws at full tilt, for breaking footprint ties (power is the brief's tiebreak) and
    nothing else: crafting machines working (effects.entity_rates: quality, modules, the beacons reaching them),
    beacons (effects.beacon_power) and an upper bound per inserter (`inserter_power`). Belts and poles draw none;
    other consumers (drills, labs) aren't counted."""
    targets = checks.beacon_targets(bp)
    watts = 0.0
    for e in bp.entities:
        kind = e.prototype.get("type")
        if "crafting_speed" in e.prototype:
            watts += _machine_power(e, targets.get(e, []), research)
        elif kind == "beacon":
            watts += effects.beacon_power(e)
        elif kind == "inserter":
            watts += inserter_power(e)
    return watts


def _check_request(request) -> None:
    if not isinstance(request, dict):
        raise SpecError(f"a request must be an object like {{\"item\": \"electronic-circuit\", \"rate\": 240}}, "
                        f"got {request!r}")
    item, rate = request.get("item"), request.get("rate")
    if not isinstance(item, str) or not item:
        raise SpecError(f"'item' must be an item name, got {item!r}")
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate) or rate <= 0:
        raise SpecError(f"'rate' must be a number of {item}/s above 0, got {rate!r}")


def _is_burner(machine: str) -> bool:
    return entities.raw.get(machine, {}).get("energy_source", {}).get("type") == "burner"


def _allowed(request: dict, spec: dict) -> bool:
    """False when `spec` uses a burner machine the request doesn't name: burners are tried only on request."""
    named = {request.get(k) for k in MACHINE_KEYS}
    return all(m in named or not _is_burner(m) for k in MACHINE_KEYS if isinstance(m := spec.get(k), str))


def _offers(request: dict) -> tuple[list[dict], list[tuple[str, generators.Skeleton]]]:
    """What the generators offer for `request`: (complete specs from the bespoke generators, (type, skeleton) from
    the skeleton generators). At most one of the two is non-empty: the skeleton generators are left unasked when a
    bespoke one answers, unless the request names a type (that generator alone is asked). Duplicates dropped."""
    named = request.get("type")
    if named is None:
        names = sorted(set(generators.VARIANTS) | set(generators.SKELETONS))
    elif isinstance(named, str):
        generators.get(named)  # SpecError for an unknown type
        names = [named]
    else:
        raise SpecError(f"'type' must be a blueprint type name, got {named!r}")
    specs, seen = [], set()
    for name in names:
        if name in generators.SKELETONS:
            continue
        for spec in generators.VARIANTS.get(name, lambda _: ())(dict(request)):
            if _allowed(request, spec) and (k := _key(spec)) not in seen:
                seen.add(k)
                specs.append(spec)
    skeletons = []
    if named is not None or not specs:
        for name in names:
            for skeleton in generators.SKELETONS.get(name, lambda _: ())(dict(request)):
                if (k := (name, _key(skeleton.spec))) not in seen:
                    seen.add(k)
                    skeletons.append((name, skeleton))
    if not specs and not skeletons:
        searchable = sorted(set(generators.VARIANTS) | set(generators.SKELETONS))
        who = f"type {named!r} makes" if named is not None else "generator makes"
        raise SpecError(f"no {who} {request['rate']:g} {request['item']}/s; the types the optimiser searches are "
                        f"{', '.join(searchable) or 'none'}")
    return specs, skeletons


def _candidate(spec: dict, rejected: list) -> Candidate | None:
    """Build `spec` and measure it; a spec that fails to build goes on `rejected` with why, not raised."""
    try:
        built = build(spec)
    except SpecError as e:
        rejected.append((spec, str(e)))
        return None
    except BuildError as e:
        rejected.append((spec, "; ".join(e.problems)))
        return None
    width, height = footprint(built.blueprint)
    power = power_estimate(built.blueprint, generators.RESEARCH.get(spec["type"], "none"))
    return Candidate(spec, built, width, height, width * height, power)


def _minimal(tunings: list[generators.Tuning]) -> list[generators.Tuning]:
    """The Pareto-minimal tunings: none has another's counts with fewer or equal inserters on every link. Equal
    counts keep the first. Fewer inserters never change the footprint and only cut power, so the rest are dominated."""
    first: dict[tuple, generators.Tuning] = {}
    for t in tunings:
        first.setdefault(tuple(t.counts), t)
    if len({len(c) for c in first}) > 1:
        raise ValueError(f"the tunings of one skeleton must count the same links, got {sorted(first)}")
    return [t for c, t in first.items()
            if not any(o != c and all(a <= b for a, b in zip(o, c)) for o in first)]


class _Harness:
    """Runs ranked candidates in parallel batches, counting the runs against `max_runs` across calls."""

    def __init__(self, pool, evaluator, jobs: int, keep_dir: bool, max_runs: int | None):
        self.pool, self.evaluator, self.jobs, self.keep_dir, self.max_runs = pool, evaluator, jobs, keep_dir, max_runs
        self.runs = 0

    @property
    def exhausted(self) -> bool:
        return self.max_runs is not None and self.runs >= self.max_runs

    def run(self, candidates: list[Candidate], cap: int | None = None) -> Candidate | None:
        """The best-ranked pass among `candidates` (best first), run in batches of `jobs` and stopping at the first
        batch that holds one: every candidate ranked above it has run and failed. At most `cap` runs here."""
        done = 0
        while done < len(candidates):
            size = self.jobs
            if self.max_runs is not None:
                size = min(size, self.max_runs - self.runs)
            if cap is not None:
                size = min(size, cap - done)
            if size <= 0:
                return None
            batch = candidates[done:done + size]
            futures = [self.pool.submit(self.evaluator, c.built, research=generators.RESEARCH.get(c.spec["type"], "none"),
                                        keep_dir=self.keep_dir) for c in batch]
            for c, f in zip(batch, futures):
                c.evaluation = f.result()
            done += len(batch)
            self.runs += len(batch)
            if winner := next((c for c in batch if c.evaluation.verdict.passed), None):
                return winner
        return None


def optimise(request: dict, *, evaluator: Callable | None = None, jobs: int | None = None,
             max_runs: int | None = None, keep_dir: bool = False, skeleton_runs: int | None = None) -> Optimised:
    """The smallest-footprint candidate for `request` that passes the harness (ties: less power), or no winner.

    Builds serially, since pipeline.build records warnings process-wide; a spec that fails to build is rejected,
    not fatal. `WARNING:` notes don't filter: variants are solver-feasible by contract, and the harness decides the
    borderline ones. Then up to `jobs` harness runs at once (default min(8, CPUs)), at most `max_runs` in all. A
    staged search (the module docstring) also takes at most `skeleton_runs` (default SKELETON_RUNS) per skeleton.
    `evaluator(built, research=..., keep_dir=...)` defaults to evaluate.evaluate; research is the type's declared
    generators.RESEARCH. Raises SpecError for a bad request or one no generator makes; harness.HarnessUnavailable
    and harness.HarnessError propagate."""
    _check_request(request)
    for name, value, least in (("jobs", jobs, 1), ("max_runs", max_runs, 0), ("skeleton_runs", skeleton_runs, 1)):
        if value is not None and value < least:
            raise ValueError(f"{name} must be at least {least}, got {value}")
    specs, offered = _offers(request)
    evaluator = evaluator or evaluate
    jobs = jobs or min(MAX_JOBS, os.cpu_count() or 1)
    skeleton_runs = skeleton_runs or SKELETON_RUNS

    rejected: list = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        harness = _Harness(pool, evaluator, jobs, keep_dir, max_runs)
        if not offered:  # the old path: every variant built, then run best-first
            candidates = [c for spec in specs if (c := _candidate(spec, rejected))]
            candidates.sort(key=lambda c: c.rank)
            winner = harness.run(candidates)
            return Optimised(winner, candidates, rejected, harness.runs)
        return _staged(request, offered, harness, skeleton_runs, rejected)


def _staged(request: dict, offered: list[tuple[str, generators.Skeleton]], harness: _Harness, skeleton_runs: int,
            rejected: list) -> Optimised:
    """The staged search over `offered` skeletons (the module docstring's stages 1-3)."""
    bar = RATE_BAR * request["rate"] - 1e-9  # the generators' own 1e-9 slack for float noise
    kept = [(name, s) for name, s in offered if s.bound >= bar and _allowed(request, s.spec)]
    reps = [(c, name, s) for name, s in kept if (c := _candidate(s.spec, rejected))]
    reps.sort(key=lambda r: r[0].rank)
    out = Optimised(None, [], rejected, 0, skeletons=[c for c, _, _ in reps], offered=len(offered),
                    dropped=len(offered) - len(kept))
    for rep, name, skeleton in reps:
        if harness.exhausted:
            break
        tunings = _minimal(list(generators.EXPANDERS[name](skeleton)))
        tuned = [c for t in tunings if _allowed(request, t.spec) and (c := _candidate(t.spec, rejected))]
        tuned.sort(key=lambda c: c.rank)
        for c in tuned:
            if (c.width, c.height) != (rep.width, rep.height):
                out.notes.append(f"{c.spec['type']}: a tuning is {c.width}x{c.height}, not its skeleton's "
                                 f"{rep.width}x{rep.height}, so the skeletons' footprint ranking can't be trusted: "
                                 f"{_key(c.spec)}")
        out.candidates += tuned
        out.tried += 1
        out.winner = harness.run(tuned, cap=skeleton_runs)
        if out.winner:
            break
    out.runs = harness.runs
    return out
