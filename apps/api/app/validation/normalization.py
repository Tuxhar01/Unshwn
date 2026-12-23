"""Conservative normalization of already grounded, single-post observations."""

import re
from collections.abc import Sequence
from datetime import date
from typing import Literal, NamedTuple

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
CALENDAR_DAY = (
    rf"(?:\d{{4}}[-/]\d{{1,2}}[-/]\d{{1,2}}|\d{{1,2}}[-/]\d{{1,2}}[-/]\d{{4}}"
    rf"|{_MONTH}\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}\s+{_MONTH}\s+\d{{4}})"
)
_DATE = re.compile(rf"(?<![\w/-]){CALENDAR_DAY}(?![\w/-])", re.IGNORECASE)


def birth_date(text: str, path: str) -> tuple[str, TextSpan]:
    """Keep offsets relative to the exact quote, even when a date is reformatted."""
    matches = list(_DATE.finditer(text))
    if len(matches) != 1:
        raise Rejection("unsupported_claim", path, "expected_one_birth_date")
    match = matches[0]
    return calendar_day(match.group(), path, "birth_date"), TextSpan(
        start=match.start(), end=match.end()
    )


def calendar_day(
    value: str, path: str, kind: Literal["birth_date", "travel_date"]
) -> str:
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
                    raise Rejection("unsupported_claim", path, f"ambiguous_{kind}")
                day, month = max(first, second), min(first, second)
        else:
            a, b, c = value.replace(",", "").split()
            name, number = (b, a) if a.isdigit() else (a, b)
            year, month, day = int(c), _MONTHS.index(name.title()) + 1, int(number)
        normalized = date(year, month, day).isoformat()
    except Rejection:
        raise
    except ValueError:
        raise Rejection("unsupported_claim", path, f"invalid_{kind}") from None
    return normalized


# Match the full token in the original source, including a possible meridiem.
# A quote that omits "PM" or starts in the middle of a clock is insufficient.
_CLOCK = re.compile(
    r"(?<![\w:/+.-])(?P<hour>[0-9]{1,2})(?::(?P<minute>[0-9]{2}))?"
    r"(?P<period>[^\S\n]*(?:[ap]m|[ap]\.m\.?)(?!\w))?+(?![\w:/]|[.,][0-9])",
    re.IGNORECASE,
)
_RANGE_LEFT = re.compile(
    r"\d(?:\s*[ap]\.?m\.?)?\s*(?:[-–—/]|to|or|and)\s*$", re.IGNORECASE
)
_RANGE_RIGHT = re.compile(
    r"\s*(?:(?:[-–—/+]|to|or|and)\s*(?:\d|noon\b|midnight\b)|"
    r"(?:(?:[-–—/+]|or|and)\s*)?[ap]\.?m\b)",
    re.IGNORECASE,
)


def routine_time(
    text: str, path: str, span: TextSpan | None = None
) -> tuple[str, TextSpan]:
    """One literal 24-hour HH:MM or 12-hour clock. Never infer AM/PM from prose."""
    start, end = (span.start, span.end) if span else (0, len(text))
    matches = [
        m
        for m in _CLOCK.finditer(text)
        if m.start() < end and m.end() > start and (m["minute"] or m["period"])
    ]
    if len(matches) != 1:
        raise Rejection("unsupported_claim", path, "expected_one_routine_time")
    clock = matches[0]
    if (
        clock.start() < start
        or clock.end() > end
        or _RANGE_LEFT.search(text[: clock.start()])
        or _RANGE_RIGHT.match(text[clock.end() :])
    ):
        raise Rejection("unsupported_claim", path, "ambiguous_routine_time")

    hour = int(clock["hour"])
    minute = int(clock["minute"] or 0)
    if minute > 59 or hour > 23:
        raise Rejection("unsupported_claim", path, "invalid_routine_time")
    if clock["period"]:
        if not 1 <= hour <= 12:
            raise Rejection("unsupported_claim", path, "invalid_routine_time")
        pm = clock["period"].strip().casefold().startswith("p")
        hour = hour % 12 + (12 if pm else 0)
    elif len(clock["hour"]) != 2:
        raise Rejection("unsupported_claim", path, "ambiguous_routine_time")
    return f"{hour:02d}:{minute:02d}", TextSpan(start=clock.start(), end=clock.end())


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


class CaptionValue(NamedTuple):
    kind: Literal["birth_date", "contact"]
    start: int
    end: int
    subject: str
    value: str

    @property
    def key(self) -> tuple[str, int, int]:
        return self.kind, self.start, self.end


# Match a declaration and its value together. A possessive elsewhere in the
# caption (for instance, a reference to a card) cannot own a different token.
_START = r"(?:^|(?<=[.!;\n]))[^\w\n\"'‘’“”]*"
_END = r"(?=[ \t]*(?:[.!;](?:\s|$)|\n|$))"
_SEPARATOR = r"(?:[ \t]*[:=][ \t]*|[ \t]+)"
_EMAIL = (
    r"[a-zA-Z0-9_+%-]+(?:\.[a-zA-Z0-9_+%-]+)*@"
    r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}"
)
_CONTACT_DECLARATION = re.compile(
    _START
    + r"(?i:my (?:friend (?P<friend>[^\W\d_]+)['’]s )?(?:own |personal |work )?"
    + rf"(?:e-?mail(?: address)?|contact)(?: is)?{_SEPARATOR}|"
    + r"(?:(?:the )?(?:best|easiest|quickest|preferred) way to (?:contact|reach|e-?mail) me"
    + r"(?: is)?|(?:you can |please |feel free to |dms (?:are )?open or )?(?:e-?mail|contact|reach) me)"
    + rf"(?: (?:by|via) e-?mail(?: at)?| at| via)?{_SEPARATOR})"
    + rf"(?P<value>{_EMAIL})"
    + _END
)
# Existing model-only phone contacts still need an exact, explicitly owned value.
_PHONE_DECLARATION = re.compile(
    _START
    + rf"(?:my (?:phone(?: number)?|number)(?: is)?{_SEPARATOR}|call me at[ \t]+)"
    + r"(?P<value>\+?[0-9][0-9 ()-]{5,24}[0-9])"
    + _END,
    re.IGNORECASE,
)


def owned_phone(caption: str, start: int, end: int) -> bool:
    return any(
        match.span("value") == (start, end)
        and 7 <= sum(c.isdigit() for c in match["value"]) <= 15
        and not _DATE.fullmatch(match["value"])
        for match in _PHONE_DECLARATION.finditer(caption)
    )


_BIRTH_DECLARATION = re.compile(
    _START
    + r"(?:I was born|my (?:date of birth|birth ?date|birthday|DOB)(?: is)?"
    + r"|my friend (?P<friend>[^\W\d_]+) was born|(?P<short>born))(?: on)?"
    + rf"{_SEPARATOR}(?P<value>{_DATE.pattern})"
    + r"(?=[ \t,;!.\n]|$)",
    re.IGNORECASE,
)

_DOUBTFUL_BIRTH = re.compile(
    r"\b(?:or|either|between|until|through|maybe|possibly|might|if|not|never|"
    r"incorrect|wrong|fake|example|placeholder|actually|instead|mistake|unsure|"
    r"belongs to|i think|i guess|i believe|kidding|joking|allegedly)\b"
    r"|n['’]t\b|[?/]|\d{4}|^\s*(?:[-–—]|to\b|\d|and\s+\d)",
    re.IGNORECASE,
)
_CORRECTION = re.compile(
    r"^\s*[.!;]\s*(?:actually\b|correction\b|just kidding\b|(?:that|it)(?:'s|’s| is| was)"
    r" (?:not|wrong|incorrect|fake)\b|(?:that|it) (?:is|was)n['’]t\b)",
    re.IGNORECASE,
)


def _birth_suffix_supported(suffix: str) -> bool:
    # A new sentence cannot extend the date token. Reject alternative values,
    # corrections and uncertainty in the rest of the declaration.
    tail = re.split(r"[.!;](?=\s|$)|\n", suffix, maxsplit=1)[0]
    return not _DOUBTFUL_BIRTH.search(tail) and not _CORRECTION.match(
        suffix[len(tail) :]
    )


def caption_values(caption: str) -> list[CaptionValue]:
    """Return only explicit, unambiguous declarations in original code points."""
    values = []
    intros = introductions(caption)
    for pattern in (_CONTACT_DECLARATION, _BIRTH_DECLARATION):
        for match in pattern.finditer(caption):
            friend = match["friend"]
            if friend and (
                not friend[0].isupper() or friend.casefold() in {"self", "unknown"}
            ):
                continue
            owner = friend or "self"
            token = match["value"]
            suffix = caption[match.end("value") :]
            if pattern is _CONTACT_DECLARATION:
                if (
                    len(token) <= 254
                    and len(token.partition("@")[0]) <= 64
                    and not _CORRECTION.match(suffix)
                ):
                    values.append(
                        CaptionValue("contact", *match.span("value"), owner, token)
                    )
                continue
            if not _birth_suffix_supported(suffix):
                continue
            if match["short"]:
                # A standalone "Born ..." needs an immediately preceding introduction.
                if len(intros) != 1 or intros[0][2] > match.start():
                    continue
                if caption[intros[0][2] : match.start()].strip() not in {".", "!", ""}:
                    continue
            try:
                value, _ = birth_date(token, "$.caption")
            except Rejection:
                continue
            values.append(
                CaptionValue("birth_date", *match.span("value"), owner, value)
            )

    # Multiple inconsistent declarations do not establish one person's birthday.
    dates: dict[str, set[str]] = {}
    for item in values:
        if item.kind == "birth_date":
            dates.setdefault(item.subject.casefold(), set()).add(item.value)
    return sorted(
        (
            v
            for v in values
            if v.kind != "birth_date" or len(dates[v.subject.casefold()]) == 1
        ),
        key=lambda v: v.start,
    )


def distinguish_namesakes(
    posts: Sequence[Post],
    results: Sequence[ExtractionResult],
    *,
    friend_signs: frozenset[str] = frozenset(),
) -> None:
    """Keep explicit friends distinct even when a name is also the author's alias."""
    names = {name for post in posts for name, _, _ in introductions(post.caption)}
    if not names:
        return
    for post, result in zip(posts, results, strict=True):
        friends = [
            v
            for v in caption_values(post.caption)
            if v.subject != "self" and v.subject.casefold() in names
        ]
        qualified = {}
        for clue in result.clues:
            # A validated caption residence uses "self" for the author.
            # A named owner there comes from an explicit friend declaration.
            if clue.subject.casefold() in names and any(
                o.id in friend_signs or (clue.type == "home_area" and o.span)
                for o in clue.occurrences
            ):
                clue.subject = f"friend {clue.subject}"
                qualified.update({o.id: clue.subject for o in clue.occurrences})
            for friend in friends:
                if clue.type == friend.kind and any(
                    o.span and o.span.start <= friend.start and friend.end <= o.span.end
                    for o in clue.occurrences
                ):
                    clue.subject = f"friend {friend.subject}"
                    qualified.update({o.id: clue.subject for o in clue.occurrences})
        for fact in result.contextual_evidence:
            owner = qualified.get(fact.occurrence_ids[0])
            if (
                owner
                and owner.casefold() == f"friend {fact.subject.casefold()}"
                and all(qualified.get(oid) == owner for oid in fact.occurrence_ids)
            ):
                fact.subject = owner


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
        declarations = {v.key: v.subject for v in caption_values(caption)}
        subjects = {}
        for clue in result.clues:
            subject = clue.subject.strip().casefold()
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
            if clue.type in _OWN and subject in {"self", alias}:
                owned = all(
                    (
                        declarations.get((clue.type, o.span.start, o.span.end))
                        == "self"
                        or (
                            clue.type == "contact"
                            and owned_phone(caption, o.span.start, o.span.end)
                        )
                    )
                    if o.span
                    else explicit_ownership(clue.type, caption)
                    for o in clue.occurrences
                )
                if len(names) <= 1 and owned:
                    clue.subject = "self"
                elif subject == "self":
                    clue.subject = "unknown"
                for occurrence in clue.occurrences:
                    subjects[occurrence.id] = clue.subject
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
