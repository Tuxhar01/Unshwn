"""Conservative normalization of already grounded, single-post observations."""

import re
from collections.abc import Sequence
from datetime import date

from app.contracts import ExtractionResult, Post, TextSpan
from app.extraction.proposals import Rejection

_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
_MONTH = "(?:" + "|".join(_MONTHS) + ")"
_DATE = re.compile(
    rf"(?<![\w/-])(?:\d{{4}}[-/]\d{{1,2}}[-/]\d{{1,2}}|\d{{1,2}}[-/]\d{{1,2}}[-/]\d{{4}}"
    rf"|{_MONTH}\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}\s+{_MONTH}\s+\d{{4}})(?![\w/-])",
    re.IGNORECASE,
)


def birth_date(text: str, path: str) -> tuple[str, TextSpan]:
    """Keep offsets relative to the exact quote, even when a date is reformatted."""
    matches = list(_DATE.finditer(text))
    if len(matches) != 1:
        raise Rejection("unsupported_claim", path, "expected_one_birth_date")
    match = matches[0]
    value = match.group()
    try:
        if "/" in value or "-" in value:
            if "/" in value and "-" in value:
                raise ValueError
            a, b, c = re.split("[-/]", value)
            if len(a) == 4:
                year, month, day = int(a), int(b), int(c)
            else:
                first, second, year = int(a), int(b), int(c)
                if 1 <= first <= 12 and 1 <= second <= 12 and first != second:
                    raise Rejection("unsupported_claim", path, "ambiguous_birth_date")
                day, month = max(first, second), min(first, second)
        else:
            a, b, c = value.replace(",", "").split()
            name, number = (b, a) if a.isdigit() else (a, b)
            year, month, day = int(c), _MONTHS.index(name.title()) + 1, int(number)
        normalized = date(year, month, day).isoformat()
    except Rejection:
        raise
    except ValueError:
        raise Rejection("unsupported_claim", path, "invalid_birth_date") from None
    return normalized, TextSpan(start=match.start(), end=match.end())


_INSTITUTION = {
    "university",
    "college",
    "institute",
    "academy",
    "school",
    "polytechnic",
}
_GROUP_LABELS = {
    "club",
    "society",
    "association",
    "union",
    "council",
    "group",
    "team",
    "department",
    "office",
}
_GENERIC = _INSTITUTION | {
    "a",
    "an",
    "the",
    "of",
    "at",
    "my",
    "our",
    "and",
    "for",
    "in",
    "campus",
    "student",
    "students",
    "alumni",
    "public",
    "private",
    "community",
    "primary",
    "middle",
    "secondary",
    "high",
    "local",
}


def specific_institution(text: str) -> bool:
    """Require a named institution, keeping group labels and descriptors tentative."""
    tokens = re.findall(r"[^\W\d_]+", text)
    words = {word.casefold() for word in tokens}
    if not words & _INSTITUTION or words & _GROUP_LABELS:
        return False
    return any(
        len(word) > 1 and word[0].isupper() and word.casefold() not in _GENERIC
        for word in tokens
    )


# Only standalone self-introductions can establish an alias. Mentions in other
# people's statements, email addresses and OCR are never identity evidence.
_INTRO = re.compile(
    r"(?:^|[.!?]\s+)[^\w\"'“‘]*(?:I['’]m|I am|My name is)\s+"
    r"([^\W\d_]+(?:[-'’ ][^\W\d_]+){0,2})(?=[.!?,\n]|$)",
    re.IGNORECASE,
)
_OWN = {
    "contact": re.compile(
        r"\b(?:my (?:own |personal |work )?(?:e-?mail|phone|number|contact)"
        r"|my (?:[\w-]+ )?contact card"
        r"|(?:contact|email|reach|call) me at)\b",
        re.IGNORECASE,
    ),
    "birth_date": re.compile(
        r"\b(?:I was born|my (?:birthday|birth date|date of birth))\b", re.IGNORECASE
    ),
}
_CONFLICT = re.compile(
    r"\b(?:my (?:friend|sibling|sister|brother|parent|partner|classmate|colleague)|"
    r"his|her|their|not|never)\b|n['’]t\b|\w['’]s\s+(?:email|contact|birthday)",
    re.IGNORECASE,
)


def explicit_ownership(kind: str, caption: str) -> bool:
    return bool(_OWN[kind].search(caption) and not _CONFLICT.search(caption))


def introductions(caption: str) -> list[tuple[str, int, int]]:
    return [
        (match[1].casefold(), match.start(1), match.end(1))
        for match in _INTRO.finditer(caption)
        if all(word[0].isupper() for word in match[1].split())
    ]


def resolve_sources(
    posts: Sequence[Post], results: Sequence[ExtractionResult]
) -> list[ExtractionResult]:
    """Create consolidation copies. Per-post reports retain original subjects and quotes."""
    sources = {p.id: p for p in posts}
    names = {name for post in posts for name, _, _ in introductions(post.caption)}
    alias = next(iter(names)) if len(names) == 1 else None
    resolved = []
    for original in results:
        result = original.model_copy(deep=True)
        post = sources[result.post_id]
        caption = post.caption
        subjects = {}
        for clue in result.clues:
            subject = clue.subject.strip().casefold()
            if clue.type in _OWN and subject in {"self", alias}:
                if len(names) <= 1 and explicit_ownership(clue.type, caption):
                    clue.subject = "self"
                elif subject == "self":
                    clue.subject = "unknown"
                for occurrence in clue.occurrences:
                    subjects[occurrence.id] = clue.subject
            if clue.type == "birth_date":
                for occurrence in clue.occurrences:
                    if occurrence.span is None:
                        continue
                    _, local = birth_date(occurrence.evidence_text, "$.evidence_text")
                    start = occurrence.span.start
                    occurrence.span = TextSpan(
                        start=start + local.start, end=start + local.end
                    )
                    occurrence.evidence_text = occurrence.span.slice(caption)
        for fact in result.contextual_evidence:
            if fact.subject.strip().casefold() in {"self", alias}:
                linked = {subjects.get(oid) for oid in fact.occurrence_ids}
                if linked == {"self"}:
                    fact.subject = "self"
                elif "unknown" in linked:
                    fact.subject = "unknown"
        result.validate_against(post)
        resolved.append(result)
    return resolved
