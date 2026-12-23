"""Experimental extraction uses synthetic inputs and mocked transport only."""

import json
from datetime import date
from io import BytesIO
from unittest.mock import Mock

import pytest
from PIL import Image

from app.contracts import BoundingBox, Post, PrivateDevelopmentInput
from app.extraction import service
from app.extraction.ocr import OcrResult, Word
from app.extraction.proposals import BatchProposal
from app.extraction.providers import BATCH_INSTRUCTION, MockProvider, ProviderError
from app.inference.service import Scenario
from app.validation.extraction import word_box

EMPTY = OcrResult("empty", ())
TODAY = date(2027, 2, 1)


def clue(kind, quote, subject="self", **updates):
    return {
        "type": kind,
        "evidence_text": quote,
        "subject": subject,
        "source": "caption",
        "time_context": "unknown",
        "place_context": "unknown",
    } | updates


def row(pid, *clues, facts=()):
    return {"post_id": pid, "clues": clues, "contextual_evidence": facts}


def response(*rows):
    return json.dumps({"posts": rows})


def fact(text, refs=(0,)):
    return {
        "predicate": "household_absence",
        "subject": "self",
        "time_context": "unknown",
        "place_context": "Linden Quay",
        "occurrence_indices": refs,
        "evidence_text": text,
    }


def inputs(first, second):
    posts = [
        Post(id=pid, order=i, caption=text, image_ref=f"art{i}.png")
        for i, (pid, text) in enumerate([("alpha", first), ("beta", second)], 1)
    ]
    buf = BytesIO()
    Image.new("RGB", (80, 40), "white").save(buf, "PNG")
    return PrivateDevelopmentInput(posts=posts[::-1], fictional_authorized=True), {
        p.image_ref: buf.getvalue() for p in posts
    }


def extract(monkeypatch, batch, replies, readings=(EMPTY, EMPTY), **kwargs):
    monkeypatch.setattr(service, "recognize", Mock(side_effect=readings))
    provider = MockProvider()
    provider.extract = Mock(side_effect=AssertionError("unexpected per-post rollback"))
    provider.generate = Mock(side_effect=replies)
    report = service.extract_batch(*batch, provider, mode="batch", **kwargs)
    assert len(report.requests) == provider.generate.call_count
    return report, provider.generate


def test_multi_post_context_preserves_source_ids_spans_and_deterministic_inference(
    monkeypatch,
):
    first = "🌊 I live in Linden Quay."
    second = "✈️ Our trip is 3 March 2027 through 8 March 2027. Nobody will be home."
    batch = inputs(first, second)
    reply = response(
        row("beta", clue("travel_date", second), facts=[fact("Nobody will be home.")]),
        row("alpha", clue("home_area", first)),
    )
    report, send = extract(monkeypatch, batch, [reply])
    assert report.status == "complete" and report.mode == "batch"
    send.assert_called_once()
    assert send.call_args.kwargs["schema"] == BatchProposal.model_json_schema()
    assert send.call_args.kwargs["instruction"] == BATCH_INSTRUCTION
    assert [p.id for p, _, _ in send.call_args.args[0]] == ["alpha", "beta"]
    assert report.requests[0].post_id is None
    assert all(not run.request_trace for run in report.posts)
    area, trip = report.evidence.clues
    assert area.normalized_value == "Linden Quay"
    assert trip.normalized_value == "2027-03-03/2027-03-08"
    assert area.occurrences[0].span.slice(first) == "Linden Quay"
    assert trip.occurrences[0].span.slice(second) == "3 March 2027 through 8 March 2027"
    (support,) = report.evidence.contextual_evidence
    assert support.occurrence_ids == [trip.occurrences[0].id]
    assert (
        report.posts[1].fact_spans[support.id].slice(second) == "Nobody will be home."
    )
    result = Scenario.from_extraction(batch[0], report, as_of=TODAY).recompute()
    assert [i.category for i in result.inferences] == ["possible_household_absence"]
    assert result.paths[0].post_ids == ["alpha", "beta"]


@pytest.mark.parametrize(
    "bad",
    [
        "not JSON",
        response(),
        response(row("alpha")),
        response(row("alpha"), row("alpha")),
        response(row("alpha"), row("beta"), row("unexpected")),
        response(row("beta"), row("wrong")),
        response(row("alpha"), {"post_id": "beta", "clues": []}),
        response(row("alpha"), row("beta", clue("contact", "my@example.invalid"))),
        response(
            row("alpha"),
            row("beta", clue("travel_date", "2027-02-19", post_id="alpha")),
        ),
        response(
            row("alpha"),
            row("beta", clue("travel_date", "2027-02-19"), facts=[fact("Invented")]),
        ),
        response(
            row("alpha"),
            row(
                "beta",
                clue("travel_date", "2027-02-19"),
                facts=[fact("Nobody home.", [1])],
            ),
        ),
        response(
            row("alpha"),
            row(
                "beta",
                clue("travel_date", "2027-02-19"),
                facts=[fact("Nobody home.", [0, 0])],
            ),
        ),
        response(
            row("alpha"),
            row(
                "beta",
                clue("travel_date", "2027-02-19"),
                facts=[fact("Nobody home.")] * 2,
            ),
        ),
        response(
            row("alpha"),
            row(
                "beta",
                clue("travel_date", "2027-02-19"),
                clue("travel_date", "Away on 2027-02-19"),
            ),
        ),
        response(row("alpha"), row("beta") | {"inferences": []}),
    ],
)
def test_invalid_or_incomplete_response_is_atomic(monkeypatch, bad):
    batch = inputs("My email: my@example.invalid", "Away on 2027-02-19. Nobody home.")
    report, send = extract(monkeypatch, batch, [bad, bad])
    assert send.call_count == 2
    assert report.status == "incomplete" and report.evidence is None
    assert all(r.result is None and not r.caption_origins for r in report.posts)
    assert [i.retry for i in report.batch_request.issues] == ["validation", "exhausted"]
    assert "my@example.invalid" not in report.model_dump_json()
    assert "Invented" not in send.call_args.kwargs["instruction"]
    assert not Scenario.from_extraction(batch[0], report, as_of=TODAY).complete


def test_batch_checks_ocr_against_its_own_post_and_retries_the_whole_group(monkeypatch):
    box = BoundingBox(x=0.2, y=0.3, width=0.4, height=0.1)
    email = "team@example.invalid"
    word = Word(email, box, (1, 1, 1))
    card = clue("contact", email, source="image", box=box.model_dump())
    bad = response(row("alpha"), row("beta", card))
    good = response(row("alpha", card), row("beta"))
    report, send = extract(
        monkeypatch,
        inputs("My email is on this card.", "A garden."),
        [bad, good],
        (OcrResult("ok", (word,)), EMPTY),
    )
    assert send.call_count == 2 and report.status == "complete"
    assert report.batch_request.issues[0].reason == "unconfirmed_ocr_location"
    assert report.evidence.clues[0].occurrences[0].post_id == "alpha"
    assert not report.posts[1].result.clues
    assert service.recognize.call_count == 2


def test_distinct_repeated_evidence_and_caption_ownership(monkeypatch):
    address = "north@example.invalid"
    batch = inputs(
        f"Email me at {address}. My friend Sia was born on 2001-03-19.",
        f"My email: {address}.",
    )
    good = response(row("alpha", clue("contact", address)), row("beta"))
    report, _ = extract(monkeypatch, batch, [good])
    contact, other = report.evidence.clues
    assert [o.post_id for o in contact.occurrences] == ["alpha", "beta"]
    assert [contact.subject, other.subject] == ["self", "Sia"]
    assert (
        not Scenario.from_extraction(batch[0], report, as_of=TODAY)
        .recompute()
        .inferences
    )
    assert set(report.posts[0].caption_origins.values()) == {"both", "deterministic"}


def test_ocr_travel_evidence_is_narrowed_with_both_endpoints(monkeypatch):
    text = "Flight 2027-06-19 to 2027-06-25"
    words = tuple(
        Word(t, BoundingBox(x=i * 0.2, y=0.2, width=0.16, height=0.1), (1, 1, 1))
        for i, t in enumerate(text.split())
    )
    partial = clue(
        "travel_date", words[1].text, source="image", box=words[1].box.model_dump()
    )
    full = clue("travel_date", text, source="image", box=word_box(words).model_dump())
    replies = [response(row("alpha", obs), row("beta")) for obs in [partial, full]]
    report, send = extract(
        monkeypatch,
        inputs("Our itinerary.", "Waiting."),
        replies,
        (OcrResult("ok", words), EMPTY),
    )
    assert send.call_count == 2
    (trip,) = report.evidence.clues
    assert trip.normalized_value == "2027-06-19/2027-06-25"
    (token,) = trip.occurrences
    assert token.box == word_box(words[1:])
    assert token.evidence_text == "2027-06-19 to 2027-06-25"


def test_multiple_contexts_can_cite_one_precise_clock(monkeypatch):
    caption = "I leave home every weekday at 07:15."
    facts = [
        fact(quote) | {"predicate": predicate}
        for predicate, quote in [
            ("home_departure", "I leave home"),
            ("repetition", "every weekday"),
        ]
    ]
    reply = response(
        row("alpha", clue("home_area", "Linden Quay")),
        row("beta", clue("routine_time", "07:15"), facts=facts),
    )
    batch = inputs("Our home base is Linden Quay.", caption)
    report, _ = extract(monkeypatch, batch, [reply])
    assert [s.slice(caption) for s in report.posts[1].fact_spans.values()] == [
        "I leave home",
        "every weekday",
    ]
    analysis = Scenario.from_extraction(batch[0], report, as_of=TODAY).recompute()
    assert [i.category for i in analysis.inferences] == ["home_routine_exposure"]


def test_explicit_friend_residence_cannot_become_an_author_alias(monkeypatch):
    batch = inputs(
        "My name is Tala. I live in North Beach.",
        "My friend Tala lives in Juniper Bay.",
    )
    reply = response(
        row("alpha", clue("home_area", "North Beach", "unknown")),
        row("beta", clue("home_area", "Juniper Bay", "Tala")),
    )
    report, _ = extract(monkeypatch, batch, [reply])
    assert [(c.subject, c.normalized_value) for c in report.evidence.clues] == [
        ("self", "North Beach"),
        ("friend Tala", "Juniper Bay"),
    ]


@pytest.mark.parametrize(
    "sentence,quote,owner",
    [
        ("My house will not be empty.", "My house will not be empty.", "self"),
        ("Maybe nobody will be home.", "nobody will be home", "self"),
        ("I booked my flight.", "my flight", "self"),
        ("The house will be empty.", "The house will be empty.", "Elio"),
    ],
)
def test_quote_alone_cannot_establish_incompatible_or_unsupported_facts(
    monkeypatch, sentence, quote, owner
):
    batch = inputs("Home in Linden Quay.", f"My trip is on 2027-05-22. {sentence}")
    bad = response(
        row("alpha"),
        row(
            "beta",
            clue("travel_date", "2027-05-22"),
            facts=[fact(quote) | {"subject": owner}],
        ),
    )
    report, _ = extract(monkeypatch, batch, [bad, bad])
    assert report.status == "incomplete" and not report.evidence


@pytest.mark.parametrize(
    "caption,valid",
    [
        ("Our trip to the city on that sign.", False),
        ("The village pictured on this sign is our home.", True),
        ("I grew up in the district on this sign and still live here.", True),
        ("Home in the city on that sign.", True),
        ("I live near the city on that sign.", False),
    ],
)
def test_home_label_needs_a_local_residential_link(monkeypatch, caption, valid):
    box = BoundingBox(x=0.2, y=0.3, width=0.4, height=0.1)
    word = Word("Flintmere", box, (1, 1, 1))
    label = clue("home_area", word.text, source="image", box=box.model_dump())
    reply = response(row("alpha", label), row("beta"))
    report, _ = extract(
        monkeypatch,
        inputs(caption, "I live in the city on that sign."),
        [reply, reply],
        (OcrResult("ok", (word,)), EMPTY),
    )
    if valid:
        (area,) = report.evidence.clues
        assert area.normalized_value == word.text and area.occurrences[0].box == box
    else:
        assert report.evidence is None
        assert report.batch_request.issues[0].reason == "unconfirmed_residence"


@pytest.mark.parametrize(
    "phrase,canonical",
    [
        ("2027-03-12", "2027-03-12"),
        ("March 12, 2027", "2027-03-12"),
        ("2027-03-12/2027-03-16", "2027-03-12/2027-03-16"),
        ("12 March 2027 – 16 March 2027", "2027-03-12/2027-03-16"),
        ("2027-03-12 to 2027-03-16", "2027-03-12/2027-03-16"),
    ],
)
def test_travel_values_and_unicode_spans(monkeypatch, phrase, canonical):
    caption = f"🧳 We are away {phrase} for a break."
    reply = response(row("alpha", clue("travel_date", caption)), row("beta"))
    report, _ = extract(monkeypatch, inputs(caption, "Harbour."), [reply])
    (trip,) = report.evidence.clues
    assert trip.normalized_value == canonical
    (token,) = trip.occurrences
    assert token.span.slice(caption) == token.evidence_text == phrase
    assert token.span.start == caption.index(phrase)


@pytest.mark.parametrize(
    "caption,kind,quote",
    [
        ("Away 2027-02-25/2027-02-28.", "travel_date", "2027-02-25"),
        ("Trip 2027-04-30 to 2027-04-18.", "travel_date", "2027-04-30 to 2027-04-18"),
        ("Trip 2027-02-29.", "travel_date", "2027-02-29"),
        ("Away 02/03/2027.", "travel_date", "02/03/2027"),
        ("Travel 2027-03-04 or 2027-04-04.", "travel_date", "2027-03-04"),
        ("Trip March 4, 2027 or April 4, 2027.", "travel_date", "March 4, 2027"),
        ("My friend Ro is away 2027-04-01.", "travel_date", "2027-04-01"),
        ("Trip payment deadline 2027-05-02.", "travel_date", "2027-05-02"),
        ("Registration 2027-03-04.", "travel_date", "2027-03-04"),
        ("I was born on 2000-03-04. Trip later.", "travel_date", "2000-03-04"),
        ("Visiting Willow End.", "home_area", "Willow End"),
        ("I live in Lakefold. I live in Marshdown.", "home_area", "Lakefold"),
        ("Winter Bay neighbours, good morning!", "home_area", "Winter Bay"),
        ("My friend Bo lives in Willow End.", "home_area", "Willow End"),
        ("I live in Willow End or Silverbank.", "home_area", "Willow End"),
        ("I live in Willow End.", "home_area", "Willow"),
        ("I live in the city.", "home_area", "the city"),
    ],
)
def test_unsupported_travel_and_residence_claims_fail_closed(
    monkeypatch, caption, kind, quote
):
    bad = response(row("alpha", clue(kind, quote)), row("beta"))
    report, _ = extract(monkeypatch, inputs(caption, "Other."), [bad, bad])
    assert (
        report.evidence is None and report.batch_request.error == "invalid_extraction"
    )


def test_no_partial_input_or_failed_response_can_count_as_complete(monkeypatch):
    batch = inputs("My DOB: 2000-02-29.", "A walk.")
    failed, send = extract(
        monkeypatch, batch, [ProviderError("provider_failed", "http_503")]
    )
    assert failed.evidence is None and send.call_count == 1
    assert failed.batch_request.issues[0].http_status == 503
    missing, send = extract(
        monkeypatch, batch, [], (EMPTY, OcrResult("low_quality", ()))
    )
    assert missing.status == "incomplete" and missing.evidence is None
    send.assert_not_called()


def test_batch_retry_uses_remaining_budget(monkeypatch):
    clock = 0

    def slow(*args, **kwargs):
        nonlocal clock
        clock = 34
        raise TimeoutError

    monkeypatch.setattr(service, "perf_counter", lambda: clock)
    report, send = extract(monkeypatch, inputs("One.", "Two."), slow)
    assert (
        send.call_count == 1
        and report.batch_request.issues[0].retry == "budget_exhausted"
    )
    assert report.status == "incomplete"


def test_partial_batch_keeps_independent_observations_only(monkeypatch):
    email = "nova@story.example.invalid"
    batch = inputs(
        f"You can reach me at {email}.", "Born 2000-03-04. A trip on 2027-02-24."
    )
    invalid = response(
        row(
            "beta",
            clue("contact", email),
            clue("birth_date", "2000-03-04"),
            clue("travel_date", "2027-02-24"),
            facts=[fact("Born", [0])],
        ),
        row("alpha", clue("contact", email)),
    )
    report, _ = extract(monkeypatch, batch, [invalid, invalid])
    assert report.partial and report.status == "incomplete" and report.evidence is None
    first, second = report.posts
    assert [c.type for c in first.retained_clues] == ["contact"]
    (trip,) = second.retained_clues
    assert trip.type == "travel_date" and trip.occurrences[0].post_id == "beta"
    assert trip.occurrences[0].id.endswith("o2")
    assert not second.fact_spans and second.result is None
    assert not Scenario.from_extraction(batch[0], report, as_of=TODAY).complete
    good = response(row("alpha"), row("beta"))
    recovered, _ = extract(monkeypatch, batch, [invalid, good])
    assert recovered.status == "complete" and not recovered.partial
    assert all(not p.retained_clues for p in recovered.posts)
    assert [c.type for c in recovered.evidence.clues] == ["contact"]


def test_invalid_envelope_cannot_supply_partial_evidence(monkeypatch):
    batch = inputs("I live in Bayfall.", "I live in Rivervale.")
    bad = response(row("alpha", clue("home_area", "Bayfall")), row("alpha"))
    report, _ = extract(monkeypatch, batch, [bad, bad])
    assert report.status == "incomplete" and not report.partial
    assert all(not p.retained_clues for p in report.posts)


def test_batch_rejects_fallback_and_oversize_before_transport(monkeypatch):
    provider = MockProvider()
    provider.name = "groq"
    provider.generate = Mock(side_effect=AssertionError("unexpected request"))
    batch, images = inputs("Museum.", "Another museum.")
    with pytest.raises(ValueError, match="invalid_mode_or_fallback"):
        service.extract_batch(batch, images, provider, mode="batch", fallback=Mock())
    complete = PrivateDevelopmentInput(
        posts=[
            Post(id=f"item{i}", order=i, caption="Sunlight.", image_ref=f"sun{i}.png")
            for i in range(1, 5)
        ],
        fictional_authorized=True,
    )
    pictures = {p.image_ref: images["art1.png"] for p in complete.posts}
    monkeypatch.setattr(service, "recognize", Mock(return_value=EMPTY))
    with pytest.raises(ProviderError) as error:
        service.extract_batch(complete, pictures, provider, mode="batch")
    assert error.value.reason == "image_limit"
    provider.generate.assert_not_called()
