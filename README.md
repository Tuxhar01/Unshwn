# Unshwn

Phase 1B includes shared data contracts, a React placeholder and a FastAPI health endpoint. No credentials or personal data are needed.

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

## Shared contracts

Edit the Pydantic models in `apps/api/app/contracts`. With both setup steps complete, regenerate the JSON Schema and TypeScript together from the repository root.

```powershell
corepack.cmd pnpm contracts:generate
corepack.cmd pnpm contracts:check
```

Keep the generated `packages/contracts/schema.json` and `packages/contracts/index.ts` together. The read-only check compares two independent exports and checks both files byte for byte. Use type-only imports such as `import type { Analysis } from '@unshwn/contracts'` in the web app.

Pydantic validates cross-object references and state transitions. The public input accepts only fixture and selection IDs. Resolve them with `PublicDemoInput.validate_against(fixtures)`. Bind each untrusted extraction to the original post with `ExtractionResult.validate_against(post)` to check quoted text. Only server results carry verdicts. Saved verification requires matching input, edit and output versions.

The [five-post fixture](fixtures/first-proof.json) is hand-authored fictional evidence with placeholder image references. Its finding is an example. No model or rules ran. Caption spans use half-open Unicode code-point offsets. In JavaScript, slice `[...caption]` to count emoji the same way as Python.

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
