> **Technical Reference** — Preserved from release checkpoint 301371b (README.md). For the project overview and ForgeHacks 2026 submission summary, see [../README.md](../README.md).

# Unshwn

Unshwn v1.2 detects cumulative privacy risks across multiple social media posts, computes minimum-cost interventions, and separates simulated plans from verified re-analysis. The **public deployment** runs strictly offline (`create_app(private=False)`, `UNSHWN_ENABLE_LIVE_GEMINI=0`) using three saved fictional scenarios (`mira`, `tara`, `arjun`), live deterministic reasoning, and an immutable historical Gemini Phase 4 verification replay. Live AI extraction and user uploads are disabled in public mode and return HTTP 404.

## Production Deployment

- **Frontend (Vercel, free tier):** Set Root Directory to `apps/web` (or build from repo root with `pnpm --filter @unshwn/web build` and output `apps/web/dist`). [apps/web/vercel.json](../apps/web/vercel.json) configures SPA rewrites for `/workspace` and strict security headers. Set `VITE_API_BASE_URL` to the deployed FastAPI origin (e.g. `https://unshwn-api.onrender.com`, no trailing slash).
- **Backend (Render, free tier):** Deploy [render.yaml](../render.yaml) (`rootDir: apps/api`, `pip install .`, `uvicorn app.main:app --host 0.0.0.0 --port $PORT --no-access-log`, health check `/health`). Public mode requires **no Gemini/Groq keys and no Tesseract**. Set `UNSHWN_CORS_ORIGINS` to the exact Vercel origin (comma-separated; wildcards are rejected).
- **Private local mode:** Only local development/private containers running `create_app(private=True)` mount `/redact`, `/live-status`, `/live-analyze`, `/investigate/status`, `/investigate`, and `/investigate/verify`. Those modes require Tesseract 5 and server-side `GEMINI_API_KEY` + `UNSHWN_ENABLE_LIVE_GEMINI=1`.
- **Evidence & Evaluation Modes (kept strictly separate):**
  - *Public offline demonstration:* Saved fictional scenarios (`mira`, `tara`, `arjun`) + live deterministic reasoning + optimizer (`create_app(private=False)`, no AI keys, no uploads).
  - *Private live Gemini investigation:* Opt-in local/private mode (`create_app(private=True)`, `UNSHWN_ENABLE_LIVE_GEMINI=1`, Tesseract 5 + server-side `GEMINI_API_KEY`). Disabled by default.
  - *Deterministic regression benchmark (`eval-v1`, [benchmark.md](../artifacts/evaluation/benchmark.md)):* `15/15` complete, `10 TP / 0 FP / 0 FN` (100.0% P/R/F1 across all 5 rules), `10/10` evidence coverage, `~1.3–1.8 ms` mean latency. Applies only to supplied fictional regression evidence.
  - *Live fictional evaluation (`eval-live-v3`, [live-evaluation-summary.md](../artifacts/evaluation/live-evaluation-summary.md), `gemini-3.1-flash-lite`, `batch`, 8/8 req):* `3/5` complete, `3/5` correct case-level findings, clue Precision `6/6` (100.0%), Recall `6/11` (54.5%), F1 `70.6%`, `0` negative-control FPs, `1` prompt-injection pass (`v3-prompt-inject`), and `1` fresh risk-elimination verification (`v3-impersonation`, `blur p1`, cost 1). Multi-sentence `home_routine` and `campus_schedule` extraction remain unreliable under strict validation and free-tier latency. *Prior development run `eval-live-v2` (11/12 req) is preserved alongside it.*
  - *Simulated interventions:* `/fix` optimizer output always reports `verified: false` and `after.run_status: "simulated"`.
  - *Historical verification replay:* Immutable saved Phase 4 Gemini `caption_edit` proof on `p3` (cost 3) — never applied to simulated blur plans.
  - *Genuine fresh verification:* Applies real image/caption edits to copies and runs independent fresh OCR + Gemini extraction before comparing before/after findings.
- These small fictional benchmarks do not establish production-scale accuracy or general privacy safety.

## Setup

Run these Windows PowerShell commands from the repository root. Use Node.js with Corepack and Python 3.11+ on PATH. Tested with Node.js 22.17.0 and Python 3.12.14. Corepack uses the pnpm version pinned in `package.json`.

```powershell
corepack.cmd pnpm install --frozen-lockfile
python -m venv .\apps\api\.venv
.\apps\api\.venv\Scripts\python.exe -m pip install -e ".\apps\api[dev]"
```

If `python` is unavailable, replace it in the setup command with `& 'C:\path\to\python.exe'`. The remaining commands use the local environment directly.

## Run

Start the web app at <http://localhost:5173> in one PowerShell window. Vite proxies `/health`, `/recompute` and `/fix` to `VITE_DEV_API_TARGET` (default `http://127.0.0.1:8000`).

```powershell
corepack.cmd pnpm --filter @unshwn/web dev
```

Start the API in a second window. [GET /health](http://127.0.0.1:8000/health) returns HTTP 200 with `{"status":"ok"}`. For cross-origin deployments, set `UNSHWN_CORS_ORIGINS` to explicit comma-separated origins (wildcards are rejected).

```powershell
.\apps\api\.venv\Scripts\python.exe -m uvicorn app.main:app --no-access-log
```

## Public demo assets

The approved `mira` fictional assets and pinned historical Gemini Phase 4 replay (`a4676913225817d5`) are bundled under `apps/web/public/demo/mira/` so a clean checkout does not require the untracked `artifacts/` directory. Validate the bundled hashes offline with:

```powershell
.\apps\api\.venv\Scripts\python.exe apps/api/scripts/export_demo_assets.py --check
```

To re-export from the local verified Phase 4 artifact (fails closed on missing or corrupted records):

```powershell
.\apps\api\.venv\Scripts\python.exe apps/api/scripts/export_demo_assets.py
```

The historical Gemini verification checked a `caption_edit` on `p3` (cost 3) from an earlier extraction run and predates per-request trace recording (`model` and `request_trace` are absent). The current `/fix` optimizer produces a simulated two-blur plan on `p1` and `p2` (cost 2). The frontend must keep historical replay strictly separate from simulated interventions and never mark a simulated plan verified.

Live extraction remains constrained by provider availability and validation failures (`batch-evaluation-v1` completed 3/12 pipeline and 4/12 single-prompt attempts before `ValidationIssue` diagnostics were added; legacy per-post runs saw HTTP 503/504 and transport timeouts). `per-post` remains the default mode; `batch` stays experimental.

## Offline reasoning benchmark

Run the 15 fictional cases from the repository root. This requires only the API environment. It makes no provider calls and reads no images.

```powershell
.\apps\api\.venv\Scripts\python.exe -m app.benchmark
.\apps\api\.venv\Scripts\python.exe -m pytest -q apps/api/tests/test_benchmark.py apps/api/tests/test_eval_cases.py apps/api/tests/test_reasoning.py apps/api/tests/test_reasoning_api.py apps/api/tests/test_solver.py
```

The runner writes `benchmark.json` and `benchmark.md` to `artifacts/evaluation/`. Use `--output-dir PATH` to keep another run. JSON includes input and label fingerprints, per-case counts and timings. Each case uses its analysis date or 2026-12-21. Timing covers validation and deterministic recomputation, including ordered prefixes. File I/O and scoring are excluded. Timings vary between runs.

The runner reads `fixtures/eval-labels.json` after processing the evidence in `fixtures/eval-cases.json`. Each prediction matches at most one label by case, category and normalized subject. The overall scores pool finding counts across completed cases. Evidence coverage is the fraction of reported findings with at least one complete support path to caption spans or image regions. Zero denominators appear as `null` in JSON and `undefined` in Markdown. Incomplete attempts retain their timing and are reported separately with the number of excluded labels. Exit codes are 0 for a completed benchmark, 1 for incomplete attempts and 2 for invalid input or export failure.

### Saved single-prompt predictions

To score a future baseline offline, add `--baseline PATH` to the benchmark command. Use only the same ordered fictional posts and analysis dates under the same evaluation conditions. Keep case IDs, clues, contextual annotations and labels out of the prompt. The JSON file must contain matching `dataset_version` and `posts_sha256` values from the report and a `runs` array with one record per case. Each record requires `case_id`, `status` (`complete`, `incomplete`, `provider_failure` or `error`), measured `latency_ms` and an `inferences` array of objects with `category` and `subject`. Use `self` for the author. Retain failed attempts.

Saved predictions receive their own scores. They provide no source paths for evidence coverage. An end-to-end comparison still requires independent extraction and full pipeline runs on the same posts. These fixtures contain placeholder image references.

## Experimental batch extraction

Use `--mode batch` with extraction, evaluation or fresh verification. The default `--mode per-post` remains available. From the repository root, these PowerShell commands use local OCR and either a mock provider or an offline request estimate.

```powershell
$py = '.\apps\api\.venv\Scripts\python.exe'
& $py -m app.extraction --confirm-fictional --mode batch --diagnose p1 p2 p3 p4 p5
& $py -m app.verification --confirm-fictional --mode batch
& $py -m app.evaluation --provider gemini --mode batch --confirm-fictional --run-id batch-preflight
& $py -m app.evaluation --provider groq --mode batch --confirm-fictional --run-id groq-batch-check --cases eval-hr-1 eval-ha-2 eval-neg-past-travel
```

Each batch sends all selected posts in order with cleaned images and fresh OCR. The extractor returns one entry per post ID, including empty results. Quotes, OCR boxes and contextual references must resolve within that post. Contextual facts require an exact caption quote and local clue indices. A failed post invalidates the whole attempt. One validation or timeout retry can resend the complete group within the 44-second pass budget. The pipeline keeps inference and edits local. No fallback, automatic splitting or truncation is available in batch mode.

For 15 Gemini cases, plan for 15 extraction requests and 15 independent baseline requests, up to 45 total with retries. Groq supports at most three images in one request. Oversized selections fail preflight. The local inline payload check reserves space for the request envelope. Both providers retain the 4,096-token output cap. Use a fresh run ID when changing mode. Batch requests have a null post ID in the request trace. A two-pass batch verification uses two extraction requests, up to four with retries.

## Paired vision evaluation

The private CLI reuses all 15 fictional cases in a separate multimodal variant. The [input manifest](../fixtures/eval-media/posts.json) contains 36 posts. Thirteen first-post clues moved from captions to synthetic text cards. Four text-free landscapes fill the other image slots. The [source overrides](../fixtures/eval-media-labels.json) apply only during scoring. The original offline benchmark stays separate.

Use the API development environment with English Tesseract. Read the private provider instructions below before opting in. Only eligible adults may confirm these fictional inputs. Never substitute personal data. The live CLI checks the entire approved manifest and PNGs, performs local OCR and prints the request budget before sending anything. The default plan reads no credentials and makes no provider requests.

```powershell
$py = '.\apps\api\.venv\Scripts\python.exe'
$pilot = @('--confirm-fictional', '--run-id', 'pilot', '--cases', 'eval-ir-1', 'eval-cs-1', 'eval-neg-unrelated')
& $py -m app.evaluation @pilot
```

The default per-post pilot uses six extraction requests and three single-prompt requests. Allow up to 15 requests with retries. With Gemini, omitting `--cases` selects the full dataset with 51 expected requests and an upper bound of 87. The pipeline permits one validation or timeout retry per post within its batch deadline. The baseline has one request per case and no retries. SDK retries and automatic continuation are disabled for both.

Both methods are pinned to one provider and model for the entire run, including retries and resumes. Gemini is the default. Use a separate run ID for Groq. Both providers must use the same cases for a fair comparison. Groq rejects any selection containing the four-image `eval-ir-2` before sending anything because the baseline must fit one request. The following Groq plan runs offline.

```powershell
& $py -m app.evaluation --provider groq --confirm-fictional --run-id groq-check --cases eval-ir-1 eval-cs-1 eval-neg-unrelated
```

For an authorized Groq run, configure Groq as described below, set `$env:UNSHWN_ENABLE_LIVE_GROQ = '1'` in the process and append `--live --max-requests 15` to that plan. Reset the flag to `'0'` when finished. Include `--provider groq` on resume. The JSON checkpoint records the provider and model in `provenance` and every `attempts[].request_trace` entry. The one-based request numbers in `provider_errors` refer to this ordered list. A multi-post baseline has a null post ID.

Only when ready to incur usage, run the following after a successful plan. Set `GEMINI_API_KEY` privately in the ignored `apps/api/.env` and use `GEMINI_MODEL=gemini-3.1-flash-lite`. The explicit process opt-in, live switch and sufficient per-invocation budget are all required.

```powershell
$env:UNSHWN_ENABLE_LIVE_GEMINI = '1'
try {
    & $py -m app.evaluation @pilot --live --max-requests 15
} finally {
    $env:UNSHWN_ENABLE_LIVE_GEMINI = '0'
}
```

Use `& $py -m app.evaluation @pilot --resume` to estimate remaining requests. Add `--resume` to the live command to retry incomplete methods and skip completed ones. Use a single process per run ID. A different selection, model, implementation, prompt, input, OCR or label digest requires a new run ID. The CLI checkpoints after each method in `artifacts/evaluation/live/pilot/results.json` and `results.md`. A hard process stop can lose the current method and resuming can repeat its requests. Exit codes are 0 for successful planning or completion, 1 for outstanding work and 2 for configuration or input errors.

Both methods use the same cleaned images, neutral post IDs, captions, OCR, analysis date, model and generation settings. The pipeline validates single-post extractions and recomputes findings with the existing rules. The baseline independently predicts all clues and findings in one prompt. Local validation checks its citations without substituting rule outputs. Only an unambiguous self-introduction in the supplied captions can link a named subject to `self`.

For new runs, compare `attempts[].diagnostics.expected` and `predicted` in the JSON checkpoint. A null prediction means the method did not complete. Each clue includes its post, source, type, normalized length and case-specific value fingerprint. Caption spans are half-open Unicode offsets. Image boxes come from validated OCR. Compare fingerprints within a case and inspect the pinned fixture at the recorded location. Named subjects are pseudonymized. The baseline records when an explicit introduction resolved the subject. `provider_errors` retains sanitized request categories and status codes, including recovered retries. Raw responses, captions, credentials and provider messages are excluded. Older checkpoints lack these diagnostics and require a new run ID for new measurements.

Clue matches require the same post, source, type and normalized value, counting repeated occurrences separately. Findings match by category and normalized subject within a case. Accuracy is the fraction of complete cases with exactly the expected findings, including controls. Coverage measures traceable findings. A baseline citation must locate both required clue types in validated sources. Scores use each method's completed cases, so check the denominators before comparing. Timings cover preprocessing through prediction validation and include earlier failed attempts. Failure rates use failed method attempts over attempts and provider failures over request attempts. Undefined rates appear as `null` or `undefined`. No fresh edit verification is performed.

## Phase 4 end-to-end proof

Use the local Tesseract setup below. From the repository root, run both passes with the offline provider and inspect the exported images. The negative control applies only the first action and should exit with code 1 because another occurrence survives.

```powershell
.\apps\api\.venv\Scripts\python.exe -m app.verification --confirm-fictional --save
.\apps\api\.venv\Scripts\python.exe -m app.verification --confirm-fictional --first-action-only
```

Each run checks the original fingerprint, extracts the complete batch, computes a plan and applies compatible actions to copies. Padded blur masks use upright original coordinates before the retained crop. Caption cuts run from right to left in Unicode code points. The service reconstructs the derivative from the approved originals and checks the action version before a second independent extraction. Only post ID, cleaned pixels, caption and newly computed OCR go to the provider. Fresh full-image and region OCR, remaining support paths and normalized subject and finding comparisons can block verification. Missing posts, failed reads or lost unrelated evidence leave the check incomplete.

The CLI reports provider, timing, attempts, safe issue codes, affected posts, OCR status, exposure and removed, remaining and new finding IDs. Exit code 0 means the targeted check passed, 1 means failed or incomplete, and 2 means a configuration, input or export error. An `offline_mock_passed` result uses real Pillow and Tesseract with the mock extractor. Only a successful two-pass Gemini run reports `live_verified`. This checks the targeted finding only. A blur does not guarantee that text is irrecoverable.

With `--save`, a successful run writes metadata-free PNGs to `artifacts/phase4/<provider>/<receipt-prefix>/before/` and `after/` by post ID. The adjacent `record.json` contains validated fictional evidence, findings, edits, provider and verification provenance. Git ignores the exports. To replay, pin the CLI receipt and input, edit and output versions in trusted server configuration. Pass those to `app.verification.artifacts.replay(directory, receipt=..., expected=SavedRun(...))`. A changed selection, record or image invalidates replay. Saved checks retain the provider label and are never fresh runs.

### Controlled live proof

Follow the Gemini eligibility and private key setup below. Use only the approved synthetic fixture. In per-post mode, expect ten provider requests for two complete five-post passes. Each post can use one shared validation or timeout retry, for at most twenty requests total. Each pass has its own 44-second budget. Local region checks do not call Gemini. The command never substitutes mock results on failure.

```powershell
$env:UNSHWN_ENABLE_LIVE_GEMINI = '1'
try {
    .\apps\api\.venv\Scripts\python.exe -m app.verification --confirm-fictional --live --save
} finally {
    $env:UNSHWN_ENABLE_LIVE_GEMINI = '0'
}
```

### Private image export

Only `create_app(private=True)` registers `POST /redact`. Send the exact bundled image bytes in the body with `confirm_fictional=true`, the approved `post_id`, `kind=blur` or `kind=crop` and normalized `x`, `y`, `width`, `height` query parameters. A crop specifies the rectangle to retain. The endpoint returns a flattened PNG with caching disabled. It cannot submit a derivative for verification. The local proof regenerates edits itself.

## Phase 3 offline demonstration

Run the five-post proof from saved evidence without credentials, OCR or model requests.

```powershell
.\apps\api\.venv\Scripts\python.exe -m app.inference
```

With the API running, request a baseline, inspect a simulation and obtain a plan.

```powershell
$api = 'http://127.0.0.1:8000'
$body = @{ fixture_id = 'mira' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$api/recompute" -ContentType 'application/json' -Body $body
$selection = @{ fixture_id = 'mira'; excluded_post_ids = @('p1') } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$api/recompute" -ContentType 'application/json' -Body $selection
Invoke-RestMethod -Method Post -Uri "$api/fix" -ContentType 'application/json' -Body $body
```

Each request starts from the bundled fixture. The supported selection fields are `excluded_post_ids`, `dismissed_clue_ids`, `removed_occurrence_ids` and `ordered_post_ids`. Omit a selection to restore it. A custom order must list every post exactly once, including excluded posts. The service evaluates prefixes after exclusions. Each finding has alternative clue sets and traceable occurrence paths, including contextual dependencies. Only active posts can supply a self-introduction.

The default app accepts only the `mira` fixture and IDs. For private local tests, `create_app(private=True, as_of=...)` also accepts `PrivateRecomputeInput` from the validated fictional pipeline. Use `Scenario.from_extraction(batch, report, as_of=...)` to retain original subject labels and detect incomplete runs. The analysis date defaults to the current UTC day in the API. Travel timing supports ISO dates, inclusive `YYYY-MM-DD/YYYY-MM-DD` ranges and explicit relative context. Missing required facts produce questions.

The solver targets severity 4–5. It enumerates compatible subsets through 15 candidate actions, then uses a deterministic greedy approximation for larger sets. Blur boxes cover grounded regions. Crop boxes describe the retained rectangle after an edge cut. Caption spans use original Unicode offsets. The solver reruns the rules after simulated removal and reports unresolved targets. No pixels or captions are edited and `verified` stays false.

## Extract the fictional example

Use [Tesseract 5](https://tesseract-ocr.github.io/tessdoc/Installation.html) with English language data and TSV support. The adapter checks `TESSERACT_CMD`, PATH, the virtual environment's `tesseract` folder and the default Windows installation directory. If needed, set the full path in this PowerShell session.

```powershell
$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
& $env:TESSERACT_CMD --list-langs
```

The command below uses Pillow and real local OCR with a deterministic mock provider. It reads only the [input manifest](../fixtures/first-proof/posts.json) and its five synthetic images. The [hand-authored labels](../fixtures/first-proof.json) are separate. Only adult operators should confirm the examples are fictional and authorized. Never substitute personal media.

```powershell
.\apps\api\.venv\Scripts\python.exe -m app.extraction --confirm-fictional
```

Images stay in memory. Limits are 5,000,000 bytes, 16 million pixels and 8,192 pixels per edge. The service normalizes orientation, records only GPS presence, and strips metadata. Caption offsets count Unicode code points. Image text requires matching OCR words with confidence at least 60 and at least 50% intersection over union with the proposed box. The returned region comes from OCR. Model-only landmark and vehicle observations stay separate from confirmed evidence.

JSON output reports each post's duration, upright dimensions, OCR status and occurrence provenance. Empty OCR still requires a provider response. Missing OCR, wholly low-confidence OCR, invalid images, unresolved provider or validation errors and exhausted batch budgets produce an incomplete run, exit code 1 and no merged evidence. Successful posts remain inspectable. The mock recognizes the example's email and birthday phrases. It does not run inference or scoring.

Per-post results preserve exact quotes and original subject labels. Merged evidence uses the same occurrence IDs and narrows caption birth dates to their original date tokens. Normalized dates use `YYYY-MM-DD`. Ambiguous numeric dates, invalid calendar dates and multi-date quotes fail validation. Matching contacts alone cannot establish identity. An unambiguous first-person introduction and explicit ownership support resolving a named contact or birth date to `self`. Generic organization labels and facts relying on them remain tentative in the post report.

### Optional private Gemini run

Review the [Gemini API terms](https://ai.google.dev/gemini-api/terms) and [available regions](https://ai.google.dev/gemini-api/docs/available-regions) first. Only eligible adult developers may use this mode. Each request sends one cleaned image, its post ID, caption and OCR words with boxes to Google. Use only nonsensitive fictional data. Requests may incur charges.

Gemini returns one observation per occurrence and links facts by zero-based index. Python assigns IDs, derives values from exact quotes and computes half-open caption spans. Absent and ambiguous quotes fail validation. The application checks every result against the canonical contracts and original sources. Empty OCR does not prevent caption extraction.

SDK retries and automatic continuation are disabled. The 44-second extraction budget includes preprocessing and OCR and reserves one second for cleanup. Each post gets at most one retry for invalid output, a transport timeout, HTTP 408 or HTTP 504. Both attempts target 15 seconds. When less time is available, the timeout rounds down to whole seconds after the cleanup reserve. With less than 11 seconds remaining, extraction skips the request and reports the post as incomplete. HTTP 400 errors, including short deadline rejections, are never retried. Quota exhaustion stops further requests. SDK and subprocess overhead can extend wall-clock time beyond a timeout.

The default [Gemini 3.1 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite) supports images and structured JSON. Google lists [free-tier pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite). Check your project's [active limits](https://aistudio.google.com/rate-limit) before running.

If `apps/api/.env` is missing, copy [.env.example](../.env.example) there. Set `GEMINI_API_KEY` privately in that ignored file, keep `GEMINI_MODEL=gemini-3.1-flash-lite`, and leave `UNSHWN_ENABLE_LIVE_GEMINI=0` until ready. Only the live CLI reads this file. Process variables take precedence. The command checks the entire five-post manifest and image bytes against the approved fingerprint before loading credentials. Changed or missing inputs block the whole run. Ground-truth labels are outside the input directory.

```powershell
$env:UNSHWN_ENABLE_LIVE_GEMINI = '1'
try {
    .\apps\api\.venv\Scripts\python.exe -m app.extraction --confirm-fictional --live
} finally {
    $env:UNSHWN_ENABLE_LIVE_GEMINI = '0'
}
```

The CLI requires both the live switch and the environment opt-in. Tests replace the Gemini transport and never need a key. The real OCR test skips when Tesseract is unavailable.

### Optional Groq vision

Set `GROQ_API_KEY` privately in the ignored `apps/api/.env` and keep `GROQ_MODEL=qwen/qwen3.8-27b`. Leave `UNSHWN_ENABLE_LIVE_GROQ=0` until ready. The existing API development dependencies include the HTTP client. Only the approved fictional fixtures may be sent. Groq receives the same cleaned PNGs, post IDs, captions and OCR with boxes. The two-pass verification command stays on Gemini for live checks.

For private extraction, set `$env:UNSHWN_ENABLE_LIVE_GROQ = '1'` and add one of these options to the live extraction command above. Reset the flag after use.

- `--provider groq` selects Groq alone. No Gemini key is needed.
- `--groq-fallback` requires both providers enabled and configured. Gemini gets the first attempt. A transport timeout, transient connection failure or HTTP 408, 429, 500, 502, 503 or 504 can use the sole retry slot for Groq within the same batch deadline. A Gemini rate limit moves later posts in that batch to Groq. Authentication, permission, invalid request and evidence failures never trigger a switch. An invalid extraction can only retry with the same provider. The report labels mixed runs and lists the provider and model for each post attempt in `request_trace`.

Groq lists [Qwen 3.8 27B](https://console.groq.com/docs/model/qwen/qwen3.8-27b) in preview with [strict JSON Schema support](https://console.groq.com/docs/structured-outputs). For caption clues the wire format requires an explicit null box. Local schema and evidence checks still apply. [Vision limits](https://console.groq.com/docs/vision) are three images per request, 2,048 input tokens per image and a 20 MB request limit. The documented [free organization limits](https://console.groq.com/docs/rate-limits) are 10 requests/minute, 100 requests/day, 8,000 tokens/minute and 200,000 tokens/day. Check the organization's actual limits. Image tokens alone can exhaust the minute budget during the pilot. The runner stops on quota exhaustion and supports resume.

Groq [retains usage metadata](https://console.groq.com/docs/your-data). Ordinary inference content is not retained by default. Reliability or abuse logs may retain it for up to 30 days, longer if legally required. Eligible organizations can enable zero data retention in Data Controls. [Section 4.2 of the services agreement](https://console.groq.com/docs/legal/services-agreement) requires customer permission or instruction for training or fine-tuning on inputs or outputs.

### Diagnose selected posts

Use the same opt-in for a controlled retry. This command checks the full five-post fingerprint before selecting posts. The diagnostic report includes only post IDs, status, timing, clue counts and sanitized attempt details. It always leaves `evidence` null. A successful subset reports `diagnostic_complete` and cannot complete an earlier run.

```powershell
$env:UNSHWN_ENABLE_LIVE_GEMINI = '1'
try {
    .\apps\api\.venv\Scripts\python.exe -m app.extraction --confirm-fictional --live --diagnose p2 p3 p4
} finally {
    $env:UNSHWN_ENABLE_LIVE_GEMINI = '0'
}
```

Each `issues` entry gives the attempt, category, safe field path, reason and retry decision. A post can succeed on attempt two while retaining the first issue. A skipped post has zero attempts. Omitting `--live` explicitly runs the offline mock.

## Shared contracts

Edit the Pydantic models in `apps/api/app/contracts`. With both setup steps complete, regenerate the JSON Schema and TypeScript together from the repository root.

```powershell
corepack.cmd pnpm contracts:generate
corepack.cmd pnpm contracts:check
```

Keep the generated `packages/contracts/schema.json` and `packages/contracts/index.ts` together. The read-only check compares two independent exports and checks both files byte for byte. Use type-only imports such as `import type { Analysis } from '@unshwn/contracts'` in the web app.

Pydantic validates cross-object references and state transitions. The public input accepts only fixture and selection IDs. Resolve them with `PublicDemoInput.validate_against(fixtures)`. Bind each untrusted extraction to the original post with `ExtractionResult.validate_against(post)` to check quoted text. Only server results carry verdicts. Saved verification requires matching input, edit and output versions.

Caption spans use half-open Unicode code-point offsets. In JavaScript, slice `[...caption]` to count emoji the same way as Python.

## Checks

```powershell
corepack.cmd pnpm contracts:check
corepack.cmd pnpm --filter @unshwn/web build
corepack.cmd pnpm --filter @unshwn/web typecheck
corepack.cmd pnpm --filter @unshwn/web lint
corepack.cmd pnpm --filter @unshwn/web test
.\apps\api\.venv\Scripts\python.exe -m ruff check apps/api
.\apps\api\.venv\Scripts\python.exe -m pytest -q apps/api/tests
```
