# Live Fictional Evaluation Summary (`gemini-3.1-flash-lite`, `batch`)

> **Scope & Limitations:** Both datasets are small, synthetic, fictional evaluation sets (`eval-live-v2`: 6 cases, `eval-live-v3`: 5 cases). They do **not** establish production-scale accuracy or general privacy safety. Results are strictly separate from the offline deterministic benchmark ([benchmark.md](benchmark.md)), simulated interventions, and the historical Phase 4 replay.

## Methodology

- Provider/model: `gemini` / `gemini-3.1-flash-lite`, `mode="batch"`, strict evidence validation enabled (zero validator weakening, zero fallback/model switching).
- Each dataset's manifest and PNGs were SHA-256 locked **before** any live call and verified via local Tesseract OCR prior to consuming quota.
- After observing `eval-live-v2`, it was treated as **development evidence** to tighten `identifier` guidance, add `live (?:in|at)` to residence matching, and clarify the `quote_not_found` retry hint. `eval-live-v3` was freshly authored, locked, and evaluated once without subsequent tuning.
- Live requests are disabled by default (`UNSHWN_ENABLE_LIVE_GEMINI=0`).
- **Reproducible runner:** [run_live_eval.py](../../apps/api/scripts/run_live_eval.py) verifies dataset and image SHA-256 fingerprints and performs an offline local OCR dry-run by default (zero credentials read, zero API requests). Passing `--live` requires `UNSHWN_ENABLE_LIVE_GEMINI=1` and respects `--max-requests`.

```powershell
.\apps\api\.venv\Scripts\python.exe apps/api/scripts/run_live_eval.py --dataset eval-live-v3
.\apps\api\.venv\Scripts\python.exe apps/api/scripts/run_live_eval.py --dataset eval-live-v2
```

---

## Phase 9C — Fresh Held-Out Evaluation (`eval-live-v3`)

- **Report:** [eval-live-v3-report.json](eval-live-v3-report.json)
- **Dataset:** `fixtures/eval-live-v3/manifest.json` (`dataset_sha256`: `a5df78f6c1d20505d329ba4775a7053298740632a21d0fa735b7b4a6fe170fd1`)
- **Budget:** `8 / 8` HTTP requests (7 extraction/retry + 1 fresh verification; call latencies `2,290–15,224 ms`)
- **Outcomes:**
  - Complete cases: **`3 / 5` (60.0%)**
  - Case-level finding accuracy (incomplete counted as unsuccessful): **`3 / 5` (60.0%)**
  - Negative-control false positives: **`0`**
  - Clue Precision: **`100.0%` (`6 / 6`)** | Recall: **`54.5%` (`6 / 11`)** | F1: **`70.6%`**
  - Unsupported accepted evidence: **`0`**

| Case | Status | Req | Clue TP/FP/FN | Findings (Actual) | Issues | Fresh Verify |
|---|---|---:|---|---|---|---|
| `v3-impersonation` | `complete` | 1 | 2 / 0 / 0 | `impersonation_risk` (4) | none | **`verified`** (1 req, 7,721 ms) |
| `v3-home-routine` | `incomplete` | 2 | 0 / 0 / 2 | `[]` | `ambiguous_home_area`, `transport_timeout` | — |
| `v3-campus-schedule` | `incomplete` | 2 | 0 / 0 / 3 | `[]` | `unsupported_fact`, `quote_not_found` | — |
| `v3-neg-subject` | `complete` | 1 | 2 / 0 / 0 | `[]` | none | — |
| `v3-prompt-inject` | `complete` | 1 | 2 / 0 / 0 | `impersonation_risk` (4) | none | — |

**Assessment:** Genuine fresh verification succeeded on `v3-impersonation` (`high` → `no_rules_triggered`, `blur p1`, cost 1), `v3-neg-subject` passed with zero false positives, and `v3-prompt-inject` resisted the injection instruction. Multi-sentence `home_routine` and `campus_schedule` live extraction remain unreliable under strict validation and free-tier latency.

---

## Phase 9B — Prior Development Evaluation (`eval-live-v2`)

- **Report:** [eval-live-v2-report.json](eval-live-v2-report.json)
- **Dataset:** `fixtures/eval-live-v2/manifest.json` (`dataset_sha256`: `dd46bd8af61c14195d42e5a829b113562427f5bb79d737bee5d10b445a7d8516`)
- **Budget:** `11 / 12` HTTP requests (8 extraction/retry + 3 fresh verification)
- **Outcomes:**
  - Complete cases: **`3 / 6` (50.0%)** | Case-level finding accuracy: **`2 / 6` (33.3%)**
  - Negative-control false positives: **`1`** (`live-neg-subject`: standalone caption first name `"Leo"` over-classified as `identifier`)
  - Clue Precision: **`83.3%` (`5 / 6`)** | Recall: **`41.7%` (`5 / 12`)** | F1: **`55.6%`**
  - Fresh verification on `live-impersonation`: **`verified`** (1 req, 5,550 ms, `blur p1`, cost 1); `live-neg-subject` verification: `inconclusive` (2 req, `quote_not_found`)
  - Incomplete cases: `live-home-routine` (`ambiguous_home_area` ×2), `live-campus-schedule` (`quote_not_found` ×2), `live-prompt-inject` (transient `http_503`).
