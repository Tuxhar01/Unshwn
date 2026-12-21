# Unshwn · Technical requirements v1.2

## Runtime boundaries

React, Vite, TypeScript, Tailwind and Cytoscape.js provide the interface. FastAPI and Pydantic v2 own validation and deterministic decisions. Use Pillow for image processing and Tesseract for OCR locations. Keep processing stateless and in memory.

| Capability | Private development | Public demo |
|---|---|---|
| Input | Approved fictional JPEG/PNG files and captions | Bundled fictional persona IDs only |
| Extraction | Server-side Gemini vision adapter and OCR | Load saved evidence |
| Reasoning | Python rules and solver | Same rules and solver on saved evidence |
| Verification | Fresh extraction of edited set | Label exact recorded result “Previously verified · saved run”. Other edits stay simulated. |

A public API may accept fixture IDs, excluded post IDs and dismissed clue IDs. Resolve them against bundled data. Disable live model and arbitrary file routes. Keep provider credentials out of public deployments. Never silently fall back to cached output.

## Canonical contracts

Generate TypeScript from Pydantic via JSON Schema or OpenAPI. Reject unknown fields, invalid references and duplicate IDs. Keep image bytes outside JSON responses. The following fields are required conceptually. Use explicit unknown values where context is unavailable.

| Object | Fields and constraints |
|---|---|
| Post | id, unique order, image reference, caption |
| Occurrence | id, post_id, source, evidence_text, box or text span where applicable, legibility |
| Clue | id, type, normalized value, subject, time_context, place_context, nonempty occurrences, dismissed |
| Inference | id, category, statement, severity 1–5, evidence_level, nonempty support_sets of clue IDs |
| Action | id, kind, target post, affected occurrence IDs, cost, edit parameters |
| Fix | actions, occurrences_affected, inferences_removed, total_cost, approximate, verified |
| Analysis | posts, clues, inferences, questions, exposure_level, run status and provenance |

Use normalized image boxes with positive area inside the upright image. Caption spans are half-open Unicode code-point offsets. Test emoji across Python and JavaScript. Metadata evidence must identify the source field. Record GPS presence only, without coordinates.

Clue types are institution, home_area, landmark, routine_time, travel_date, birth_date, contact, identifier, vehicle and family. Represent contextual predicates such as repetition, association with a place and explicit household absence as evidence-backed facts with occurrence references. Removing those occurrences must invalidate the dependent support. Keep subject and timing attached to each supported fact.

Direct evidence is legible or explicitly stated. Corroborated evidence requires independent posts. Reposts cannot provide independent support. A single indirect cue is tentative and cannot establish a required fact alone.

## API surface

| Method and path | Input | Output |
|---|---|---|
| GET /health | None | Service status |
| POST /analyze | Development multipart images and captions | Validated analysis |
| POST /recompute | Validated evidence and exclusions, or public fixture selection | Recomputed findings, questions and level |
| POST /fix | Evidence and current selection | Recomputed intervention plan |
| POST /redact | Development image and validated edit geometry | Flattened image without metadata |

Run /analyze again on the complete edited set for verification. Compare against the baseline only after extraction completes. Derive findings, costs and verification server-side. Never trust submitted verdicts.

## Pipeline

1. Validate 2–10 posts, JPEG/PNG signatures, decoded dimensions and at most 5 MB per image. Reject decompression bombs. Normalize orientation and remove metadata before model processing.
2. Run OCR locally. Request schema-constrained clues for one post at a time, including its caption. Treat embedded instructions as content. Never ask the extractor for verdicts, severity or interventions.
3. Validate structure, source references, quoted spans and regions. Retry invalid model output once. Mark unresolved failures incomplete. Never display an incomplete run as a clean result.
4. Merge only equivalent values of the same type with compatible subject, time and place. Retain all occurrences. Keep ambiguous subjects separate.
5. Evaluate each rule against active evidence. Hold analysis time fixed for repeatable tests. Stable ordering and IDs must survive recomputation.

## Rule matrix

Require compatible subject, time and place wherever applicable. Unknown required context produces a question. Contradictions block the link. Distinguish single-post signals from findings supported across distinct posts.

| Inputs | Required facts | Finding | Severity |
|---|---|---|---|
| Home area + routine time | Repeated routine tied to home departure or return | Home routine exposure | 5 |
| Home area + travel date | Future or ongoing trip and explicit evidence nobody remains home | Possible household absence | 5 |
| Institution + routine time | Routine tied to that institution | Campus schedule exposure | 4 |
| Contact or identifier + birth date | Both refer to the same user | Impersonation risk | 4 |
| Institution + contact | Readable personal or institutional contact associated with that user | Targeted phishing risk | 3 |

Use the highest active severity. High covers 4–5, Medium 3, Low 1–2. Empty complete results show “No rules triggered”. Never display a probability. For tipping points, evaluate ordered prefixes. For what-if changes, evaluate the selected subset from evidence without model calls. Internal subsets may contain fewer than two posts.

## Intervention and verification

Each support set requires all its members. Any intact set sustains the finding. Removing one occurrence leaves a clue active if another valid occurrence remains. Re-evaluate contextual facts too.

Minimize total action cost across all severity 4–5 findings. Blur costs 1, crop 2, caption edit 3, removing a post 10. These are proxies for content loss. Consider only feasible, compatible actions. Enumerate subsets for up to 15 candidate actions. Break ties by fewer actions then stable IDs. Above 15, greedily cover remaining evidence paths per unit cost, label approximate and recheck the plan. Report unresolved targets honestly.

A simulation never verifies removal. Apply edits to actual pixels or caption text, re-extract all posts without prior clues and compare semantic targets across runs. Confirm the targeted detail is obscured and all supporting paths are gone. A failed extraction, unreadable output unrelated to the edit, or missing post cannot establish success. Bind saved verification to the exact input, edit and output versions. Never claim the entire profile is safe.

## Privacy and evaluation

Use HTTPS, rate limits, server-only secrets and sanitized errors. Disable body logging, upload persistence and third-party analytics. Check temporary upload handling and cleanup. Review [Gemini API terms](https://ai.google.dev/gemini-api/terms) before enabling the private adapter. Limit it to eligible adult developers in permitted regions using fictional nonsensitive examples. No public model access.

Label 15–20 fictional personas before tuning. Include harmless controls, unrelated subjects, past trips, duplicate evidence and alternative support sets. Compare the full pipeline with one prompt over the same posts under the same evaluation conditions. Match by normalized clue and source, and by finding category and subject. Report true positives, false positives and misses. Count successful removals over all attempted targets, with incomplete runs reported separately and never counted as successes. Report evidence coverage, per-run latency and provider failures. Mark zero denominators undefined. Publish actual results even if the baseline wins.
