"""Export or verify static public-demo assets for the approved Mira scenario.

Only the approved fictional images and the pinned historical Gemini Phase 4
replay are exported. Running with ``--check`` validates the bundled output
without requiring the owner's untracked ``artifacts/`` directory.
"""

from __future__ import annotations

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.contracts import SavedRun, VerificationResult
from app.extraction.__main__ import load_fixture, require_approved
from app.verification.artifacts import replay

DEFAULT_DEST = ROOT / "apps" / "web" / "public" / "demo" / "mira"
DEFAULT_SOURCE = ROOT / "artifacts" / "phase4" / "gemini" / "a4676913225817d5"

APPROVED_RECEIPT = "a4676913225817d5fd189b0f1dfb5f1cdbb82402f0a37e6cc7b59d40e1514b47"
APPROVED_BINDING = SavedRun(
    input_version="e363eb15ea01862989f9c14b40654cf635aea6fb4839b94a06709b1509414f1d",
    edit_version="ab24b8589c80ad8ab2e54a26da165e8d70ecd0310b5f1c7107b0fc9256d23c67",
    output_version="84922e210dd227a13ed7be94ac807c16f3b235b4d3c511ae3fe3c1b9a2ea4f63",
)
APPROVED_IMAGE_FILES = (
    "card.png",
    "poster.png",
    "cake.png",
    "balloons.png",
    "landscape.jpg",
)


def _sha256(data: bytes) -> str:
    return sha256(data).hexdigest()


def _write_if_changed(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == content:
        return
    path.write_bytes(content)


def export_assets(
    dest: Path = DEFAULT_DEST, source: Path = DEFAULT_SOURCE
) -> tuple[dict, dict]:
    batch, images = load_fixture(confirmed=True)
    require_approved(batch, images)
    if set(images) != set(APPROVED_IMAGE_FILES):
        raise ValueError("unexpected fixture image set")

    record = replay(source, receipt=APPROVED_RECEIPT, expected=APPROVED_BINDING)
    if record.provider != "gemini" or record.verification.status != "saved":
        raise ValueError("unexpected historical verification record")

    post_assets: list[dict[str, object]] = []
    for post in sorted(batch.posts, key=lambda p: p.order):
        filename = post.image_ref
        if filename not in APPROVED_IMAGE_FILES:
            raise ValueError(f"unapproved asset {filename}")
        data = images[filename]
        _write_if_changed(dest / "posts" / filename, data)
        post_assets.append(
            {
                "post_id": post.id,
                "order": post.order,
                "image_ref": filename,
                "url": f"/demo/mira/posts/{filename}",
                "sha256": _sha256(data),
            }
        )

    asset_hashes: dict[str, str] = {}
    before_urls: dict[str, str] = {}
    after_urls: dict[str, str] = {}
    for post in sorted(record.verification.before.posts, key=lambda p: p.order):
        for stage, target in (("before", before_urls), ("after", after_urls)):
            rel = f"{stage}/{post.id}.png"
            data = (source / rel).read_bytes()
            _write_if_changed(dest / "verification" / rel, data)
            asset_hashes[rel] = _sha256(data)
            target[post.id] = f"/demo/mira/verification/{rel}"

    manifest = {
        "fixture_id": "mira",
        "posts": post_assets,
        "verification_url": "/demo/mira/verification/replay.json",
    }
    replay_bundle = {
        "label": record.label,
        "provider": record.provider,
        "mode": record.mode,
        "model": None,
        "model_note": (
            "The historical Phase 4 record predates per-request trace recording; "
            "it does not embed the exact model string or request trace."
        ),
        "request_trace_recorded": record.request_trace is not None,
        "analysis_date": record.analysis_date,
        "receipt": APPROVED_RECEIPT,
        "binding": APPROVED_BINDING.model_dump(),
        "binding_note": (
            "Saved verification is bound to the exact historical extraction run "
            "and caption edit on p3 (cost 3). It is presented as an immutable "
            "historical replay separate from the current simulated /fix plan."
        ),
        "region_ocr": record.region_ocr,
        "assets": {
            "before": before_urls,
            "after": after_urls,
            "sha256": asset_hashes,
        },
        "verification": record.verification.model_dump(),
    }

    _write_if_changed(
        dest / "manifest.json",
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )
    _write_if_changed(
        dest / "verification" / "replay.json",
        (json.dumps(replay_bundle, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )
    return manifest, replay_bundle


def check_assets(dest: Path = DEFAULT_DEST) -> None:
    manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
    replay_bundle = json.loads(
        (dest / "verification" / "replay.json").read_text(encoding="utf-8")
    )
    if manifest.get("fixture_id") != "mira":
        raise ValueError("unexpected fixture_id")

    batch, images = load_fixture(confirmed=True)
    require_approved(batch, images)
    expected_posts = {p.id: p.image_ref for p in batch.posts}
    actual_posts = manifest.get("posts", [])
    if len(actual_posts) != len(expected_posts):
        raise ValueError("post asset count mismatch")
    for entry in actual_posts:
        pid = entry["post_id"]
        filename = entry["image_ref"]
        if expected_posts.get(pid) != filename:
            raise ValueError(f"post asset mapping mismatch for {pid}")
        if filename not in APPROVED_IMAGE_FILES:
            raise ValueError(f"unapproved asset {filename}")
        disk = (dest / "posts" / filename).read_bytes()
        if _sha256(disk) != entry["sha256"] or disk != images[filename]:
            raise ValueError(f"corrupted post asset {filename}")

    if replay_bundle.get("receipt") != APPROVED_RECEIPT:
        raise ValueError("verification receipt mismatch")
    if SavedRun.model_validate(replay_bundle.get("binding")) != APPROVED_BINDING:
        raise ValueError("verification binding mismatch")
    verification = VerificationResult.model_validate(replay_bundle["verification"])
    if verification.status != "saved" or verification.saved_run != APPROVED_BINDING:
        raise ValueError("invalid verification result")
    if verification.before.provenance != "saved" or verification.after.provenance != "saved":
        raise ValueError("verification provenance must be saved")

    hashes = replay_bundle["assets"]["sha256"]
    expected_rels = {
        f"{stage}/{p.id}.png"
        for stage in ("before", "after")
        for p in verification.before.posts
    }
    if set(hashes) != expected_rels:
        raise ValueError("verification asset set mismatch")
    for rel, expected_hash in hashes.items():
        data = (dest / "verification" / rel).read_bytes()
        if _sha256(data) != expected_hash:
            raise ValueError(f"corrupted verification asset {rel}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate bundled assets without requiring artifacts/.",
    )
    args = parser.parse_args()
    if args.check:
        check_assets(args.dest)
        print("Demo asset bundle verified.")
    else:
        export_assets(args.dest, args.source)
        print(f"Exported approved Mira demo assets to {args.dest}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
