# Offline evaluation

Dataset `eval-v1` uses fictional captions and supplied evidence.
These fictional cases also serve as regression tests. Scores apply only to this dataset.
Only complete cases contribute to scores. Matches require the same case, rule and subject.
Evidence coverage counts reported findings with a traceable source path.

## Deterministic reasoning (measured)

15/15 complete, 0 incomplete, 0 expected findings excluded.
Timing covers validation and recomputation, including ordered prefixes.
All attempts took 18.913 ms in total, 1.261 ms mean and 1.066 ms median.

| Rule | TP | FP | FN | Precision | Recall | F1 | Inspectable / reported |
|---|---:|---:|---:|---:|---:|---:|---:|
| All | 10 | 0 | 0 | 100.0% | 100.0% | 100.0% | 10/10 (100.0%) |
| home routine exposure | 2 | 0 | 0 | 100.0% | 100.0% | 100.0% | 2/2 (100.0%) |
| possible household absence | 2 | 0 | 0 | 100.0% | 100.0% | 100.0% | 2/2 (100.0%) |
| campus schedule exposure | 2 | 0 | 0 | 100.0% | 100.0% | 100.0% | 2/2 (100.0%) |
| impersonation risk | 2 | 0 | 0 | 100.0% | 100.0% | 100.0% | 2/2 (100.0%) |
| targeted phishing risk | 2 | 0 | 0 | 100.0% | 100.0% | 100.0% | 2/2 (100.0%) |

## AI extraction (unavailable)

Clue precision, recall and provider failures require extraction runs.

## End-to-end evaluation (unavailable)

No full pipeline timing, fresh re-analysis or removal trials.

## Single-prompt baseline (pending)

No saved single-prompt predictions supplied.
