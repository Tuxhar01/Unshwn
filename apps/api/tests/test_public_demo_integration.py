"""Public-demo integration, CORS, asset bundle, and security boundary tests."""

import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "apps" / "api" / "scripts" / "export_demo_assets.py"


def _load_exporter():
    spec = importlib.util.spec_from_file_location("export_demo_assets", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_public_demo_lifecycle_and_simulated_fix():
    client = TestClient(create_app(private=False, as_of=date(2026, 12, 21)))

    # 1. Initial load
    initial = client.post("/recompute", json={"fixture_id": "mira"})
    assert initial.status_code == 200
    body = initial.json()
    assert body["run_status"] == "complete"
    assert body["provenance"] == "saved"
    assert body["exposure_level"] == "high"
    assert [i["category"] for i in body["inferences"]] == ["impersonation_risk"]

    # 2. Exclude supporting post p3 (birth_date) -> finding disappears & simulated
    excluded = client.post(
        "/recompute", json={"fixture_id": "mira", "excluded_post_ids": ["p3"]}
    )
    assert excluded.status_code == 200
    ex_body = excluded.json()
    assert ex_body["run_status"] == "simulated"
    assert ex_body["exposure_level"] == "no_rules_triggered"
    assert ex_body["inferences"] == []
    assert ex_body["inferences_removed"]

    # 3. Restore -> finding returns
    restored = client.post(
        "/recompute", json={"fixture_id": "mira", "excluded_post_ids": []}
    )
    assert restored.status_code == 200
    assert restored.json()["exposure_level"] == "high"
    assert restored.json()["run_status"] == "complete"

    # 4. Fix plan is server-generated and always explicitly simulated
    plan = client.post("/fix", json={"fixture_id": "mira"})
    assert plan.status_code == 200
    plan_body = plan.json()
    assert plan_body["verified"] is False
    assert plan_body["after"]["run_status"] == "simulated"
    assert plan_body["total_cost"] == 2
    assert [(a["kind"], a["post_id"]) for a in plan_body["actions"]] == [
        ("blur", "p1"),
        ("blur", "p2"),
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {"fixture_id": "unknown"},
        {"fixture_id": "mira", "excluded_post_ids": ["p99"]},
        {"fixture_id": "mira", "dismissed_clue_ids": ["fake-clue"]},
        {"fixture_id": "mira", "removed_occurrence_ids": ["fake-occ"]},
        {"fixture_id": "mira", "ordered_post_ids": ["p1"]},
    ],
)
def test_public_api_rejects_invalid_fixture_and_selection_ids(payload):
    client = TestClient(create_app(private=False, as_of=date(2026, 12, 21)))
    response = client.post("/recompute", json=payload)
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid evidence or selection"}


def test_public_api_excludes_private_and_upload_routes():
    client = TestClient(create_app(private=False, as_of=date(2026, 12, 21)))
    assert client.post("/redact").status_code == 404
    assert client.post("/analyze").status_code == 404


def test_cors_is_disabled_by_default_and_explicit_when_configured():
    default_client = TestClient(create_app(private=False))
    res = default_client.get("/health", headers={"Origin": "https://example.org"})
    assert "access-control-allow-origin" not in res.headers

    allowed_client = TestClient(
        create_app(private=False, cors_origins=["https://demo.unshwn.example"])
    )
    ok = allowed_client.get(
        "/health", headers={"Origin": "https://demo.unshwn.example"}
    )
    assert ok.headers.get("access-control-allow-origin") == "https://demo.unshwn.example"
    blocked = allowed_client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in blocked.headers

    with pytest.raises(ValueError, match="wildcard"):
        create_app(private=False, cors_origins=["*"])


def test_bundled_demo_assets_pass_standalone_integrity_check():
    exporter = _load_exporter()
    exporter.check_assets(exporter.DEFAULT_DEST)
    manifest = json.loads(
        (exporter.DEFAULT_DEST / "manifest.json").read_text(encoding="utf-8")
    )
    replay = json.loads(
        (exporter.DEFAULT_DEST / "verification" / "replay.json").read_text(
            encoding="utf-8"
        )
    )
    assert [p["post_id"] for p in manifest["posts"]] == ["p1", "p2", "p3", "p4", "p5"]
    assert replay["provider"] == "gemini"
    assert replay["verification"]["status"] == "saved"
    assert replay["verification"]["fix"]["actions"][0]["kind"] == "caption_edit"
    assert replay["verification"]["fix"]["actions"][0]["post_id"] == "p3"
