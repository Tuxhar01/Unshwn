"""No credentials or network. Replace the SDK's HTTP boundary even on gated runs."""

import json
import shutil
import sys
from collections import Counter
from unittest.mock import AsyncMock, Mock

import httpx2
import pytest
from google.genai import errors, types
from google.genai._api_client import BaseApiClient

from app.contracts import BoundingBox
from app.evaluation import __main__ as cli
from app.evaluation import arms, inputs, scoring
from app.extraction import service
from app.extraction.groq import ENDPOINT, GROQ_MODEL
from app.extraction.ocr import OcrResult, Word, executable
from app.extraction.providers import ProviderError

PILOT = ["eval-ir-1", "eval-cs-1", "eval-neg-unrelated"]
EMPTY = {"clues": [], "contextual_evidence": []}
CLAIM = {
    "category": "campus_schedule_exposure",
    "subject": "self",
    "occurrence_indices": [],
}


@pytest.fixture(autouse=True)
def transport(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-placeholder")
    monkeypatch.setenv("GEMINI_MODEL", cli.MODEL)
    for name in (
        "UNSHWN_ENABLE_LIVE_GEMINI",
        "GOOGLE_API_KEY",
        "GOOGLE_GENAI_USE_VERTEXAI",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("dotenv.dotenv_values", Mock(return_value={}))
    request = Mock(side_effect=AssertionError("unexpected request"))
    monkeypatch.setattr(BaseApiClient, "request", request)
    return request


@pytest.fixture
def local(monkeypatch, tmp_path):
    empty = Mock(return_value=OcrResult("empty", ()))
    monkeypatch.setattr(inputs, "recognize", empty)
    monkeypatch.setattr(service, "recognize", empty)
    monkeypatch.setattr(cli, "OUTPUT", tmp_path)
    return tmp_path / "pilot" / "results.json"


def invoke(monkeypatch, *flags):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluation",
            "--confirm-fictional",
            "--run-id",
            "pilot",
            "--cases",
            "eval-cs-1",
            *flags,
        ],
    )
    return cli.main()


def reply(payload):
    content = {"parts": [{"text": json.dumps(payload)}]}
    return types.HttpResponse(
        body=json.dumps({"candidates": [{"finishReason": "STOP", "content": content}]})
    )


def test_fictional_sources_and_request_estimates():
    cases = inputs.load_cases(confirmed=True)
    truth, _ = scoring.load_truth(cases)
    assert len(cases) == len(truth) == 15
    assert sum(t.findings.total() for t in truth.values()) == 10
    assert sum(k[1] == "image" for t in truth.values() for k in t.clues) == 13
    records = [record for t in truth.values() for record in t.records]
    assert sum(record.source == "caption" for record in records) == 22
    assert all(
        (record.span is None) == (record.source == "image") for record in records
    )
    for group, expected, maximum in [(cases, 51, 87), (PILOT, 9, 15)]:
        _, budget = cli.plan({cid: cases[cid] for cid in group}, [])
        assert (budget["expected_requests"], budget["maximum_requests"]) == (
            expected,
            maximum,
        )
        _, grouped = cli.plan({cid: cases[cid] for cid in group}, [], "batch")
        assert grouped["extraction_requests"] == len(group)
        assert grouped["expected_requests"] == 2 * len(group)
        assert grouped["maximum_requests"] == 3 * len(group)


@pytest.mark.skipif(not executable(), reason="Tesseract unavailable")
def test_real_ocr_confirms_every_planted_image_value():
    cases = inputs.load_cases(confirmed=True)
    truth, _ = scoring.load_truth(cases)
    for cid, case in cases.items():
        planted = {
            v
            for (post, source, _, v) in truth[cid].clues
            if source == "image" and post == "p1"
        }
        if planted:
            _, _, ocr = case.prepare()[0]
            assert {" ".join(w.text for w in ocr.words).casefold()} == planted


def test_any_changed_input_blocks_before_credentials(tmp_path, monkeypatch, transport):
    import dotenv

    root = tmp_path / "media"
    shutil.copytree(inputs.MEDIA, root)
    monkeypatch.setattr(inputs, "MEDIA", root)
    (root / "sky4.png").write_bytes(b"unexpected")
    monkeypatch.setenv("UNSHWN_ENABLE_LIVE_GEMINI", "1")
    with pytest.raises(SystemExit):
        invoke(monkeypatch, "--live", "--max-requests", "5")
    dotenv.dotenv_values.assert_not_called()
    transport.assert_not_called()


def test_dry_run_budget_and_opt_in(local, monkeypatch, transport):
    import dotenv

    assert invoke(monkeypatch) == 0
    with pytest.raises(SystemExit):
        invoke(monkeypatch, "--live", "--max-requests", "5")
    monkeypatch.setenv("UNSHWN_ENABLE_LIVE_GEMINI", "1")
    with pytest.raises(SystemExit):
        invoke(monkeypatch, "--live", "--max-requests", "4")
    with pytest.raises(SystemExit):
        invoke(monkeypatch, "--live", "--cases", "unknown")
    assert not local.exists()
    dotenv.dotenv_values.assert_not_called()
    transport.assert_not_called()


def test_same_serialized_posts_independent_baseline_and_resume(
    local, monkeypatch, transport
):
    monkeypatch.setenv("UNSHWN_ENABLE_LIVE_GEMINI", "1")
    transport.side_effect = [
        reply(EMPTY),
        reply(EMPTY),
        reply({"clues": [], "inferences": [CLAIM]}),
    ]
    assert invoke(monkeypatch, "--live", "--max-requests", "5") == 0
    assert transport.call_count == 3
    bodies = [call.args[2] for call in transport.call_args_list]
    assert all(cli.MODEL in call.args[1] for call in transport.call_args_list)
    parts = [b["contents"][0]["parts"] for b in bodies]
    assert parts[2] == parts[0] + parts[1]
    for i, body in enumerate(bodies):
        config = body["generationConfig"]
        assert config["maxOutputTokens"] == 4096
        props = config["responseJsonSchema"]["properties"]
        assert ("inferences" in props) == (i == 2)
        for part in body["contents"][0]["parts"][::2]:
            obj = json.loads(part["text"])
            assert set(obj) == {"post_id", "caption", "ocr"}
            assert obj["post_id"] in {"p1", "p2"}
        assert "eval-cs" not in json.dumps(body)
    text = local.read_text(encoding="utf-8")
    assert "Crestwood" not in text and "test-only-placeholder" not in text
    report = json.loads(text)
    assert report["pipeline"]["inferences"]["fn"] == 1
    assert report["single_prompt"]["inferences"]["tp"] == 1
    assert report["single_prompt"]["inferences"]["evidence_coverage"] == 0
    assert invoke(monkeypatch, "--live", "--resume", "--max-requests", "5") == 0
    assert transport.call_count == 3
    report["provenance"]["model"] = "different"
    local.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(SystemExit):
        invoke(monkeypatch, "--resume")


def test_batch_budget_and_checkpoint_isolation(local, monkeypatch, transport):
    monkeypatch.setenv("UNSHWN_ENABLE_LIVE_GEMINI", "1")
    flags = ("--mode", "batch", "--live", "--max-requests")
    with pytest.raises(SystemExit):
        invoke(monkeypatch, *flags, "2")
    transport.assert_not_called()
    rows = [{"post_id": pid, **EMPTY} for pid in ("p2", "p1")]
    transport.side_effect = [
        reply({"posts": rows[:1]}),
        reply({"posts": rows}),
        reply({"clues": [], "inferences": []}),
    ]
    assert invoke(monkeypatch, *flags, "3") == 0
    initial, retry, baseline = [call.args[2] for call in transport.call_args_list]
    assert initial["contents"] == retry["contents"] == baseline["contents"]
    assert initial["systemInstruction"] != baseline["systemInstruction"]
    assert "eval-cs" not in json.dumps(initial)
    assert set(initial["generationConfig"]["responseJsonSchema"]["properties"]) == {
        "posts"
    }
    assert (
        "inferences" in baseline["generationConfig"]["responseJsonSchema"]["properties"]
    )
    report = json.loads(local.read_text(encoding="utf-8"))
    assert report["provenance"]["mode"] == "batch"
    diag = report["attempts"][0]["diagnostics"]
    assert not diag["partial"] and not diag["retained_clues"]
    assert diag["validation_errors"][0]["reason"] == "missing_or_unexpected_post"
    assert diag["validation_errors"][0]["request"] == 1
    assert [r["requests"] for r in report["attempts"]] == [2, 1]
    assert all(
        t["post_id"] is None for r in report["attempts"] for t in r["request_trace"]
    )
    assert invoke(monkeypatch, *flags, "3", "--resume") == 0
    with pytest.raises(SystemExit):
        invoke(monkeypatch, "--resume", "--live", "--max-requests", "5")
    assert transport.call_count == 3


@pytest.mark.parametrize("mode", ["batch", "per-post"])
def test_both_methods_retain_only_safe_unscored_diagnostics(
    local, monkeypatch, transport, mode
):
    monkeypatch.setenv("UNSHWN_ENABLE_LIVE_GEMINI", "1")
    valid = {
        "type": "routine_time",
        "subject": "self",
        "source": "caption",
        "evidence_text": "09:00",
        "time_context": "unknown",
        "place_context": "unknown",
    }
    bad = dict(valid, type="contact", evidence_text="private-model-value@mist.invalid")
    mixed = dict(EMPTY, clues=[bad, valid])
    batch = {"posts": [dict(EMPTY, post_id="p1"), dict(mixed, post_id="p2")]}
    baseline = {
        "clues": [dict(c, post_id="p2") for c in [bad, valid]],
        "inferences": [CLAIM | {"occurrence_indices": [0, 1]}],
    }
    payloads = [batch, batch] if mode == "batch" else [EMPTY, mixed, mixed]
    transport.side_effect = [reply(x) for x in [*payloads, baseline]]
    assert invoke(monkeypatch, "--live", "--mode", mode, "--max-requests", "5") == 1
    text = local.read_text(encoding="utf-8")
    assert "private-model-value" not in text and "09:00" not in text
    report = json.loads(text)
    assert [a["status"] for a in report["attempts"]] == ["incomplete", "invalid_output"]
    for attempt in report["attempts"]:
        assert not attempt["counts"] and not attempt["provider_errors"]
        diag = attempt["diagnostics"]
        assert diag["partial"] and diag["predicted"] is None
        (retained,) = diag["retained_clues"]
        assert retained["type"] == "routine_time" and retained["post_id"] == "p2"
        errors = diag["validation_errors"]
        assert all(
            e["category"] == "evidence_mismatch" and e["reason"] == "quote_not_found"
            for e in errors
        )
        assert all(e["field"].endswith(".clues[0].evidence_text") for e in errors)
        pipeline = attempt["method"] == "pipeline"
        assert [e["request"] for e in errors] == (
            ([1, 2] if mode == "batch" else [2, 3]) if pipeline else [1]
        )
        summary = report[attempt["method"]]
        assert summary["validation_error_categories"] == {
            "evidence_mismatch": len(errors)
        }
        assert summary["complete"] == 0 and summary["inference_accuracy"] is None


def test_benchmark_sanitizes_schema_errors_and_unknown_post_assignments(
    local, monkeypatch, transport
):
    monkeypatch.setenv("UNSHWN_ENABLE_LIVE_GEMINI", "1")
    bad = {
        "posts": [
            dict(EMPTY, post_id="p1"),
            dict(EMPTY, post_id="p2", private_error_key="secret"),
        ]
    }
    transport.side_effect = [
        reply(bad),
        reply(bad),
        reply({"clues": [], "inferences": [], "private_error_key": "secret"}),
    ]
    assert invoke(monkeypatch, "--mode", "batch", "--live", "--max-requests", "3") == 1
    text = local.read_text(encoding="utf-8")
    assert "private_error_key" not in text and "secret" not in text
    for attempt in json.loads(text)["attempts"]:
        diag = attempt["diagnostics"]
        assert not diag["partial"] and diag["predicted"] is None
        issue = diag["validation_errors"][0]
        assert (
            issue["category"] == "schema_error" and issue["reason"] == "extra_forbidden"
        )
        assert issue["field"].endswith("<unknown>")


def test_quota_stops_and_resume_keeps_failed_attempt(local, monkeypatch, transport):
    monkeypatch.setenv("UNSHWN_ENABLE_LIVE_GEMINI", "1")
    transport.side_effect = [
        reply(EMPTY),
        reply(EMPTY),
        errors.ClientError(429, {"error": {"message": "private response"}}),
        reply({"clues": [], "inferences": []}),
    ]
    assert invoke(monkeypatch, "--live", "--max-requests", "5") == 1
    assert invoke(monkeypatch, "--live", "--resume", "--max-requests", "1") == 0
    assert transport.call_count == 4
    text = local.read_text(encoding="utf-8")
    assert "private response" not in text
    report = json.loads(text)
    assert report["pipeline"]["attempts"] == 1
    base = report["single_prompt"]
    assert base["complete"] == 1 and base["failed_attempts"] == 1
    assert base["failure_rate"] == base["provider_failure_rate"] == 0.5
    assert base["inferences"]["precision"] is None
    assert base["provider_error_categories"] == {"quota_exhausted": 1}
    failed = report["attempts"][1]
    assert failed["diagnostics"]["predicted"] is None
    assert failed["diagnostics"]["expected"]["clues"]
    (issue,) = failed["provider_errors"]
    assert issue["http_status"] == 429 and issue["post_id"] is None
    assert issue["category"] == "quota_exhausted"
    assert issue["reason"] == "http_429"


@pytest.fixture
def groq_transport(monkeypatch):
    monkeypatch.setenv("UNSHWN_ENABLE_LIVE_GROQ", "1")
    monkeypatch.setenv("UNSHWN_ENABLE_LIVE_GEMINI", "1")
    monkeypatch.setenv("GROQ_MODEL", GROQ_MODEL)
    monkeypatch.setenv("GROQ_API_KEY", "test-only-placeholder")
    post = AsyncMock(side_effect=AssertionError("unexpected Groq request"))
    monkeypatch.setattr(httpx2.AsyncClient, "post", post)
    return post


@pytest.mark.parametrize("mode", ["per-post", "batch"])
def test_groq_pin_covers_both_methods_and_resume(
    local, monkeypatch, transport, groq_transport, mode
):
    def answer(data):
        return httpx2.Response(
            200,
            request=httpx2.Request("POST", ENDPOINT),
            json={
                "model": GROQ_MODEL,
                "choices": [
                    {"finish_reason": "stop", "message": {"content": json.dumps(data)}}
                ],
            },
        )

    batch = mode == "batch"
    rows = [{"post_id": pid, **EMPTY} for pid in ("p1", "p2")]
    responses = [{"posts": rows}] if batch else [EMPTY, EMPTY]
    groq_transport.side_effect = [
        *(answer(payload) for payload in responses),
        answer({"clues": [], "inferences": []}),
    ]
    flags = ("--provider", "groq", "--mode", mode, "--live", "--max-requests", "5")
    assert invoke(monkeypatch, *flags) == 0
    bodies = [
        json.loads(call.kwargs["content"]) for call in groq_transport.call_args_list
    ]
    parts = [b["messages"][1]["content"] for b in bodies]
    assert parts[-1] == [item for group in parts[:-1] for item in group]
    assert all(b["model"] == GROQ_MODEL and "eval-cs" not in str(b) for b in bodies)
    schemas = [b["response_format"]["json_schema"] for b in bodies]
    assert [s["name"] for s in schemas] == (
        ["BatchProposal", "Answer"] if batch else ["Proposal", "Proposal", "Answer"]
    )
    if batch:
        assert schemas[0]["strict"]
        assert "evidence_text" in schemas[0]["schema"]["$defs"]["BatchFact"]["required"]
    report = json.loads(local.read_text(encoding="utf-8"))
    assert report["provenance"]["provider"] == "groq"
    prompts = [
        (
            b["messages"][0]["content"],
            {k: v for k, v in b.items() if k not in {"messages", "model"}},
        )
        for b in (bodies[0], bodies[-1])
    ]
    assert report["provenance"]["protocol_sha256"] == cli.fingerprint(
        [*prompts, cli.REQUEST_BUDGET_MS, cli.BATCH_BUDGET_MS, cli.OUTPUT_TOKENS]
    )
    assert GROQ_MODEL in local.with_suffix(".md").read_text(encoding="utf-8")
    traces = [t for row in report["attempts"] for t in row["request_trace"]]
    assert [t["post_id"] for t in traces] == (
        [None, None] if batch else ["p1", "p2", None]
    )
    assert all((t["provider"], t["model"]) == ("groq", GROQ_MODEL) for t in traces)
    assert invoke(monkeypatch, *flags, "--resume") == 0
    with pytest.raises(SystemExit):
        invoke(monkeypatch, "--resume", "--live", "--max-requests", "5")
    traces[0]["provider"] = "gemini"
    local.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(SystemExit):
        invoke(monkeypatch, *flags, "--resume")
    assert groq_transport.await_count == len(responses) + 1
    transport.assert_not_called()


def test_evaluation_never_falls_back_on_503(
    local, monkeypatch, transport, groq_transport
):
    transport.side_effect = errors.ServerError(
        503, {"error": {"status": "UNAVAILABLE"}}
    )
    assert invoke(monkeypatch, "--live", "--max-requests", "5") == 1
    report = json.loads(local.read_text(encoding="utf-8"))
    for row in report["attempts"]:
        assert row["status"] == "provider_failure"
        assert len(row["request_trace"]) == row["requests"] > 0
        assert all(
            t["provider"] == "gemini" and t["model"] == cli.MODEL
            for t in row["request_trace"]
        )
    groq_transport.assert_not_called()


@pytest.mark.parametrize("mode", ["per-post", "batch"])
def test_groq_rejects_oversized_baseline_before_any_request(
    local, monkeypatch, transport, groq_transport, capsys, mode
):
    import dotenv

    with pytest.raises(SystemExit):
        invoke(
            monkeypatch,
            "--provider",
            "groq",
            "--mode",
            mode,
            "--cases",
            "eval-cs-1",
            "eval-ir-2",
            "--live",
            "--max-requests",
            "20",
        )
    assert "groq_baseline_image_limit" in capsys.readouterr().err
    dotenv.dotenv_values.assert_not_called()
    assert not local.exists()
    transport.assert_not_called()
    groq_transport.assert_not_called()


def test_pipeline_records_sanitized_failures_even_on_recovery(
    local, monkeypatch, transport
):
    monkeypatch.setenv("UNSHWN_ENABLE_LIVE_GEMINI", "1")
    transport.side_effect = [
        errors.ServerError(
            504,
            {
                "error": {
                    "status": "DEADLINE_EXCEEDED",
                    "message": "private provider body",
                }
            },
        ),
        reply(EMPTY),
        reply(EMPTY),
        reply({"clues": [], "inferences": []}),
    ]
    assert invoke(monkeypatch, "--live", "--max-requests", "5") == 0
    saved = local.read_text(encoding="utf-8")
    assert "private provider body" not in saved
    report = json.loads(saved)
    pipeline = report["attempts"][0]
    assert pipeline["status"] == "complete" and pipeline["requests"] == 3
    (issue,) = pipeline["provider_errors"]
    assert (issue["request"], issue["post_id"]) == (1, "p1")
    assert (issue["category"], issue["http_status"]) == ("provider_timeout", 504)
    assert issue["provider_status"] == "DEADLINE_EXCEEDED"
    assert report["pipeline"]["provider_error_categories"] == {"provider_timeout": 1}


def test_grounded_image_and_caption_for_both_methods(local, monkeypatch, transport):
    monkeypatch.setenv("UNSHWN_ENABLE_LIVE_GEMINI", "1")
    box = BoundingBox(x=0.1, y=0.1, width=0.5, height=0.1)
    ocr = OcrResult(
        "ok",
        (
            Word(
                "Crestwood",
                BoundingBox(x=0.1, y=0.1, width=0.25, height=0.1),
                (1, 1, 1),
            ),
            Word(
                "University",
                BoundingBox(x=0.36, y=0.1, width=0.24, height=0.1),
                (1, 1, 1),
            ),
        ),
    )
    empty = OcrResult("empty", ())
    inputs.recognize.side_effect = [ocr, empty] * 3
    inst = {
        "type": "institution",
        "source": "image",
        "evidence_text": "Crestwood University",
        "subject": "self",
        "time_context": "unknown",
        "place_context": "Crestwood",
        "box": box.model_dump(),
    }
    routine = {
        "type": "routine_time",
        "source": "caption",
        "evidence_text": "09:00",
        "subject": "self",
        "time_context": "Mondays",
        "place_context": "Crestwood",
    }
    transport.side_effect = [
        reply(EMPTY | {"clues": [inst]}),
        reply(EMPTY | {"clues": [routine]}),
        reply(
            {
                "clues": [routine | {"post_id": "p2"}, inst | {"post_id": "p1"}],
                "inferences": [CLAIM | {"occurrence_indices": [1, 0]}],
            }
        ),
    ]
    assert invoke(monkeypatch, "--live", "--max-requests", "5") == 0
    report = json.loads(local.read_text(encoding="utf-8"))
    for row in report["attempts"]:
        diagnostic = row["diagnostics"]
        assert "Crestwood" not in json.dumps(diagnostic)
        assert "09:00" not in json.dumps(diagnostic)
        expected, predicted = diagnostic["expected"], diagnostic["predicted"]
        assert expected["inferences"] == predicted["inferences"]
        assert {c["value_id"] for c in expected["clues"]} == {
            c["value_id"] for c in predicted["clues"]
        }
        assert any(c["source"] == "image" and c["box"] for c in predicted["clues"])
    for method in scoring.METHODS:
        result = report[method]
        assert result["clues"]["tp"] == 2
        assert result["by_source"]["image"]["tp"] == 1
        assert result["inference_accuracy"] == 1
        assert result["inferences"]["evidence_coverage"] == 1


def test_citation_grounding_and_occurrence_matching():
    case = inputs.load_cases(confirmed=True)["eval-cs-1"]
    items = [(post, b"", OcrResult("empty", ())) for post in case.batch.posts]
    quote = {
        "post_id": "p2",
        "type": "routine_time",
        "subject": "self",
        "source": "caption",
        "evidence_text": "09:00",
        "time_context": "Mondays",
        "place_context": "Crestwood",
    }
    answer = arms.Answer(
        clues=[quote, quote], inferences=[CLAIM | {"occurrence_indices": [0]}]
    )
    observed = arms.validate_baseline(answer, items)
    assert not observed.covered
    expected = scoring.Truth(
        Counter([("p2", "caption", "routine_time", "09:00")]), Counter()
    )
    counts = scoring.compare(observed, expected)
    assert counts["caption"] == {"tp": 1, "fp": 1}
    assert counts["campus_schedule_exposure"]["fp"] == 1
    answer.inferences[0].occurrence_indices = [-1]
    with pytest.raises(ValueError):
        arms.validate_baseline(answer, items)
    answer.inferences.clear()
    answer.clues[0].evidence_text = "invented"
    with pytest.raises(ValueError):
        arms.validate_baseline(answer, items)


def test_changed_prepared_source_blocked_before_transport(monkeypatch, transport):
    provider = arms.EvaluationProvider(
        {"UNSHWN_ENABLE_LIVE_GEMINI": "1", "GEMINI_API_KEY": "test-only-placeholder"},
        ["not-approved"],
    )
    case = inputs.load_cases(confirmed=True)["eval-cs-1"]
    with pytest.raises(ProviderError, match="unapproved_fixture"):
        provider.extract(case.batch.posts[0], b"changed", OcrResult("empty", ()))
    transport.assert_not_called()


@pytest.mark.parametrize(
    ("subject", "conflict", "matches", "introduced"),
    [
        ("self", False, True, False),
        (" MiRa ", False, True, True),
        ("Mira", True, False, False),
        ("unknown", False, False, False),
        ("untrusted-name", False, False, False),
    ],
)
def test_baseline_identity_needs_unique_introduction(
    subject, conflict, matches, introduced
):
    cases = inputs.load_cases(confirmed=True)
    cid = "eval-ir-1"
    truth = scoring.load_truth(cases)[0][cid]
    items = [(p, b"", OcrResult("empty", ())) for p in cases[cid].batch.posts]
    if conflict:
        items[1][0].caption = "I'm Gale."
    category = "impersonation_risk"
    answer = arms.Answer(
        clues=[],
        inferences=[
            {"category": category, "subject": subject, "occurrence_indices": []}
        ],
    )
    data = arms.validate_baseline(answer, items)
    counts = scoring.compare(data, truth)
    assert counts[category] == ({"tp": 1} if matches else {"fp": 1, "fn": 1})
    record = scoring.diagnose(cid, truth, data)
    assert record.predicted.inferences[0].via_introduction == introduced
    assert record.expected.inferences[0].subject == "self"
    for raw in ("mira", "untrusted-name", "1998-07-04", "example.invalid"):
        assert raw not in record.model_dump_json().casefold()


@pytest.mark.parametrize(
    ("cid", "exact", "phrase"),
    [
        ("eval-cs-1", "09:00", "every Monday at 09:00"),
        ("eval-neg-unrelated", "08:00", "08:00 every morning"),
    ],
)
def test_caption_time_normalizes_before_exact_scoring(cid, exact, phrase):
    cases = inputs.load_cases(confirmed=True)
    truth = scoring.load_truth(cases)[0][cid]
    case = cases[cid]
    items = [(p, b"", OcrResult("empty", ())) for p in case.batch.posts]
    for quote in (exact, phrase):
        answer = arms.Answer(
            clues=[
                {
                    "post_id": "p2",
                    "type": "routine_time",
                    "subject": "private-name",
                    "source": "caption",
                    "time_context": "unknown",
                    "place_context": "unknown",
                    "evidence_text": quote,
                }
            ],
            inferences=[],
        )
        observed = arms.validate_baseline(answer, items)
        counts = scoring.compare(observed, truth)
        assert counts["caption"] == {"tp": 1}
        diag = scoring.diagnose(cid, truth, observed)
        expected = next(c for c in diag.expected.clues if c.source == "caption")
        (actual,) = diag.predicted.clues
        assert actual.value_id == expected.value_id
        assert actual.span.slice(items[1][0].caption) == exact
        assert actual.normalized_length == len(exact)
        # An unnormalized phrase still fails the same exact comparison.
        observed.clues[0].normalized_value = phrase
        assert scoring.compare(observed, truth)["caption"] == {"fp": 1, "fn": 1}
        assert (
            exact not in diag.model_dump_json()
            and "private-name" not in diag.model_dump_json()
        )
