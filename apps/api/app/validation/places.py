"""Literal dates and named residences, with offsets in the original source."""

import re

from app.contracts import TextSpan
from app.extraction.proposals import Rejection

from .normalization import CALENDAR_DAY, calendar_day

_TRAVEL = re.compile(
    r"\b(?:trip|travel(?:ling|ing)?|vacation|holiday|away|fly(?:ing)?|flight|"
    r"depart(?:ure|ing)?|return(?:ing)? (?:home|from)|journey|abroad|getaway)\b",
    re.IGNORECASE,
)
_DATES = re.compile(
    rf"(?<![\w/-])(?P<start>{CALENDAR_DAY})"
    rf"(?:\s*(?:/|[-–—]|\bto\b|\bthrough\b|\buntil\b)\s*(?P<end>{CALENDAR_DAY}))?"
    r"(?![\w/-])",
    re.IGNORECASE,
)


def travel_date(
    text: str, path: str, span: TextSpan | None = None
) -> tuple[str, TextSpan]:
    """Do not accept a single endpoint quoted from a longer range."""
    start, end = (span.start, span.end) if span else (0, len(text))
    matches = [m for m in _DATES.finditer(text) if m.start() < end and m.end() > start]
    if len(matches) != 1:
        raise Rejection("unsupported_claim", path, "expected_one_trip_or_range")
    match = matches[0]
    before, after = text[: match.start()], text[match.end() :]
    if (
        match.start() < start
        or match.end() > end
        or re.search(
            r"\d\s*(?:/|[-–—]|or|and|to|through|until)\s*$", before, re.IGNORECASE
        )
        or re.match(
            r"\s*(?:/|[-–—]|or\b|and\b|to\b|through\b|until\b)\s*\d",
            after,
            re.IGNORECASE,
        )
        or re.match(rf"\s*(?:or|and)\s+{CALENDAR_DAY}", after, re.IGNORECASE)
    ):
        raise Rejection("unsupported_claim", path, "ambiguous_travel_range")
    value = calendar_day(match["start"], path, "travel_date")
    if match["end"]:
        last = calendar_day(match["end"], path, "travel_date")
        if last < value:
            raise Rejection("unsupported_claim", path, "reversed_travel_range")
        value += "/" + last
    return value, TextSpan(start=match.start(), end=match.end())


def trip_context(text: str, token: TextSpan, subject: str) -> bool:
    left = re.split(r"[.!?;\n]", text[: token.start])[-1]
    right = re.split(r"[.!;\n]", text[token.end :])[0]
    context = left + " " + right
    if subject.strip().casefold() == "self" and re.search(
        r"\b(?:my (?:friend|sister|brother|partner)|his|her|their|he|she|they)\b",
        context,
        re.IGNORECASE,
    ):
        return False
    return bool(_TRAVEL.search(context)) and not re.search(
        r"\b(?:born|birthday|birth|DOB|not|never|cancelled|canceled|maybe|possibly|if|"
        r"deadline|registration|payment|passed away)\b|n['’]t\b|\?",
        context,
        re.IGNORECASE,
    )


_NAME = r"[^\W\d_]+(?:['’\-][^\W\d_]+)*"
_PLACE = rf"(?P<place>{_NAME}(?:[ \t]+{_NAME}){{0,4}})"
_LEAD = r"(?:^|(?<=[.!;\n]))[^\w\n\"'‘’“”]*"
_RESIDENCES = (
    re.compile(
        _LEAD + rf"(?i:(?:I|we) live (?:in|at)|(?:my|our) (?:house|home|apartment) (?:is )?in|"
        rf"my friend (?P<friend>{_NAME}) lives in|(?:I am |I'm |I’m )?home (?:sweet home )?in|"
        r"(?:(?:my|our) )?home (?:base|area)(?: is|:)|(?:my|our) home is) " + _PLACE,
    ),
    re.compile(_LEAD + _PLACE + r" (?i:is (?:my |our )?home)(?=[.!;\n]|$)"),
)
_GENERIC = {
    "town",
    "city",
    "neighborhood",
    "neighbourhood",
    "village",
    "area",
    "home",
    "sign",
    "the",
}


def home_area(caption: str, span: TextSpan, path: str) -> tuple[str, TextSpan, str]:
    candidates = []
    residences: dict[str, set[str]] = {}
    for pattern in _RESIDENCES:
        for match in pattern.finditer(caption):
            start = match.start("place")
            end = start
            for word in re.finditer(_NAME, match["place"]):
                if not word.group()[0].isupper():
                    break
                end = start + word.end()
            if end <= start:
                continue
            name = caption[start:end]
            if name.casefold() in _GENERIC or re.match(
                r"\s*(?:/|&|or\b|and\b|\?|not\b|instead\b|if\b|of\b|the\b)",
                caption[end:],
                re.IGNORECASE,
            ):
                continue
            friend = match.groupdict().get("friend")
            if friend and (
                not friend[0].isupper() or friend.casefold() in {"self", "unknown"}
            ):
                continue
            owner = friend or "self"
            residences.setdefault(owner.casefold(), set()).add(name.casefold())
            if end <= span.start or start >= span.end:
                continue
            if start < span.start or end > span.end:
                raise Rejection("unsupported_claim", path, "partial_home_area")
            candidates.append((name, TextSpan(start=start, end=end), owner))
    if len(candidates) != 1 or len(residences[candidates[0][2].casefold()]) != 1:
        raise Rejection("unsupported_claim", path, "ambiguous_home_area")
    return candidates[0]
