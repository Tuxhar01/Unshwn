"""Phase 6C tests: private user investigation uploads using mocked providers only."""

import base64
import json
from datetime import date
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from app.extraction.providers import ProviderError
from app.main import create_app

AS_OF = date(2026, 12, 24)


def _png_b64(color=(240, 236, 230)) -> str:
    buf = BytesIO()
    Image.new("RGB", (320, 200), color).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _upload(pid: str, order: int, caption: str = "", data: str | None = None) -> dict:
    return {
        "id": pid,
        "order": order,
        "caption": caption,
        "filename": f"{pid}.png",
        "image_base64": data if data is not None else _png_b64(),
    }


class FakeProvider:
    name = "gemini"
    model = "gemini-3.1-flash-lite"

    def __init__(self, handler):
        self._handler = handler

    def extract(self, post, png, ocr, *, timeout_ms, retry_hint):
        return self._handler(post, png, ocr)

    def generate(self, inputs, *, instruction, schema, timeout_ms):
        raise AssertionError("unexpected batch call")


def test_public_app_blocks_user_investigation_routes():
    client = TestClient(create_app(private=False, as_of=AS_OF))
    assert client.get("/investigate/status").status_code == 404
    assert (
        client.post(
            "/investigate",
            json={
                "posts": [_upload("p1", 1)],
                "confirm_authorized": True,
                "consent_third_party_ai": True,
            },
        ).status_code
        == 404
    )


def test_consent_and_upload_limits_are_enforced():
    client = TestClient(create_app(private=True, as_of=AS_OF))
    # Missing authorization / consent
    assert (
        client.post(
            "/investigate",
            json={
                "posts": [_upload("p1", 1)],
                "confirm_authorized": False,
                "consent_third_party_ai": True,
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/investigate",
            json={
                "posts": [_upload("p1", 1)],
                "confirm_authorized": True,
                "consent_third_party_ai": False,
            },
        ).status_code
        == 422
    )
    # Too many posts (>5)
    assert (
        client.post(
            "/investigate",
            json={
                "posts": [_upload(f"p{i}", i) for i in range(1, 7)],
                "confirm_authorized": True,
                "consent_third_party_ai": True,
            },
        ).status_code
        == 422
    )
    # Duplicate IDs
    assert (
        client.post(
            "/investigate",
            json={
                "posts": [_upload("p1", 1), _upload("p1", 2)],
                "confirm_authorized": True,
                "consent_third_party_ai": True,
            },
        ).status_code
        == 422
    )
    # Invalid image signature
    bad_bytes = base64.b64encode(b"not-an-image").decode("ascii")
    assert (
        client.post(
            "/investigate",
            json={
                "posts": [_upload("p1", 1, data=bad_bytes)],
                "confirm_authorized": True,
                "consent_third_party_ai": True,
            },
        ).status_code
        == 422
    )
    # Oversized (>5 MB)
    huge = base64.b64encode(b"\x00" * (5_000_001)).decode("ascii")
    assert (
        client.post(
            "/investigate",
            json={
                "posts": [_upload("p1", 1, data=huge)],
                "confirm_authorized": True,
                "consent_third_party_ai": True,
            },
        ).status_code
        in {413, 422}
    )


def test_single_post_zero_findings_reports_honest_disclaimer():
    provider = FakeProvider(
        lambda post, png, ocr: json.dumps(
            {"post_id": post.id, "clues": [], "contextual_evidence": []}
        )
    )
    client = TestClient(
        create_app(private=True, as_of=AS_OF, provider_factory=lambda: provider)
    )
    res = client.post(
        "/investigate",
        json={
            "posts": [_upload("p1", 1, "Sunny afternoon.")],
            "confirm_authorized": True,
            "consent_third_party_ai": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "complete"
    assert body["provenance"] == "fresh"
    assert body["source"] == "user_upload"
    assert body["zero_findings_note"]
    assert "does not guarantee" in body["zero_findings_note"]


def test_multi_post_user_investigation_runs_full_deterministic_pipeline():
    def extract(post, png, ocr):
        clues = []
        if post.id == "p1":
            inst = "Northbrook College"
            s = post.caption.index(inst)
            clues.append(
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
                            "post_id": "p1",
                            "source": "caption",
                            "evidence_text": inst,
                            "legibility": "explicit",
                            "span": {"start": s, "end": s + len(inst)},
                        }
                    ],
                }
            )
        elif post.id == "p2":
            email = "me@example.invalid"
            s = post.caption.index(email)
            clues.append(
                {
                    "id": "c1",
                    "type": "contact",
                    "normalized_value": email,
                    "subject": "self",
                    "time_context": "current",
                    "place_context": "unknown",
                    "occurrences": [
                        {
                            "id": "o1",
                            "post_id": "p2",
                            "source": "caption",
                            "evidence_text": email,
                            "legibility": "explicit",
                            "span": {"start": s, "end": s + len(email)},
                        }
                    ],
                }
            )
        return json.dumps(
            {"post_id": post.id, "clues": clues, "contextual_evidence": []}
        )

    provider = FakeProvider(extract)
    client = TestClient(
        create_app(private=True, as_of=AS_OF, provider_factory=lambda: provider)
    )
    res = client.post(
        "/investigate",
        json={
            "posts": [
                _upload("p1", 1, "Studying at Northbrook College."),
                _upload("p2", 2, "My email is me@example.invalid."),
            ],
            "confirm_authorized": True,
            "consent_third_party_ai": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "complete"
    assert body["accepted_clue_count"] == 2
    assert [i["category"] for i in body["analysis"]["inferences"]] == [
        "targeted_phishing_risk"
    ]
    assert body["fix_plan"]["verified"] is False


def test_provider_failure_never_substitutes_fictional_results():
    def fail():
        raise ProviderError("live_disabled")

    client = TestClient(create_app(private=True, as_of=AS_OF, provider_factory=fail))
    res = client.post(
        "/investigate",
        json={
            "posts": [_upload("p1", 1, "Test")],
            "confirm_authorized": True,
            "consent_third_party_ai": True,
        },
    )
    assert res.status_code == 503
    assert res.json() == {"detail": "live_disabled"}


def test_public_app_blocks_verify_route():
    client = TestClient(create_app(private=False, as_of=AS_OF))
    assert client.post("/investigate/verify", json={}).status_code == 404


def test_verify_route_distinguishes_verified_failed_and_inconclusive():
    from app.extraction.__main__ import load_fixture
    from app.extraction.ocr import OcrResult
    from app.extraction.providers import MockProvider

    batch, images = load_fixture(confirmed=True)
    uploads = [
        {
            "id": p.id,
            "order": p.order,
            "caption": p.caption,
            "filename": p.image_ref,
            "image_base64": base64.b64encode(images[p.image_ref]).decode("ascii"),
        }
        for p in batch.posts
    ]

    # 1. Run fresh baseline with MockProvider
    mock_client = TestClient(
        create_app(private=True, as_of=AS_OF, provider_factory=MockProvider)
    )
    init = mock_client.post(
        "/investigate",
        json={
            "posts": uploads,
            "confirm_authorized": True,
            "consent_third_party_ai": True,
        },
    )
    assert init.status_code == 200
    body = init.json()
    assert body["status"] == "complete"
    assert body["analysis"]["exposure_level"] == "high"
    assert len(body["fix_plan"]["actions"]) == 2

    # 2. Full 2-blur verification -> verified!
    verified = mock_client.post(
        "/investigate/verify",
        json={
            "posts": uploads,
            "before": {
                k: body["analysis"][k]
                for k in (
                    "version",
                    "run_status",
                    "provenance",
                    "posts",
                    "clues",
                    "contextual_evidence",
                    "inferences",
                    "questions",
                    "exposure_level",
                )
            },
            "actions": body["fix_plan"]["actions"],
            "confirm_authorized": True,
            "consent_third_party_ai": True,
        },
    )
    assert verified.status_code == 200
    vbody = verified.json()
    assert vbody["status"] == "verified"
    assert vbody["before_exposure"] == "high"
    assert vbody["after_exposure"] == "no_rules_triggered"
    assert len(vbody["removed_finding_ids"]) == 1
    assert vbody["remaining_finding_ids"] == []
    assert vbody["residual_detected"] is False
    assert vbody["total_cost"] == 2

    # 3. Partial 1-blur edit -> failed (residual risk remains!)
    partial = mock_client.post(
        "/investigate/verify",
        json={
            "posts": uploads,
            "before": {
                k: body["analysis"][k]
                for k in (
                    "version",
                    "run_status",
                    "provenance",
                    "posts",
                    "clues",
                    "contextual_evidence",
                    "inferences",
                    "questions",
                    "exposure_level",
                )
            },
            "actions": body["fix_plan"]["actions"][:1],
            "confirm_authorized": True,
            "consent_third_party_ai": True,
        },
    )
    assert partial.status_code == 200
    pbody = partial.json()
    assert pbody["status"] == "failed"
    assert pbody["residual_detected"] is True
    assert len(pbody["remaining_finding_ids"]) == 1

    # 4. Provider timeout on fresh pass -> inconclusive (never verified!)
    def timeout_extract(post, png, ocr):
        raise ProviderError("provider_timeout")

    timeout_client = TestClient(
        create_app(
            private=True,
            as_of=AS_OF,
            provider_factory=lambda: FakeProvider(timeout_extract),
        )
    )
    inconclusive = timeout_client.post(
        "/investigate/verify",
        json={
            "posts": uploads,
            "before": {
                k: body["analysis"][k]
                for k in (
                    "version",
                    "run_status",
                    "provenance",
                    "posts",
                    "clues",
                    "contextual_evidence",
                    "inferences",
                    "questions",
                    "exposure_level",
                )
            },
            "actions": body["fix_plan"]["actions"],
            "confirm_authorized": True,
            "consent_third_party_ai": True,
        },
    )
    assert inconclusive.status_code == 200
    assert inconclusive.json()["status"] == "inconclusive"
    assert inconclusive.json()["error"] == "provider_timeout"
    _ = OcrResult


def test_verify_route_reports_after_clues_when_new_identifier_keeps_finding_active():
    """Reproduce Phase 6D.1 root cause: blurring both emails removes contact text in OCR,
    yet a newly proposed identifier ('MIRA') paired with birth_date keeps impersonation_risk
    active honestly and exposes after_clues + after_findings for diagnostics."""
    from app.extraction.__main__ import load_fixture
    from app.extraction.providers import MockProvider

    batch, images = load_fixture(confirmed=True)
    uploads = [
        {
            "id": p.id,
            "order": p.order,
            "caption": p.caption,
            "filename": p.image_ref,
            "image_base64": base64.b64encode(images[p.image_ref]).decode("ascii"),
        }
        for p in batch.posts
    ]

    # Baseline with MockProvider produces contact (p1, p2) + birth_date (p3) -> 2 blur actions
    mock_client = TestClient(
        create_app(private=True, as_of=AS_OF, provider_factory=MockProvider)
    )
    init = mock_client.post(
        "/investigate",
        json={
            "posts": uploads,
            "confirm_authorized": True,
            "consent_third_party_ai": True,
        },
    )
    assert init.status_code == 200
    body = init.json()
    assert len(body["fix_plan"]["actions"]) == 2

    # Pass 2 mock asserts OCR no longer contains the blurred email, and proposes MIRA (identifier)
    def post_edit_extract(post, png, ocr):
        words = [w.text for w in ocr.words]
        assert "mira@example.invalid" not in words
        clues = []
        if post.id == "p1":
            mira_word = next(w for w in ocr.words if w.text == "MIRA")
            clues.append(
                {
                    "id": "c1",
                    "type": "identifier",
                    "normalized_value": "MIRA",
                    "subject": "self",
                    "time_context": "unknown",
                    "place_context": "unknown",
                    "occurrences": [
                        {
                            "id": "o1",
                            "post_id": "p1",
                            "source": "image",
                            "evidence_text": "MIRA",
                            "legibility": "legible",
                            "box": mira_word.box.model_dump(),
                        }
                    ],
                }
            )
        elif post.id == "p3":
            token = "2001-05-16"
            s = post.caption.index(token)
            clues.append(
                {
                    "id": "c1",
                    "type": "birth_date",
                    "normalized_value": token,
                    "subject": "self",
                    "time_context": token,
                    "place_context": "unknown",
                    "occurrences": [
                        {
                            "id": "o1",
                            "post_id": "p3",
                            "source": "caption",
                            "evidence_text": token,
                            "legibility": "explicit",
                            "span": {"start": s, "end": s + len(token)},
                        }
                    ],
                }
            )
        return json.dumps(
            {"post_id": post.id, "clues": clues, "contextual_evidence": []}
        )

    client = TestClient(
        create_app(
            private=True,
            as_of=AS_OF,
            provider_factory=lambda: FakeProvider(post_edit_extract),
        )
    )
    res = client.post(
        "/investigate/verify",
        json={
            "posts": uploads,
            "before": {
                k: body["analysis"][k]
                for k in (
                    "version",
                    "run_status",
                    "provenance",
                    "posts",
                    "clues",
                    "contextual_evidence",
                    "inferences",
                    "questions",
                    "exposure_level",
                )
            },
            "actions": body["fix_plan"]["actions"],
            "confirm_authorized": True,
            "consent_third_party_ai": True,
        },
    )
    assert res.status_code == 200
    vbody = res.json()
    assert vbody["status"] == "failed"
    assert vbody["residual_detected"] is False
    assert vbody["after_exposure"] == "high"
    assert len(vbody["remaining_finding_ids"]) == 1
    assert any(
        c["type"] == "identifier" and c["value"] == "MIRA" and c["post_ids"] == ["p1"]
        for c in vbody["after_clues"]
    )
    assert any(
        f["category"] == "impersonation_risk" and f["severity"] == 4
        for f in vbody["after_findings"]
    )
