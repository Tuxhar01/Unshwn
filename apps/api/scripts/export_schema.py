"""Emit the canonical JSON Schema on stdout for workspace generation."""

import json
import sys

from pydantic import TypeAdapter

from app.contracts import (
    Analysis,
    ExtractionResult,
    FixPlan,
    PrivateDevelopmentInput,
    PrivateRecomputeInput,
    PublicDemoInput,
    RecomputeResult,
    VerificationResult,
)


def export_schema() -> str:
    contracts = TypeAdapter(
        PrivateDevelopmentInput
        | PrivateRecomputeInput
        | PublicDemoInput
        | ExtractionResult
        | Analysis
        | RecomputeResult
        | FixPlan
        | VerificationResult
    )
    schema = contracts.json_schema()
    # Only models need named exports. Field titles create colliding TypeScript aliases.
    for definition in schema["$defs"].values():
        for field in definition.get("properties", {}).values():
            field.pop("title", None)
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "UnshwnContract"
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    sys.stdout.buffer.write(export_schema().encode("utf-8"))
