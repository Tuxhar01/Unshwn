import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest
from PIL import Image, ImageChops

from app.contracts import Analysis, BoundingBox
from app.extraction import ocr
from app.extraction import service as extraction
from app.extraction.__main__ import load_fixture
from app.extraction.providers import MockProvider, ProviderError
from app.inference.service import Scenario
from app.verification import service
from app.verification.artifacts import binding, replay, save
from app.verification.bindings import check_derivative, derive
from app.verification.compare import compare

TODAY = date(2026, 12, 21)


@pytest.fixture(scope="module")
def completed():
    if not ocr.executable():
        pytest.skip("real Tesseract required")
    batch, images = load_fixture(confirmed=True)
    result = service.run(confirmed=True, as_of=TODAY)
    assert load_fixture(confirmed=True) == (batch, images)
    return result


def test_real_tesseract_full_and_partial_edits_with_no_label_or_live_access(
    completed, monkeypatch
):
    proof = completed.result
    assert completed.provider == "mock" and completed.label == "offline_mock_passed"
    assert proof.status == "verified" and proof.detail_obscured
    assert [len(r.posts) for r in completed.reports] == [5, 5]
    assert all(p.attempts == 1 for r in completed.reports for p in r.posts)
    (finding,) = proof.before.inferences
    assert (finding.category, finding.severity, proof.before.exposure_level) == (
        "impersonation_risk",
        4,
        "high",
    )
    (contact,) = [c for c in proof.before.clues if c.type == "contact"]
    assert [o.post_id for o in contact.occurrences] == ["p1", "p2"]
    assert proof.fix.total_cost == 2 and not proof.fix.approximate
    assert {(a.post_id, a.kind) for a in proof.fix.actions} == {
        ("p1", "blur"),
        ("p2", "blur"),
    }
    assert completed.regions == {a.id: "empty" for a in proof.fix.actions}
    for analysis in (proof.before, proof.after):
        birthdays = {c.subject: c for c in analysis.clues if c.type == "birth_date"}
        assert {name: c.normalized_value for name, c in birthdays.items()} == {
            "self": "2001-05-16",
            "Sol": "1999-11-03",
        }
        if analysis is proof.before:
            assert finding.support_sets == [sorted([contact.id, birthdays["self"].id])]
    assert (
        len(proof.after.posts) == 5
        and proof.after.exposure_level == "no_rules_triggered"
    )
    assert not proof.after.inferences and proof.fix.inferences_removed == [finding.id]
    assert completed.changes.removed == [finding.id] and not completed.changes.new
    assert not any(c.type == "contact" for c in proof.after.clues)
    assert all(
        c.normalized_value not in json.dumps(completed.diagnostics())
        for c in proof.before.clues
    )

    read = Path.open

    def guard(path, *args, **kwargs):
        assert path.name not in {"first-proof.json", ".env"}
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guard)
    monkeypatch.setattr(service, "live_provider", Mock(side_effect=AssertionError))
    partial = service.run(confirmed=True, first_action_only=True, as_of=TODAY)
    assert partial.result.status == "failed" and not partial.result.fix.verified
    assert (
        partial.result.after.exposure_level == "high"
        and "uncovered_support" in partial.reasons
    )
    assert partial.changes.remaining == [finding.id] and not partial.changes.removed
    (remaining,) = [c for c in partial.result.after.clues if c.type == "contact"]
    assert len(remaining.occurrences) == 1
    assert remaining.occurrences[0].post_id != partial.result.fix.actions[0].post_id


@pytest.fixture
def export_root():
    with TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as directory:
        yield Path(directory)


def test_replay_is_bound_to_approved_bytes_edits_and_result(completed, export_root):
    directory, receipt = save(completed, export_root)
    expected = binding(completed.result)
    saved = replay(directory, receipt=receipt, expected=expected)
    assert (
        saved.verification.status == "saved"
        and saved.verification.saved_run == expected
    )
    assert saved.provider == "mock" and saved.label == "Saved offline mock check"
    assert (
        saved.verification.after.provenance
        == saved.verification.before.provenance
        == "saved"
    )
    for post in completed.result.before.posts:
        with (
            Image.open(directory / "before" / f"{post.id}.png") as before,
            Image.open(directory / "after" / f"{post.id}.png") as after,
        ):
            assert not before.info and not after.info
            assert bool(ImageChops.difference(before, after).getbbox()) == (
                post.id in {"p1", "p2"}
            )
    for key in ("input_version", "edit_version", "output_version"):
        with pytest.raises(ValueError, match="selection"):
            replay(
                directory,
                receipt=receipt,
                expected=expected.model_copy(update={key: "other"}),
            )
    (directory / "after/p2.png").write_bytes((directory / "before/p2.png").read_bytes())
    with pytest.raises(ValueError, match="pixels"):
        replay(directory, receipt=receipt, expected=expected)
    record = directory / "record.json"
    record.write_bytes(record.read_bytes().replace(b'"mock"', b'"gemini"'))
    with pytest.raises(ValueError, match="record mismatch"):
        replay(directory, receipt=receipt, expected=expected)


def test_replaced_media_captions_actions_or_versions_cannot_be_authorized(completed):
    batch, images = load_fixture(confirmed=True)
    baseline = Scenario.from_extraction(
        batch, completed.reports[0], as_of=TODAY
    ).recompute()
    baseline.version = completed.result.before.version
    actions = completed.result.fix.actions
    version = completed.result.fix.edit_version
    edited = derive(batch, images, baseline, actions)

    def check(value=version):
        return check_derivative(batch, images, baseline, actions, edited, value)

    assert check().posts == edited.posts
    with pytest.raises(ValueError, match="binding"):
        check("wrong")
    ref = edited.posts[0].image_ref
    original = edited.images[ref]
    edited.images[ref] = images[batch.posts[0].image_ref]
    with pytest.raises(ValueError, match="binding"):
        check()
    edited.images[ref] = original
    edited.posts[-1].caption += " replacement"
    with pytest.raises(ValueError, match="binding"):
        check()
    with pytest.raises(ValueError, match="unauthorized"):
        derive(
            batch, images, baseline, [actions[0].model_copy(update={"id": "made-up"})]
        )
    with pytest.raises(ProviderError, match="unapproved_fixture"):
        derive(batch, images | {"unexpected.png": original}, baseline, actions)
    batch.posts[0].caption += " change"
    with pytest.raises(ProviderError, match="unapproved_fixture"):
        derive(batch, images, baseline, actions)


def test_comparison_survives_new_ids_aliases_changed_support_and_unrelated_new_findings(
    proof,
):
    before = Analysis.model_validate(proof)
    after = before.model_copy(deep=True)
    old = before.inferences[0]
    after.clues[0].id = "replacement-contact"
    after.clues[0].subject = after.clues[1].subject = "self"
    after.clues[0].occurrences.pop()
    current = after.inferences[0]
    current.id = "regenerated"
    current.support_sets = [["replacement-contact", after.clues[1].id]]
    after.inferences.append(
        current.model_copy(
            update={
                "id": "unrelated",
                "category": "targeted_phishing_risk",
                "severity": 3,
            }
        )
    )
    changes = compare(before, Analysis.model_validate(after))
    assert (
        changes.remaining == [old.id]
        and changes.new == ["unrelated"]
        and not changes.removed
    )
    after.clues[0].subject = after.clues[1].subject = "Sol"
    changes = compare(before, after)
    assert changes.removed == [old.id] and not changes.remaining
    assert changes.new == ["regenerated", "unrelated"]


@pytest.fixture
def readings(monkeypatch):
    # Isolate failure injection from the real OCR integration test.
    empty = ocr.OcrResult("empty", ())

    def word(y):
        return ocr.OcrResult(
            "ok",
            (
                ocr.Word(
                    "demo@example.invalid",
                    BoundingBox(x=0.1, y=y, width=0.7, height=0.10),
                    (1, 1, 1),
                ),
            ),
        )

    items = [word(0.63), word(0.86), empty, empty, empty, *([empty] * 5)]
    monkeypatch.setattr(extraction, "recognize", Mock(side_effect=items))
    monkeypatch.setattr(service, "recognize", Mock(return_value=empty))
    return items


@pytest.mark.parametrize("broken_second", [False, True])
def test_batch_verification_requires_two_fresh_complete_passes(
    readings, monkeypatch, broken_second, export_root
):
    calls = []
    original = MockProvider.generate

    def record(self, inputs, **kwargs):
        calls.append(inputs)
        if broken_second and len(calls) > 1:
            return json.dumps({"posts": []})
        return original(self, inputs, **kwargs)

    monkeypatch.setattr(MockProvider, "generate", record)
    run = service.run(confirmed=True, as_of=TODAY, mode="batch")
    before, after = run.reports
    assert extraction.recognize.call_count == len(readings) == 10
    assert before.mode == after.mode == "batch"
    assert len(before.requests) == 1 and len(after.requests) == (
        2 if broken_second else 1
    )
    assert all(len(items) == 5 for items in calls)
    assert [(p.id, p.order, p.caption) for p, _, _ in calls[0]] == [
        (p.id, p.order, p.caption) for p, _, _ in calls[1]
    ]
    assert [
        png != edited
        for (_, png, _), (_, edited, _) in zip(calls[0], calls[1], strict=True)
    ] == [True, True, False, False, False]
    assert calls[0][0][2].words and not calls[1][0][2].words
    if broken_second:
        assert calls[1] == calls[2] and after.evidence is None
        assert (
            run.result.status == "incomplete"
            and run.result.after.exposure_level is None
        )
        assert not run.result.fix.verified and not run.result.fix.inferences_removed
    else:
        assert run.label == "offline_mock_passed"
        assert run.result.fix.verified and run.result.fix.inferences_removed
        directory, receipt = save(run, export_root)
        saved = replay(directory, receipt=receipt, expected=binding(run.result))
        assert saved.mode == "batch" and saved.verification.status == "saved"
        assert saved.request_trace == [before.requests, after.requests]


def test_batch_verification_rejects_a_pass_from_another_mode(readings, monkeypatch):
    def wrong_mode(*args, **kwargs):
        report = extraction.extract_batch(*args, **kwargs)
        if extraction.recognize.call_count == len(readings):
            report.mode = "per-post"
        return report

    monkeypatch.setattr(service, "extract_batch", wrong_mode)
    run = service.run(confirmed=True, as_of=TODAY, mode="batch")
    assert all(r.status == "complete" for r in run.reports)
    assert run.result.status == "incomplete" and not run.result.fix.verified


def test_partial_fresh_evidence_cannot_verify_removal(readings, monkeypatch):
    original = MockProvider.generate

    def mixed_second_pass(self, inputs, **kwargs):
        payload = json.loads(original(self, inputs, **kwargs))
        if not inputs[0][2].words:
            payload["posts"][0]["clues"].append(
                {
                    "type": "birth_date",
                    "subject": "self",
                    "time_context": "unknown",
                    "place_context": "unknown",
                    "source": "caption",
                    "evidence_text": "1990-05-10",
                }
            )
        return json.dumps(payload)

    monkeypatch.setattr(MockProvider, "generate", mixed_second_pass)
    run = service.run(confirmed=True, as_of=TODAY, mode="batch")
    assert run.reports[1].partial and run.diagnostics()["passes"][1]["partial"]
    assert run.result.status == "incomplete" and run.result.after.exposure_level is None
    assert not run.result.fix.verified and not run.result.fix.inferences_removed


@pytest.mark.parametrize(
    "failure", ["ocr", "region", "timeout", "missing", "unrelated"]
)
def test_incomplete_reanalysis_never_confirms_removal(readings, monkeypatch, failure):
    if failure == "ocr":
        readings[5] = ocr.OcrError("ocr_timeout")
    elif failure == "region":
        monkeypatch.setattr(
            service, "recognize", Mock(side_effect=ocr.OcrError("ocr_failed"))
        )
    elif failure == "timeout":
        original = MockProvider.extract
        calls = []

        def timeout(self, post, *args, **kwargs):
            calls.append(post.id)
            if len(calls) > 5 and post.id == "p5":
                raise TimeoutError("not for output")
            return original(self, post, *args, **kwargs)

        monkeypatch.setattr(MockProvider, "extract", timeout)
    elif failure == "missing":
        original = service.extract_batch

        def missing(batch, *args, **kwargs):
            report = original(batch, *args, **kwargs)
            if any("edited" in p.image_ref for p in batch.posts):
                report.posts.pop()
            return report

        monkeypatch.setattr(service, "extract_batch", missing)
    else:
        # A valid empty response can now be supplemented from the caption.
        # Simulate a genuine loss of untouched evidence after both paths run.
        original = extraction.validate_extraction

        def missing_birth(raw, post, *args, **kwargs):
            result, tentative = original(raw, post, *args, **kwargs)
            if extraction.recognize.call_count > 5 and post.id == "p4":
                assert [clue.type for clue in result.clues] == ["birth_date"]
                result.clues.clear()
                kwargs["supplement"].clear()
            return result, tentative

        monkeypatch.setattr(extraction, "validate_extraction", missing_birth)
    run = service.run(confirmed=True, as_of=TODAY)
    assert run.result.status == "incomplete" and run.result.after.exposure_level is None
    assert (
        not run.result.fix.verified
        and not run.result.fix.inferences_removed
        and not run.result.detail_obscured
    )
    assert len(run.reports) == 2 and "not for output" not in str(run.diagnostics())
    if failure == "timeout":
        assert run.reports[1].posts[-1].attempts == 2
    if failure == "unrelated":
        assert run.reasons == ["unreadable_or_missing_evidence"]


def test_local_region_ocr_overrules_a_clean_provider_answer(readings, monkeypatch):
    monkeypatch.setattr(service, "recognize", Mock(return_value=readings[0]))
    run = service.run(confirmed=True, as_of=TODAY)
    assert run.result.after.exposure_level == "no_rules_triggered"
    assert run.result.status == "failed" and not run.result.fix.verified
    assert "region_text_detected" in run.reasons


def test_full_image_fragment_blocks_verification_even_when_region_ocr_is_empty(
    readings,
):
    word = ocr.Word(
        "fragment", BoundingBox(x=0.3, y=0.66, width=0.1, height=0.03), (1, 1, 1)
    )
    readings[5] = ocr.OcrResult("ok", (word,))
    proof = service.run(confirmed=True, as_of=TODAY)
    assert proof.result.after.exposure_level == "no_rules_triggered"
    assert set(proof.regions.values()) == {"empty"}
    assert proof.reasons == ["full_image_text_in_mask"]
    assert proof.result.status == "failed" and not proof.result.fix.verified


def test_unapproved_input_or_failed_baseline_stops_before_next_request(
    monkeypatch, readings
):
    readings[0] = ocr.OcrError("ocr_unavailable")
    run = service.run(confirmed=True, as_of=TODAY)
    assert (
        len(run.reports) == 1
        and run.result.status == "incomplete"
        and not run.result.fix.actions
    )
    batch, images = load_fixture(confirmed=True)
    images[batch.posts[0].image_ref] = images[batch.posts[1].image_ref]
    monkeypatch.setattr(service, "load_fixture", lambda **kwargs: (batch, images))
    provider = Mock(side_effect=AssertionError)
    monkeypatch.setattr(service, "live_provider", provider)
    with pytest.raises(ProviderError, match="unapproved_fixture"):
        service.run(confirmed=True, live=True)
    provider.assert_not_called()
