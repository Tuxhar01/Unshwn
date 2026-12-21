from datetime import date
from itertools import combinations

import pytest

from app.contracts import BoundingBox, Post, PrivateRecomputeInput, Selection
from app.inference.service import Scenario
from app.intervention.solver import candidates, solve


@pytest.fixture
def data(proof):
    return PrivateRecomputeInput(
        posts=proof["posts"],
        clues=[
            {k: v for k, v in c.items() if k != "dismissed"} for c in proof["clues"]
        ],
    )


def reference(scenario):
    """Small-case oracle. Actually rerun the engine for each feasible subset."""
    options = candidates(scenario.recompute())
    scores = []
    for size in range(len(options) + 1):
        for subset in combinations(options, size):
            remove = [a.post_id for a in subset if a.kind == "remove_post"]
            if any(a.post_id in remove and a.kind != "remove_post" for a in subset):
                continue
            # In these cases the only alternative to an edge crop on a post
            # is blurring the regions the crop already removes.
            if any(
                a.post_id == b.post_id and "crop" in (a.kind, b.kind)
                for a, b in combinations(subset, 2)
            ):
                continue
            affected = {oid for a in subset for oid in a.occurrence_ids}
            result = scenario.simulate(
                Selection(
                    excluded_post_ids=remove, removed_occurrence_ids=sorted(affected)
                )
            )
            if not any(i.severity >= 4 for i in result.inferences):
                scores.append(
                    (sum(a.cost for a in subset), size, sorted(a.id for a in subset))
                )
    return min(scores)


@pytest.mark.parametrize("layout", ["separate", "nested", "edge", "three", "shared"])
def test_exact_cost_and_ties_match_independent_reference(data, layout):
    contact = data.clues[0]
    card, poster = contact.occurrences
    if layout in {"nested", "edge"}:
        poster.post_id = card.post_id
        if layout == "nested":
            poster.box = BoundingBox(x=0.2, y=0.65, width=0.1, height=0.03)
    if layout == "three":
        contact.occurrences.append(
            card.model_copy(update={"id": "o3", "post_id": "p5"})
        )
    if layout == "shared":
        # One blur affects both observations of the same region.
        data.clues.append(
            contact.model_copy(
                update={
                    "id": "other",
                    "type": "identifier",
                    "occurrences": [card.model_copy(update={"id": "copy"})],
                }
            )
        )
    scenario = Scenario(data, as_of=date(2026, 12, 21))
    plan = solve(scenario)
    assert (
        plan.total_cost,
        len(plan.actions),
        [a.id for a in plan.actions],
    ) == reference(scenario)
    assert not plan.approximate and not plan.unresolved_inference_ids
    if layout == "nested":
        assert plan.total_cost == 1 and set(plan.occurrences_affected) == {
            card.id,
            poster.id,
        }
    if layout == "edge":
        (crop,) = plan.actions
        assert crop.kind == "crop" and plan.total_cost == 2
        for o in contact.occurrences:
            b, k = o.box, crop.box
            assert (
                b.x + b.width <= k.x
                or k.x + k.width <= b.x
                or b.y + b.height <= k.y
                or k.y + k.height <= b.y
            )
    if layout == "three":
        assert len(plan.actions) == 1 and plan.actions[0].kind == "caption_edit"
    if layout == "shared":
        assert "copy" in plan.occurrences_affected


def test_tie_breaks_by_stable_id_regardless_of_input_order(data):
    contact, birth, _ = data.clues
    contact.occurrences = contact.occurrences[:1]
    birth.occurrences = [
        contact.occurrences[0].model_copy(
            update={
                "id": "birthday",
                "post_id": "p3",
                "evidence_text": birth.normalized_value,
            }
        )
    ]
    scenario = Scenario(data, as_of=date(2026, 12, 21))
    options = [a for a in candidates(scenario.recompute()) if a.kind == "blur"]
    assert len(options) == 2 and solve(scenario).actions == [
        min(options, key=lambda a: a.id)
    ]
    data.clues.reverse()
    data.posts.reverse()
    assert solve(scenario) == solve(Scenario(data, as_of=scenario.as_of))


@pytest.mark.parametrize(("post_count", "approximate"), [(7, False), (8, True)])
def test_exact_cutoff_and_rechecked_deterministic_greedy(data, post_count, approximate):
    contact = data.clues[0]
    data.posts.extend(
        Post(id=f"p{i}", order=i, image_ref=f"image{i}.png", caption="")
        for i in range(6, post_count + 1)
    )
    contact.occurrences.extend(
        contact.occurrences[0].model_copy(update={"id": f"o{i}", "post_id": f"p{i}"})
        for i in range(3, post_count + 1)
    )
    scenario = Scenario(data, as_of=date(2026, 12, 21))
    assert len(candidates(scenario.recompute())) == 2 * post_count + 1
    plan = solve(scenario)
    assert plan.approximate is approximate and plan.total_cost == 3
    assert not plan.after.inferences and not plan.verified
    assert plan == solve(scenario)


def test_impossible_plan_reports_intact_finding(data):
    scenario = Scenario(data, as_of=date(2026, 12, 21))
    result = scenario.recompute()
    plan = solve(scenario, allowed=frozenset())
    assert plan.unresolved_inference_ids == [result.inferences[0].id]
    assert plan.after.exposure_level == "high" and plan.after.run_status == "simulated"
    assert not plan.actions and not plan.inferences_removed and not plan.verified
    removal = solve(scenario, allowed=frozenset({"remove_post"}))
    assert removal.total_cost == 10 and removal.actions[0].post_id == "p3"
    assert len(removal.after.posts) == 4
