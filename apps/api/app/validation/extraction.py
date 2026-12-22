"""Bind extractor output to local sources before making it available for reasoning."""

from collections.abc import Sequence
from typing import Literal

from app.contracts import BoundingBox, ExtractedClue, ExtractionResult, Occurrence, Post
from app.extraction.ocr import OcrResult, Word
from app.extraction.proposals import Rejection

from .normalization import (
    CaptionValue,
    birth_date,
    caption_values,
    introductions,
    owned_phone,
    routine_time,
)

CaptionOrigin = Literal["provider", "deterministic", "both"]


def _overlap(a: BoundingBox, b: BoundingBox) -> float:
    width = min(a.x + a.width, b.x + b.width) - max(a.x, b.x)
    height = min(a.y + a.height, b.y + b.height) - max(a.y, b.y)
    intersection = max(width, 0) * max(height, 0)
    return intersection / (a.width * a.height + b.width * b.height - intersection)


def word_box(words: Sequence[Word]) -> BoundingBox:
    if len(words) == 1:
        return words[0].box
    x, y = min(w.box.x for w in words), min(w.box.y for w in words)
    return BoundingBox(
        x=x,
        y=y,
        width=max(w.box.x + w.box.width for w in words) - x,
        height=max(w.box.y + w.box.height for w in words) - y,
    )


def _confirm_text(source: Occurrence, ocr: OcrResult, path: str) -> BoundingBox:
    """Match a contiguous run on one OCR line. Never reuse the proposed geometry."""
    if source.box is None:
        raise Rejection("schema_error", path + ".box", "missing_box")
    tokens = source.evidence_text.split()
    count = len(tokens)
    matches = []
    for start, first in enumerate(ocr.words):
        if first.text != tokens[0]:
            continue
        words = ocr.words[start : start + count]
        if any(word.line != first.line for word in words):
            continue
        if " ".join(w.text for w in words) != source.evidence_text:
            continue
        box = word_box(words)
        if _overlap(source.box, box) >= 0.5:
            matches.append(box)
    if len(matches) != 1:
        raise Rejection("evidence_mismatch", path + ".box", "unconfirmed_ocr_location")
    return matches[0]


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _caption_clue(item: CaptionValue, post: Post, prefix: str) -> ExtractedClue:
    # Span-based IDs distinguish repeats without renumbering provider references.
    suffix = f"{item.start}-{item.end}"
    quote = post.caption[item.start : item.end]
    return ExtractedClue(
        id=f"{prefix}caption-c-{suffix}",
        type=item.kind,
        normalized_value=item.value,
        subject=item.subject,
        time_context=item.value if item.kind == "birth_date" else "unknown",
        place_context="unknown",
        occurrences=[
            Occurrence(
                id=f"{prefix}caption-o-{suffix}",
                post_id=post.id,
                source="caption",
                evidence_text=quote,
                legibility="explicit",
                span={"start": item.start, "end": item.end},
            )
        ],
    )


def _check_owner(
    clue: ExtractedClue, owner: str, names: set[str], path: str, *, enrich: bool
) -> None:
    subject = _normalize(clue.subject)
    if subject == "unknown":
        if enrich and len(clue.occurrences) == 1:
            clue.subject = owner
    elif subject != owner.casefold() and not (owner == "self" and names == {subject}):
        raise Rejection("unsupported_claim", path + ".subject", "conflicting_owner")


def validate_extraction(
    raw: str | ExtractionResult,
    post: Post,
    ocr: OcrResult,
    *,
    supplement: dict[str, CaptionOrigin] | None = None,
) -> tuple[ExtractionResult, list[ExtractedClue]]:
    """Validate both methods. Only the extraction pipeline requests supplementation."""
    result = (
        ExtractionResult.model_validate(raw)
        if isinstance(raw, ExtractionResult)
        else ExtractionResult.model_validate_json(raw)
    )
    if result.post_id != post.id:
        raise Rejection("evidence_mismatch", "$.post_id", "wrong_post")
    # IDs assigned by an adapter are local to each post. Include the length so that
    # combinations of arbitrary IDs and separators cannot alias another post.
    prefix = f"{len(post.id)}-{post.id}-"
    declarations = {v.key: v for v in caption_values(post.caption)}
    names = {name for name, _, _ in introductions(post.caption)}
    matched = set()
    origins = {}
    trusted, tentative = [], []
    for index, clue in enumerate(result.clues):
        clue.id = prefix + clue.id
        visual = False
        canonical = None
        for offset, source in enumerate(clue.occurrences):
            # Gemini proposes one observation per row. Point corrections back
            # to the fields in its input schema, not the generated occurrence.
            path = f"$.clues[{index}]"
            if not isinstance(raw, ExtractionResult):
                path += f".occurrences[{offset}]"
            source.id = prefix + source.id
            if source.source == "caption":
                if source.span is None or source.span.end > len(post.caption):
                    raise Rejection("invalid_span", path + ".span", "outside_caption")
                if source.span.slice(post.caption) != source.evidence_text:
                    raise Rejection(
                        "evidence_mismatch", path + ".span", "quote_does_not_match"
                    )
                if source.legibility != "explicit":
                    raise Rejection(
                        "unsupported_claim", path + ".legibility", "not_explicit"
                    )
            elif source.source == "image" and source.legibility == "legible":
                source.box = _confirm_text(source, ocr, path)
            elif (
                source.source == "image"
                and source.legibility == "illegible"
                and clue.type in {"vehicle", "landmark"}
                and clue.normalized_value == clue.type
            ):
                visual = True
            else:
                raise Rejection(
                    "unsupported_claim", path + ".source", "unsupported_evidence"
                )
            supported = _normalize(clue.normalized_value) == _normalize(
                source.evidence_text
            )
            start, end = 0, len(source.evidence_text)
            if clue.type == "birth_date":
                value, token = birth_date(source.evidence_text, path + ".evidence_text")
                start, end = token.start, token.end
            elif clue.type == "routine_time":
                value, token = routine_time(
                    post.caption if source.span else source.evidence_text,
                    path + ".evidence_text",
                    source.span,
                )
                if source.span:
                    source.span = token
                    source.evidence_text = token.slice(post.caption)
            if clue.type in {"birth_date", "routine_time"}:
                supported = (supported or clue.normalized_value == value) and (
                    canonical is None or canonical == value
                )
                canonical = value
            if not supported:
                raise Rejection(
                    "unsupported_claim",
                    f"$.clues[{index}].normalized_value",
                    "unsupported_normalized_value",
                )
            if source.span is None:
                continue
            origins[source.id] = "provider"
            if clue.type not in {"contact", "birth_date"}:
                continue
            start, end = source.span.start + start, source.span.start + end
            declaration = declarations.get((clue.type, start, end))
            if declaration is None:
                if clue.type == "contact" and owned_phone(post.caption, start, end):
                    _check_owner(clue, "self", names, path, enrich=False)
                    continue
                raise Rejection(
                    "unsupported_claim",
                    path + ".evidence_text",
                    "expected_owned_email"
                    if clue.type == "contact"
                    else "missing_birth_context",
                )
            _check_owner(
                clue, declaration.subject, names, path, enrich=supplement is not None
            )
            matched.add(declaration.key)
            origins[source.id] = "both"
        if canonical is not None:
            clue.normalized_value = canonical
        if visual and any(o.legibility != "illegible" for o in clue.occurrences):
            raise Rejection(
                "unsupported_claim", f"$.clues[{index}]", "mixed_visual_sources"
            )
        (tentative if visual else trusted).append(clue)

    for fact in result.contextual_evidence:
        fact.id = prefix + fact.id
        fact.occurrence_ids = [prefix + oid for oid in fact.occurrence_ids]
    if supplement is not None:
        for key, declaration in declarations.items():
            if key not in matched:
                clue = _caption_clue(declaration, post, prefix)
                trusted.append(clue)
                origins[clue.occurrences[0].id] = "deterministic"
    # Revalidation also rejects facts depending on quarantined visual observations.
    confirmed = ExtractionResult(
        post_id=post.id, clues=trusted, contextual_evidence=result.contextual_evidence
    )
    confirmed.validate_against(post)
    if supplement is not None:
        supplement.update(origins)
    return confirmed, tentative


def merge_clues(results: Sequence[ExtractionResult]) -> list[ExtractedClue]:
    merged: list[ExtractedClue] = []
    by_key = {}
    for result in results:
        for clue in result.clues:
            subject = _normalize(clue.subject)
            context = (_normalize(clue.time_context), _normalize(clue.place_context))
            # A repeat of the author's own contact can stand independently of
            # place and time. Other unresolved contexts stay separate.
            ambiguous = subject in {
                "unknown",
                "other",
                "someone",
                "they",
                "friend",
                "ambiguous",
            }
            if ambiguous or (
                "unknown" in context
                and not (subject == "self" and clue.type == "contact")
            ):
                merged.append(clue)
                continue
            key = (clue.type, _normalize(clue.normalized_value), subject, context)
            if key in by_key:
                by_key[key].occurrences.extend(clue.occurrences)
            else:
                by_key[key] = clue.model_copy(deep=True)
                merged.append(by_key[key])
    return merged
