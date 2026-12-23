"""Local fictional end-to-end proof. The network is opt-in."""

import argparse
import json
import sys

from app.extraction.providers import ProviderError
from app.extraction.service import MODES

from .artifacts import binding, save
from .service import run


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=MODES, default="per-post")
    parser.add_argument(
        "--confirm-fictional",
        required=True,
        action="store_true",
        help="I am an adult and confirm these examples are fictional and authorized.",
    )
    parser.add_argument(
        "--live", action="store_true", help="Use Gemini for both complete passes."
    )
    parser.add_argument(
        "--first-action-only", action="store_true", help="Offline negative control."
    )
    parser.add_argument(
        "--save", action="store_true", help="Export successful fictional runs locally."
    )
    args = parser.parse_args()
    if args.live and args.first_action_only:
        parser.error("partial checks are offline only")
    try:
        proof = run(
            confirmed=args.confirm_fictional,
            live=args.live,
            first_action_only=args.first_action_only,
            mode=args.mode,
        )
        output = proof.diagnostics()
        if args.save and proof.result.status == "verified":
            directory, receipt = save(proof)
            output["artifacts"] = {
                "path": directory.relative_to(directory.parents[3]).as_posix(),
                "receipt": receipt,
                "versions": binding(proof.result).model_dump(),
            }
        print(json.dumps(output, indent=2))
        return 0 if proof.result.status == "verified" else 1
    except ProviderError as exc:
        code = (
            str(exc)
            if str(exc)
            in {"live_disabled", "missing_configuration", "unapproved_fixture"}
            else "provider_failed"
        )
        parser.error(code)
    except (ValueError, OSError):
        parser.error("invalid or unavailable fictional inputs or artifacts")


if __name__ == "__main__":
    sys.exit(main())
