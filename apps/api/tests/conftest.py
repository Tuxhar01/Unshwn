import json
from pathlib import Path

import pytest


@pytest.fixture
def proof() -> dict:
    path = Path(__file__).resolve().parents[3] / "fixtures" / "first-proof.json"
    return json.loads(path.read_text(encoding="utf-8"))
