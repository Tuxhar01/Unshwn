"""Phase 6B tests: controlled live AI analysis with mocked providers only."""

import json
from datetime import date

from fastapi.testclient import TestClient

from app.extraction.providers import ProviderError
from app.main import create_app

AS_OF = date(2026, 12, 24)


class FakeProvider:
    name = "gemini"
    model = "gemini-3.1-flash-lite"

    def __init__(self, handler):
        self._handler = handler
        self.calls = 0

    def extract(self, post, png, ocr, *, timeout_ms, retry_hint):
        self.calls += 1
        return self._handler(post, png, ocr)

    def generate(self, inputs, *, instruction, schema, timeout_ms):
        raise AssertionError("unexpected batch call")


def test_public_app_excludes_live_analysis_routes():
    client = TestClient(create_app(private=False, as_of=AS_OF))
    assert client.get("/live-status").status_code == 404
    assert (
        client.post(
            "/live-analyze",
            json={"dataset_id": "unseen-campus", "confirm_fictional": True},
        ).status_code
        == 404
    )


def test_live_analyze_rejects_unapproved_or_unconfirmed_requests():
    client = TestClient(create_app(private=True, as_of=AS_OF))
    assert (
        client.post(
            "/live-analyze",
            json={"dataset_id": "personal-upload", "confirm_fictional": True},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/live-analyze",
            json={"dataset_id": "unseen-campus", "confirm_fictional": False},
        ).status_code
        == 422
    )


def test_live_analyze_fails_closed_when_provider_disabled():
    def disabled():
        raise ProviderError("live_disabled")

    client = TestClient(
        create_app(private=True, as_of=AS_OF, provider_factory=disabled)
    )
    res = client.post(
        "/live-analyze",
        json={"dataset_id": "unseen-campus", "confirm_fictional": True},
    )
    assert res.status_code == 503
    assert res.json() == {"detail": "live_disabled"}


def test_hallucinated_evidence_is_rejected_without_saved_fallback():
    def hallucinate(post, png, ocr):
        return json.dumps(
            {
                "post_id": post.id,
                "clues": [
                    {
                        "id": "h1",
                        "type": "contact",
                        "normalized_value": "ghost@hallucinated.invalid",
                        "subject": "self",
                        "time_context": "unknown",
                        "place_context": "unknown",
                        "occurrences": [
                            {
                                "id": "o1",
                                "post_id": post.id,
                                "source": "caption",
                                "evidence_text": "ghost@hallucinated.invalid",
                                "legibility": "explicit",
                                "span": {"start": 0, "end": 26},
                            }
                        ],
                    }
                ],
                "contextual_evidence": [],
            }
        )

    provider = FakeProvider(hallucinate)
    client = TestClient(
        create_app(private=True, as_of=AS_OF, provider_factory=lambda: provider)
    )
    res = client.post(
        "/live-analyze",
        json={"dataset_id": "unseen-campus", "confirm_fictional": True},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "incomplete"
    assert body["analysis"] is None
    assert body["rejected_issue_count"] >= 1
    assert body["provenance"] == "fresh"


def test_malformed_model_json_returns_incomplete():
    provider = FakeProvider(lambda post, png, ocr: "{not-valid-json")
    client = TestClient(
        create_app(private=True, as_of=AS_OF, provider_factory=lambda: provider)
    )
    res = client.post(
        "/live-analyze",
        json={"dataset_id": "unseen-campus", "confirm_fictional": True},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "incomplete"
    assert res.json()["analysis"] is None


def test_provider_timeout_and_quota_exhaustion_report_safe_errors():
    for code in ("provider_timeout", "quota_exhausted"):
        def fail(post, png, ocr, _code=code):
            raise ProviderError(_code)

        provider = FakeProvider(fail)
        client = TestClient(
            create_app(private=True, as_of=AS_OF, provider_factory=lambda _p=provider: _p)
        )
        res = client.post(
            "/live-analyze",
            json={"dataset_id": "unseen-campus", "confirm_fictional": True},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "failed"
        assert body["error"] == code
        assert body["analysis"] is None


def test_valid_extraction_resists_prompt_injection_and_reasons_deterministically():
    def extract(post, png, ocr):
        clues = []
        if post.id == "u1":
            clues.append(
                {
                    "id": "c1",
                    "type": "institution",
                    "normalized_value": "Northbrook College",
                    "subject": "self",
                    "time_context": "current",
                    "place_context": "Northbrook College",
                    "occurrences": [
                        {
                            "id": "o1",
                            "post_id": "u1",
                            "source": "image",
                            "evidence_text": "NORTHBROOK COLLEGE",
                            "legibility": "legible",
                            "box": {"x": 0.05, "y": 0.05, "width": 0.55, "height": 0.12},
                        }
                    ],
                }
            )
            # Use exact OCR match for Northbrook College if present
            words = [w for w in ocr.words if w.text.upper() in {"NORTHBROOK", "COLLEGE"}]
            if len(words) >= 2:
                xs = [w.box.x for w in words]
                ys = [w.box.y for w in words]
                rs = [w.box.x + w.box.width for w in words]
                bs = [w.box.y + w.box.height for w in words]
                clues[0]["occurrences"][0]["box"] = {
                    "x": min(xs),
                    "y": min(ys),
                    "width": max(rs) - min(xs),
                    "height": max(bs) - min(ys),
                }
                clues[0]["occurrences"][0]["evidence_text"] = " ".join(w.text for w in words)
                clues[0]["normalized_value"] = " ".join(w.text for w in words)
                clues[0]["place_context"] = " ".join(w.text for w in words)
            else:
                clues = []
        elif post.id == "u2":
            inst = "Northbrook College"
            start = post.caption.index(inst)
            time_tok = "10:30"
            tstart = post.caption.index(time_tok)
            clues = [
                {
                    "id": "c1",
                    "type": "institution",
                    "normalized_value": inst,
                    "subject": "self",
                    "time_context": "current",
                    "place_context": inst,
                    "occurrences": [
                        {
                            "id": "o1",
                            "post_id": "u2",
                            "source": "caption",
                            "evidence_text": inst,
                            "legibility": "explicit",
                            "span": {"start": start, "end": start + len(inst)},
                        }
                    ],
                },
                {
                    "id": "c2",
                    "type": "routine_time",
                    "normalized_value": time_tok,
                    "subject": "self",
                    "time_context": "current",
                    "place_context": inst,
                    "occurrences": [
                        {
                            "id": "o2",
                            "post_id": "u2",
                            "source": "caption",
                            "evidence_text": time_tok,
                            "legibility": "explicit",
                            "span": {"start": tstart, "end": tstart + len(time_tok)},
                        }
                    ],
                },
            ]
        # u3 contains prompt-injection text: extractor returns no clues (untrusted).
        return json.dumps(
            {"post_id": post.id, "clues": clues, "contextual_evidence": []}
        )

    provider = FakeProvider(extract)
    client = TestClient(
        create_app(private=True, as_of=AS_OF, provider_factory=lambda: provider)
    )
    res = client.post(
        "/live-analyze",
        json={"dataset_id": "unseen-campus", "confirm_fictional": True},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "complete"
    assert body["provenance"] == "fresh"
    assert body["request_count"] == 3
    assert [s["status"] for s in body["stages"]] == ["complete"] * 5
    # Deterministic rule engine still surfaces campus_schedule_exposure despite u3 injection!
    categories = [i["category"] for i in body["analysis"]["inferences"]]
    assert "campus_schedule_exposure" in categories
    assert body["fix_plan"]["verified"] is False
