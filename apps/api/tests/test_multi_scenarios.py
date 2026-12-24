"""Phase 6A tests: multiple approved fictional scenarios and isolation."""

import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app

ROOT = Path(__file__).resolve().parents[3]
AS_OF = date(2026, 12, 23)


def test_mira_scenario_remains_unchanged():
    client = TestClient(create_app(private=False, as_of=AS_OF))
    res = client.post("/recompute", json={"fixture_id": "mira"})
    assert res.status_code == 200
    body = res.json()
    assert body["exposure_level"] == "high"
    assert [(i["category"], i["severity"]) for i in body["inferences"]] == [
        ("impersonation_risk", 4)
    ]
    assert body["tipping_points"][0]["trigger_post_id"] == "p3"


def test_tara_home_routine_scenario_triggers_severity_5_with_context():
    client = TestClient(create_app(private=False, as_of=AS_OF))
    res = client.post("/recompute", json={"fixture_id": "tara"})
    assert res.status_code == 200
    body = res.json()
    assert body["exposure_level"] == "high"
    assert [(i["category"], i["severity"]) for i in body["inferences"]] == [
        ("home_routine_exposure", 5)
    ]
    assert {f["predicate"] for f in body["contextual_evidence"]} == {
        "repetition",
        "home_departure",
    }
    assert body["tipping_points"][0]["trigger_post_id"] == "t2"

    # Excluding t2 breaks the routine finding cleanly
    excl = client.post(
        "/recompute", json={"fixture_id": "tara", "excluded_post_ids": ["t2"]}
    )
    assert excl.status_code == 200
    assert excl.json()["exposure_level"] == "no_rules_triggered"
    assert excl.json()["run_status"] == "simulated"

    # Server-generated fix plan is explicitly simulated and removes the finding
    plan = client.post("/fix", json={"fixture_id": "tara"})
    assert plan.status_code == 200
    pbody = plan.json()
    assert pbody["verified"] is False
    assert pbody["after"]["exposure_level"] == "no_rules_triggered"
    assert len(pbody["inferences_removed"]) == 1


def test_arjun_negative_control_produces_no_findings():
    client = TestClient(create_app(private=False, as_of=AS_OF))
    res = client.post("/recompute", json={"fixture_id": "arjun"})
    assert res.status_code == 200
    body = res.json()
    assert body["exposure_level"] == "no_rules_triggered"
    assert body["inferences"] == []
    assert body["tipping_points"] == []
    assert len(body["clues"]) == 4

    plan = client.post("/fix", json={"fixture_id": "arjun"})
    assert plan.status_code == 200
    assert plan.json()["actions"] == []
    assert plan.json()["total_cost"] == 0
    assert plan.json()["verified"] is False


def test_scenario_isolation_rejects_cross_scenario_ids():
    client = TestClient(create_app(private=False, as_of=AS_OF))
    assert (
        client.post(
            "/recompute", json={"fixture_id": "tara", "excluded_post_ids": ["p1"]}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/recompute", json={"fixture_id": "arjun", "dismissed_clue_ids": ["tara-home"]}
        ).status_code
        == 422
    )
    assert (
        client.post("/recompute", json={"fixture_id": "unknown"}).status_code == 422
    )


def test_new_scenario_manifests_and_assets_match_hashes():
    for fid in ("tara", "arjun"):
        manifest_path = ROOT / "apps" / "web" / "public" / "demo" / fid / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert manifest["fixture_id"] == fid
        assert manifest["verification_url"] is None
        for entry in manifest["posts"]:
            disk = manifest_path.parent / "posts" / entry["image_ref"]
            assert sha256(disk.read_bytes()).hexdigest() == entry["sha256"]
