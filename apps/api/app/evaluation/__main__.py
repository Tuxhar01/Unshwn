"""Plan by default. Only the gated private CLI can run the paired evaluation."""

import argparse
import json
import os
import re
from collections import ChainMap
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

from pydantic import ValidationError

from app.benchmark import AS_OF, ROOT, fingerprint, percentage
from app.extraction.__main__ import API_ENV
from app.extraction.groq import GROQ_MODEL, MAX_IMAGES, groq_options
from app.extraction.ocr import OcrError
from app.extraction.proposals import (
    BatchProposal,
    Proposal,
    Rejection,
    schema_rejection,
)
from app.extraction.providers import (
    BATCH_INSTRUCTION,
    GEMINI_MODEL,
    INSTRUCTION,
    OUTPUT_TOKENS,
    REQUEST_BUDGET_MS,
    ProviderError,
    check_group,
)
from app.extraction.service import BATCH_BUDGET_MS, MODES, Mode

from .arms import (
    BASELINE,
    DATE_CONTEXT,
    Answer,
    EvaluationProvider,
    ValidationIssue,
    pipeline,
)
from .inputs import APPROVED, Case, load_cases, source_hash
from .scoring import METHODS, Attempt, Truth, compare, diagnose, load_truth, summarize

OUTPUT = ROOT / "artifacts" / "evaluation" / "live"
MODEL = GEMINI_MODEL
MODELS = {"gemini": MODEL, "groq": GROQ_MODEL}


def plan(
    cases: dict[str, Case], history: list[Attempt], mode: Mode = "per-post"
) -> tuple[list, dict]:
    done = {(r.case_id, r.method) for r in history if r.status == "complete"}
    pending = [
        (cid, method)
        for cid in cases
        for method in METHODS
        if (cid, method) not in done
    ]
    posts = sum(
        len(cases[cid].batch.posts) for cid, method in pending if method == "pipeline"
    )
    prompts = sum(method == "single_prompt" for _, method in pending)
    extraction = (
        sum(method == "pipeline" for _, method in pending) if mode == "batch" else posts
    )
    return pending, {
        "mode": mode,
        "cases": list(cases),
        "extraction_posts": posts,
        "extraction_requests": extraction,
        "baseline_prompts": prompts,
        "expected_requests": extraction + prompts,
        "maximum_requests": 2 * extraction + prompts,
    }


def provenance(
    cases: dict[str, Case],
    labels_hash: str,
    provider: str = "gemini",
    mode: Mode = "per-post",
) -> dict:
    # Local preflight runs even in plan mode. Bind the exact cleaned inputs and
    # OCR to both requests and to future resumptions, without storing OCR text.
    sources = {}
    for cid, case in cases.items():
        items = case.prepare()
        check_group(provider, items)  # The baseline always submits the whole case.
        sources[cid] = [source_hash(*item) for item in items]
    app = Path(__file__).resolve().parents[1]
    code = [app / "benchmark.py"]
    for component in (
        "evaluation",
        "extraction",
        "validation",
        "inference",
        "contracts",
    ):
        code.extend(sorted((app / component).glob("*.py")))
    prompts = [
        (DATE_CONTEXT + BATCH_INSTRUCTION, BatchProposal.model_json_schema())
        if mode == "batch"
        else (DATE_CONTEXT + INSTRUCTION, Proposal.model_json_schema()),
        (DATE_CONTEXT + BASELINE, Answer.model_json_schema()),
    ]
    if provider == "groq":
        prompts = [groq_options(*prompt) for prompt in prompts]
    return {
        "dataset": "eval-v1-multimodal",
        "analysis_date": AS_OF,
        "provider": provider,
        "mode": mode,
        "model": MODELS[provider],
        "sdk_version": version("google-genai" if provider == "gemini" else "httpx2"),
        "implementation_sha256": fingerprint(
            {
                p.relative_to(app).as_posix(): sha256(
                    p.read_text(encoding="utf-8").encode()
                ).hexdigest()
                for p in code
            }
        ),
        "input_sha256": APPROVED,
        "labels_sha256": labels_hash,
        "sources": sources,
        "protocol_sha256": fingerprint(
            [
                *prompts,
                REQUEST_BUDGET_MS,
                BATCH_BUDGET_MS,
                OUTPUT_TOKENS,
            ]
        ),
        "max_output_tokens": OUTPUT_TOKENS,
        "request_timeout_ms": REQUEST_BUDGET_MS,
        "batch_budget_ms": BATCH_BUDGET_MS,
    }


def measure(
    cid: str, method: str, case: Case, provider: EvaluationProvider, truth: Truth
) -> Attempt:
    start = perf_counter_ns()
    data = None
    try:
        data = (
            pipeline(case, provider)
            if method == "pipeline"
            else provider.single_prompt(case.prepare())
        )
        status = "complete" if data is not None else "incomplete"
    except (ValueError, KeyError, TypeError) as exc:
        status = "invalid_output"
        if isinstance(exc, ValidationError):
            error = schema_rejection(exc)
        elif isinstance(exc, Rejection):
            error = exc
        else:
            error = Rejection("schema_error", "$", "validation_failed")
        provider.validation_errors.append(
            ValidationIssue(
                request=provider.requests,
                post_id=None,
                category=error.category,
                field=error.field,
                reason=error.reason,
            )
        )
    except (OcrError, ProviderError, OSError, RuntimeError):
        status = "incomplete"
    except KeyboardInterrupt:
        status = "interrupted"
        provider.stop = True
    elapsed = (perf_counter_ns() - start) / 1e6
    if status == "incomplete" and provider.errors:
        status = "provider_failure"
    return Attempt(
        case_id=cid,
        method=method,
        status=status,
        latency_ms=elapsed,
        requests=provider.requests,
        request_trace=provider.request_trace,
        provider_failures=len(provider.errors),
        provider_errors=provider.errors,
        diagnostics=diagnose(
            cid,
            truth,
            data,
            retained=provider.retained,
            errors=provider.validation_errors,
        ),
        counts=compare(data, truth) if data is not None else {},
    )


def save(directory: Path, config: dict, history: list[Attempt]) -> None:
    ids = list(config["sources"])
    summaries = {m: summarize(history, ids, m) for m in METHODS}
    report = {
        "provenance": config,
        "updated_utc": datetime.now(UTC).isoformat(),
        "attempts": [r.model_dump() for r in history],
        **summaries,
    }
    lines = [
        f"# {config['provider'].title()} evaluation",
        "",
        f"Fictional multimodal cases, {config['model']}, {config['mode']} extraction, analysis date {AS_OF}.",
        "Scores include completed cases only. Timings and failures include earlier attempts.",
        "Accuracy requires an exact set of findings for a case. Evidence coverage measures traceability.",
        "",
        "| Method | Complete / selected | Clue P / R | Finding TP / FP / FN | Finding P / R / F1 | Accuracy | Evidence | Mean ms | Failed attempts | Provider failures |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for method, result in summaries.items():
        clues, findings = result["clues"], result["inferences"]
        avg = result["latency_ms"]["mean"]
        timing = f"{avg:.2f}" if avg is not None else "undefined"
        lines.append(
            f"| {method} ({result['status']}) | {result['complete']}/{len(ids)} "
            f"| {percentage(clues['precision'])} / {percentage(clues['recall'])} "
            f"| {findings['tp']} / {findings['fp']} / {findings['fn']} "
            f"| {percentage(findings['precision'])} / {percentage(findings['recall'])} / {percentage(findings['f1'])} "
            f"| {percentage(result['inference_accuracy'])} | {percentage(findings['evidence_coverage'])} "
            f"| {timing} | {result['failed_attempts']}/{result['attempts']} ({percentage(result['failure_rate'])}) "
            f"| {result['provider_failures']}/{result['requests']} ({percentage(result['provider_failure_rate'])}) |"
        )
    for suffix, content in (
        ("json", json.dumps(report, indent=2, allow_nan=False)),
        ("md", "\n".join(lines)),
    ):
        tmp = directory / f"results.{suffix}.tmp"
        tmp.write_text(content + "\n", encoding="utf-8", newline="\n")
        tmp.replace(directory / f"results.{suffix}")


def execute(args) -> int:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", args.run_id):
        raise ValueError("invalid_run_id")
    all_cases = load_cases(confirmed=args.confirm_fictional)
    ids = args.cases or list(all_cases)
    if len(set(ids)) != len(ids) or not set(ids) <= all_cases.keys():
        raise ValueError("unknown_or_duplicate_cases")
    truth, digest = load_truth(all_cases)
    cases = {cid: all_cases[cid] for cid in ids}
    if args.provider == "groq" and any(
        len(case.batch.posts) > MAX_IMAGES for case in cases.values()
    ):
        raise ValueError("groq_baseline_image_limit")
    directory = OUTPUT / args.run_id
    checkpoint = directory / "results.json"
    history = []
    if directory.is_symlink() or checkpoint.is_symlink():
        raise ValueError("invalid_directory")
    if args.resume:
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        history = [Attempt.model_validate(r) for r in saved["attempts"]]
        if any(r.case_id not in cases for r in history):
            raise ValueError("invalid_checkpoint")
    elif directory.exists() and args.live:
        raise ValueError("existing_run")
    pending, estimate = plan(cases, history, args.mode)
    print(
        json.dumps(
            {"provider": args.provider, "model": MODELS[args.provider], **estimate}
        ),
        flush=True,
    )
    config = provenance(cases, digest, args.provider, args.mode)
    if args.resume and (
        saved["provenance"] != config
        or any(
            r.requests != len(r.request_trace)
            or any(
                t.provider != args.provider
                or t.model != config["model"]
                or (t.post_id is None)
                != (r.method == "single_prompt" or args.mode == "batch")
                for t in r.request_trace
            )
            for r in history
        )
    ):
        raise ValueError("changed_provenance")
    if not args.live or not pending:
        print("Local OCR preflight passed. No provider requests made.")
        return 0
    if not args.max_requests or args.max_requests < estimate["maximum_requests"]:
        raise ValueError("insufficient_request_budget")
    if os.environ.get(f"UNSHWN_ENABLE_LIVE_{args.provider.upper()}") != "1":
        raise ProviderError("live_disabled")

    from dotenv import dotenv_values

    settings = ChainMap(
        os.environ, dotenv_values(API_ENV, encoding="utf-8-sig", interpolate=False)
    )
    for cid, method in pending:
        provider = EvaluationProvider(
            settings, config["sources"][cid], args.provider, mode=args.mode
        )
        if provider.name != args.provider or provider.model != config["model"]:
            raise ValueError("model_mismatch")
        if not history and not args.resume:
            directory.mkdir(parents=True)
            save(directory, config, history)
        attempt = measure(cid, method, cases[cid], provider, truth[cid])
        history.append(attempt)
        save(directory, config, history)
        print(cid, method, attempt.status, attempt.requests, "requests", flush=True)
        if provider.stop:
            break
    return int(bool(plan(cases, history, args.mode)[0]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--provider", choices=MODELS, default="gemini")
    parser.add_argument("--mode", choices=MODES, default="per-post")
    parser.add_argument("--cases", nargs="+")
    parser.add_argument(
        "--confirm-fictional",
        required=True,
        action="store_true",
        help="I am an eligible adult and confirm these fictional examples are authorized.",
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-requests", type=int)
    args = parser.parse_args()
    try:
        return execute(args)
    except (OcrError, ProviderError) as exc:
        parser.error(str(exc))
    except (ValueError, OSError, KeyError, TypeError, ImportError) as exc:
        reason = str(exc)
        parser.error(
            reason if re.fullmatch("[a-z_]+", reason) else "invalid_input_or_checkpoint"
        )


if __name__ == "__main__":
    raise SystemExit(main())
