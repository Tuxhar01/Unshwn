"""Opt-in fictional exports and exact replay against a trusted, pinned receipt."""

from hashlib import sha256
from pathlib import Path
from typing import Literal

from app.contracts import SavedRun, VerificationResult
from app.contracts.evidence import Contract
from app.extraction.__main__ import fingerprint, load_fixture, require_approved
from app.extraction.images import preprocess
from app.extraction.providers import RequestTrace
from app.extraction.service import Mode
from app.redaction.engine import apply

from .bindings import analysis_version, check_derivative
from .service import Run

ARTIFACTS = Path(__file__).resolve().parents[4] / "artifacts" / "phase4"


class Record(Contract):
    provider: Literal["mock", "gemini"]
    mode: Mode = "per-post"
    request_trace: list[list[RequestTrace]] | None = None
    analysis_date: str
    region_ocr: dict[str, Literal["empty"]]
    verification: VerificationResult

    @property
    def label(self) -> str:
        if self.verification.status == "saved":
            return (
                "Previously verified · saved run"
                if self.provider == "gemini"
                else "Saved offline mock check"
            )
        return "live_verified" if self.provider == "gemini" else "offline_mock_passed"


def binding(result: VerificationResult) -> SavedRun:
    return SavedRun(
        input_version=result.before.version,
        edit_version=result.fix.edit_version,
        output_version=result.after.version,
    )


def _exports(record: Record) -> dict[str, bytes]:
    result = record.verification
    before, actions = result.before, result.fix.actions
    if result.status != "verified" or set(record.region_ocr) != {
        a.id for a in actions if a.kind == "blur"
    }:
        raise ValueError("not a completed check")
    batch, originals = load_fixture(confirmed=True)
    require_approved(batch, originals)
    if batch.posts != before.posts:
        raise ValueError("original mismatch")
    edited = apply(before, originals, actions)
    derivative = check_derivative(
        batch, originals, before, actions, edited, result.fix.edit_version
    )
    if (
        result.after.posts != derivative.posts
        or result.after.version
        != analysis_version(result.after, fingerprint(derivative, edited.images))
    ):
        raise ValueError("output mismatch")
    return {
        f"{stage}/{post.id}.png": preprocess(images[post.image_ref], post.image_ref).png
        for stage, posts, images in (
            ("before", batch.posts, originals),
            ("after", edited.posts, edited.images),
        )
        for post in posts
    }


def save(run: Run, root: Path = ARTIFACTS) -> tuple[Path, str]:
    """Only validated evidence and metadata-free pixels leave memory."""
    record = Record(
        provider=run.provider,
        mode=run.reports[0].mode,
        request_trace=[report.requests for report in run.reports],
        analysis_date=run.as_of.isoformat(),
        region_ocr=run.regions,
        verification=run.result,
    )
    files = _exports(record)
    files["record.json"] = (record.model_dump_json(indent=2) + "\n").encode()
    receipt = sha256(files["record.json"]).hexdigest()
    directory = root / record.provider / receipt[:16]
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        path = directory / name
        path.parent.mkdir(exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ValueError("existing artifact mismatch")
        else:
            with path.open("xb") as stream:
                stream.write(content)
    return directory, receipt


def replay(directory: Path, *, receipt: str, expected: SavedRun) -> Record:
    """The server must pin both inputs independently of files supplied for replay."""
    raw = (directory / "record.json").read_bytes()
    if sha256(raw).hexdigest() != receipt:
        raise ValueError("record mismatch")
    record = Record.model_validate_json(raw)
    result = record.verification
    if expected != binding(result):
        raise ValueError("saved selection mismatch")
    for name, content in _exports(record).items():
        if (directory / name).read_bytes() != content:
            raise ValueError("saved pixels mismatch")
    saved = result.model_dump()
    saved["before"]["provenance"] = saved["after"]["provenance"] = "saved"
    record.verification = VerificationResult.model_validate(
        saved | {"status": "saved", "saved_run": expected}
    )
    return record
