"""Evaluate grounded occurrence combinations, keeping disjunctions intact."""

from collections import defaultdict
from datetime import date
from hashlib import sha256
from itertools import product

from app.contracts import (
    Clue,
    ContextualEvidence,
    Inference,
    Occurrence,
    Post,
    SupportPath,
)
from app.validation.normalization import specific_institution

# category, left type, right types, severity, statement, missing-context question
RULES = (
    (
        "home_routine_exposure",
        "home_area",
        ("routine_time",),
        5,
        "A recurring departure or return is linked to a home area.",
        "Does this person regularly leave or return to this home at that time?",
    ),
    (
        "possible_household_absence",
        "home_area",
        ("travel_date",),
        5,
        "A current or future trip may leave the household empty.",
        "Is this trip current or upcoming, and will nobody remain at this home?",
    ),
    (
        "campus_schedule_exposure",
        "institution",
        ("routine_time",),
        4,
        "A routine time is linked to this person's institution.",
        "Does this person's routine take place at this institution?",
    ),
    (
        "impersonation_risk",
        "birth_date",
        ("contact", "identifier"),
        4,
        "A birth date and a contact or identifier refer to the same person.",
        "Do this birth date and contact or identifier belong to the same person?",
    ),
    (
        "targeted_phishing_risk",
        "institution",
        ("contact",),
        3,
        "A readable contact and an institution refer to the same person.",
        "Does this contact belong to the person associated with this institution?",
    ),
)


def exposure(severities: list[int]) -> str:
    peak = max(severities, default=0)
    if not peak:
        return "no_rules_triggered"
    return "high" if peak >= 4 else "medium" if peak == 3 else "low"


def key(value: str) -> str:
    return " ".join(value.casefold().split())


def subject(value: str) -> str:
    name = key(value)
    return (
        "unknown"
        if name in {"other", "someone", "they", "friend", "ambiguous"}
        else name
    )


def direct(clue: Clue, occurrence: Occurrence) -> bool:
    if clue.type == "institution" and not specific_institution(clue.normalized_value):
        return False
    return (occurrence.source, occurrence.legibility) in {
        ("image", "legible"),
        ("caption", "explicit"),
    }


def _interval(value: str) -> tuple[date, date] | None:
    first, _, last = value.partition("/")
    try:
        start = date.fromisoformat(first)
        end = date.fromisoformat(last) if last else start
    except ValueError:
        return None
    return (start, end) if start <= end else None


def _period(value: str, today: date) -> str:
    """An ISO day or inclusive interval takes precedence over relative labels."""
    interval = _interval(value)
    if interval is None:
        return value if value in {"future", "ongoing", "past", "current"} else "unknown"
    start, end = interval
    if end < today:
        return "past"
    return "future" if start > today else "ongoing"


def _same_time(a: str, b: str, today: date) -> bool:
    if a == b:
        return True
    first, second = _interval(a), _interval(b)
    if first and second:
        return first[0] <= second[1] and second[0] <= first[1]
    relative = {"past", "current", "future", "ongoing"}
    if a not in relative and b not in relative:
        return False
    x, y = _period(a, today), _period(b, today)
    return x == y or {x, y} == {"current", "ongoing"}


def _requirements(left: Clue, right: Clue, today: date) -> list[tuple[str, ...]] | None:
    """None blocks the link. An empty list needs no additional predicates."""
    if left.type == "birth_date":
        return []
    place, other = key(left.place_context), key(right.place_context)
    start, when = key(left.time_context), key(right.time_context)
    if right.type == "travel_date":
        period = _period(key(right.normalized_value), today)
        timing = _period(when, today)
        if "past" in (period, timing) or start == "past":
            return None
        if "unknown" not in (period, timing) and not _same_time(
            key(right.normalized_value), when, today
        ):
            return None
        required = [("household_absence",)]
        if period == timing == "unknown":
            required.append(("future_or_ongoing_trip",))
        # The destination need not be the home. Match the absence to the home below.
        return required
    if "unknown" not in (place, other) and place != other:
        return None
    if (
        "unknown" not in (start, when)
        and (
            "past" in (start, when)
            or (_interval(start) and _interval(when))
            or (
                start in {"current", "ongoing", "future"}
                and when in {"current", "ongoing", "future"}
            )
        )
        and not _same_time(start, when, today)
    ):
        return None
    if right.type == "contact":
        return []
    if left.type == "home_area":
        return [("repetition",), ("home_departure", "home_return")]
    if "unknown" in (place, other) or place not in key(left.normalized_value):
        return [("place_association",)]
    return []


def _fact_matches(
    fact: ContextualEvidence, left: Clue, right: Clue, a: str, b: str, today: date
) -> bool | None:
    """Require the particular occurrence cited by a fact, never a surviving copy."""
    refs = set(fact.occurrence_ids)
    for clue, oid in ((left, a), (right, b)):
        if oid not in refs and any(o.id in refs for o in clue.occurrences):
            return False
    trip = right.type == "travel_date"
    when, time = key(right.time_context), key(fact.time_context)
    if trip and _period(key(right.normalized_value), today) != "unknown":
        when = key(right.normalized_value)
    if trip and _period(time, today) == "past":
        return False
    if "unknown" not in (time, when) and not _same_time(time, when, today):
        return False
    if b not in refs and (time == "unknown" or when == "unknown"):
        return None
    if fact.predicate == "future_or_ongoing_trip":
        return b in refs
    if fact.predicate in {"repetition", "place_association"} and b not in refs:
        return False
    place = key(fact.place_context)
    locations = {key(left.place_context), place}
    if not trip:
        locations.add(key(right.place_context))
    locations.discard("unknown")
    if len(locations) > 1:
        return False
    if fact.predicate != "repetition":
        if (
            a not in refs
            and key(left.place_context) == "unknown"
            and place != key(left.normalized_value)
        ):
            return None
        if (
            place == "unknown"
            and a not in refs
            and (trip or key(right.place_context) == "unknown")
        ):
            return None
        if b not in refs and place == "unknown":
            return None
    return True


def _scope(posts: list[Post], occurrences: list[Occurrence]) -> str:
    if len(posts) == 1:
        return "single_post"
    if all(o.span for o in occurrences) and len({key(p.caption) for p in posts}) == 1:
        return "repost"
    return "cross_post" if len({p.image_ref for p in posts}) > 1 else "repost"


def evaluate(
    posts: list[Post],
    clues: list[Clue],
    facts: list[ContextualEvidence],
    today: date,
    original_subjects: dict[str, str],
    aliases: dict[str, list[tuple[str, str | None]]],
) -> tuple[list[Inference], list[SupportPath], list[str]]:
    owners = {}
    by_type = defaultdict(list)
    for clue in clues:
        if clue.dismissed:
            continue
        for o in clue.occurrences:
            if direct(clue, o):
                owners[o.id] = (clue, o)
                by_type[clue.type].append((clue, o))
    usable = [f for f in facts if owners.keys() >= set(f.occurrence_ids)]
    alias = next(iter(aliases)) if len(aliases) == 1 else None
    questions = set()
    paths = {}
    details = {}
    for category, kind, partners, severity, statement, question in RULES:
        others = [entry for partner in partners for entry in by_type[partner]]
        has_self = any(subject(c.subject) == "self" for c, _ in by_type[kind])
        missing_context = set()
        supported_pairs = set()
        for (left, a), (right, b) in product(by_type[kind], others):
            people = {
                subject(original_subjects.get(o.id, c.subject))
                for c, o in ((left, a), (right, b))
            }
            if "unknown" in people:
                questions.add(question)
                continue
            # Distinct known subjects conflict unless an active introduction links them.
            if len(people) > 1 and people != {"self", alias}:
                continue
            # Anchor IDs to the same side of the rule for all alternatives.
            # Losing an alias-only partner must not rename an intact named pair.
            person = subject(left.subject)
            if has_self and person == alias:
                person = "self"
            required = _requirements(left, right, today)
            if required is None:
                continue
            if (
                right.type == "routine_time"
                and key(right.time_context) == "unknown"
                and key(right.normalized_value) == "unknown"
            ):
                questions.add(question)
                continue
            choices = []
            for predicates in required:
                options = []
                for fact in usable:
                    if fact.predicate not in predicates:
                        continue
                    if not _fact_matches(fact, left, right, a.id, b.id, today):
                        continue
                    support = {subject(original_subjects.get(fact.id, fact.subject))}
                    support.update(
                        subject(original_subjects.get(oid, owners[oid][0].subject))
                        for oid in fact.occurrence_ids
                    )
                    if "unknown" not in support and (
                        support <= people or support | people <= {"self", alias}
                    ):
                        options.append(fact)
                if not options:
                    missing_context.add((left.id, right.id))
                    break
                choices.append(options)
            else:
                fid = f"{category}-{sha256(person.encode()).hexdigest()[:16]}"
                for selected in product(*choices):
                    times = {key(f.time_context) for f in selected} - {"unknown"}
                    places = {
                        key(f.place_context)
                        for f in selected
                        if f.predicate != "future_or_ongoing_trip"
                    } - {"unknown"}
                    if len(places) > 1 or any(
                        not _same_time(x, y, today) for x in times for y in times
                    ):
                        continue
                    ids = {a.id, b.id}
                    identities = set(people)
                    for fact in selected:
                        ids.update(fact.occurrence_ids)
                        identities.add(
                            subject(original_subjects.get(fact.id, fact.subject))
                        )
                    identities.update(
                        subject(original_subjects.get(i, owners[i][0].subject))
                        for i in ids
                    )
                    posts_needed = {owners[i][1].post_id for i in ids}
                    # A named/self bridge is itself a dependency. Each independent
                    # introduction is an alternative, never borrowed from a later prefix.
                    bridges = aliases[alias] if len(identities) > 1 else [(None, None)]
                    for bridge, name_id in bridges:
                        support = ids | {name_id} if name_id else ids
                        sources = [
                            p for p in posts if p.id in posts_needed or p.id == bridge
                        ]
                        path = SupportPath(
                            inference_id=fid,
                            clue_ids=sorted({owners[i][0].id for i in support}),
                            occurrence_ids=sorted(support),
                            context_ids=sorted(f.id for f in selected),
                            post_ids=[p.id for p in sources],
                            scope=_scope(sources, [owners[i][1] for i in support]),
                        )
                        paths[path.model_dump_json()] = path
                        supported_pairs.add((left.id, right.id))
                        details[fid] = (category, statement, severity)
        # Another occurrence can supply the context for this exact clue pair.
        if missing_context - supported_pairs:
            questions.add(question)
    ordered = [paths[k] for k in sorted(paths)]
    findings = []
    for fid, (category, statement, severity) in sorted(details.items()):
        alternatives = [p for p in ordered if p.inference_id == fid]
        findings.append(
            Inference(
                id=fid,
                category=category,
                statement=statement,
                severity=severity,
                evidence_level="corroborated"
                if any(p.scope == "cross_post" for p in alternatives)
                else "direct",
                support_sets=[
                    list(ids)
                    for ids in sorted({tuple(p.clue_ids) for p in alternatives})
                ],
            )
        )
    return findings, ordered, sorted(questions)
