"""Exercise both private transports offline, including the shared retry slot."""

import json
import sys
from base64 import b64decode
from unittest.mock import AsyncMock, Mock

import httpx2
import pytest
from google.genai import errors, types
from google.genai._api_client import BaseApiClient

from app.extraction import __main__ as cli
from app.extraction import service
from app.extraction.groq import ENDPOINT, GROQ_MODEL, GroqProvider
from app.extraction.images import preprocess
from app.extraction.ocr import OcrResult
from app.extraction.proposals import Proposal
from app.extraction.providers import GEMINI_MODEL, GeminiProvider, ProviderError

EMPTY = {"clues": [], "contextual_evidence": []}
OCR = OcrResult("empty", ())


def response(payload=EMPTY, *, status=200, model=GROQ_MODEL, finish="stop"):
    return httpx2.Response(
        status,
        request=httpx2.Request("POST", ENDPOINT),
        json={
            "model": model,
            "choices": [
                {"finish_reason": finish, "message": {"content": json.dumps(payload)}}
            ],
        },
    )


@pytest.fixture(autouse=True)
def transports(monkeypatch):
    for name, model in (("GEMINI", GEMINI_MODEL), ("GROQ", GROQ_MODEL)):
        monkeypatch.setenv(f"UNSHWN_ENABLE_LIVE_{name}", "1")
        monkeypatch.setenv(f"{name}_MODEL", model)
        monkeypatch.setenv(f"{name}_API_KEY", f"private-{name}")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)
    monkeypatch.setattr("dotenv.dotenv_values", Mock(return_value={}))
    gemini = Mock(side_effect=AssertionError("unexpected Gemini request"))
    groq = AsyncMock(side_effect=AssertionError("unexpected Groq request"))
    monkeypatch.setattr(BaseApiClient, "request", gemini)
    monkeypatch.setattr(httpx2.AsyncClient, "post", groq)
    monkeypatch.setattr(service, "recognize", Mock(return_value=OCR))
    return gemini, groq


def diagnose(monkeypatch, *flags):
    monkeypatch.setattr(
        sys,
        "argv",
        ["extract", "--confirm-fictional", "--live", "--diagnose", "p1", *flags],
    )
    return cli.main()


def test_groq_requires_opt_in_key_approved_model_and_fixture(transports, monkeypatch):
    with pytest.raises(ProviderError, match="live_disabled"):
        GroqProvider({"GROQ_API_KEY": "private"})
    with pytest.raises(ProviderError, match="missing_configuration"):
        GroqProvider({"UNSHWN_ENABLE_LIVE_GROQ": "1"})
    monkeypatch.setenv("GROQ_MODEL", "other")
    with pytest.raises(SystemExit):
        diagnose(monkeypatch, "--groq-fallback")
    batch, images = cli.load_fixture(confirmed=True)
    batch.posts[-1].caption = "changed"
    with pytest.raises(ProviderError, match="unapproved_fixture"):
        cli.live_provider(batch, images, provider="groq")
    for transport in transports:
        transport.assert_not_called()


def test_503_uses_only_retry_and_cleaned_identical_inputs(
    transports, monkeypatch, capsys
):
    gemini, groq = transports
    gemini.side_effect = errors.ServerError(
        503, {"error": {"status": "UNAVAILABLE", "message": "private"}}
    )
    groq.side_effect = [response()]
    original = Proposal.model_json_schema()
    assert diagnose(monkeypatch, "--groq-fallback") == 0
    output = capsys.readouterr().out
    assert "private" not in output
    report = json.loads(output)
    assert report["provider"] == "mixed"
    (post,) = report["posts"]
    assert post["attempts"] == 2 and post["issues"][0]["retry"] == "fallback"
    assert post["request_trace"] == [
        {"provider": "gemini", "model": GEMINI_MODEL, "post_id": "p1"},
        {"provider": "groq", "model": GROQ_MODEL, "post_id": "p1"},
    ]
    gemini.assert_called_once()
    groq.assert_awaited_once()
    assert groq.call_args.args == (ENDPOINT,)
    assert groq.call_args.kwargs["headers"]["Authorization"] == "Bearer private-GROQ"
    body = json.loads(groq.call_args.kwargs["content"])
    assert body["model"] == GROQ_MODEL and body["max_completion_tokens"] == 4096
    assert body["reasoning_effort"] == "none" and not body["stream"]
    shape = body["response_format"]["json_schema"]
    assert shape["strict"] and shape["name"] == "Proposal"
    for obj in (shape["schema"], *shape["schema"]["$defs"].values()):
        assert obj["required"] == list(obj["properties"])
        assert obj["additionalProperties"] is False
    assert Proposal.model_json_schema() == original
    instruction, data = body["messages"]
    assert "Set box to null" in instruction["content"]
    text, image = data["content"]
    assert text["text"] == gemini.call_args.args[2]["contents"][0]["parts"][0]["text"]
    assert set(json.loads(text["text"])) == {"post_id", "caption", "ocr"}
    batch, images = cli.load_fixture(confirmed=True)
    ref = batch.posts[0].image_ref
    prefix, encoded = image["image_url"]["url"].split(",")
    assert prefix == "data:image/png;base64"
    assert b64decode(encoded) == preprocess(images[ref], ref).png


@pytest.mark.parametrize("code", [400, 401, 403, 404, 413, 422, 501])
def test_permanent_error_cannot_switch(transports, monkeypatch, code):
    gemini, groq = transports
    gemini.side_effect = errors.APIError(code, {"error": {"message": "private"}})
    assert diagnose(monkeypatch, "--groq-fallback") == 1
    gemini.assert_called_once()
    groq.assert_not_called()


def test_auth_detail_overrides_gateway_status(transports, monkeypatch):
    gemini, groq = transports
    gemini.side_effect = errors.ServerError(
        503, {"error": {"status": "UNAUTHENTICATED"}}
    )
    assert diagnose(monkeypatch, "--groq-fallback") == 1
    groq.assert_not_called()


def test_no_implicit_switch_even_if_both_keys_enabled(transports, monkeypatch):
    gemini, groq = transports
    gemini.side_effect = errors.ServerError(503, {"error": {}})
    assert diagnose(monkeypatch) == 1
    groq.assert_not_called()


def test_429_stops_primary_and_both_quotas_stop_batch(transports):
    gemini, groq = transports
    gemini.side_effect = errors.ClientError(429, {"error": {}})
    groq.side_effect = [response(), response({"private": "body"}, status=429)]
    result = service.extract_batch(
        *cli.load_fixture(confirmed=True), GeminiProvider(), fallback=GroqProvider()
    )
    gemini.assert_called_once()
    assert groq.await_count == 2
    assert [r.attempts for r in result.posts] == [2, 1, 0, 0, 0]
    assert result.posts[1].issues[0].category == "quota_exhausted"
    assert result.evidence is None and "private" not in result.model_dump_json()


def test_shared_deadline_can_prevent_switch(transports, monkeypatch):
    gemini, groq = transports
    clock = 0

    def slow(*args, **kwargs):
        nonlocal clock
        clock = 34
        raise httpx2.ReadTimeout("private")

    monkeypatch.setattr(service, "perf_counter", lambda: clock)
    gemini.side_effect = slow
    result = service.extract_batch(
        *cli.load_fixture(confirmed=True), GeminiProvider(), fallback=GroqProvider()
    )
    assert result.posts[0].issues[0].retry == "budget_exhausted"
    assert sum(r.attempts for r in result.posts) == 1
    groq.assert_not_called()


def test_fallback_uses_remaining_timeout(transports, monkeypatch):
    gemini, groq = transports
    clock = 0

    def slow(*args, **kwargs):
        nonlocal clock
        clock = 13.5
        raise errors.ServerError(504, {"error": {"status": "DEADLINE_EXCEEDED"}})

    monkeypatch.setattr(service, "perf_counter", lambda: clock)
    gemini.side_effect = slow
    groq.side_effect = [response()]
    batch, images = cli.load_fixture(confirmed=True)
    post = batch.posts[0]
    with_timeout = GroqProvider()
    send = AsyncMock(wraps=with_timeout._post)
    monkeypatch.setattr(with_timeout, "_post", send)
    run = service._extract_one(
        post,
        images[post.image_ref],
        GeminiProvider(),
        deadline=26,
        fallback=with_timeout,
    )
    assert run.status == "complete" and run.attempts == 2
    assert send.await_args.args[1] == 11


def test_invalid_evidence_never_switches_and_groq_cannot_bypass_validation(
    transports, monkeypatch, capsys
):
    gemini, groq = transports
    invented = {
        **EMPTY,
        "clues": [
            {
                "source": "caption",
                "subject": "self",
                "type": "contact",
                "time_context": "unknown",
                "place_context": "unknown",
                "box": None,
                "evidence_text": "invented@example.test",
            }
        ],
    }
    part = {"text": json.dumps(invented)}
    candidate = {"finishReason": "STOP", "content": {"parts": [part]}}
    gemini.side_effect = [
        types.HttpResponse(body=json.dumps({"candidates": [candidate]})),
        errors.ServerError(503, {"error": {}}),
    ]
    assert diagnose(monkeypatch, "--groq-fallback") == 1
    assert gemini.call_count == 2
    groq.assert_not_called()
    assert "quote_not_found" in capsys.readouterr().out
    groq.side_effect = [response(invented), response(invented)]
    assert diagnose(monkeypatch, "--provider", "groq") == 1
    output = capsys.readouterr().out
    assert groq.await_count == 2
    assert "quote_not_found" in output and "invented" not in output


@pytest.mark.parametrize(
    "reply",
    [
        response(model="private"),
        response(finish="length"),
        response(status=401),
        httpx2.ReadTimeout("private"),
    ],
)
def test_secondary_failure_cannot_get_a_third_attempt(
    transports, monkeypatch, capsys, reply
):
    gemini, groq = transports
    gemini.side_effect = httpx2.ConnectError("private")
    groq.side_effect = [reply]
    assert diagnose(monkeypatch, "--groq-fallback") == 1
    output = capsys.readouterr().out
    assert "private" not in output and json.loads(output)["posts"][0]["attempts"] == 2
    assert gemini.call_count == groq.await_count == 1
