"""The optimiser (M2 piece F): variants -> builds -> ranked by footprint, then power -> harness best-first in batches.

A toy generator (a straight turbo belt of `length` tiles, so its footprint is length x 1) and a fake harness keep
these off the real server; the real end-to-end run is the parent's (docs/m2-plan.md, verification step 7)."""
import inspect
import json
import re
from types import SimpleNamespace

import pytest
from draftsman.entity import new_entity

from blueprint_smith import cli, generators, pipeline
from blueprint_smith import optimise as opt
from blueprint_smith.errors import SpecError
from blueprint_smith.generators import Port
from blueprint_smith.harness import verdict
from blueprint_smith.pipeline import LABEL, build

BELT = "turbo-transport-belt"
EAST = 4
ITEM = "iron-plate"


def toy_line(spec: dict):
    """`length` belts flowing east, input at the west end, output at the east end. `blocked` puts a belt past the
    output end, which pipeline.check_ports rejects."""
    n = spec["length"]
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise SpecError(f"'length' must be a positive integer, got {n!r}")
    entities = [new_entity(BELT, tile_position=(x, 0), direction=EAST) for x in range(n + bool(spec.get("blocked")))]
    ports = [Port("input", ITEM, BELT, (0, 0), EAST, 60.0), Port("output", ITEM, BELT, (n - 1, 0), EAST, 60.0)]
    return entities, [f"toy line of {n}"], ports


def _register(monkeypatch, specs, research="none"):
    """Make `toy_line` the only type with variants; it offers `specs` (a length alone means {"length": n}). The
    toy lines leave out the output's lane balancer (P4), so a line of n is n x 1 tiles."""
    monkeypatch.setattr(pipeline, "balancers", lambda ports: ([], ports))
    monkeypatch.setattr(pipeline, "check_balancers", lambda bp, ports: [])
    specs = [s if isinstance(s, dict) else {"type": "toy_line", "length": s} for s in specs]
    requests = []

    def variants(request):
        requests.append(request)
        return iter(specs) if request["item"] == ITEM else iter(())

    monkeypatch.setitem(generators.REGISTRY, "toy_line", toy_line)
    monkeypatch.setitem(generators.CHECKS, "toy_line", ())
    monkeypatch.setitem(generators.RESEARCH, "toy_line", research)
    monkeypatch.setattr(generators, "VARIANTS", {"toy_line": variants})
    monkeypatch.setattr(generators, "SKELETONS", {})  # the toy is the only generator, whatever the real ones offer
    monkeypatch.setattr(generators, "EXPANDERS", {})
    return requests


class FakeHarness:
    """Passes every line except those whose length is in `failing`; records (length, research, keep_dir) per run."""

    def __init__(self, failing=()):
        self.failing = set(failing)
        self.calls = []

    def __call__(self, built, *, research, keep_dir):
        n = sum(e.name != LABEL for e in built.blueprint.entities)
        self.calls.append((n, research, keep_dir))
        passed = n not in self.failing
        problems = [] if passed else [f"output {ITEM}: line of {n} too slow"]
        verdict = SimpleNamespace(passed=passed, problems=problems, summary=[f"{ITEM}: line of {n}"])
        return SimpleNamespace(verdict=verdict, result=SimpleNamespace(run_dir=None))

    @property
    def lengths(self):
        return sorted(n for n, _, _ in self.calls)


REQUEST = {"item": ITEM, "rate": 60}


def _length(c: opt.Candidate) -> int:
    return c.spec["length"]


def test_picks_the_smallest_passing_footprint(monkeypatch):
    _register(monkeypatch, [5, 3, 4, 2])
    fake = FakeHarness()
    found = opt.optimise(REQUEST, evaluator=fake, jobs=1)
    w = found.winner
    assert (_length(w), w.width, w.height, w.tiles) == (2, 2, 1, 2)
    assert [_length(c) for c in found.candidates] == [2, 3, 4, 5]
    assert found.runs == 1 and fake.lengths == [2]
    assert w.evaluation.verdict.passed and found.candidates[1].evaluation is None
    assert found.rejected == [] and found.variants == 4


def test_a_variant_the_harness_fails_is_passed_over(monkeypatch):
    _register(monkeypatch, [5, 3, 4, 2])
    found = opt.optimise(REQUEST, evaluator=FakeHarness(failing={2}), jobs=1)
    assert _length(found.winner) == 3
    smallest = found.candidates[0]
    assert _length(smallest) == 2 and not smallest.evaluation.verdict.passed
    assert found.runs == 2


def test_power_breaks_a_footprint_tie(monkeypatch):
    # "a" sorts first by JSON, so only the power can put "b" ahead
    _register(monkeypatch, [{"type": "toy_line", "length": 3, "label": label} for label in ("a", "b")])
    monkeypatch.setattr(opt, "power_estimate", lambda bp, research: {"a": 2e6, "b": 1e6}[bp.label])
    found = opt.optimise(REQUEST, evaluator=FakeHarness(), jobs=1)
    assert found.winner.spec["label"] == "b" and found.winner.power == 1e6
    assert [c.spec["label"] for c in found.candidates] == ["b", "a"]
    assert found.runs == 1


def test_equal_footprint_and_power_rank_by_spec(monkeypatch):
    _register(monkeypatch, [{"type": "toy_line", "length": 3, "label": label} for label in ("b", "a")])
    found = opt.optimise(REQUEST, evaluator=FakeHarness(), jobs=1)
    assert [c.spec["label"] for c in found.candidates] == ["a", "b"]


@pytest.mark.parametrize("jobs, failing, runs, winner", [
    (1, {2}, [2, 3], 3),
    (2, {2}, [2, 3], 3),
    (2, {2, 3}, [2, 3, 4, 5], 4),
    (4, {2}, [2, 3, 4, 5], 3),  # 4 and 5 pass in the same batch, but 3 ranks above them
    (8, {2}, [2, 3, 4, 5, 6], 3),
])
def test_batches_stop_once_one_holds_a_pass(monkeypatch, jobs, failing, runs, winner):
    _register(monkeypatch, [2, 3, 4, 5, 6])
    fake = FakeHarness(failing)
    found = opt.optimise(REQUEST, evaluator=fake, jobs=jobs)
    assert fake.lengths == runs and found.runs == len(runs)
    assert _length(found.winner) == winner
    assert [_length(c) for c in found.candidates if c.evaluation is not None] == runs


@pytest.mark.parametrize("jobs, max_runs, runs", [(2, 3, [2, 3, 4]), (4, 1, [2]), (1, 0, [])])
def test_max_runs_caps_the_harness_runs(monkeypatch, jobs, max_runs, runs):
    _register(monkeypatch, [2, 3, 4, 5])
    fake = FakeHarness(failing={2, 3, 4, 5})
    found = opt.optimise(REQUEST, evaluator=fake, jobs=jobs, max_runs=max_runs)
    assert fake.lengths == runs and found.runs == len(runs)
    assert found.winner is None


def test_nothing_passing_means_no_winner(monkeypatch):
    _register(monkeypatch, [2, 3])
    found = opt.optimise(REQUEST, evaluator=FakeHarness(failing={2, 3}), jobs=1)
    assert found.winner is None and found.runs == 2


def test_an_item_no_generator_makes_is_a_spec_error(monkeypatch):
    _register(monkeypatch, [2])
    with pytest.raises(SpecError, match="no generator makes 5 copper-plate/s.*toy_line"):
        opt.optimise({"item": "copper-plate", "rate": 5}, evaluator=FakeHarness())


@pytest.mark.parametrize("request_", [
    None, [], "iron-plate",
    {"rate": 60}, {"item": 7, "rate": 60}, {"item": "", "rate": 60},
    {"item": ITEM}, {"item": ITEM, "rate": 0}, {"item": ITEM, "rate": -1}, {"item": ITEM, "rate": True},
    {"item": ITEM, "rate": "60"}, {"item": ITEM, "rate": float("nan")}, {"item": ITEM, "rate": float("inf")},
])
def test_a_bad_request_is_a_spec_error(monkeypatch, request_):
    _register(monkeypatch, [2])
    fake = FakeHarness()
    with pytest.raises(SpecError):
        opt.optimise(request_, evaluator=fake)
    assert fake.calls == []


def test_other_request_keys_reach_the_variants(monkeypatch):
    requests = _register(monkeypatch, [2])
    opt.optimise({**REQUEST, "quality": "rare"}, evaluator=FakeHarness())
    assert requests == [{**REQUEST, "quality": "rare"}]


def test_a_spec_that_fails_to_build_is_rejected_not_fatal(monkeypatch):
    bad = [
        {"type": "toy_line", "length": 1, "blocked": True},  # BuildError: the output end is blocked
        {"type": "toy_line", "length": 0},  # SpecError from the generator
        {"type": "no_such_type"},  # SpecError from the registry
    ]
    _register(monkeypatch, [*bad, 3, 2])
    found = opt.optimise(REQUEST, evaluator=FakeHarness(), jobs=1)
    assert _length(found.winner) == 2
    assert [spec for spec, _ in found.rejected] == bad
    reasons = [why for _, why in found.rejected]
    assert "output port" in reasons[0] and "length" in reasons[1] and "no_such_type" in reasons[2]
    assert found.variants == 5 and len(found.candidates) == 2


def test_duplicate_variants_run_once(monkeypatch):
    _register(monkeypatch, [3, {"length": 3, "type": "toy_line"}, 4])
    fake = FakeHarness(failing={3})
    found = opt.optimise(REQUEST, evaluator=fake, jobs=1)
    assert found.variants == 2 and fake.lengths == [3, 4]


@pytest.mark.parametrize("research", ["none", "all"])
def test_research_comes_from_the_type(monkeypatch, research):
    _register(monkeypatch, [2, 3], research=research)
    fake = FakeHarness(failing={2})
    opt.optimise(REQUEST, evaluator=fake, jobs=2, keep_dir=True)
    assert [(r, k) for _, r, k in fake.calls] == [(research, True)] * 2


def test_the_default_evaluator_is_evaluate(monkeypatch):
    _register(monkeypatch, [2])
    fake = FakeHarness()
    monkeypatch.setattr(opt, "evaluate", fake)
    assert _length(opt.optimise(REQUEST).winner) == 2
    assert fake.calls == [(2, "none", False)]


def test_harness_errors_propagate(monkeypatch):
    from blueprint_smith import harness
    _register(monkeypatch, [2, 3])

    def unavailable(built, **_):
        raise harness.HarnessUnavailable("no server")

    with pytest.raises(harness.HarnessUnavailable):
        opt.optimise(REQUEST, evaluator=unavailable, jobs=2)


# --- the registry hook (M2c piece D) ---------------------------------------------------------------------------
def _fresh_registry(monkeypatch):
    """Registrations a test makes vanish with it."""
    for table in ("REGISTRY", "CHECKS", "RESEARCH", "VARIANTS", "SKELETONS", "EXPANDERS"):
        monkeypatch.setattr(generators, table, dict(getattr(generators, table)))


def test_skeletons_and_expand_register_as_a_pair(monkeypatch):
    _fresh_registry(monkeypatch)
    for lone in ({"skeletons": lambda request: []}, {"expand": lambda skeleton: []}):
        with pytest.raises(ValueError, match="go together"):
            generators.register("lonely", **lone)
        assert "lonely" not in generators.REGISTRY
    skeletons, expand = (lambda request: []), (lambda skeleton: [])
    assert generators.register("staged", skeletons=skeletons, expand=expand)(toy_line) is toy_line
    assert generators.SKELETONS["staged"] is skeletons and generators.EXPANDERS["staged"] is expand
    assert generators.REGISTRY["staged"] is toy_line and "staged" not in generators.VARIANTS


def test_the_bespoke_generators_stay_on_variants():
    """circuit_block and the furnace columns have no staged hooks: they're the generators the precedence rule
    protects (M2c plan, "Optimiser (D)"). They never gain a skeletons hook."""
    bespoke = {"circuit_block", "smelting_column", "steel_column"}
    assert bespoke <= set(generators.REGISTRY)
    assert not bespoke & (set(generators.SKELETONS) | set(generators.EXPANDERS))


# --- the staged search (M2c piece D) -------------------------------------------------------------------------------
def toy_stage(spec: dict):
    """A generic toy: a line of `length` belts. `grows` makes the count `a` add belts, which a real generator's
    inserter counts must not do (the optimiser notes it). `broken` doesn't build."""
    if spec.get("broken"):
        raise SpecError("a broken skeleton")
    return toy_line({"length": spec["length"] + (spec["a"] - 1 if spec.get("grows") else 0)})


def _skeleton(length: int, bound: float = 100.0, **options) -> generators.Skeleton:
    """The toy skeleton of a line `length` long, its representative at counts (1, 1). `tag` prefixes the label."""
    return generators.Skeleton({"type": "toy_stage", "length": length, "a": 1, "b": 1, **options}, bound)


def _tuned(skeleton: generators.Skeleton, a: int, b: int) -> generators.Tuning:
    spec = {**skeleton.spec, "a": a, "b": b}
    spec["label"] = f"{spec.get('tag', '')}{spec['length']}/{a}/{b}"
    return generators.Tuning(spec, (a, b))


class Hooks:
    """The toy generic generator's skeletons and expand, recording what the optimiser asked. `tunings` maps a
    skeleton's length to the (a, b) counts its expansion yields; the default is the one tuple (1, 1)."""

    def __init__(self, skeletons, tunings=None):
        self.offer, self.tunings = list(skeletons), tunings or {}
        self.requests, self.expanded = [], []

    def skeletons(self, request):
        self.requests.append(request)
        return iter(self.offer)

    def expand(self, skeleton):
        self.expanded.append(skeleton.spec["length"])
        return iter(_tuned(skeleton, a, b) for a, b in self.tunings.get(skeleton.spec["length"], [(1, 1)]))


def _register_staged(monkeypatch, skeletons, tunings=None, bespoke=None):
    """Make `toy_stage` the only generic generator, offering `skeletons`. `bespoke` registers `toy_line` as a
    bespoke one too, answering ITEM with those specs (see `_register`); its variants calls land in `.variants`."""
    hooks = Hooks(skeletons, tunings)
    hooks.variants = _register(monkeypatch, bespoke or [])
    if bespoke is None:
        monkeypatch.setattr(generators, "VARIANTS", {})
    monkeypatch.setitem(generators.REGISTRY, "toy_stage", toy_stage)
    monkeypatch.setitem(generators.CHECKS, "toy_stage", ())
    monkeypatch.setitem(generators.RESEARCH, "toy_stage", "none")
    monkeypatch.setattr(generators, "SKELETONS", {"toy_stage": hooks.skeletons})
    monkeypatch.setattr(generators, "EXPANDERS", {"toy_stage": hooks.expand})
    return hooks


class Labelled:
    """A fake harness that fails the blueprints whose label (the tuning's, "length/a/b") is in `failing`, and
    those of a length in `failing_lengths`; records every label it ran, in order."""

    def __init__(self, failing=(), failing_lengths=()):
        self.failing, self.failing_lengths = set(failing), set(failing_lengths)
        self.labels = []

    def __call__(self, built, *, research, keep_dir):
        label = built.blueprint.label
        self.labels.append(label)
        m = re.match(r"[a-z]*(\d+)/", label)  # a bespoke toy_line has its type's name for a label
        passed = label not in self.failing and not (m and int(m[1]) in self.failing_lengths)
        problems = [] if passed else [f"{label} is too slow"]
        verdict = SimpleNamespace(passed=passed, problems=problems, summary=[f"{label} ran"])
        return SimpleNamespace(verdict=verdict, result=SimpleNamespace(run_dir=None))


def _builds(monkeypatch) -> list[dict]:
    """Specs the optimiser builds, in order."""
    specs, real = [], opt.build

    def counting(spec):
        specs.append(spec)
        return real(spec)

    monkeypatch.setattr(opt, "build", counting)
    return specs


def _lengths(specs) -> list[int]:
    return [s["length"] for s in specs]


def test_the_bar_is_the_harness_output_bar():
    assert opt.RATE_BAR == inspect.signature(verdict.judge).parameters["rate_min"].default == 0.98


@pytest.mark.parametrize("bound, kept", [(98.0, True), (97.99, False), (100.0, True), (240.0, True), (0.0, False)])
def test_a_skeleton_under_98_percent_is_dropped_unbuilt(monkeypatch, bound, kept):
    hooks = _register_staged(monkeypatch, [_skeleton(3, bound)])
    built, fake = _builds(monkeypatch), Labelled()
    found = opt.optimise({"item": ITEM, "rate": 100}, evaluator=fake, jobs=1)
    assert found.offered == 1 and found.dropped == (not kept)
    if kept:
        assert _lengths(built) == [3, 3] and found.winner.spec["length"] == 3  # the representative, then its tuning
    else:
        assert built == [] and hooks.expanded == [] and fake.labels == []
        assert found.winner is None and found.runs == 0 and found.skeletons == []


def test_only_the_best_skeleton_is_expanded_while_it_passes(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(5), _skeleton(3), _skeleton(4)], {3: [(1, 2), (2, 1)]})
    built, fake = _builds(monkeypatch), Labelled()
    found = opt.optimise(REQUEST, evaluator=fake, jobs=8)
    assert hooks.expanded == [3]
    assert [s.spec["length"] for s in found.skeletons] == [3, 4, 5]  # ranked by footprint
    assert (found.offered, found.dropped, found.tried, found.runs) == (3, 0, 1, 2)
    assert sorted(fake.labels) == ["3/1/2", "3/2/1"]
    assert found.winner.spec["length"] == 3 and found.winner.evaluation.verdict.passed
    assert _lengths(built) == [5, 3, 4, 3, 3]  # one representative each, then the best skeleton's two tunings
    assert [c.spec["length"] for c in found.candidates] == [3, 3] and found.variants == 2


def test_skeletons_of_one_footprint_and_power_rank_by_spec(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(3, tag=tag) for tag in "bac"])
    fake = Labelled()
    found = opt.optimise(REQUEST, evaluator=fake, jobs=1)
    assert [s.spec["tag"] for s in found.skeletons] == ["a", "b", "c"]  # the toy draws no power: by JSON
    assert fake.labels == ["a3/1/1"] and hooks.expanded == [3]


def test_power_ranks_skeletons_of_one_footprint(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(3, tag="a", label="a"), _skeleton(3, tag="b", label="b")])
    # a representative's label is its tag; a tuning's starts with it too
    monkeypatch.setattr(opt, "power_estimate", lambda bp, research: {"a": 2e6, "b": 1e6}[bp.label[0]])
    fake = Labelled()
    found = opt.optimise(REQUEST, evaluator=fake, jobs=1)
    assert [s.spec["tag"] for s in found.skeletons] == ["b", "a"]
    assert fake.labels == ["b3/1/1"] and found.winner.spec["tag"] == "b" and hooks.expanded == [3]


def test_only_pareto_minimal_tunings_are_built_and_run(monkeypatch):
    # (1,3), (2,2) and (3,1) are minimal. (2,3) and (3,3) are dominated, (1,4) too, and (1,3) comes twice.
    counts = [(2, 3), (1, 3), (3, 1), (2, 2), (3, 3), (1, 3), (1, 4)]
    _register_staged(monkeypatch, [_skeleton(3)], {3: counts})
    built, fake = _builds(monkeypatch), Labelled(failing={"3/1/3", "3/2/2"})
    found = opt.optimise(REQUEST, evaluator=fake, jobs=8)
    assert sorted(fake.labels) == ["3/1/3", "3/2/2", "3/3/1"]
    assert [(s.get("a"), s.get("b")) for s in built[1:]] == [(1, 3), (3, 1), (2, 2)]  # none of the dominated built
    assert found.winner.spec["label"] == "3/3/1" and found.runs == 3 and len(found.candidates) == 3


def test_minimal_keeps_the_first_of_equal_counts_and_an_empty_expansion_is_fine():
    a, b, c = (generators.Tuning({"n": n}, counts) for n, counts in enumerate([(2, 2), (2, 2), (1, 3)]))
    assert opt._minimal([a, b, c]) == [a, c]
    assert opt._minimal([]) == []


def test_tunings_that_count_different_links_are_a_bug(monkeypatch):
    with pytest.raises(ValueError, match="count the same links"):
        opt._minimal([generators.Tuning({}, (1, 2)), generators.Tuning({}, (1, 2, 3))])


def test_a_skeleton_that_fails_whole_moves_the_search_to_the_next(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(4), _skeleton(3), _skeleton(5)], {3: [(1, 2), (2, 1)]})
    fake = Labelled(failing_lengths={3})
    found = opt.optimise(REQUEST, evaluator=fake, jobs=8)
    assert hooks.expanded == [3, 4]  # 5 never: 4 passed
    assert found.winner.spec["length"] == 4 and (found.tried, found.runs) == (2, 3)
    assert [c.spec["length"] for c in found.candidates] == [3, 3, 4]
    assert [c.evaluation.verdict.passed for c in found.candidates] == [False, False, True]
    assert sorted(fake.labels) == ["3/1/2", "3/2/1", "4/1/1"]


def test_a_skeleton_offered_twice_is_one_skeleton(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(3), _skeleton(4), _skeleton(3)])
    built = _builds(monkeypatch)
    found = opt.optimise(REQUEST, evaluator=Labelled(), jobs=1)
    assert found.offered == 2 and len(found.skeletons) == 2 and hooks.expanded == [3]
    assert _lengths(built) == [3, 4, 3]  # each representative once, then the winner's tuning


def test_a_generator_with_skeletons_is_searched_in_stages_not_through_its_variants(monkeypatch):
    """A type with both hooks is the generic generator: its variants (kept for direct callers) don't make it a
    bespoke one, which would shut the staged search out."""
    hooks = _register_staged(monkeypatch, [_skeleton(3)])
    asked = []
    monkeypatch.setitem(generators.VARIANTS, "toy_stage", lambda request: asked.append(request) or iter([{
        "type": "toy_line", "length": 1}]))
    found = opt.optimise(REQUEST, evaluator=Labelled(), jobs=1)
    assert asked == [] and found.winner.spec["type"] == "toy_stage" and found.offered == 1 and hooks.expanded == [3]


def test_every_skeleton_failing_means_no_winner(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(3), _skeleton(4)])
    found = opt.optimise(REQUEST, evaluator=Labelled(failing_lengths={3, 4}), jobs=2)
    assert found.winner is None and hooks.expanded == [3, 4] and (found.tried, found.runs) == (2, 2)


FIVE = [(1, 5), (2, 4), (3, 3), (4, 2), (5, 1)]


@pytest.mark.parametrize("jobs, cap, runs", [(2, 3, 3), (8, 3, 3), (2, 1, 1), (3, 5, 5), (3, 9, 5)])
def test_a_skeleton_gets_at_most_its_run_cap(monkeypatch, jobs, cap, runs):
    hooks = _register_staged(monkeypatch, [_skeleton(3), _skeleton(4)], {3: FIVE})
    fake = Labelled(failing_lengths={3})
    found = opt.optimise(REQUEST, evaluator=fake, jobs=jobs, skeleton_runs=cap)
    assert hooks.expanded == [3, 4] and found.winner.spec["length"] == 4
    assert found.runs == runs + 1  # the capped skeleton's runs, then the next skeleton's one
    skeleton_3 = [c for c in found.candidates if c.spec["length"] == 3]
    assert [c.evaluation is not None for c in skeleton_3] == [True] * runs + [False] * (5 - runs)


def test_the_default_run_cap_is_per_skeleton(monkeypatch):
    assert opt.SKELETON_RUNS == 16
    monkeypatch.setattr(opt, "SKELETON_RUNS", 2)
    _register_staged(monkeypatch, [_skeleton(3), _skeleton(4)], {3: FIVE})
    fake = Labelled(failing_lengths={3})
    found = opt.optimise(REQUEST, evaluator=fake, jobs=8)
    assert found.runs == 3 and found.winner.spec["length"] == 4


@pytest.mark.parametrize("max_runs, expanded, runs", [(0, [], 0), (2, [3], 2), (4, [3, 4], 4), (9, [3, 4, 5], 9)])
def test_max_runs_counts_across_skeletons(monkeypatch, max_runs, expanded, runs):
    three = [(1, 3), (2, 2), (3, 1)]
    hooks = _register_staged(monkeypatch, [_skeleton(n) for n in (3, 4, 5)], {3: three, 4: three, 5: three})
    found = opt.optimise(REQUEST, evaluator=Labelled(failing_lengths={3, 4, 5}), jobs=2, max_runs=max_runs)
    assert hooks.expanded == expanded and found.runs == runs and found.winner is None


def test_a_skeleton_that_does_not_build_is_rejected_whole(monkeypatch):
    broken = _skeleton(2, broken=True)
    hooks = _register_staged(monkeypatch, [broken, _skeleton(3)])
    found = opt.optimise(REQUEST, evaluator=Labelled(), jobs=1)
    assert found.rejected == [(broken.spec, "a broken skeleton")] and hooks.expanded == [3]
    assert found.winner.spec["length"] == 3 and found.offered == 2 and len(found.skeletons) == 1


def test_a_tuning_that_does_not_build_is_rejected_not_fatal(monkeypatch):
    skeleton = _skeleton(3)
    hooks = _register_staged(monkeypatch, [skeleton], {3: [(1, 2), (2, 1)]})
    real = hooks.expand
    hooks.expand = lambda s: iter([generators.Tuning({**t.spec, "broken": t.counts[0] == 1}, t.counts) for t in real(s)])
    monkeypatch.setitem(generators.EXPANDERS, "toy_stage", hooks.expand)
    found = opt.optimise(REQUEST, evaluator=Labelled(), jobs=1)
    assert [why for _, why in found.rejected] == ["a broken skeleton"]
    assert found.winner.spec["label"] == "3/2/1" and found.variants == 2


def test_a_tuning_of_another_footprint_is_noted(monkeypatch):
    """Inserter counts mustn't change the footprint: the skeletons were ranked on their representatives'."""
    hooks = _register_staged(monkeypatch, [_skeleton(3, grows=True)], {3: [(1, 3), (3, 1)]})
    found = opt.optimise(REQUEST, evaluator=Labelled(), jobs=1)
    (note,) = found.notes
    assert "a tuning is 5x1, not its skeleton's 3x1" in note and '"a": 3' in note
    assert hooks.expanded == [3] and found.winner is not None
    assert opt.optimise(REQUEST, evaluator=Labelled(), jobs=1).notes == found.notes


# precedence: a generic generator's smaller block mustn't beat a bespoke one (the brief's regression rule)
def test_a_bespoke_answer_leaves_the_generic_generator_unasked(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(2)], bespoke=[5])  # the generic block is the smaller
    found = opt.optimise(REQUEST, evaluator=Labelled(), jobs=1)
    assert found.winner.spec["type"] == "toy_line" and _length(found.winner) == 5
    assert hooks.requests == [] and (found.offered, found.tried) == (0, 0)


def test_naming_the_generic_generator_asks_it_alone(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(2)], bespoke=[5])
    found = opt.optimise({**REQUEST, "type": "toy_stage"}, evaluator=Labelled(), jobs=1)
    assert found.winner.spec["type"] == "toy_stage" and found.winner.spec["length"] == 2
    assert hooks.variants == []  # the bespoke generator wasn't asked either
    assert hooks.requests == [{**REQUEST, "type": "toy_stage"}]


def test_naming_the_bespoke_generator_asks_it_alone(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(2)], bespoke=[5])
    found = opt.optimise({**REQUEST, "type": "toy_line"}, evaluator=Labelled(), jobs=1)
    assert found.winner.spec["type"] == "toy_line" and hooks.requests == []


def test_the_generic_generator_answers_what_no_bespoke_one_does(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(2)], bespoke=[5])
    found = opt.optimise({"item": "copper-plate", "rate": 60}, evaluator=Labelled(), jobs=1)  # toy_line makes iron
    assert found.winner.spec["type"] == "toy_stage" and len(hooks.variants) == 1 and len(hooks.requests) == 1


def test_a_bespoke_generator_that_answers_nothing_does_not_block_the_generic_one(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(2)], bespoke=[])
    found = opt.optimise(REQUEST, evaluator=Labelled(), jobs=1)
    assert found.winner.spec["type"] == "toy_stage" and len(hooks.variants) == 1


@pytest.mark.parametrize("type_", ["no_such_type", 7, ["toy_stage"]])
def test_a_request_must_name_a_known_type(monkeypatch, type_):
    _register_staged(monkeypatch, [_skeleton(2)])
    with pytest.raises(SpecError, match="type"):
        opt.optimise({**REQUEST, "type": type_}, evaluator=Labelled())


def test_nothing_offered_is_a_spec_error_naming_the_searched_types(monkeypatch):
    _register_staged(monkeypatch, [])
    with pytest.raises(SpecError, match="no generator makes 60 iron-plate/s.*toy_stage"):
        opt.optimise(REQUEST, evaluator=Labelled())
    with pytest.raises(SpecError, match="type 'toy_stage' makes 60 iron-plate/s"):
        opt.optimise({**REQUEST, "type": "toy_stage"}, evaluator=Labelled())


# burners are tried only when the request names one
BURNER_KEYS = ("product_machine", "intermediate_machine")


@pytest.mark.parametrize("named, kept", [
    ({}, False),
    ({"product_machine": "stone-furnace"}, True),
    ({"product_machine": "steel-furnace"}, False),  # a different burner
    ({"intermediate_machine": "stone-furnace"}, True),  # either role names it
    ({"product_machine": "electric-furnace"}, False),
    ({"fuel": "coal"}, False),
])
@pytest.mark.parametrize("key", BURNER_KEYS)
def test_a_burner_is_tried_only_when_the_request_names_it(monkeypatch, key, named, kept):
    hooks = _register_staged(monkeypatch, [_skeleton(2, **{key: "stone-furnace"}), _skeleton(4, **{key: "electric-furnace"})])
    built = _builds(monkeypatch)
    found = opt.optimise({**REQUEST, **named}, evaluator=Labelled(), jobs=1)
    assert found.winner.spec["length"] == (2 if kept else 4)
    assert found.dropped == (not kept) and hooks.requests == [{**REQUEST, **named}]
    assert (2 in _lengths(built)) == kept


def test_a_burner_added_by_a_tuning_is_dropped_too(monkeypatch):
    skeleton = _skeleton(3)
    hooks = _register_staged(monkeypatch, [skeleton], {3: [(1, 2), (2, 1)]})
    real = hooks.expand
    monkeypatch.setitem(generators.EXPANDERS, "toy_stage", lambda s: iter(
        [generators.Tuning({**t.spec, "product_machine": "steel-furnace" if t.counts[0] == 1 else "assembling-machine-3"},
                           t.counts) for t in real(s)]))
    fake = Labelled()
    opt.optimise(REQUEST, evaluator=fake, jobs=1)
    assert fake.labels == ["3/2/1"]


@pytest.mark.parametrize("machine, burner", [("stone-furnace", True), ("steel-furnace", True),
                                              ("electric-furnace", False), ("assembling-machine-1", False),
                                              ("electromagnetic-plant", False), ("foundry", False), ("not-a-machine", False)])
def test_which_machines_are_burners(machine, burner):
    assert opt._is_burner(machine) is burner


def test_the_request_overrides_reach_the_skeletons_as_given(monkeypatch):
    hooks = _register_staged(monkeypatch, [_skeleton(2)])
    request = {**REQUEST, "product_machine": "assembling-machine-3", "intermediate_machine": "electric-furnace",
               "intermediate": "iron-gear-wheel", "quality": "rare", "fuel": "solid-fuel", "type": "toy_stage"}
    opt.optimise(request, evaluator=Labelled(), jobs=1)
    assert hooks.requests == [request] and hooks.requests[0] is not request  # a copy: a hook can't change the caller's


def test_a_variants_only_generator_takes_the_old_path_unchanged(monkeypatch):
    """Nothing staged: every variant built and ranked, the staged fields left empty."""
    _register(monkeypatch, [4, 2, 3])
    found = opt.optimise(REQUEST, evaluator=FakeHarness(failing={2}), jobs=8)
    assert [_length(c) for c in found.candidates] == [2, 3, 4] and _length(found.winner) == 3
    assert (found.skeletons, found.offered, found.dropped, found.tried, found.notes) == ([], 0, 0, 0, [])


@pytest.mark.parametrize("name, value", [("jobs", 0), ("max_runs", -1), ("skeleton_runs", 0)])
def test_a_bad_option_is_a_value_error(monkeypatch, name, value):
    _register(monkeypatch, [2])
    with pytest.raises(ValueError, match=name):
        opt.optimise(REQUEST, evaluator=FakeHarness(), **{name: value})


# inserter counts are what the staged search expands, so they mustn't change the footprint it ranks on
def _footprint(spec: dict) -> tuple[int, int]:
    return opt.footprint(build(spec).blueprint)


@pytest.mark.parametrize("extra", [{}, {"copper": "north"}, {"beacons": 0}, {"beacons": 1, "copper": "north"}])
def test_circuit_block_inserter_counts_leave_the_footprint_alone(extra):
    few = {"type": "circuit_block", **extra, "iron_inserters": 1, "cable_inserters": 1, "east_inserters": 1,
           "north_inserters": 1}
    many = {**few, "iron_inserters": 4, "cable_inserters": 4, "east_inserters": 4, "north_inserters": 4}
    assert _footprint(few) == _footprint(many)


@pytest.mark.parametrize("extra", [{}, {"plants_per_row": 1}, {"plants_per_row": 3, "east_beacon": True},
                                   {"item": "electronic-circuit", "rate": 100, "plants_per_row": 2}])
def test_plant_array_inserter_counts_leave_the_footprint_alone(extra):
    few = {"type": "plant_array", **extra, "near_inserters": 1, "hand_inserters": 1, "far_inserters": 1,
           "output_inserters": 1}
    # 3 far inserters: an odd row's lone K holds 3, not 4 (plant_array.room_counts)
    many = {**few, "near_inserters": 2, "hand_inserters": 2, "far_inserters": 3, "output_inserters": 2}
    assert _footprint(few) == _footprint(many)


# --- footprint and power on the real circuit block ---------------------------------------------------------------
def test_footprint_of_the_default_circuit_block_is_14_by_14():
    """Leaving out the input labels (P3), the box runs from (-6.9, -4.7) to (6.9, 8.9): collision boxes sit inside
    their tiles, so the edges round out.
    The block is 13 x 11; the output's lane balancer (P4) adds a column east and 3 rows south."""
    assert opt.footprint(build({"type": "circuit_block"}).blueprint) == (14, 14)


def test_footprint_counts_whole_tiles_of_the_belts(monkeypatch):
    _register(monkeypatch, [])
    assert opt.footprint(build({"type": "toy_line", "length": 4}).blueprint) == (4, 1)


def test_power_estimate_of_the_circuit_block_grows_with_an_inserter():
    base = opt.power_estimate(build({"type": "circuit_block"}).blueprint, "all")
    more = opt.power_estimate(build({"type": "circuit_block", "east_inserters": 3}).blueprint, "all")
    assert base > 0
    # the one extra legendary stack inserter is the whole difference
    assert more - base == pytest.approx(opt.inserter_power(new_entity("stack-inserter", quality="legendary")))
    assert more > base


@pytest.mark.parametrize("name, quality, watts", [
    ("stack-inserter", "normal", 1e3 + 60 * (40e3 * 0.04 + 40e3 * 0.1)),  # 337 kW
    ("stack-inserter", "legendary", 1e3 + 60 * (40e3 * 0.04 + 40e3 * 0.1) * 2.5),
    ("inserter", "normal", 0.4e3 + 60 * (5e3 * 0.014 + 5e3 * 0.035)),
    ("burner-inserter", "normal", 0.0),  # burns fuel, draws no power
])
def test_inserter_power_is_its_max_consumption(name, quality, watts):
    assert opt.inserter_power(new_entity(name, quality=quality)) == pytest.approx(watts)


def test_power_estimate_counts_furnaces_without_a_recipe():
    assert opt.power_estimate(build({"type": "smelting_column", "count": 2}).blueprint) > 0


# --- CLI ---------------------------------------------------------------------------------------------------------
def _request(tmp_path, request=REQUEST) -> str:
    path = tmp_path / "request.json"
    path.write_text(json.dumps(request))
    return str(path)


def test_cli_prints_the_winner_and_the_report(tmp_path, monkeypatch, capsys):
    _register(monkeypatch, [4, 2, 3])
    monkeypatch.setattr(cli, "evaluate", FakeHarness(failing={2}))
    assert cli.main(["optimise", _request(tmp_path), "--jobs", "1"]) == 0
    out, err = capsys.readouterr()
    assert out == build({"type": "toy_line", "length": 3}).string + "\n"
    assert "optimise: 3 variant(s), 0 rejected, 2 harness run(s)" in err
    lines = err.splitlines()
    assert any(line.startswith("  2x1 = 2 tiles, 0.00 MW, length=2: FAIL: output iron-plate: line of 2")
               for line in lines)
    assert "  3x1 = 3 tiles, 0.00 MW, length=3: PASS (chosen)" in lines
    assert "4x1" not in err  # never ran
    assert "harness: iron-plate: line of 3" in lines and "toy line of 3" in lines
    assert lines[lines.index("input belts:") + 1] == "  iron-plate: 60.0/s on turbo-transport-belt"  # the one input
    assert not any(line.startswith("optimise: staged") for line in lines)  # the old path says nothing of skeletons
    assert json.loads(err.split("chosen spec:\n")[1].split("\nharness:")[0]) == {"type": "toy_line", "length": 3}


def test_cli_lists_every_input_belt_even_two_of_one_item(tmp_path, monkeypatch, capsys):
    """Two belts may carry the same item (M2c plan, finding 8), so the report goes by belt, not by item. An output is
    no input, and a stacked belt says so."""
    def three_inputs(spec):
        entities, notes, ports = toy_line(spec)
        for y in (3, 6):
            entities += [new_entity("fast-transport-belt", tile_position=(x, y), direction=EAST)
                         for x in range(spec["length"])]
        ports += [Port("input", ITEM, "fast-transport-belt", (0, 3), EAST, 25.5, stack=4),
                  Port("input", "copper-plate", "fast-transport-belt", (0, 6), EAST, 7.31)]
        return entities, notes, ports

    _register(monkeypatch, [3])
    monkeypatch.setitem(generators.REGISTRY, "toy_line", three_inputs)
    monkeypatch.setattr(cli, "evaluate", FakeHarness())
    assert cli.main(["optimise", _request(tmp_path)]) == 0
    lines = capsys.readouterr().err.splitlines()
    at = lines.index("input belts:")
    assert lines[at + 1:at + 4] == ["  iron-plate: 60.0/s on turbo-transport-belt",
                                    "  iron-plate: 25.5/s on fast-transport-belt, stacked 4",
                                    "  copper-plate: 7.3/s on fast-transport-belt"]
    assert lines[at + 4] == "toy line of 3"  # the output port isn't listed: the notes follow


def test_cli_reports_a_staged_search(tmp_path, monkeypatch, capsys):
    _register_staged(monkeypatch, [_skeleton(4), _skeleton(3), _skeleton(2, bound=50.0)], {3: [(1, 2), (2, 1)]})
    monkeypatch.setattr(cli, "evaluate", Labelled(failing_lengths={3}))
    assert cli.main(["optimise", _request(tmp_path), "--jobs", "2", "--skeleton-runs", "1"]) == 0
    out, err = capsys.readouterr()
    lines = err.splitlines()
    assert out == build({"type": "toy_stage", "length": 4, "a": 1, "b": 1, "label": "4/1/1"}).string + "\n"
    # 3 tunings built (skeleton 3's two, then 4's one) and 2 run: the cap leaves one of 3's unrun
    assert lines[0] == "optimise: 3 variant(s), 0 rejected, 2 harness run(s)"
    assert lines[1] == ("optimise: staged, 3 skeleton(s) offered, 1 dropped unbuilt (solver bound under 98%, or a "
                        "burner the request doesn't name), 2 built, 2 expanded and run")
    assert sum("3x1 = 3 tiles" in line and "FAIL: 3/" in line for line in lines) == 1  # 1 run for skeleton 3, capped
    assert any("4x1 = 4 tiles" in line and line.endswith("PASS (chosen)") for line in lines)
    assert "input belts:" in lines


def test_cli_names_both_caps_when_a_staged_search_leaves_variants_unrun(tmp_path, monkeypatch, capsys):
    _register_staged(monkeypatch, [_skeleton(3)], {3: FIVE})
    monkeypatch.setattr(cli, "evaluate", Labelled(failing_lengths={3}))
    assert cli.main(["optimise", _request(tmp_path), "--skeleton-runs", "2", "--jobs", "1"]) == 1
    out, err = capsys.readouterr()
    assert out == "" and "nothing passed the harness; 3 built variant(s) not run (--max-runs or --skeleton-runs)" in err


def test_cli_prints_a_note_about_a_tuning_of_another_footprint(tmp_path, monkeypatch, capsys):
    _register_staged(monkeypatch, [_skeleton(3, grows=True)], {3: [(1, 3), (3, 1)]})
    monkeypatch.setattr(cli, "evaluate", Labelled())
    assert cli.main(["optimise", _request(tmp_path), "--jobs", "1"]) == 0
    assert any(line.startswith("note: toy_stage: a tuning is 5x1, not its skeleton's 3x1") for line in
               capsys.readouterr().err.splitlines())


@pytest.mark.parametrize("option", ["--skeleton-runs", "--max-runs", "--jobs"])
def test_cli_wants_a_positive_run_count(tmp_path, monkeypatch, capsys, option):
    _register(monkeypatch, [2])
    with pytest.raises(SystemExit) as e:
        cli.main(["optimise", _request(tmp_path), option, "0"])
    assert e.value.code == 2 and "must be at least 1" in capsys.readouterr().err


def test_cli_writes_the_string_and_spec_to_files(tmp_path, monkeypatch, capsys):
    _register(monkeypatch, [3, 2])
    monkeypatch.setattr(cli, "evaluate", FakeHarness())
    out_file, spec_file = tmp_path / "bp.txt", tmp_path / "winner.json"
    assert cli.main(["optimise", _request(tmp_path), "-o", str(out_file), "--spec-out", str(spec_file)]) == 0
    assert capsys.readouterr().out == ""
    assert out_file.read_text() == build({"type": "toy_line", "length": 2}).string + "\n"
    assert json.loads(spec_file.read_text()) == {"type": "toy_line", "length": 2}


def test_cli_exits_1_when_nothing_passes(tmp_path, monkeypatch, capsys):
    _register(monkeypatch, [2, 3, 4])
    monkeypatch.setattr(cli, "evaluate", FakeHarness(failing={2, 3, 4}))
    spec_file = tmp_path / "winner.json"
    assert cli.main(["optimise", _request(tmp_path), "--max-runs", "2", "--spec-out", str(spec_file)]) == 1
    out, err = capsys.readouterr()
    assert out == "" and not spec_file.exists()
    assert "nothing passed the harness; 1 built variant(s) not run (--max-runs)" in err


@pytest.mark.parametrize("request_", [{"item": ITEM}, {"item": "copper-plate", "rate": 5}, "not json"])
def test_cli_exits_2_on_a_bad_request(tmp_path, monkeypatch, capsys, request_):
    _register(monkeypatch, [2])
    fake = FakeHarness()
    monkeypatch.setattr(cli, "evaluate", fake)
    path = tmp_path / "request.json"
    path.write_text(request_ if isinstance(request_, str) else json.dumps(request_))
    assert cli.main(["optimise", str(path)]) == 2
    assert "request error" in capsys.readouterr().err and fake.calls == []


def test_cli_exits_3_without_a_harness(tmp_path, monkeypatch, capsys):
    from blueprint_smith import harness
    _register(monkeypatch, [2])

    def unavailable(built, **_):
        raise harness.HarnessUnavailable("run blueprint-smith install-server")

    monkeypatch.setattr(cli, "evaluate", unavailable)
    assert cli.main(["optimise", _request(tmp_path)]) == 3
    assert "harness unavailable" in capsys.readouterr().err


# --- the real flows (real server; skipped without one) -------------------------------------------------------------
# The brief's regression rule: the red pick doesn't change, and the green pick stays circuit_block's 11x11 north layout
# (12x14 with the output's lane balancer, P4), even once a generic generator can also make a green block.
@pytest.fixture(scope="module")
def server():
    from blueprint_smith import harness
    try:
        harness.find_server()
    except harness.HarnessUnavailable as e:
        pytest.skip(f"no headless server: {e}")


@pytest.mark.harness
def test_red_circuits_still_pick_the_two_row_plant_array(server, tmp_path, capsys):
    request = tmp_path / "request.json"
    request.write_text(json.dumps({"item": "advanced-circuit", "rate": 240}))
    assert cli.main(["optimise", str(request)]) == 0
    out, err = capsys.readouterr()
    lines = err.splitlines()
    (chosen,) = [line for line in lines if line.endswith("(chosen)")]
    assert chosen.startswith("  45x21 = 945 tiles, ") and "plants_per_row=4 east_beacon=true" in chosen  # 42x21 + P4
    spec = json.loads(err.split("chosen spec:\n")[1].split("\nharness:")[0])
    assert spec["type"] == "plant_array" and spec["item"] == "advanced-circuit"
    assert out == build(spec).string + "\n"
    # the report names the belts to supply: copper, green circuits and plastic, one belt each
    at = lines.index("input belts:")
    assert sorted(line.split(":")[0].strip() for line in lines[at + 1:at + 4]) == [
        "copper-plate", "electronic-circuit", "plastic-bar"]
    assert any("advanced-circuit: 240." in line and "lanes 120.00/120.00" in line for line in lines)


@pytest.mark.harness
def test_green_circuits_still_pick_circuit_blocks_north_layout(server):
    found = opt.optimise({"item": "electronic-circuit", "rate": 240})
    w = found.winner
    assert w is not None and w.evaluation.verdict.passed
    assert w.spec["type"] == "circuit_block" and w.spec["copper"] == "north"
    assert (w.width, w.height) == (12, 14)  # 11x11 and the output's lane balancer
    (out,) = w.evaluation.result.outputs
    assert out.produced_rate >= 0.98 * 240 and out.lane_rates == pytest.approx([120, 120], rel=0.02)
