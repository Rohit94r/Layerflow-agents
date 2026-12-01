# ADR-002: Rules first, model second

- **Status:** Accepted · **Date:** 2026-12-01

## Context

Small local models write well enough but are unreliable at counting, validating and following hard constraints.
Providers publish under their own brand, so an invented number or a doorway page is a real cost.

## Decision

- Anything that can be computed is Python: keyword matrices and clusters, the doorway-page guard, SEO lengths,
  JSON-LD, link graphs, lead scores, de-duplication, the quality checklist and live verification.
- The model is used only for judgment and wording: outlines, sections, alt text, the one-line lead reason, summaries.
- A model output never overrides a rule. The quality gate's model rubric can add issues but never pass a failed
  check, and the lead reason writer cannot change a score.
- Every model call goes through a schema-validated, repaired call with a deterministic fallback where one exists. If
  the writer model is unavailable, the fast model writes and the output is flagged `model_fallback` for review.

## Consequences

The same input gives the same verdict, which the tests assert. Agents stay useful on CPU because most steps never
call a model.
