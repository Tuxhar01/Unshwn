import json
from unittest.mock import Mock

import pytest

from app.contracts import BoundingBox, Post
from app.extraction import ocr, service
from app.extraction.__main__ import load_fixture
from app.extraction.providers import MockProvider, ProviderError
from app.validation.extraction import merge_clues, validate_extraction
from app.validation.normalization import resolve_sources

EMPTY = ocr.OcrResult("empty", ())
BOX = BoundingBox(x=0.1, y=0.2, width=0.5, height=0.1)
WORD = ocr.Word("mira@example.invalid", BOX, (1, 1, 1))
WORDS = ocr.OcrResult("ok", (WORD,))


@pytest.fixture
def sample():
    batch, images = load_fixture(confirmed=True)
    return batch, images


def test_caption_extraction_requires_exact_unicode_quote_and_value(proof):
    post = Post.model_validate(proof["posts"][2])
    raw = json.loads(MockProvider().extract(post, b"", EMPTY))
    valid, _ = validate_extraction(json.dumps(raw), post, EMPTY)
    occurrence = valid.clues[0].occurrences[0]
    assert occurrence.span.slice(post.caption) == "2001-05-16"
    clue = raw["clues"][0]
    clue["normalized_value"] = "1999-11-03"
    with pytest.raises(ValueError, match="unsupported_normalized_value"):
        validate_extraction(json.dumps(raw), post, EMPTY)
    clue["occurrences"][0]["evidence_text"] = "1999-11-03"
    with pytest.raises(ValueError, match="quote_does_not_match"):
        validate_extraction(json.dumps(raw), post, EMPTY)


@pytest.mark.parametrize(
    "token", ["February 29, 2000", "29 February 2000", "29/02/2000", "02/29/2000"]
)
def test_normalization_preserves_the_original_unicode_date_token(sample, token):
    post = sample[0].posts[2]
    payload = json.loads(MockProvider().extract(post, b"", EMPTY))
    quote = f"I was born on {token}."
    prefix = "🎂 🎉 Hi! "
    post.caption = prefix + quote
    clue = payload["clues"][0]
    clue["normalized_value"] = quote
    clue["occurrences"][0].update(
        evidence_text=quote, span={"start": len(prefix), "end": len(post.caption)}
    )
    original, _ = validate_extraction(json.dumps(payload), post, EMPTY, supplement={})
    (resolved,) = resolve_sources([post], [original])
    assert original.clues[0].occurrences[0].evidence_text == quote
    assert resolved.clues[0].normalized_value == "2000-02-29"
    target = resolved.clues[0].occurrences[0]
    assert target.span.slice(post.caption) == target.evidence_text == token


def test_standalone_validation_narrows_birth_date_immediately(sample):
    post = sample[0].posts[2]
    token = "February 29, 2000"
    quote = f"I was born on {token}."
    prefix = "🎂 🎉 Hi! "
    post.caption = prefix + quote
    payload = json.loads(MockProvider().extract(post, b"", EMPTY))
    clue = payload["clues"][0]
    clue["normalized_value"] = quote
    clue["occurrences"][0].update(
        evidence_text=quote, span={"start": len(prefix), "end": len(post.caption)}
    )
    standalone, _ = validate_extraction(json.dumps(payload), post, EMPTY)
    target = standalone.clues[0].occurrences[0]
    assert standalone.clues[0].normalized_value == "2000-02-29"
    assert target.span.slice(post.caption) == target.evidence_text == token


@pytest.mark.parametrize(
    ("intro", "caption", "subject", "expected"),
    [
        ("My name is Ada.", "This is my email.", "Ada", ["self"]),
        ("A note from Ada.", "This is my email.", "Ada", ["self", "Ada"]),
        ("I'm Ada.", "My friend Ada's email.", "Ada", ["self", "Ada"]),
        ("I'm Ada.", "The address on a poster.", "self", ["self", "unknown"]),
        ("I'm Ada.", "This isn't my email.", "self", ["self", "unknown"]),
        ("I'm Ada.", "My neighbor uses email.", "Ada", ["self", "Ada"]),
        ("I'm Ada.", "My friend Noor's email.", "Noor", ["self", "Noor"]),
        ("I'm Ada.", "I'm Noor. My own email.", "Noor", ["unknown", "Noor"]),
    ],
)
def test_same_ocr_value_cannot_establish_contact_ownership(
    sample, intro, caption, subject, expected
):
    posts = sample[0].posts[:2]
    posts[0].caption = intro + " Contact me at this address."
    posts[1].caption = caption
    originals = []
    for post, name in zip(posts, ("self", subject), strict=True):
        payload = json.loads(MockProvider().extract(post, b"", WORDS))
        payload["clues"][0]["subject"] = name
        result, _ = validate_extraction(json.dumps(payload), post, WORDS)
        originals.append(result)
    clues = merge_clues(resolve_sources(posts, originals))
    assert [clue.subject for clue in clues] == expected
    assert [o for c in clues for o in c.occurrences] == [
        r.clues[0].occurrences[0] for r in originals
    ]


def test_only_ocr_can_confirm_image_text_and_location(proof):
    post = Post.model_validate(proof["posts"][0])
    payload = json.loads(MockProvider().extract(post, b"", WORDS))
    occurrence = payload["clues"][0]["occurrences"][0]
    occurrence["box"]["x"] += 0.01
    with pytest.raises(ValueError, match="unconfirmed_ocr_location"):
        validate_extraction(json.dumps(payload), post, EMPTY)
    result, _ = validate_extraction(json.dumps(payload), post, WORDS)
    confirmed = result.clues[0].occurrences[0]
    assert confirmed.box == BOX and confirmed.evidence_text == WORD.text
    occurrence["box"]["y"] = 0.7
    with pytest.raises(ValueError, match="unconfirmed_ocr_location"):
        validate_extraction(json.dumps(payload), post, WORDS)
    occurrence["box"]["y"] = 1.5
    with pytest.raises(ValueError, match="box"):
        validate_extraction(json.dumps(payload), post, WORDS)


def test_visual_only_observation_is_never_text_or_fact_support(proof):
    post = Post.model_validate(proof["posts"][0])
    payload = json.loads(MockProvider().extract(post, b"", WORDS))
    clue = payload["clues"][0]
    occurrence = clue["occurrences"][0]
    occurrence["legibility"] = "illegible"
    with pytest.raises(ValueError, match="unsupported_evidence"):
        validate_extraction(json.dumps(payload), post, EMPTY)
    clue.update(type="landmark", normalized_value="landmark")
    occurrence["evidence_text"] = "landmark"
    result, tentative = validate_extraction(json.dumps(payload), post, EMPTY)
    assert not result.clues and tentative[0].type == "landmark"
    payload["contextual_evidence"] = [
        {
            "id": "fact",
            "predicate": "place_association",
            "subject": "self",
            "place_context": "unknown",
            "time_context": "unknown",
            "occurrence_ids": [occurrence["id"]],
        }
    ]
    with pytest.raises(ValueError, match="unknown contextual"):
        validate_extraction(json.dumps(payload), post, EMPTY)


def test_merge_preserves_post_local_ids_and_context_references(proof):
    results = []
    for post_data in proof["posts"][:2]:
        post = Post.model_validate(post_data)
        payload = json.loads(MockProvider().extract(post, b"", WORDS))
        payload["contextual_evidence"] = [
            {
                "id": "fact",
                "predicate": "place_association",
                "subject": "self",
                "place_context": "unknown",
                "time_context": "unknown",
                "occurrence_ids": ["o1"],
            }
        ]
        result, _ = validate_extraction(json.dumps(payload), post, WORDS)
        results.append(result)
    (clue,) = merge_clues(results)
    assert len(results[0].clues[0].occurrences) == 1
    assert [o.post_id for o in clue.occurrences] == ["p1", "p2"]
    ids = {o.id for o in clue.occurrences}
    assert len(ids) == 2
    assert ids == {item.contextual_evidence[0].occurrence_ids[0] for item in results}
    for field, value in (
        ("subject", "sol"),
        ("time_context", "past"),
        ("place_context", "elsewhere"),
    ):
        changed = results[1].model_copy(deep=True)
        setattr(changed.clues[0], field, value)
        assert len(merge_clues([results[0], changed])) == 2
    for result in results:
        result.clues[0].subject = "unknown"
    assert len(merge_clues(results)) == 2


def test_mock_batch_does_not_read_label_file(sample, monkeypatch):
    batch, images = sample
    simulated_ocr = Mock(side_effect=[WORDS, WORDS, EMPTY, EMPTY, EMPTY])
    monkeypatch.setattr(service, "recognize", simulated_ocr)
    batch.posts.reverse()
    report = service.extract_batch(batch, images, MockProvider())
    assert report.status == "complete" and report.provider == "mock"
    assert simulated_ocr.call_count == 5
    assert len(report.evidence.clues) == 3
    assert [run.post_id for run in report.posts] == ["p1", "p2", "p3", "p4", "p5"]
    assert all(run.duration_ms >= 0 and run.error is None for run in report.posts)
    assert not report.posts[-1].result.clues
    assert (
        "inferences" not in report.model_dump()
        and "exposure_level" not in report.model_dump()
    )


@pytest.mark.skipif(not ocr.executable(), reason="Tesseract executable unavailable")
def test_real_tesseract_with_mock_provider(sample, proof):
    batch, images = sample
    assert [post.model_dump() for post in batch.posts] == proof["posts"]
    report = service.extract_batch(batch, images, MockProvider())
    assert report.status == "complete", [(p.post_id, p.error) for p in report.posts]
    contact, own, other = report.evidence.clues
    assert own.subject == contact.subject == "self" and other.subject == "Sol"
    assert [c.normalized_value for c in (contact, own, other)] == [
        c["normalized_value"] for c in proof["clues"]
    ]
    assert [o.post_id for o in contact.occurrences] == ["p1", "p2"]
    for run, occurrence, expected in zip(
        report.posts[:2],
        contact.occurrences,
        proof["clues"][0]["occurrences"],
        strict=True,
    ):
        assert run.provenance[occurrence.id] == "ocr"
        assert (run.width, run.height) == (1200, 800)
        assert occurrence.box.x == pytest.approx(expected["box"]["x"], abs=0.02)
        assert occurrence.box.y == pytest.approx(expected["box"]["y"], abs=0.02)
    assert report.posts[-1].ocr_status == "empty" and not report.posts[-1].result.clues


def test_retry_once_then_fail_closed_and_continue(sample, monkeypatch):
    batch, images = sample
    monkeypatch.setattr(service, "recognize", Mock(return_value=EMPTY))
    attempts = []

    def extract(post, png, words, **options):
        attempts.append(post.id)
        if post.id == "p1":
            return "not json"
        if post.id == "p2" and attempts.count("p2") == 1:
            return '{"post_id":"p2","clues":[],"severity":5}'
        if post.id == "p3":
            raise TimeoutError("private diagnostic")
        if post.id == "p4":
            raise ProviderError("private diagnostic")
        return MockProvider().extract(post, png, words)

    provider = MockProvider()
    monkeypatch.setattr(provider, "extract", extract)
    report = service.extract_batch(batch, images, provider)
    assert attempts == ["p1", "p1", "p2", "p2", "p3", "p3", "p4", "p5"]
    assert [p.error for p in report.posts] == [
        "invalid_extraction",
        None,
        "provider_timeout",
        "provider_failed",
        None,
    ]
    assert report.status == "incomplete" and report.evidence is None
    assert "private diagnostic" not in report.model_dump_json()


def test_missing_invalid_or_unreadable_inputs_never_reach_provider(sample, monkeypatch):
    batch, images = sample
    images.pop(batch.posts[0].image_ref)
    images[batch.posts[1].image_ref] = b"bad"
    recognize = Mock(
        side_effect=[
            ocr.OcrError("ocr_unavailable"),
            ocr.OcrResult("low_quality", ()),
            EMPTY,
        ]
    )
    monkeypatch.setattr(service, "recognize", recognize)
    provider = MockProvider()
    extract = Mock(wraps=provider.extract)
    monkeypatch.setattr(provider, "extract", extract)
    report = service.extract_batch(batch, images, provider)
    assert [run.error for run in report.posts] == [
        "invalid_image",
        "invalid_image",
        "ocr_unavailable",
        "ocr_low_quality",
        None,
    ]
    assert report.evidence is None and extract.call_count == 1
