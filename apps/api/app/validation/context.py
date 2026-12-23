"""Local checks on quoted context in the experimental batch response."""

import re

from app.contracts import ExtractionResult, Post, TextSpan
from app.extraction.proposals import Rejection

# A quotation must contain a cue for its own predicate. The inference engine
# separately decides whether that fact applies to a particular support path.
_CUES = {
    "repetition": (
        {"routine_time"},
        (
            r"every(?:day)?|each|daily|weekly|weekdays|weekends|regularly|usually|always|"
            r"(?:mon|tues|wednes|thurs|fri|satur|sun)days"
        ),
    ),
    "place_association": (
        {"routine_time", "institution", "home_area", "landmark"},
        r"campus|home|(?:at|from|to|in|on) [^\W\d_]+",
    ),
    "home_departure": (
        {"home_area", "routine_time"},
        (
            r"(?:leav(?:e|es|ing)|depart(?:ing|s)?(?: from)?|head(?:ing)? out of) "
            r"(?:(?:my|our) )?(?:home|house|place|apartment)|"
            r"(?:leav(?:e|es|ing)|depart(?:ing|s)?)\b[^.!?;\n]{0,60}\bfrom (?:my|our) (?:house|place|apartment)"
        ),
    ),
    "home_return": (
        {"home_area", "routine_time"},
        r"(?:back|return(?:ing|s)?|get(?:ting|s)?|arriv(?:e|ing|es)) (?:back )?home",
    ),
    "household_absence": (
        {"home_area", "travel_date"},
        (
            r"(?:nobody|no one)(?: (?:is|was|will be|stays?|remains?|left|at))* home|"
            r"(?:house|home|apartment|place)\b[^.!?;\n]{0,60}\b(?:is|was|will be|stays?|remains?) (?:empty|vacant|unoccupied)|"
            r"(?:everyone|all of us|whole household) (?:is |are |will be )?(?:away|gone)"
        ),
    ),
    "future_or_ongoing_trip": (
        {"travel_date"},
        r"away|travel(?:ling|ing)?|trip|flight|fly(?:ing)?|abroad|vacation|holiday",
    ),
}
_UNSURE = re.compile(
    r"\b(?:if|maybe|might|never|not|possibly|cancelled|canceled)\b|n['’]t\b|\?",
    re.IGNORECASE,
)


def validate_batch_facts(
    result: ExtractionResult, post: Post, spans: list[TextSpan], aliases: set[str]
) -> dict[str, TextSpan]:
    sources = {o.id: c for c in result.clues for o in c.occurrences}
    anchors = {}
    for i, (fact, span) in enumerate(
        zip(result.contextual_evidence, spans, strict=True)
    ):
        field = f"$.contextual_evidence[{i}]"
        clues = [sources[oid] for oid in fact.occurrence_ids]
        kinds, cue = _CUES[fact.predicate]
        quote = span.slice(post.caption)
        # Check surrounding negation even if the model omitted it from the quote.
        left = re.split(r"[.!?;\n]", post.caption[: span.start])[-1]
        right = re.split(r"[.!;\n]", post.caption[span.end :])[0]
        if (
            not any(c.type in kinds for c in clues)
            or not re.search(rf"\b(?:{cue})\b", quote, re.IGNORECASE)
            or _UNSURE.search(left + quote + right)
        ):
            raise Rejection("unsupported_claim", field, "unsupported_fact")
        owners = {c.subject.strip().casefold() for c in [fact, *clues]} - {"unknown"}
        if len(aliases) == 1 and "self" in owners:
            owners -= aliases
        if len(owners) > 1:
            raise Rejection("unsupported_claim", field, "conflicting_owner")
        anchors[fact.id] = span
    return anchors
