# Unshwn

Phase 3 adds deterministic reasoning and simulated intervention plans on validated fictional evidence. The public API runs offline. No public upload or model route is enabled.

## Setup

Run these Windows PowerShell commands from the repository root. Use Node.js with Corepack and Python 3.11+ on PATH. Tested with Node.js 22.17.0 and Python 3.12.14. Corepack uses the pnpm version pinned in `package.json`.

```powershell
corepack.cmd pnpm install --frozen-lockfile
python -m venv .\apps\api\.venv
.\apps\api\.venv\Scripts\python.exe -m pip install -e ".\apps\api[dev]"
```

If `python` is unavailable, replace it in the setup command with `& 'C:\path\to\python.exe'`. The remaining commands use the local environment directly.

## Run

Start the web app at <http://localhost:5173> in one PowerShell window.

```powershell
corepack.cmd pnpm --filter @unshwn/web dev
```

Start the API in a second window. [GET /health](http://127.0.0.1:8000/health) returns HTTP 200 with `{"status":"ok"}`.

```powershell
.\apps\api\.venv\Scripts\python.exe -m uvicorn app.main:app --no-access-log
```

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

The command below uses Pillow and real local OCR with a deterministic mock provider. It reads only the [input manifest](fixtures/first-proof/posts.json) and its five synthetic images. The [hand-authored labels](fixtures/first-proof.json) are separate. Only adult operators should confirm the examples are fictional and authorized. Never substitute personal media.

```powershell
.\apps\api\.venv\Scripts\python.exe -m app.extraction --confirm-fictional
```

Images stay in memory. Limits are 5,000,000 bytes, 16 million pixels and 8,192 pixels per edge. The service normalizes orientation, records only GPS presence, and strips metadata. Caption offsets count Unicode code points. Image text requires matching OCR words with confidence at least 60 and at least 50% intersection over union with the proposed box. The returned region comes from OCR. Model-only landmark and vehicle observations stay separate from confirmed evidence.

JSON output reports each post's duration, upright dimensions, OCR status and occurrence provenance. Empty OCR still requires a provider response. Missing OCR, wholly low-confidence OCR, invalid images, unresolved provider or validation errors and exhausted batch budgets produce an incomplete run, exit code 1 and no merged evidence. Successful posts remain inspectable. The mock recognizes the example's email and birthday phrases. It does not run inference or scoring.

Per-post results preserve exact quotes and original subject labels. Merged evidence uses the same occurrence IDs and narrows caption birth dates to their original date tokens. Normalized dates use `YYYY-MM-DD`. Ambiguous numeric dates, invalid calendar dates and multi-date quotes fail validation. Matching contacts alone cannot establish identity. An unambiguous first-person introduction and explicit ownership support resolving a named contact or birth date to `self`. Generic organization labels and facts relying on them remain tentative in the post report.

### Optional private Gemini run

Review the [Gemini API terms](https://ai.google.dev/gemini-api/terms) and [available regions](https://ai.google.dev/gemini-api/docs/available-regions) first. Only eligible adult developers may use this mode. Each request sends one cleaned image, its post ID, caption and OCR words with boxes to Google. Use only nonsensitive fictional data. Requests may incur charges.

Gemini returns one observation per occurrence and links facts by zero-based index. Python assigns IDs, derives values from exact quotes and computes half-open caption spans. Absent and ambiguous quotes fail validation. The application checks every result against the canonical contracts and original sources. Empty OCR does not prevent caption extraction.

SDK retries and automatic continuation are disabled. A 44-second batch budget includes preprocessing and OCR, leaving a margin for the 45-second target. Each post starts with up to 15 seconds and gets at most one retry. Invalid output uses the remainder of those 15 seconds for a correction. Transport timeouts and HTTP 408 or 504 can use up to 8 seconds of remaining batch time for recovery. Requests require at least 2 seconds of available budget. Quota exhaustion stops further requests. SDK and subprocess overhead can extend wall-clock time beyond a timeout.

The default [Gemini 3.1 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite) supports images and structured JSON. Google lists [free-tier pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite). Check your project's [active limits](https://aistudio.google.com/rate-limit) before running.

If `apps/api/.env` is missing, copy [.env.example](.env.example) there. Set `GEMINI_API_KEY` privately in that ignored file, keep `GEMINI_MODEL=gemini-3.1-flash-lite`, and leave `UNSHWN_ENABLE_LIVE_GEMINI=0` until ready. Only the live CLI reads this file. Process variables take precedence. The command checks the entire five-post manifest and image bytes against the approved fingerprint before loading credentials. Changed or missing inputs block the whole run. Ground-truth labels are outside the input directory.

```powershell
$env:UNSHWN_ENABLE_LIVE_GEMINI = '1'
try {
    .\apps\api\.venv\Scripts\python.exe -m app.extraction --confirm-fictional --live
} finally {
    $env:UNSHWN_ENABLE_LIVE_GEMINI = '0'
}
```

The CLI requires both the live switch and the environment opt-in. Tests replace the Gemini transport and never need a key. The real OCR test skips when Tesseract is unavailable.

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
