from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.contracts import FixPlan, RecomputeResult
from app.main import app, create_app


def test_public_recomputes_from_evidence_and_plans_for_the_selection():
    with TestClient(app) as client:
        payload = {"fixture_id": "mira", "excluded_post_ids": ["p1"]}
        result = RecomputeResult.model_validate(
            client.post("/recompute", json=payload).json()
        )
        assert result.provenance == "saved" and result.run_status == "simulated"
        assert result.tipping_points[0].earlier_post_ids == ["p2"]
        plan = FixPlan.model_validate(client.post("/fix", json=payload).json())
        assert plan.total_cost == 1 and not plan.verified
        assert plan.actions[0].post_id == "p2"
        changed = client.post(
            "/fix", json=payload | {"removed_occurrence_ids": ["contact-poster"]}
        ).json()
        assert changed["total_cost"] == 0 and changed["actions"] == []
        restored = client.post("/recompute", json={"fixture_id": "mira"}).json()
        assert restored["run_status"] == "complete" and len(restored["paths"]) == 2


@pytest.mark.parametrize("route", ["/fix", "/recompute"])
def test_public_selection_rejects_invalid_ids_and_untrusted_decisions(route):
    with TestClient(app) as client:
        for change in (
            {"fixture_id": "other"},
            {"ordered_post_ids": ["p2"]},
            {"excluded_post_ids": ["p6"]},
            {"dismissed_clue_ids": ["missing"]},
            {"removed_occurrence_ids": ["missing"]},
            {"removed_occurrence_ids": ["contact-card"] * 2},
            {"severity": 5},
            {"run_status": "complete"},
            {"exposure_level": "low"},
            {"verified": True},
            {"cost": 1},
            {"actions": []},
            {"inferences": []},
            {"posts": [{"caption": "confidential"}]},
            {"clues": []},
            {"as_of": "2020-01-01"},
        ):
            response = client.post(route, json={"fixture_id": "mira"} | change)
            assert response.status_code == 422
            assert "confidential" not in response.text
        assert client.post("/analyze", json={}).status_code == 404


def test_private_input_is_explicit_and_never_accepts_verdicts_or_bad_evidence(proof):
    payload = {
        "posts": proof["posts"],
        "clues": [
            {k: v for k, v in c.items() if k != "dismissed"} for c in proof["clues"]
        ],
    }
    with TestClient(app) as client:
        assert client.post("/recompute", json=payload).status_code == 422
    with TestClient(create_app(private=True, as_of=date(2026, 12, 21))) as client:
        assert (
            client.post("/recompute", json=payload).json()["exposure_level"] == "high"
        )
        assert client.post("/fix", json=payload).json()["total_cost"] == 2
        for bad in (
            {"verified": True},
            {"total_cost": 0},
            {"severity": 1},
            {"inferences": []},
            {"excluded_post_ids": ["bad"]},
            {"removed_occurrence_ids": ["bad"]},
        ):
            assert client.post("/fix", json=payload | bad).status_code == 422
        birth = payload["clues"][1]
        birth["normalized_value"] = "2000-01-01"
        assert client.post("/recompute", json=payload).status_code == 422
        birth["normalized_value"] = birth["occurrences"][0]["evidence_text"]
        birth["occurrences"][0]["span"]["start"] += 1
        response = client.post("/recompute", json=payload)
        assert response.status_code == 422 and "2001-05-16" not in response.text
