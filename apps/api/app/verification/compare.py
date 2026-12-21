"""Conservative checks of a completed second pass, independent of extraction IDs."""

from collections import Counter
from dataclasses import dataclass
from unicodedata import normalize

from app.contracts import Action, Analysis, BoundingBox, Inference, RecomputeResult
from app.extraction.ocr import OcrResult
from app.inference.rules import key
from app.redaction.engine import padded, pixels
from app.validation.normalization import introductions


@dataclass(frozen=True)
class Changes:
    removed: list[str]
    remaining: list[str]
    new: list[str]


def _identity(
    analysis: Analysis, finding: Inference, aliases: set[str]
) -> tuple[str, str]:
    supported = {cid for group in finding.support_sets for cid in group}
    people = {key(c.subject) for c in analysis.clues if c.id in supported}
    if len(aliases) == 1:
        people = {"self" if p in aliases else p for p in people}
    return finding.category, next(iter(people)) if len(people) == 1 else "unknown"


def compare(before: Analysis, after: Analysis) -> Changes:
    """Compare rule and subject, regardless of changed IDs or alternative support."""
    if any(a.run_status != "complete" for a in (before, after)):
        raise ValueError("incomplete comparison")
    aliases = {
        name
        for p in [*before.posts, *after.posts]
        for name, _, _ in introductions(p.caption)
    }
    old = {f.id: _identity(before, f, aliases) for f in before.inferences}
    current = {f.id: _identity(after, f, aliases) for f in after.inferences}
    remaining = []
    new = set(current)
    for fid, (category, who) in old.items():
        matches = {
            other
            for other, (rule, person) in current.items()
            if category == rule and (who == person or "unknown" in (who, person))
        }
        if matches:
            remaining.append(fid)
            new -= matches
    return Changes(sorted(set(old) - set(remaining)), sorted(remaining), sorted(new))


def covers_targets(before: RecomputeResult, actions: list[Action]) -> bool:
    targets = {f.id for f in before.inferences if f.severity >= 4}
    affected = {oid for a in actions for oid in a.occurrence_ids}
    paths = [p for p in before.paths if p.inference_id in targets]
    return (
        targets == {p.inference_id for p in paths}
        and bool(targets)
        and all(affected.intersection(p.occurrence_ids) for p in paths)
    )


def _compact(text: str) -> str:
    return "".join(c for c in normalize("NFKC", text).casefold() if c.isalnum())


def residual(
    before: Analysis, after: Analysis, actions: list[Action], ocr: dict[str, OcrResult]
) -> bool:
    affected = {oid for a in actions for oid in a.occurrence_ids}
    targets = {
        c.normalized_value
        for c in before.clues
        if any(o.id in affected for o in c.occurrences)
    }
    fresh = [c.normalized_value for c in after.clues] + [p.caption for p in after.posts]
    fresh.extend(" ".join(w.text for w in reading.words) for reading in ocr.values())
    texts = [_compact(t) for t in fresh]
    return any(
        not _compact(value) or any(_compact(value) in t for t in texts)
        for value in targets
    )


def lost_untouched_evidence(
    before: Analysis, after: Analysis, actions: list[Action]
) -> bool:
    """Check unchanged modalities independently of the edited detail."""
    changed = {(a.post_id, "caption" if a.span else "image") for a in actions}
    names = {
        name
        for p in [*before.posts, *after.posts]
        for name, _, _ in introductions(p.caption)
    }

    def signals(analysis: Analysis) -> Counter:
        return Counter(
            (
                o.post_id,
                o.source,
                c.type,
                key(c.normalized_value),
                "self" if names == {key(c.subject)} else key(c.subject),
            )
            for c in analysis.clues
            for o in c.occurrences
            if (o.post_id, o.source) not in changed
        )

    return bool(signals(before) - signals(after))


def lost_ocr(
    old: OcrResult, new: OcrResult, actions: list[Action], size: tuple[int, int]
) -> bool:
    keep = next(
        (pixels(a.box, size, retain=True) for a in actions if a.kind == "crop"),
        (0, 0, *size),
    )
    masks = [padded(a.box, size) for a in actions if a.kind == "blur"]
    expected = Counter()
    for word in old.words:
        x, y, r, b = pixels(word.box, size)
        if not (keep[0] <= x and keep[1] <= y and r <= keep[2] and b <= keep[3]):
            continue
        if not any(
            x < right and r > left and y < bottom and b > top
            for left, top, right, bottom in masks
        ):
            expected[key(word.text)] += 1
    return bool(expected - Counter(key(w.text) for w in new.words))


def text_in_mask(
    reading: OcrResult,
    mask: BoundingBox,
    size: tuple[int, int],
    crop: BoundingBox | None,
) -> bool:
    """Full-frame OCR may see fragments that an isolated region scan misses."""
    x, y, right, bottom = pixels(mask, size)
    left, top, r, b = pixels(crop, size, retain=True) if crop else (0, 0, *size)
    for word in reading.words:
        wx, wy, wr, wb = pixels(word.box, (r - left, b - top))
        if wx + left < right and wr + left > x and wy + top < bottom and wb + top > y:
            return True
    return False
