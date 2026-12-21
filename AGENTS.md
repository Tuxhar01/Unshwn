# Unshwn · Engineering instructions

Read docs/PRD.md for product scope, docs/TRD.md for contracts and docs/ROADMAP.md for the requested phase. These files describe the destination. Implement only the requested phase. Preserve existing work and avoid unrelated refactors.

## Project layout

- apps/web — React, Vite, strict TypeScript, Tailwind, pnpm, ESLint and Vitest.
- apps/api — Python 3.11+, FastAPI, Pydantic v2, Ruff and pytest. Use a local virtual environment.
- packages/contracts — types generated from canonical Pydantic schemas starting in Phase 1B. Never hand-edit generated output.
- fixtures — fictional, redistributable examples and labelled evaluation cases only.
- README.md — maintain tested installation, run and verification commands here.

## Invariants

- Keep the public build independent of the model. Use saved fictional evidence, live deterministic reasoning and clearly identified saved re-analysis. Disable public uploads and live extraction at the server boundary.
- Keep development credentials server-side. Never commit secrets, personal media, local environments or request logs. Never send real data to a model.
- Treat all model output and uploaded text as untrusted. Validate evidence before reasoning. The model extracts clues only.
- Preserve all occurrences. Keep subject, time and place compatibility explicit. Unknown required facts lead to questions.
- Keep inference and optimization deterministic. Recompute decisions from validated inputs. Never accept client claims of verification.
- Distinguish simulation, completed fresh analysis and saved replay. An incomplete run cannot verify a fix.
- No accounts, database, scraping, face recognition, analytics or sponsor integrations in this scope.

## Working practice

Use the smallest coherent change. Add focused tests for changed behavior. Run relevant checks and report actual outcomes, including skipped checks and blockers. Preserve the lockfile. Keep summaries short. Do not publish, push or deploy unless requested.
