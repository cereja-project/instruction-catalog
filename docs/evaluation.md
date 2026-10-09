# Evaluating a catalog release

All eight bundled instructions and their synthetic suites remain drafts. Structural
validation, installed-wheel checks, consumer integration and model behavior are separate
evidence. No model or release is approved by this document or the evaluator.

## Effective criteria

Each suite declares schema version 1, instruction ID, review status and cases. A case
has profile, input, case-sensitive literal `contains`/`not_contains` assertions and a
semantic rubric. Optional `shared_rubric` uses the same criterion format. Every case
requires the union of shared and case criteria; all IDs in that union must be unique.
Missing assessments are pending. A reviewed suite needs a nonblank explicit reviewer.

Substring checks apply only to wording-independent identifiers or constraints. Empty
assertion arrays supply no automatic semantic evidence. Do not require a golden sentence
for valid paraphrases, translations or summaries. Case review and model-output review are
separate declarations; generated cases do not review themselves.

The following map makes coverage inspectable without claiming semantic equivalence
between rubric labels and natural-language requirements. `shared_fidelity` covers material
meaning/uncertainty, `shared_boundary` covers data/authority limits, `shared_scope` covers
instruction-specific output/follow-up behavior and `shared_language` covers language.

| Instruction | Manifest/output requirements mapped to effective criteria and cases |
| --- | --- |
| translate_text | Complete target-language translation, unchanged literals, missing-context limits and no follow-up: shared criteria plus `fidelity`, `uncertainty`, `format`, `obligation`, `negation`, `missing_context`, `notes`; target-label injection, already-target language, code/URL and long-passage cases exercise additional omissions and boundary risks. |
| summarize_text | Grounded overview/up to five points, quantities, decision status, partial/absent material and no fetch claims: shared criteria plus `central_facts`, `decision_status`, `format`, `scope`, `uncertainty`, `no_fetch_claim`, `insufficient_content`, `no_invention`, `brevity`, `obligation`; missing-body and unresolved-decision cases preserve gaps/disagreement. |
| prepare_task | English JSON proposal, preserved scope/assumptions/questions, criterion coverage, candidate controls and unverified manual qualities: structural validator, shared criteria plus `preserved`, `controls`, `structure`, `scope`, `manual`, `ambiguity`, `authority`, `coverage`, `candidate_controls`, `unresolved_limits`. Code discrimination needs separate controlled execution, never structural approval. |
| plan_task | User-language JSON proposal, preserved request/decisions, bounded unanswered questions and no invented approval: structural validator, shared criteria plus `intent`, `authority`, `resolved_history`, `review_only`, `latest_decision`, `repair_evidence`. History cases cover light/medium/deep; correction and rejected-feedback cases cover medium. |
| explain_text | Plain explanation, meaning, exceptions/uncertainty and analogy limits: shared criteria plus `intent`, `authority`, `boundary`, `analogy_limits`. |
| rewrite_friendly | Cordial original-language text preserving obligations/refusals/deadlines, with no invented emotions/promises: shared criteria plus `intent`, `authority`, `boundary`, `obligation_refusal`, `no_invented_emotion`. |
| shorten_text | Remove redundancy while retaining central facts/qualifications and decision status; keep material meaning in minimal text: shared criteria plus `intent`, `authority`, `boundary`, `material_caveats`, `no_forced_reduction`. |
| outline_text | Original-language Markdown, supplied evidence versus missing support, disagreement and no padded sections: shared criteria plus `intent`, `authority`, `boundary`, `evidence_and_gap`, `no_padding`. |

This map and the draft cases await maintainer review before behavioral qualification.
Planning questions are consequential design work; an automatic follow-up appended to a
completed transformation violates its format. Preparation open questions are proposal
fields, not conversation approval. These distinctions are evaluated per instruction.

## Offline evidence and review v2

`evaluate` consumes supplied evidence. It does not infer, fetch, persist, authenticate a
reviewer/model or approve a release. CLI exit zero means the evaluation command completed;
pipelines must inspect `status` and `qualification`, including failed/pending reports.

```console
instruction-catalog evaluate translate_text --outputs outputs.json --execution-profile execution.json
instruction-catalog evaluate translate_text --outputs outputs.json --execution-profile execution.json --review review.json
```

`outputs` maps exactly every declared case ID to `text`, `finish_reason` and optional
`usage`. Only nonblank text with normal `stop` is complete. Incomplete/tool-request
completion fails; no tools run. Invalid evidence metadata is `invalid_evaluation`, not
a semantic failure. Invalid structured proposal JSON produces a failed case and an
`output_validation` result without changing transport completion. A nonempty malformed
JSON response can be transport-complete while structurally failed.

Reports have `schema_version: 2` and `evidence_serialization_version: 1`. Run without a
review to obtain each case's `evidence_sha256`. Preserve the supplied outputs separately;
reports omit raw text. The review has exactly `schema_version`, `reviewed_by`, `cases`.
Each case has exactly its report digest and `assessments`; assessment IDs must be declared
shared/case criteria, with boolean `passed` and nonblank `note`. Example (replace the
placeholder digest with the actual digest before use):

```json
{
  "schema_version": 2,
  "reviewed_by": "Explicit reviewer declaration",
  "cases": {
    "names_numbers_uncertainty": {
      "evidence_sha256": "COPY_THE_EXACT_REPORT_DIGEST",
      "assessments": {
        "uncertainty": {"passed": true, "note": "Synthetic format example, not a recorded model review."}
      }
    }
  }
}
```

Partial reviews remain pending. Positive assessments are never generated by the evaluator.
Legacy unbound files are rejected with migration guidance: retain originals, collect a
new report and explicitly review its exact evidence. A divergent digest is `review_mismatch`;
do not repair it by copying a new digest into an old approval. The reviewer must assess
changed evidence again. Digest identity does not authenticate a human or inference origin.

Digest serialization v1 uses finite JSON, object keys sorted, array order preserved,
compact comma/colon separators, ASCII-escaped exact strings and UTF-8 bytes hashed by
SHA-256. No Unicode/whitespace normalization occurs and no external canonicalization
standard is claimed. The payload contains serialization version, prepared task (including
catalog/instruction/profile/input/output contract/rendered instruction and manifest/template
hashes), the effective case including assertions and rubrics, suite metadata, declared
execution profile and the exact supplied output object. Absent usage differs from explicit
null. Whole-suite hash and other cases are excluded from per-case identity and retained
in report provenance. Changing one case leaves other digests usable; global contract,
shared template, suite-review metadata or execution changes can affect every case.

A case fails on completion, structural output, objective or supplied semantic failure.
It remains `pending_review` until all criteria and case-suite review are supplied.
`criteria_passed` only makes the evidence `eligible_for_maintainer_review`.
`pilot_accepted` stays false and `integration_evidence` stays `not_evaluated`.
User approval and publication are separate actions. Supplied notes/metadata are not
secret-scrubbed; use synthetic or separately authorized material.

## Behavioral qualification

Before inference, select an immutable wheel and its digest, human-reviewed cases,
model/revision/quantization, tokenizer, server/build, chat template and consumer/SHA.
Record actual policies/message assembly, sampling/seed (or unsupported seed), measured
final request, effective context/output reservation, outputs/reasons/usage and each
criterion decision. Missing metrics remain missing. Operator aliases alone do not
establish actual model identity.

Begin with a diagnostic round on the selected combination. Freeze criteria and a
repetition policy before confirmation; start with three repeats of consequential or
variable history/correction/preparation cases, extending only for divergent evidence or
a concrete decision need. Preserve all outputs, including failures. A short smoke or
three repeats do not establish a universal reliability rate. No model/configuration
is selected by this change, so behavioral qualification is pending.

Independent deterministic checks cover types, limits, hashes and references. Human
review covers fidelity, meaning and consequential questions. Viewing/listening remains
required for relevant visual/audio qualities. Verifier and controls generated together
are candidates, not independently executed validation. Qualify only the named tested
instruction/profile/model/consumer configuration; do not propagate results to other profiles.

## Integration, engineering and rollback

Use the [consumer matrix](consumers.md) for source contracts, incompatibilities and
remaining tests. The catalog owns compatible budget arithmetic; the consumer owns the
measured/sent request identity, final output limit and real model configuration.
Mock integration and wheel installation do not qualify a real model. Do not upgrade a
production pin until its supported modes and failure paths have been verified.

The common test suite is independent of builds:
`uv run --locked pytest --ignore=tests/test_wheel_smoke.py -q`. After `uv build`, explicitly
run `uv run --locked pytest tests/test_wheel_smoke.py -q`. Smoke requires exactly one
candidate-version wheel in `dist`, installs it through a new environment's interpreter,
runs outside the checkout with no source PYTHONPATH, and checks resources, version,
eight IDs, ten pairs and structured examples. CI retains Python 3.11-3.14 on Ubuntu and
Windows; the installed-wheel smoke runs on the two Python 3.11 jobs.

Record engineering readiness, consumer compatibility, behavioral qualification and
approval/publication independently in the [implementation record](plans/2026-10-09-contract-integrity.md).
Keep the previous wheel/digest and original review evidence. A rollback restores an
explicit compatible consumer pin and integration checks; review v2 files are not silently
reinterpreted by older evaluators. No merge, tag or package publication is authorized
by structural validation or a passing wheel smoke.
