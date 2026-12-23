# Unshwn · Delivery plan v1.2

Solo plan · 21–27 December 2026 · All dates in IST. These are planned milestones. No phase is marked complete.

| Date | Phase | Exit test |
|---|---|---|
| Dec 21 | 1A · Foundation | Web builds and type-checks. Both linters and API health test pass. README documents working commands. |
| Dec 21 | 1B · Contracts | Strict Pydantic models accept one valid example and reject broken references, invalid geometry and unsupported fields. Generated TypeScript compiles and regeneration is reproducible. |
| Dec 22 | 2 · Extraction | Five fictional posts yield traceable clues. Validate image regions, captions, metadata stripping, retry behavior and incomplete runs. |
| Dec 22–23 | 3 · Reasoning | Test all five rules with positive, incompatible and unknown contexts. Test duplicate occurrences, alternative support paths and minimum-cost edits. |
| Dec 23 | 4 · End-to-end proof | Apply an actual edit and reanalyse all five posts from scratch. Confirm the targeted exposure disappears and unrelated evidence survives. |
| Dec 23 | 5A · Public-demo integration | **Complete (local checkpoint).** Dev proxy, explicit CORS, typed API client, nonvisual state/evidence helpers, and 17 hash-checked fictional & historical replay assets bundled. |
| Dec 24 | 5B · Product interface | **Awaiting design approval.** Finalize branding here. A judge can inspect evidence, view the graph, find the tipping point, exclude and restore posts, compare edits and distinguish historical replay from simulation. |
| Dec 25 | 6A · Evaluation and deployment | Publish results against the baseline. Check the public link signed out. Verify zero live model calls and no public upload route. |
| Dec 26 | 6B · Submission | Submit one Devpost entry in AI + Cybersecurity with video, code access and written description. Verify every link signed out. |
| Dec 27 | Buffer | Resolve submission issues before the 10:30 PM IST deadline. |

## First proof case

Use five fictional posts. Put the same fictional contact in two separate images, the persona’s birth date in a caption, a different person’s date in another caption and an unrelated landscape last. State ownership clearly. Both contact occurrences must be obscured for that clue to disappear. Two small region edits cost 2 versus 3 for the caption edit. Confirm one edit leaves the finding active. Freshly analyse both edited images with the three unchanged posts. Check the unrelated date never substitutes for the persona’s date.

## Scope and judging

Prepare labels early. Finish one real pipeline before polishing the graph. Cut download first, then tipping point if necessary. Keep functional redaction, actual verification, evidence and negative tests. No sponsor integration unless separately approved.

All five criteria have equal weight. Show who benefits, how AI contributes, what differentiates the workflow, a functioning product and evidence of limits.

## Video and submission

Aim for 165 seconds. Show the running product immediately.

- 0–20s — Five fictional posts and the privacy problem.
- 20–55s — Real private extraction with any waiting time cuts disclosed.
- 55–90s — Inspect a source region, a caption and the triggering combination.
- 90–140s — Simulate one edit, apply the full plan and show fresh re-analysis.
- 140–165s — Actual evaluation, limits and how judges can explore the saved demo.

Use a public video of at most three minutes. Include a clear README, accessible source repository, track, contributors, problem, users, AI approach, impact and any pre-existing work. Label fictional data and saved AI results in the UI, README and submission. Check the [event rules](https://forgehacks-december-2026.devpost.com/rules) before submission.
