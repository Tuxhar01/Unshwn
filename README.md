
<div align="center">

# ◈ UNSHWN

### Hidden in plain sight.

**AI-powered cross-post privacy intelligence.**

*Harmless alone. Revealing together.*

[![Version](https://img.shields.io/badge/Version-1.2-FF8966?style=for-the-badge)](https://github.com/Tuxhar01/Unshwn)
[![ForgeHacks](https://img.shields.io/badge/ForgeHacks-2026-181818?style=for-the-badge)](https://github.com/Tuxhar01/Unshwn)
[![Track](https://img.shields.io/badge/Track-AI%20%2B%20Cybersecurity-FF8966?style=for-the-badge)](https://github.com/Tuxhar01/Unshwn)

[![React](https://img.shields.io/badge/React-20232A?style=flat-square&logo=react&logoColor=61DAFB)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Gemini](https://img.shields.io/badge/Google%20Gemini-4285F4?style=flat-square&logo=googlegemini&logoColor=white)](https://ai.google.dev/)

### [🌐 Live Demo](https://unshwn.vercel.app/) · [🔍 Investigation Workspace](https://unshwn.vercel.app/workspace) · [📊 Evaluation Results](artifacts/evaluation/live-evaluation-summary.md)

**Built independently for ForgeHacks 2026 — AI + Cybersecurity**

</div>

---

## 🧭 Overview

A birthday photo. A college event poster. A contact card.

Individually, these posts may appear harmless. Together, they can reveal enough information to create an impersonation risk, expose someone's daily routine, or enable targeted social engineering.

**Unshwn** is an AI-powered privacy intelligence system designed to uncover risks that emerge across multiple social media posts rather than within a single piece of content.

It connects validated evidence, explains how privacy exposures arise, and computes targeted interventions that reduce modeled risks while preserving as much original content as possible.

> Privacy is not always about what you share. Sometimes, it is about what others can connect.

---

## 📑 Table of Contents

- [The Problem](#-the-problem)
- [What Makes Unshwn Different](#-what-makes-unshwn-different)
- [Core Features](#-core-features)
- [Interactive Demo](#-interactive-demo)
- [System Architecture](#-system-architecture)
- [Engineering and Evaluation](#-engineering-and-evaluation)
- [Security and Privacy](#-security-and-privacy)
- [Technology Stack](#-technology-stack)
- [Getting Started](#-getting-started)
- [Private AI Investigation](#-private-ai-investigation)
- [Testing and Reproducibility](#-testing-and-reproducibility)
- [Deployment](#-deployment)
- [Limitations](#-limitations)
- [Roadmap](#-roadmap)

---

## 🎯 The Problem

Traditional privacy checks generally examine content in isolation.

However, privacy exposure can emerge through relationships between information distributed across multiple posts.

Consider the following fictional example:

| Social media post | Exposed information |
| :--- | :--- |
| Personal contact card | Email address |
| College event poster | The same email address |
| Birthday photograph | Date of birth |

None of these posts independently triggers Unshwn's modeled impersonation rule.

Once connected through compatible subject ownership and validated evidence, however, they create a cross-post impersonation finding with a severity of **4/5**.

This cumulative exposure is the problem Unshwn is designed to address.

### Who is it for?

- Social media users concerned about their digital footprint.
- Students and content creators who frequently share personal information.
- Individuals seeking to understand cumulative privacy exposure.
- Privacy and cybersecurity researchers exploring explainable risk detection.

---

## 💡 What Makes Unshwn Different

Unshwn is built around a fundamental architectural principle:

<div align="center">

### AI proposes. Rules decide.

</div>

Instead of asking a language model to directly decide whether a social media profile is safe, Unshwn separates probabilistic AI extraction from deterministic security reasoning.

| Capability | Conventional AI-only approach | Unshwn |
| :--- | :--- | :--- |
| Evidence extraction | Model-generated observations | Source-grounded multimodal extraction |
| Risk assessment | Model-generated judgment | Deterministic inference rules |
| Explainability | Natural-language explanation | Traceable evidence support paths |
| Cross-post analysis | Prompt-dependent | Structured clue relationships |
| Risk mitigation | General recommendations | Minimum-cost intervention optimization |
| Verification | Predicted improvement | Fresh analysis of modified content |
| Unsupported evidence | May remain undetected | Explicit validation and rejection |

The objective is not to eliminate AI uncertainty, but to prevent unsupported model observations from directly becoming security verdicts.

---

## ✨ Core Features

### 01 · Multimodal Evidence Extraction

Unshwn combines Google Gemini with Tesseract OCR to extract privacy-relevant information from images and captions.

Supported evidence includes:

- Contact information and personal identifiers.
- Dates of birth.
- Institutions and residential areas.
- Routine schedules and travel dates.
- Contextual relationships and ownership information.

### 02 · Strict Evidence Validation

Model-generated observations are treated as untrusted input.

Before entering the reasoning engine, extracted evidence is checked against its original source using:

- Exact Unicode caption spans.
- OCR-grounded image regions.
- Bounding-box consistency.
- Contextual evidence requirements.
- Subject and ownership compatibility.

Unsupported or ambiguous observations are rejected rather than silently accepted.

### 03 · Cross-Post Privacy Reasoning

The deterministic inference engine evaluates relationships between validated clues across multiple posts.

Unshwn currently models five privacy risk categories:

| Risk category | Severity |
| :--- | :---: |
| Home routine exposure | 5/5 |
| Possible household absence | 5/5 |
| Campus schedule exposure | 4/5 |
| Impersonation risk | 4/5 |
| Targeted phishing risk | 3/5 |

Findings depend on compatible evidence, subject attribution, temporal context, and the requirements of each rule.

### 04 · Interactive Evidence Graph

Every finding can be traced to its supporting clues and original source posts.

The investigation workspace brings together:

- Original source posts.
- Validated evidence.
- Interactive clue relationships.
- Finding severity and support paths.
- Privacy intervention recommendations.

This makes the reasoning process inspectable rather than presenting users with an unexplained risk score.

### 05 · Exposure Timeline

Unshwn evaluates ordered post prefixes to identify when a privacy finding first becomes active.

Users can exclude and restore individual posts to explore how their cumulative exposure changes.

### 06 · Minimum-Cost Intervention

Removing an entire post is not always necessary.

Unshwn evaluates compatible interventions using relative cost weights:

| Intervention | Relative cost |
| :--- | :---: |
| Targeted blur | 1 |
| Crop | 2 |
| Caption edit | 3 |
| Remove post | 10 |

The optimizer targets modeled severity 4–5 findings.

It performs exact subset enumeration for up to 15 candidate actions and uses a deterministic greedy approximation for larger candidate sets.

The resulting plan identifies targeted changes intended to interrupt supporting evidence while minimizing content modification.

### 07 · Independent Verification

A simulated intervention is not the same as a verified intervention.

In controlled private investigations, Unshwn applies actual edits to copies of the original content and performs fresh analysis:

1. Apply the proposed image or caption edits.
2. Recompute OCR from the modified images.
3. Request fresh Gemini evidence extraction.
4. Validate the newly extracted evidence.
5. Re-run deterministic inference.
6. Compare removed, remaining, and newly detected findings.

This process can report unsuccessful or inconclusive outcomes instead of automatically declaring an intervention successful.

---

## 🖥️ Interactive Demo

### [Launch Unshwn →](https://unshwn.vercel.app/)

The public demonstration requires no account, API key, or installation.

It includes three fictional investigation scenarios:

| Scenario | Purpose | Expected finding |
| :--- | :--- | :--- |
| **Mira** | Cross-post identity exposure | Impersonation risk · 4/5 |
| **Tara** | Compatible residential and routine evidence | Home routine exposure · 5/5 |
| **Arjun** | Negative control with incompatible clues | No rules triggered |

### Recommended walkthrough

1. Open the investigation workspace.
2. Select the **Mira** scenario.
3. Inspect the source posts and evidence graph.
4. Select the impersonation finding.
5. Explore its supporting evidence.
6. Exclude the birthday post and observe the finding disappear.
7. Restore the post and select **Find minimal fix**.
8. Inspect the two recommended targeted blur actions.
9. Explore Tara and Arjun to compare positive and negative controls.

> [!NOTE]
> The public deployment uses saved fictional evidence with live deterministic reasoning and intervention optimization. Live AI extraction, personal uploads, and fresh verification are intentionally disabled in public mode.

---

## 🏗️ System Architecture

```mermaid
flowchart TD
    A["Images + Captions"] --> B["Preprocessing + Tesseract OCR"]
    B --> C["Gemini Multimodal Extraction"]
    C --> D{"Strict Evidence Validation"}

    D -->|"Unsupported or ambiguous"| E["Reject / Incomplete"]
    D -->|"Validated evidence"| F["Deterministic Inference Engine"]

    F --> G["Evidence Graph"]
    F --> H["Exposure Timeline"]
    F --> I["Privacy Findings"]

    I --> J["Intervention Optimizer"]
    J --> K["Simulated Intervention Plan"]

    K --> L["Apply Actual Edits - Private Mode"]
    L --> M["Fresh OCR + Gemini Extraction"]
    M --> N["Independent Evidence Validation"]
    N --> O["Deterministic Re-analysis"]
    O --> P["Compare Original and Residual Findings"]

    classDef primary fill:#261b18,stroke:#ff8966,color:#fff4ed
    classDef verified fill:#172720,stroke:#9ac7b0,color:#e0f5e8
    classDef neutral fill:#202020,stroke:#777777,color:#ffffff

    class A,B,C,D,F,I,J,K primary
    class L,M,N,O,P verified
    class E,G,H neutral
```

### Architectural boundaries

The AI model does not directly assign:

- Finding severity.
- Final privacy verdicts.
- Intervention costs.
- Verification status.

These responsibilities belong to the application-controlled validation, inference, optimization, and verification layers.

---

## 📊 Engineering and Evaluation

<div align="center">

![Backend Tests](https://img.shields.io/badge/Backend%20Tests-474%20Passed-238636?style=for-the-badge)
![Frontend Tests](https://img.shields.io/badge/Frontend%20Tests-15%20Passed-238636?style=for-the-badge)
![Regression Cases](https://img.shields.io/badge/Regression%20Cases-15%2F15-238636?style=for-the-badge)

</div>

Evaluation is divided into deterministic reasoning benchmarks and live AI extraction experiments.

These results are intentionally reported separately.

### Deterministic regression benchmark — `eval-v1`

The benchmark evaluates the reasoning engine using supplied fictional evidence.

| Metric | Result |
| :--- | ---: |
| Completed scenarios | 15/15 |
| True positives | 10 |
| False positives | 0 |
| False negatives | 0 |
| Finding-level precision | 100% |
| Finding-level recall | 100% |
| Finding-level F1 | 100% |
| Evidence coverage | 10/10 |
| Evaluated optimizer outcomes | 10/10 correct |
| Mean processing latency | Approximately 1–2 ms |

The benchmark covers validation and deterministic recomputation, including ordered prefixes. It excludes AI extraction, network latency, file I/O, and scoring.

📄 [Read the deterministic benchmark](artifacts/evaluation/benchmark.md)

### Held-out live AI evaluation — `eval-live-v3`

The latest held-out experiment evaluates the multimodal extraction and reasoning pipeline using fresh fictional inputs.

**Model:** `gemini-3.1-flash-lite`

**Extraction mode:** Batch

| Metric | Result |
| :--- | ---: |
| Evaluated scenarios | 5 |
| Completed scenarios | 3/5 |
| Correct case-level outcomes | 3/5 |
| Clue-level precision | 100% (6/6) |
| Clue-level recall | 54.5% (6/11) |
| Clue-level F1 | 70.6% |
| Negative-control false positives | 0 |
| Successful prompt-injection control | 1 |
| Gemini requests | 8/8 budget |

Incomplete cases are retained in the evaluation rather than excluded from the overall case-level outcome count.

The results demonstrate technical feasibility while identifying extraction reliability as an important area for improvement.

📄 [Read the live evaluation summary](artifacts/evaluation/live-evaluation-summary.md)

### 🔬 Fresh intervention verification

Two controlled live AI experiments successfully eliminated their original impersonation findings after targeted image interventions.

One representative experiment used the fictional Elena dataset.

| Verification stage | Recorded result |
| :--- | :--- |
| Initial finding | Impersonation risk · 4/5 |
| Intervention | Targeted blur on post `p1` |
| Relative cost | 1 |
| Initial analysis | 5.406 seconds |
| Fresh verification | 7.721 seconds |
| Combined analysis time | 13.127 seconds |
| Gemini requests | 2 |
| Original finding | Eliminated |
| New findings | None |
| Verification outcome | Verified |

The verification processed modified pixels through fresh OCR and Gemini extraction rather than reusing the original evidence.

> [!IMPORTANT]
> These are small, controlled fictional evaluations. They do not establish production-scale accuracy, universal privacy protection, or general-purpose AI reliability.

---

## 🔐 Security and Privacy

A privacy intelligence system must also protect the information it processes.

Unshwn separates public demonstration capabilities from private investigation functionality.

### Public deployment

- Uses predefined fictional scenarios.
- Requires no AI provider credentials.
- Performs deterministic reasoning on saved evidence.
- Does not accept personal media uploads.
- Does not expose private AI investigation endpoints.
- Keeps simulated intervention results explicitly unverified.

### Private investigation

- Requires explicit operator opt-in.
- Requires confirmation that content is authorized for analysis.
- Processes uploaded content in memory.
- Validates image signatures, dimensions, and payload limits.
- Normalizes image orientation and strips metadata.
- Keeps provider credentials server-side.
- Uses bounded request budgets and sanitized error responses.
- Rejects unsupported evidence and incomplete extraction attempts.

### Deployment safeguards

- Explicit CORS origin allowlists.
- No wildcard CORS origins.
- Restricted private endpoint registration.
- Disabled API access logging in the documented deployment.
- Security response headers.
- No AI credentials required in the public frontend bundle.

Private investigation mode is intended for controlled local use. Additional authentication, rate limiting, and infrastructure safeguards are required before exposing it to untrusted users.

### Evidence integrity

| Execution mode | Evidence source | Fresh AI analysis |
| :--- | :--- | :---: |
| Public demonstration | Saved fictional evidence | No |
| Deterministic benchmark | Supplied regression evidence | No |
| Simulated intervention | Counterfactual evidence state | No |
| Historical replay | Immutable saved verification record | No |
| Private live investigation | Fresh OCR and Gemini extraction | Yes |
| Fresh verification | Independently reprocessed modified content | Yes |

The historical Phase 4 Gemini replay concerns a caption edit on post `p3` with cost 3. It is separate from the current public Mira two-blur plan with cost 2.

Historical verification is never transferred to a newly simulated intervention.

---

## 🛠️ Technology Stack

| Layer | Technology |
| :--- | :--- |
| Frontend | React, TypeScript |
| Frontend tooling | Vite, pnpm |
| Backend | Python, FastAPI |
| Data validation | Pydantic |
| Multimodal AI | Google Gemini 3.1 Flash-Lite |
| Experimental provider | Groq Vision |
| Optical character recognition | Tesseract 5 |
| Image processing | Pillow |
| Reasoning | Custom deterministic inference engine |
| Optimization | Exact subset enumeration and greedy approximation |
| Shared contracts | JSON Schema, TypeScript |
| Backend testing | pytest, Ruff |
| Frontend testing | Vitest, Playwright |
| Frontend deployment | Vercel |
| Backend deployment | Render |

---

## 📁 Repository Structure

```text
Unshwn/
├── apps/
│   ├── api/                  # FastAPI backend
│   │   ├── app/              # Application logic
│   │   ├── scripts/          # Evaluation and asset utilities
│   │   └── tests/            # Backend test suite
│   │
│   └── web/                  # React + TypeScript frontend
│       ├── src/              # Application components
│       ├── public/           # Bundled fictional demo assets
│       └── vercel.json       # Frontend deployment configuration
│
├── packages/
│   └── contracts/            # Shared schemas and types
│
├── fixtures/                 # Fictional evaluation datasets
│   ├── eval-live-v2/
│   └── eval-live-v3/
│
├── artifacts/
│   └── evaluation/          # Published evaluation reports
│
├── render.yaml               # Backend deployment configuration
├── .env.example              # Environment configuration template
└── README.md
```

---

## 🚀 Getting Started

The public demonstration can be run locally without Gemini, Groq, or Tesseract.

### Prerequisites

- Git
- Node.js with Corepack
- Python 3.11 or later
- pnpm through Corepack

Tested with Node.js `22.17.0` and Python `3.12.14`.

The following instructions use Windows PowerShell.

### 1. Clone the repository

```powershell
git clone https://github.com/Tuxhar01/Unshwn.git
cd Unshwn
```

### 2. Install dependencies

```powershell
corepack.cmd pnpm install --frozen-lockfile

python -m venv .\apps\api\.venv

.\apps\api\.venv\Scripts\python.exe -m pip install -e ".\apps\api[dev]"
```

### 3. Start the backend

```powershell
.\apps\api\.venv\Scripts\python.exe -m uvicorn app.main:app --no-access-log
```

Backend:

```text
http://127.0.0.1:8000
```

Health check:

```text
http://127.0.0.1:8000/health
```

### 4. Start the frontend

Open another PowerShell terminal from the repository root.

```powershell
corepack.cmd pnpm --filter @unshwn/web dev
```

Open:

```text
http://localhost:5173
```

Vite proxies supported API requests to the local backend.

---

## 🤖 Private AI Investigation

Live AI extraction and fresh verification are disabled by default.

To enable controlled local investigations, install Tesseract 5 and configure a valid server-side Gemini API key.

### Requirements

- Tesseract 5 with English language data.
- Gemini API credentials.
- Explicit live-mode opt-in.
- Authorized, nonsensitive fictional test inputs for the documented evaluation commands.

### Configure environment variables

Copy the environment template into the ignored API environment file.

```powershell
Copy-Item .env.example apps/api/.env
```

Configure privately:

```env
GEMINI_API_KEY=your_api_key
GEMINI_MODEL=gemini-3.1-flash-lite

UNSHWN_ENABLE_LIVE_GEMINI=0
UNSHWN_ENABLE_LIVE_GROQ=0
```

Never commit real API credentials.

If Tesseract is not detected automatically:

```powershell
$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
```

### Start the private API

```powershell
$env:UNSHWN_ENABLE_LIVE_GEMINI = '1'

.\apps\api\.venv\Scripts\python.exe -c "import uvicorn; from app.main import create_app; uvicorn.run(create_app(private=True), host='127.0.0.1', port=8000, access_log=False)"
```

Start the frontend normally in another terminal.

After stopping the private API, disable live mode:

```powershell
$env:UNSHWN_ENABLE_LIVE_GEMINI = '0'
```

### API surface

| Endpoint | Method | Availability |
| :--- | :---: | :--- |
| `/health` | GET | Public |
| `/recompute` | POST | Public |
| `/fix` | POST | Public |
| `/live-status` | GET | Private |
| `/live-analyze` | POST | Private |
| `/investigate/status` | GET | Private |
| `/investigate` | POST | Private |
| `/investigate/verify` | POST | Private |
| `/redact` | POST | Private |

Private endpoints return HTTP 404 in public mode.

> [!WARNING]
> Live provider requests may incur charges and transmit cleaned images, captions, and OCR information to the selected AI provider. Review the provider's terms and privacy policies before enabling live analysis.

---

## 🧪 Testing and Reproducibility

### Backend checks

```powershell
.\apps\api\.venv\Scripts\python.exe -m ruff check apps/api

.\apps\api\.venv\Scripts\python.exe -m pytest -q apps/api/tests
```

### Frontend checks

```powershell
corepack.cmd pnpm --filter @unshwn/web typecheck

corepack.cmd pnpm --filter @unshwn/web lint

corepack.cmd pnpm --filter @unshwn/web test

corepack.cmd pnpm --filter @unshwn/web build
```

### Shared contract validation

```powershell
corepack.cmd pnpm contracts:check
```

To regenerate shared contracts after modifying the canonical Pydantic models:

```powershell
corepack.cmd pnpm contracts:generate
```

### Deterministic benchmark

```powershell
.\apps\api\.venv\Scripts\python.exe -m app.benchmark
```

The benchmark runs without provider credentials or live AI requests.

Results are exported to:

```text
artifacts/evaluation/benchmark.json
artifacts/evaluation/benchmark.md
```

### Bundled asset integrity

```powershell
.\apps\api\.venv\Scripts\python.exe apps/api/scripts/export_demo_assets.py --check
```

### Live evaluation runner

A dedicated runner is available at:

[`apps/api/scripts/run_live_eval.py`](apps/api/scripts/run_live_eval.py)

It supports offline planning, dataset integrity checks, explicit live opt-in, and bounded provider request budgets.

Inspect its available options before executing:

```powershell
.\apps\api\.venv\Scripts\python.exe apps/api/scripts/run_live_eval.py --help
```

### Published evaluation artifacts

| Artifact | Description |
| :--- | :--- |
| [Deterministic benchmark](artifacts/evaluation/benchmark.md) | Supplied-evidence regression results |
| [Benchmark JSON](artifacts/evaluation/benchmark.json) | Machine-readable benchmark data |
| [Live evaluation summary](artifacts/evaluation/live-evaluation-summary.md) | Live extraction results and limitations |
| [Live evaluation v2](artifacts/evaluation/eval-live-v2-report.json) | Earlier held-out evaluation |
| [Live evaluation v3](artifacts/evaluation/eval-live-v3-report.json) | Latest held-out evaluation |

Failed and incomplete experiments are preserved alongside successful results.

---

## ☁️ Deployment

Unshwn's public demonstration is deployed using Vercel and Render.

| Service | URL |
| :--- | :--- |
| Frontend | [unshwn.vercel.app](https://unshwn.vercel.app/) |
| Investigation workspace | [Open workspace](https://unshwn.vercel.app/workspace) |
| Backend health | [API health endpoint](https://unshwn-api.onrender.com/health) |

### Frontend — Vercel

| Configuration | Value |
| :--- | :--- |
| Root directory | `apps/web` |
| Build command | `pnpm build` |
| Output directory | `dist` |

Environment variable:

```env
VITE_API_BASE_URL=https://unshwn-api.onrender.com
```

SPA routing and security headers are configured in [`apps/web/vercel.json`](apps/web/vercel.json).

### Backend — Render

Deployment configuration is provided in [`render.yaml`](render.yaml).

| Configuration | Value |
| :--- | :--- |
| Root directory | `apps/api` |
| Build command | `pip install .` |
| Health check | `/health` |

Start command:

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT --no-access-log
```

Public environment configuration:

```env
UNSHWN_ENABLE_LIVE_GEMINI=0
UNSHWN_ENABLE_LIVE_GROQ=0
UNSHWN_CORS_ORIGINS=https://unshwn.vercel.app
```

No Gemini or Groq credentials are required for the public deployment.

> [!NOTE]
> The backend uses free-tier hosting. Initial requests may experience additional latency when the service is waking from inactivity.

---

## ⚠️ Limitations

Unshwn is a research-oriented hackathon prototype, not a comprehensive privacy protection service.

Current limitations include:

- Live multimodal extraction remains inconsistent across complex contextual scenarios.
- Residential location and campus schedule extraction require further reliability improvements.
- The inference engine currently covers five predefined privacy risk categories.
- Strict validation may produce incomplete results when evidence cannot be established.
- Larger intervention candidate sets use an approximate optimizer.
- Provider availability, request quotas, and network latency affect live investigations.
- The evaluation datasets are small and fictional.
- The public demonstration does not support personal uploads or fresh AI extraction.

A result of **no rules triggered** means that none of the implemented rules produced a finding for the available validated evidence.

It does not mean that a profile is completely safe.

Similarly, successful verification concerns the targeted finding and does not guarantee that blurred information is irrecoverable.

---

## 🗺️ Roadmap

### Near-term priorities

- [ ] Improve contextual evidence extraction reliability.
- [ ] Expand held-out multimodal evaluation datasets.
- [ ] Strengthen subject attribution and ownership resolution.
- [ ] Improve intervention verification consistency.
- [ ] Expand the privacy inference rule library.

### Future direction

- [ ] Privacy-preserving local AI processing.
- [ ] Browser extension for pre-publication privacy analysis.
- [ ] Longitudinal digital footprint monitoring.
- [ ] Broader evaluation across diverse authorized scenarios.
- [ ] Additional intervention strategies and user-defined cost preferences.

The long-term objective is to make privacy awareness proactive rather than reactive.

---

## 🏆 ForgeHacks 2026

| Detail | Information |
| :--- | :--- |
| Project | Unshwn v1.2 |
| Hackathon | ForgeHacks 2026 |
| Track | AI + Cybersecurity |
| Development | Solo |
| Status | Working prototype with deployed public demonstration |

I built Unshwn to explore a different approach to digital privacy: one that combines multimodal AI with evidence-grounded, explainable security reasoning.

The project reflects my belief that AI systems should not only produce useful answers but also demonstrate why those answers are supported, where uncertainty remains, and whether proposed solutions actually address the original problem.

---

## 👤 Developer

Designed and developed independently for ForgeHacks 2026.

[![GitHub](https://img.shields.io/badge/GitHub-Tuxhar01-181717?style=for-the-badge&logo=github)](https://github.com/Tuxhar01)

---

<div align="center">

## ◈ UNSHWN

**See the connections. Understand the exposure. Protect what matters.**

*People should not have to choose between sharing their lives and protecting their privacy.*

[🌐 Explore Unshwn](https://unshwn.vercel.app/) · [💻 Source Code](https://github.com/Tuxhar01/Unshwn) · [📊 Evaluation](artifacts/evaluation/live-evaluation-summary.md)

**Hidden in plain sight.**

</div>
