"""Offline demonstration using bundled fictional evidence only."""

import json
from datetime import UTC, datetime

from app.contracts import PublicDemoInput, Selection
from app.intervention.solver import solve

from .service import Scenario


def main() -> None:
    scenario = Scenario.demo(
        PublicDemoInput(fixture_id="mira"), as_of=datetime.now(UTC).date()
    )
    before = scenario.recompute()
    plan = solve(scenario)
    output = {
        "source": before.provenance,
        "exposure": before.exposure_level,
        "findings": [
            {"category": f.category, "severity": f.severity, "supports": f.support_sets}
            for f in before.inferences
        ],
        "occurrences": {c.id: [o.id for o in c.occurrences] for c in before.clues},
        "tipping_points": [
            {"trigger": p.trigger_post_id, "earlier": p.earlier_post_ids}
            for p in before.tipping_points
        ],
        "exposure_without_each_post": {
            p.id: scenario.recompute(Selection(excluded_post_ids=[p.id])).exposure_level
            for p in before.posts
        },
        "actions": [
            {"kind": a.kind, "post": a.post_id, "cost": a.cost} for a in plan.actions
        ],
        "cost": plan.total_cost,
        "approximate": plan.approximate,
        "after": plan.after.exposure_level,
        "status": plan.after.run_status,
        "verified": plan.verified,
        "unresolved": plan.unresolved_inference_ids,
    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
