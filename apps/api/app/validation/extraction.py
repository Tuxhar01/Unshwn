"""Bind extractor output to local sources before making it available for reasoning."""

from collections.abc import Sequence

from app.contracts import BoundingBox, ExtractedClue, ExtractionResult, Occurrence, Post
from app.extraction.ocr import OcrResult
from app.extraction.proposals import Rejection

from .normalization import birth_date


def _overlap(a: BoundingBox, b: BoundingBox) -> float:
    width = min(a.x + a.width, b.x + b.width) - max(a.x, b.x)
    height = min(a.y + a.height, b.y + b.height) - max(a.y, b.y)
    intersection = max(width, 0) * max(height, 0)
    return intersection / (a.width * a.height + b.width * b.height - intersection)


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
        box = first.box
        if count > 1:
            x, y = min(w.box.x for w in words), min(w.box.y for w in words)
            box = BoundingBox(
                x=x,
                y=y,
                width=max(w.box.x + w.box.width for w in words) - x,
                height=max(w.box.y + w.box.height for w in words) - y,
            )
        if _overlap(source.box, box) >= 0.5:
            matches.append(box)
    if len(matches) != 1:
        raise Rejection("evidence_mismatch", path + ".box", "unconfirmed_ocr_location")
    return matches[0]


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def validate_extraction(
    raw: str | ExtractionResult, post: Post, ocr: OcrResult
) -> tuple[ExtractionResult, list[ExtractedClue]]:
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
    trusted, tentative = [], []
    for index, clue in enumerate(result.clues):
        clue.id = prefix + clue.id
        visual = False
        normalized_date = None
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
            if clue.type == "birth_date":
                value, _ = birth_date(source.evidence_text, path + ".evidence_text")
                supported = (supported or clue.normalized_value == value) and (
                    normalized_date is None or normalized_date == value
                )
                normalized_date = value
            if not supported:
                raise Rejection(
                    "unsupported_claim",
                    f"$.clues[{index}].normalized_value",
                    "unsupported_normalized_value",
                )
        if normalized_date is not None:
            clue.normalized_value = normalized_date
        if visual and any(o.legibility != "illegible" for o in clue.occurrences):
            raise Rejection(
                "unsupported_claim", f"$.clues[{index}]", "mixed_visual_sources"
            )
        (tentative if visual else trusted).append(clue)

    for fact in result.contextual_evidence:
        fact.id = prefix + fact.id
        fact.occurrence_ids = [prefix + oid for oid in fact.occurrence_ids]
    # Revalidation also rejects facts depending on quarantined visual observations.
    confirmed = ExtractionResult(
        post_id=post.id, clues=trusted, contextual_evidence=result.contextual_evidence
    )
    confirmed.validate_against(post)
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
