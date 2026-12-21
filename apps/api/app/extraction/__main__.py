"""Development command restricted to the bundled, fictional proof case."""

import argparse
import json
import os
import sys
from collections import ChainMap
from hashlib import sha256
from pathlib import Path

from app.contracts import PrivateDevelopmentInput

from .images import MAX_BYTES
from .providers import GeminiProvider, MockProvider, ProviderError
from .service import extract_batch

FIXTURE = Path(__file__).resolve().parents[4] / "fixtures" / "first-proof"
API_ENV = Path(__file__).resolve().parents[2] / ".env"
# Approved five-post input only. Re-review any fixture change before replacing this digest.
APPROVED_INPUT = "f59ab6c4b2c518cdbb99bc8fa070779d0600e3b623930d6cccce93c40d76f0e9"


def load_fixture(
    *, confirmed: bool
) -> tuple[PrivateDevelopmentInput, dict[str, bytes]]:
    batch = PrivateDevelopmentInput(
        posts=json.loads((FIXTURE / "posts.json").read_text(encoding="utf-8")),
        fictional_authorized=confirmed,
    )
    images = {}
    for post in batch.posts:
        path = FIXTURE / post.image_ref
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as stream:
                images[post.image_ref] = stream.read(MAX_BYTES + 1)
    return batch, images


def fingerprint(batch: PrivateDevelopmentInput, images: dict[str, bytes]) -> str:
    digest = sha256()
    for post in batch.posts:
        digest.update(post.model_dump_json().encode("utf-8"))
        digest.update(sha256(images.get(post.image_ref, b"")).digest())
    return digest.hexdigest()


def require_approved(batch: PrivateDevelopmentInput, images: dict[str, bytes]) -> None:
    if (
        batch.fictional_authorized is not True
        or set(images) != {p.image_ref for p in batch.posts}
        or fingerprint(batch, images) != APPROVED_INPUT
    ):
        raise ProviderError("unapproved_fixture")


def live_provider(
    batch: PrivateDevelopmentInput, images: dict[str, bytes]
) -> GeminiProvider:
    # Check the entire in-memory batch before loading configuration or sending post one.
    require_approved(batch, images)

    from dotenv import dotenv_values

    local = dotenv_values(API_ENV, encoding="utf-8-sig", interpolate=False)
    return GeminiProvider(ChainMap(os.environ, local))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--confirm-fictional",
        action="store_true",
        required=True,
        help="I am an adult and confirm the bundled examples are fictional and authorized.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Send each sanitized fixture image, caption and OCR words to Gemini.",
    )
    parser.add_argument(
        "--diagnose",
        nargs="+",
        type=str.lower,
        metavar="POST_ID",
        help="Run only the named approved posts and print sanitized diagnostics without evidence.",
    )
    args = parser.parse_args()
    selection = set(args.diagnose) if args.diagnose else None
    try:
        batch, images = load_fixture(confirmed=args.confirm_fictional)
        if selection is not None and (
            len(selection) != len(args.diagnose)
            or not selection.issubset(post.id for post in batch.posts)
        ):
            parser.error("expected distinct approved fixture post IDs")
        # Fingerprint the original, complete batch even for a single diagnostic post.
        provider = live_provider(batch, images) if args.live else MockProvider()
    except ProviderError as exc:
        parser.error(str(exc))
    except (OSError, ValueError):
        parser.error("invalid or unavailable fictional fixture")
    report = extract_batch(batch, images, provider, diagnostic_ids=selection)
    if selection is not None:
        output = report.model_dump(
            include={
                "provider": True,
                "status": True,
                "duration_ms": True,
                "posts": {
                    "__all__": {
                        "post_id",
                        "status",
                        "error",
                        "attempts",
                        "issues",
                        "ocr_status",
                        "duration_ms",
                    }
                },
            }
        )
        output["evidence"] = None
        for item, run in zip(output["posts"], report.posts, strict=True):
            item["clue_count"] = len(run.result.clues) if run.result else None
        print(json.dumps(output, indent=2))
    else:
        sys.stdout.buffer.write(
            (report.model_dump_json(indent=2) + "\n").encode("utf-8")
        )
    return 1 if report.status == "incomplete" else 0


if __name__ == "__main__":
    sys.exit(main())
