"""Simulate grounded edits against every occurrence path of serious findings."""

from collections import defaultdict
from fractions import Fraction
from itertools import combinations

from app.contracts import (
    Action,
    Analysis,
    BoundingBox,
    FixPlan,
    RecomputeResult,
    Selection,
    TextSpan,
)
from app.contracts.results import ACTION_COSTS
from app.inference.service import Scenario, version

EXACT_LIMIT = 15


def _contains(outer: BoundingBox, inner: BoundingBox) -> bool:
    return (
        outer.x <= inner.x
        and outer.y <= inner.y
        and inner.x + inner.width <= outer.x + outer.width
        and inner.y + inner.height <= outer.y + outer.height
    )


def _crops(box: BoundingBox):
    # Crop parameters describe the retained rectangle. Every cut is flush with
    # an evidence edge and leaves a positive image area.
    right, bottom = box.x + box.width, box.y + box.height
    if right < 1:
        yield (
            BoundingBox(x=right, y=0, width=1 - right, height=1),
            lambda b: b.x + b.width <= right,
        )
    if bottom < 1:
        yield (
            BoundingBox(x=0, y=bottom, width=1, height=1 - bottom),
            lambda b: b.y + b.height <= bottom,
        )
    if box.x > 0:
        yield BoundingBox(x=0, y=0, width=box.x, height=1), lambda b: b.x >= box.x
    if box.y > 0:
        yield BoundingBox(x=0, y=0, width=1, height=box.y), lambda b: b.y >= box.y


def candidates(
    before: RecomputeResult, allowed: frozenset[str] = frozenset(ACTION_COSTS)
) -> list[Action]:
    serious = {i.id for i in before.inferences if i.severity >= 4}
    paths = [p for p in before.paths if p.inference_id in serious]
    targets = {oid for p in paths for oid in p.occurrence_ids}
    by_post = defaultdict(list)
    for clue in before.clues:
        for o in clue.occurrences:
            by_post[o.post_id].append(o)
    actions = {}

    def add(
        kind: str,
        affected: list[str],
        box: BoundingBox | None = None,
        span: TextSpan | None = None,
    ):
        if kind not in allowed or not affected:
            return
        ids = sorted(affected)
        params = box or span
        aid = (
            kind
            + "-"
            + version(repr((post, ids, params.model_dump() if params else None)))
        )
        action = Action(
            id=aid,
            kind=kind,
            post_id=post,
            occurrence_ids=ids,
            cost=ACTION_COSTS[kind],
            box=box,
            span=span,
        )
        # Equivalent cuts keep the largest possible area, then the stable ID.
        key = (kind, post, tuple(ids))
        previous = actions.get(key)
        if (
            previous
            and kind == "crop"
            and (-previous.box.width * previous.box.height, previous.id)
            <= (-box.width * box.height, aid)
        ):
            return
        actions[key] = action

    for post in sorted({pid for p in paths for pid in p.post_ids}):
        items = by_post[post]
        add("remove_post", [o.id for o in items])
        for o in items:
            if o.id not in targets:
                continue
            if o.span:
                add(
                    "caption_edit",
                    [
                        x.id
                        for x in items
                        if x.span
                        and o.span.start <= x.span.start
                        and x.span.end <= o.span.end
                    ],
                    span=o.span,
                )
            elif o.box:
                add(
                    "blur",
                    [x.id for x in items if x.box and _contains(o.box, x.box)],
                    box=o.box,
                )
                for keep, outside in _crops(o.box):
                    affected = [x.id for x in items if x.box and outside(x.box)]
                    # A single-target crop is dominated by its cheaper blur.
                    if (
                        "blur" not in allowed
                        or len(targets.intersection(affected)) >= 2
                    ):
                        add("crop", affected, box=keep)
    return sorted(actions.values(), key=lambda a: a.id)


def compatible(a: Action, b: Action) -> bool:
    if a.post_id != b.post_id:
        return True
    if "remove_post" in {a.kind, b.kind} or a.kind == b.kind == "crop":
        return False
    if a.span and b.span:
        return a.span.end <= b.span.start or b.span.end <= a.span.start
    if a.box and b.box and "crop" in {a.kind, b.kind}:
        return _contains(a.box, b.box) if a.kind == "crop" else _contains(b.box, a.box)
    return True


def _choose(
    actions: list[Action], masks: list[int], targets: dict[str, int]
) -> list[int]:
    all_paths = sum(targets.values())
    if len(actions) > EXACT_LIMIT:
        chosen = []
        remaining = all_paths
        while remaining:
            scores = [
                (
                    -Fraction((mask & remaining).bit_count(), action.cost),
                    -(mask & remaining).bit_count(),
                    action.id,
                    i,
                )
                for i, (action, mask) in enumerate(zip(actions, masks, strict=True))
                if mask & remaining
                and all(compatible(action, actions[j]) for j in chosen)
            ]
            if not scores:
                break
            i = min(scores)[-1]
            chosen.append(i)
            remaining &= ~masks[i]
        # Later edits may subsume an earlier choice.
        for i in reversed(chosen.copy()):
            other = 0
            for j in chosen:
                if j != i:
                    other |= masks[j]
            if masks[i] & ~other == 0:
                chosen.remove(i)
        return sorted(chosen)

    best = None
    chosen = []
    # The exact search uses bit sets for the occurrence paths. If no complete
    # plan exists prefer fewer unresolved findings, then fewer intact paths.
    for size in range(len(actions) + 1):
        for indices in combinations(range(len(actions)), size):
            cost = sum(actions[i].cost for i in indices)
            if best and best[0] == 0 and cost > best[2]:
                continue
            if any(
                not compatible(actions[i], actions[j])
                for i, j in combinations(indices, 2)
            ):
                continue
            remaining = all_paths
            for i in indices:
                remaining &= ~masks[i]
            score = (
                sum(bool(remaining & mask) for mask in targets.values()),
                remaining.bit_count(),
                cost,
                size,
                tuple(actions[i].id for i in indices),
            )
            if best is None or score < best:
                best, chosen = score, list(indices)
    return chosen


def apply_selection(current: Selection, actions: list[Action]) -> Selection:
    return Selection(
        excluded_post_ids=sorted(
            set(current.excluded_post_ids)
            | {a.post_id for a in actions if a.kind == "remove_post"}
        ),
        dismissed_clue_ids=current.dismissed_clue_ids,
        removed_occurrence_ids=sorted(
            set(current.removed_occurrence_ids)
            | {
                oid
                for a in actions
                if a.kind != "remove_post"
                for oid in a.occurrence_ids
            }
        ),
        ordered_post_ids=current.ordered_post_ids,
    )


def solve(
    scenario: Scenario, *, allowed: frozenset[str] = frozenset(ACTION_COSTS)
) -> FixPlan:
    before = scenario.recompute()
    serious = {
        i.id: i.category.replace("_", " ") for i in before.inferences if i.severity >= 4
    }
    paths = [p for p in before.paths if p.inference_id in serious]
    actions = candidates(before, allowed) if scenario.complete else []
    targets = defaultdict(int)
    masks = [0] * len(actions)
    for index, path in enumerate(paths):
        bit = 1 << index
        targets[path.inference_id] |= bit
        for i, action in enumerate(actions):
            if set(action.occurrence_ids).intersection(path.occurrence_ids) or (
                action.kind == "remove_post" and action.post_id in path.post_ids
            ):
                masks[i] |= bit
    chosen = _choose(actions, masks, targets)
    edits = [actions[i] for i in chosen]
    explanations = {}
    for i in chosen:
        labels = sorted(
            {serious[fid] for fid, mask in targets.items() if mask & masks[i]}
        )
        action = actions[i]
        explanations[action.id] = (
            f"{action.kind.replace('_', ' ').capitalize()} on {action.post_id} "
            f"interrupts supporting evidence for {', '.join(labels)}."
        )
    after = scenario.simulate(apply_selection(scenario.selection, edits))
    remaining = {i.id for i in after.inferences}
    plan = FixPlan(
        edit_version=version(before.version + "".join(a.id for a in edits)),
        actions=edits,
        occurrences_affected=sorted({oid for a in edits for oid in a.occurrence_ids}),
        inferences_removed=sorted(
            i.id for i in before.inferences if i.id not in remaining
        ),
        total_cost=sum(a.cost for a in edits),
        approximate=len(actions) > EXACT_LIMIT,
        verified=False,
        after=after.model_dump(include=set(Analysis.model_fields)),
        explanations=explanations,
        unresolved_inference_ids=[i.id for i in after.inferences if i.severity >= 4],
    )
    plan.validate_against(before)
    return plan
