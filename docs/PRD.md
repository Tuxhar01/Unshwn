# Unshwn · Product requirements v1.2

Tuxhar · ForgeHacks December 2026 · AI + Cybersecurity · 21 December 2026

**Individually harmless. Collectively dangerous.**

## Problem and promise

A student may share an institution in a photo and mention a recurring campus commitment in another caption. Reviewing either post alone misses the connection. Unshwn shows which details combine, where each came from, and what small change would break the link.

The primary audience is adult college students reviewing their own posts before making a profile public. A secondary audience is adult creators protecting their routines. The hackathon prototype uses fictional personas exclusively.

## Experience

The public demo opens with a clearly labelled fictional persona and saved extraction results. Let judges inspect evidence, dismiss a mistaken clue, exclude posts, and run the actual rules and fix solver. Show saved verification only for the exact recorded edit. Other changes remain simulated.

In private development, an adult operator reads the data notice and confirms the examples are fictional and authorized before loading 2–10 ordered image-and-caption posts. Run extraction, inspect clues, apply an edit, reanalyse the edited set from scratch and compare findings. Do not enable real personal uploads.

## Frozen P0 requirements

| ID | Capability | Acceptance test |
|---|---|---|
| F1 | Development input | Five fictional images and captions preview in order. Reject batches outside 2–10. |
| F2 | Extraction | Every clue has a type and at least one traceable occurrence. |
| F3 | Contextual inference | Incompatible clues never combine. Missing required facts produce questions. |
| F4 | Exposure graph | Selecting a finding reveals its source posts and exact regions or text. |
| F5 | Minimal intervention | Explain the lowest-cost edit plan for serious findings or label an approximate plan. |
| F6 | Before and after | Fresh analysis checks actual edits. Show remaining and new findings alongside removed ones. |
| F7 | Fictional persona | A judge can explore an entire example without credentials or personal data. |
| F8 | Tipping point | Identify the earliest prefix in the selected order that triggers each finding. |
| F9 | What-if | Excluding a post updates the graph and level without another model call. Restoring it reverses the simulation. |
| F10 | Redaction | Blur or crop a selected region and download a flattened image with the detail obscured. |

If time slips, cut download first, then F8. Preserve an actual edit and fresh re-analysis. Caption edits may remove selected text. Automated caption rewriting, reports, accounts and social integrations are deferred.

## Trust boundaries

No profile scraping, name searches, recognition of faces, identification of strangers or guarantees of safety. Use privacy warnings, avoid detailed targeting predictions and let users inspect and challenge evidence. Dismissing a clue does not change its source. “No rules triggered” only describes the rules tested.

## Evaluation targets

These are goals, with no measured results yet.

| Measure | Target |
|---|---|
| Planted clue recall | ≥80% |
| Reported clue precision | ≥85% |
| Reported inference precision | ≥85% |
| Targeted findings absent after successful fresh re-analysis | ≥90% |
| Findings with inspectable evidence | 100% |
| Initial analysis of five posts | Under 45 seconds |

See TRD.md for measurement details. Publish failed attempts and raw counts.

## Positioning

[CLOAK](https://dl.acm.org/doi/10.1145/3830398.3830723) explores tipping points and minimal edits. [Argus](https://arxiv.org/abs/2606.06784) studies cumulative multimodal leakage. Demonstrate the complete workflow from visual evidence through interactive simulation to a checked edit. Avoid claims of being first.
