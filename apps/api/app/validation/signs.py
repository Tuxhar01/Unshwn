"""Bind a direct reference to a sign to one legible label on the same post."""

import re
from typing import Literal

from pydantic import Field

from app.contracts import ExtractedClue, ExtractionResult, Occurrence, Post, TextSpan
from app.contracts.evidence import Contract
from app.extraction.ocr import OcrResult

from .extraction import validate_extraction, word_box
from .normalization import specific_institution

_SCHOOL = r"university|college|institute|academy|school|polytechnic"
_AFFILIATION = re.compile(
    r"(?:I (?:study at|attend|am enrolled at)|my (?:first|second|third|fourth|final) year at)"
    rf" the (?P<school>{_SCHOOL})",
    re.IGNORECASE,
)
_SIGN = r" (?:shown |named |pictured )?on (?:this|the|that) sign"
_END = r"(?=[.!](?:\s|$)|$)"
_AREA = r"the (?:town|city|village|neighbou?rhood|district|area)" + _SIGN
# Time modifiers don't introduce another place. Keep the reference itself
# narrow so later place mentions cannot be bound to the sign.
_WHEN = r"(?:before|after) (?:sunrise|sunset|dawn|dusk|work|school|class|lunch|dinner|(?:the |my |our )?(?:(?:morning|evening) )?(?:run|walk|commute))"
_RESIDENCE = re.compile(
    rf"(?:(?:I live|we live|my home is|home(?: sweet home)?|my friend (?P<friend>[^\W\d_]+) lives)"
    rf" in {_AREA}|{_AREA} is (?:my|our) home(?: base)?|"
    rf"(?:I )?grew up in {_AREA}(?:,| and) (?:I )?still live here)"
    rf"(?=(?: {_WHEN})?{_END})",
    re.IGNORECASE,
)
_HOME_TIME = re.compile(rf"(?<=[.!])\s*home {_WHEN}{_END}", re.IGNORECASE)
_SCHOOL_SIGN = re.compile(_SIGN + _END, re.IGNORECASE)
_CONFLICT = re.compile(
    r"\b(?:not|never|no|or|if|maybe|wish|joking|kidding|formerly|moved|another|instead|actually)\b"
    r"|n['’]t\b|\?",
    re.IGNORECASE,
)


class SignContext(Contract):
    kind: Literal["institution", "home_area"]
    subject: str
    span: TextSpan
    image_occurrence_id: str | None = None
    correction: Literal["ocr_institution", "residential_landmark"] | None = None
    references: list[ExtractedClue] = Field(default_factory=list)

    def is_reference(self, clue: ExtractedClue) -> bool:
        # "the town on this sign" provides context, not a second named location.
        return clue.type == self.kind and all(
            o.span and self.span.start <= o.span.start and o.span.end <= self.span.end
            for o in clue.occurrences
        )


def describe_sign(post: Post) -> SignContext | None:
    caption = post.caption
    affiliation = _AFFILIATION.match(caption)
    declaration = affiliation or _RESIDENCE.match(caption)
    if not declaration or _CONFLICT.search(caption):
        return None
    sign = (
        _SCHOOL_SIGN.match(caption, declaration.end()) if affiliation else declaration
    )
    if not sign:
        return None
    tail = caption[sign.end() :]
    if not affiliation:
        tail = _HOME_TIME.sub("", tail)
    if re.search(
        r"\b(?:sign|live|lives|home|study|attend|visiting|staying|temporarily)\b",
        tail,
        re.IGNORECASE,
    ):
        return None
    friend = None if affiliation else declaration["friend"]
    if friend and (not friend[0].isupper() or friend.casefold() in {"unknown", "self"}):
        return None
    return SignContext(
        kind="institution" if affiliation else "home_area",
        subject=friend or "self",
        span=TextSpan(
            start=declaration.start(),
            end=sign.end() + int(caption[sign.end() : sign.end() + 1] in {".", "!"}),
        ),
    )


def bind_sign(
    post: Post, ocr: OcrResult, result: ExtractionResult, context: SignContext | None
) -> SignContext | None:
    """Pipeline only. Never generate a contextual predicate or assume a campus link."""
    if context is None:
        return None
    affiliation = _AFFILIATION.match(post.caption)
    words = ocr.words
    if ocr.status != "ok" or not words or len({w.line for w in words}) != 1:
        return context
    label = " ".join(w.text for w in words)
    if not all(
        re.fullmatch(r"[^\W\d_]+(?:[-’'][^\W\d_]+)*", w.text)
        and (w.text[0].isupper() or w.text in {"of", "the"})
        for w in words
    ):
        return context
    images = [c for c in result.clues if any(o.box for o in c.occurrences)]
    if affiliation:
        # A visiting caption, a generic school label or conflicting evidence is
        # insufficient. Require the exact school kind in a single proper name.
        school = affiliation["school"].casefold()
        name = label.casefold()
        if (
            images
            or not specific_institution(label)
            or not (name.endswith(" " + school) or name.startswith(school + " of "))
            or len(re.findall(rf"\b(?:{_SCHOOL})\b", name)) != 1
            or any(
                c.type == "institution" and not context.is_reference(c)
                for c in result.clues
            )
        ):
            return context
        source = Occurrence(
            id="sign-o",
            post_id=post.id,
            source="image",
            legibility="legible",
            evidence_text=label,
            box=word_box(words),
        )
        institution = ExtractedClue(
            id="sign-c",
            type="institution",
            subject="self",
            normalized_value=label,
            time_context="unknown",
            place_context="unknown",
            occurrences=[source],
        )
        grounded, _ = validate_extraction(
            ExtractionResult(post_id=post.id, clues=[institution]), post, ocr
        )
        result.clues.extend(grounded.clues)
        context.image_occurrence_id = grounded.clues[0].occurrences[0].id
        context.correction = "ocr_institution"
    elif len(images) == 1:
        clue = images[0]
        if (
            clue.type not in {"landmark", "home_area"}
            or len(clue.occurrences) != 1
            or clue.occurrences[0].evidence_text != label
            or clue.subject.casefold() != context.subject.casefold()
            or clue.place_context.casefold() not in {"unknown", label.casefold()}
            or specific_institution(label)
            or re.search(
                rf"\b(?:{_SCHOOL}|bridge|tower|museum|station|monument|park|exit|welcome|sign|stop)\b",
                label,
                re.IGNORECASE,
            )
        ):
            return context
        context.image_occurrence_id = clue.occurrences[0].id
        if clue.type == "landmark":
            clue.type = "home_area"
            context.correction = "residential_landmark"
    return context
