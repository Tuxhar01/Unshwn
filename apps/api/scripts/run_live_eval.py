"""Reproducible, offline-by-default runner for locked live fictional evaluations.

By default this script verifies the dataset SHA-256 fingerprint, image hashes,
and local OCR status without loading credentials or making any API requests.
Pass ``--live`` (with ``UNSHWN_ENABLE_LIVE_GEMINI=1`` and ``GEMINI_API_KEY`` set
privately in ``apps/api/.env`` or the environment) to execute a budgeted run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import ChainMap, Counter
from datetime import date
from pathlib import Path
from time import perf_counter

from app.contracts import Post, PrivateDevelopmentInput
from app.extraction.__main__ import API_ENV
from app.extraction.images import preprocess
from app.extraction.ocr import recognize
from app.extraction.providers import GeminiProvider, ocr_contact_candidates
from app.extraction.service import extract_batch
from app.inference.service import Scenario
from app.intervention.solver import solve
from app.redaction.engine import apply as apply_edits
from app.verification.compare import compare as compare_findings
from app.verification.compare import residual as has_residual

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "fixtures"
DATASETS = {
    "eval-live-v2": (12, "live-impersonation"),
    "eval-live-v3": (8, "v3-impersonation"),
}


class BudgetExceeded(RuntimeError):
    pass


class BudgetedGemini(GeminiProvider):
    def __init__(self, settings, max_requests: int):
        super().__init__(settings)
        self.max_requests = max_requests
        self.calls: list[dict] = []

    def generate(self, inputs, *, instruction, schema, timeout_ms):
        if len(self.calls) >= self.max_requests:
            raise BudgetExceeded(f"Hard cap {self.max_requests} reached")
        idx = len(self.calls) + 1
        t0 = perf_counter()
        err = None
        try:
            return super().generate(
                inputs, instruction=instruction, schema=schema, timeout_ms=timeout_ms
            )
        except Exception as exc:
            err = f"{type(exc).__name__}:{getattr(exc, 'reason', 'error')}"
            raise
        finally:
            self.calls.append(
                {
                    "n": idx,
                    "post_count": len(inputs),
                    "duration_ms": round((perf_counter() - t0) * 1000),
                    "timeout_ms": timeout_ms,
                    "error": err,
                }
            )


def _norm(s: str) -> str:
    return " ".join(s.casefold().split())


def verify_manifest(dataset: str) -> tuple[Path, dict]:
    folder = FIXTURES / dataset
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"Missing manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    locked = manifest["dataset_sha256"]
    check_copy = {k: v for k, v in manifest.items() if k != "dataset_sha256"}
    recomputed = hashlib.sha256(
        json.dumps(check_copy, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if recomputed != locked:
        raise SystemExit(f"Dataset fingerprint mismatch: {recomputed} != {locked}")
    for name, expected_sha in manifest["image_sha256"].items():
        actual = hashlib.sha256((folder / name).read_bytes()).hexdigest()
        if actual != expected_sha:
            raise SystemExit(f"Image hash mismatch for {name}")
    return folder, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=sorted(DATASETS), required=True)
    parser.add_argument("--max-requests", type=int, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Opt in to live Gemini calls (also requires UNSHWN_ENABLE_LIVE_GEMINI=1).",
    )
    args = parser.parse_args()

    default_budget, verify_case_id = DATASETS[args.dataset]
    max_requests = args.max_requests if args.max_requests is not None else default_budget
    if max_requests < 1:
        raise SystemExit("--max-requests must be >= 1")

    folder, manifest = verify_manifest(args.dataset)
    print(f"VERIFIED {args.dataset}: sha256={manifest['dataset_sha256']}")
    print(f"CASES: {len(manifest['cases'])} | MAX_REQUESTS: {max_requests}")

    if not args.live:
        for name in sorted(manifest["image_sha256"]):
            path = folder / name
            ocr = recognize(preprocess(path.read_bytes(), name))
            cands = [c["text"] for c in ocr_contact_candidates(ocr)]
            print(f"  OCR {name}: status={ocr.status} words={len(ocr.words)} contacts={len(cands)}")
        print("DRY RUN COMPLETE (no credentials read, zero API requests made).")
        return 0

    from dotenv import dotenv_values

    local = dotenv_values(API_ENV, encoding="utf-8-sig", interpolate=False)
    settings = ChainMap(os.environ, local)
    provider = BudgetedGemini(settings, max_requests=max_requests)
    as_of = date.fromisoformat(manifest["as_of"])

    case_reports = []
    tot_tp = tot_fp = tot_fn = 0
    complete_cases = correct_finding_cases = neg_fp = 0

    for case in manifest["cases"]:
        cid = case["id"]
        if len(provider.calls) >= max_requests:
            case_reports.append({"id": cid, "status": "skipped_budget"})
            continue
        before_n = len(provider.calls)
        posts = [Post.model_validate(p) for p in case["posts"]]
        images = {p.image_ref: (folder / p.image_ref).read_bytes() for p in posts}
        batch = PrivateDevelopmentInput(posts=posts, fictional_authorized=True)
        try:
            report = extract_batch(batch, images, provider, mode="batch")
        except BudgetExceeded:
            case_reports.append({"id": cid, "status": "skipped_budget"})
            continue

        used = provider.calls[before_n:]
        issues = [
            {
                "attempt": i.attempt,
                "kind": i.kind,
                "category": i.category,
                "field": i.field,
                "reason": i.reason,
                "retry": i.retry,
                "duration_ms": i.duration_ms,
            }
            for i in (report.batch_request.issues if report.batch_request else [])
        ]
        exp_clues = Counter(
            (c["post_id"], c["source"], c["type"], _norm(c["value"]), _norm(c["subject"]))
            for c in case["expected_clues"]
        )
        exp_findings = Counter(
            (f["category"], f["severity"]) for f in case["expected_findings"]
        )
        act_clues: Counter = Counter()
        act_findings: Counter = Counter()
        tp = fp = fn = 0
        finding_match = False
        analysis = fix_plan = None

        if report.status == "complete" and not report.partial:
            complete_cases += 1
            scenario = Scenario.from_extraction(batch, report, as_of=as_of)
            analysis = scenario.recompute()
            fix_plan = solve(scenario)
            for c in analysis.clues:
                for o in c.occurrences:
                    act_clues[
                        (o.post_id, o.source, c.type, _norm(c.normalized_value), _norm(c.subject))
                    ] += 1
            for f in analysis.inferences:
                act_findings[(f.category, f.severity)] += 1
            tp = (act_clues & exp_clues).total()
            fp = (act_clues - exp_clues).total()
            fn = (exp_clues - act_clues).total()
            tot_tp += tp
            tot_fp += fp
            tot_fn += fn
            finding_match = act_findings == exp_findings
            if finding_match:
                correct_finding_cases += 1
            if not exp_findings and act_findings:
                neg_fp += act_findings.total()
        else:
            fn = exp_clues.total()
            tot_fn += fn

        case_reports.append(
            {
                "id": cid,
                "status": report.status,
                "duration_ms": report.duration_ms,
                "requests": used,
                "issues": issues,
                "expected_clues": [list(k) for k in exp_clues.elements()],
                "actual_clues": [list(k) for k in act_clues.elements()],
                "clue_tp": tp,
                "clue_fp": fp,
                "clue_fn": fn,
                "expected_findings": [list(k) for k in exp_findings.elements()],
                "actual_findings": [list(k) for k in act_findings.elements()],
                "finding_match": finding_match,
                "fix_actions": [
                    {"kind": a.kind, "post_id": a.post_id, "cost": a.cost}
                    for a in (fix_plan.actions if fix_plan else [])
                ],
                "verification": None,
                "_objs": (analysis, fix_plan, images),
            }
        )

    for rec in case_reports:
        objs = rec.pop("_objs", None)
        if not objs or rec["id"] != verify_case_id:
            continue
        analysis, fix_plan, images = objs
        if not analysis or not fix_plan or not fix_plan.actions or len(provider.calls) >= max_requests:
            continue
        before_n = len(provider.calls)
        edited = apply_edits(analysis, images, fix_plan.actions)
        edited_batch = PrivateDevelopmentInput(posts=edited.posts, fictional_authorized=True)
        fresh_ocr = {}
        try:
            vreport = extract_batch(
                edited_batch, edited.images, provider, ocr_results=fresh_ocr, mode="batch"
            )
        except BudgetExceeded:
            rec["verification"] = {"status": "skipped_budget"}
            continue
        vused = provider.calls[before_n:]
        if vreport.status != "complete" or vreport.partial:
            rec["verification"] = {
                "status": "inconclusive",
                "requests": vused,
                "duration_ms": vreport.duration_ms,
            }
        else:
            rebuilt = Scenario.from_extraction(edited_batch, vreport, as_of=as_of)
            after_analysis = rebuilt.recompute()
            changes = compare_findings(analysis, after_analysis)
            resid = has_residual(analysis, after_analysis, fix_plan.actions, fresh_ocr)
            high_rem = any(
                i.severity >= 4 and i.id in changes.remaining
                for i in analysis.inferences
            )
            if not high_rem and not resid and not changes.new:
                vstatus = "verified"
            elif changes.removed and (high_rem or resid or changes.new):
                vstatus = "partially_effective"
            else:
                vstatus = "failed"
            rec["verification"] = {
                "status": vstatus,
                "requests": vused,
                "duration_ms": vreport.duration_ms,
                "before_exposure": analysis.exposure_level,
                "after_exposure": after_analysis.exposure_level,
                "removed": changes.removed,
                "remaining": changes.remaining,
                "new": changes.new,
                "residual_detected": resid,
            }

    prec = tot_tp / (tot_tp + tot_fp) if (tot_tp + tot_fp) else None
    rec_rate = tot_tp / (tot_tp + tot_fn) if (tot_tp + tot_fn) else None
    f1 = (
        2 * tot_tp / (2 * tot_tp + tot_fp + tot_fn)
        if (2 * tot_tp + tot_fp + tot_fn)
        else None
    )
    summary = {
        "dataset_version": manifest["version"],
        "dataset_sha256": manifest["dataset_sha256"],
        "provider": "gemini",
        "model": provider.model,
        "mode": "batch",
        "total_requests": len(provider.calls),
        "max_requests": max_requests,
        "complete_cases": f"{complete_cases}/{len(manifest['cases'])}",
        "correct_finding_cases": f"{correct_finding_cases}/{len(manifest['cases'])}",
        "negative_control_false_positives": neg_fp,
        "clue_metrics": {
            "tp": tot_tp,
            "fp": tot_fp,
            "fn": tot_fn,
            "precision": prec,
            "recall": rec_rate,
            "f1": f1,
        },
        "all_calls": provider.calls,
        "cases": case_reports,
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"TOTAL REQUESTS: {len(provider.calls)}/{max_requests} | COMPLETE: {summary['complete_cases']} | FINDING ACC: {summary['correct_finding_cases']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
