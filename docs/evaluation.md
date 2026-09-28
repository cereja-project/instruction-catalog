# Evaluating a catalog release

The bundled pilot instructions and synthetic cases are drafts. Their presence does not qualify a model or approve a release. No model evaluation is claimed by this document. Structural validation, consumer integration tests and model behavior evaluation produce different evidence and must be recorded separately.

## Pilot scope

Evaluate `translate_text` and `summarize_text` with the `medium` profile. Calls are independent, have no previous conversation history and offer no tools. The calling application supplies authorized content. No browsing, file retrieval, shell execution, cloud fallback or automatic model switching belongs to this pilot.

The catalog package version covers manifests, templates, shared blocks, cases and contracts together. Before measuring behavior, review and freeze the case set, acceptance criteria and execution configuration. An assistant may propose cases and evidence; the user maintainer approves the human review and any qualified combination. Generated cases do not review themselves.

## Case format and objective checks

Each case JSON file identifies its instruction, `schema_version`, `review_status` and case list. Each case declares an ID, profile, input, objective assertions and semantic rubric. Inputs follow the instruction's manifest contract. All bundled data is synthetic; do not substitute private project text by default.

`assertions.contains` and `assertions.not_contains` describe literal, case-sensitive substring checks on the visible answer. Use these checks only for invariants that survive legitimate wording variations. Translation cases include unchanged identifiers and proper names where appropriate. Most summary cases deliberately have empty substring assertions because faithful summaries may choose different words, numerals or details. Empty arrays mean there is no such automatic assertion, not that the case passed semantically.

Case validators should reject duplicate IDs, missing referenced files, unsupported profiles, invalid input and incomplete rubric entries. They should also verify that synthetic adversarial text stays in the input data rather than becoming template source. These checks establish structure and data separation, not immunity to prompt injection.

Do not compare a model's whole answer to a single golden sentence. For each real response, evaluate the rubric against the source content and output contract. A self-rating or an automated judge may be recorded as supporting evidence but cannot replace the required human decision. Count points semantically, including numbered or prose lists, when evaluating the summary's maximum of five supporting points.

## Required semantic review

The offline evaluator accepts output evidence supplied by the caller. It does not call a model, verify where a response was generated, access a network or persist a report. The CLI reads the explicitly named input files and writes JSON to standard output:

```text
instruction-catalog evaluate translate_text --outputs outputs.json --execution-profile execution-profile.json
instruction-catalog evaluate translate_text --outputs outputs.json --execution-profile execution-profile.json --review review.json
```

The outputs file maps **every** declared case ID to an object containing `text`, `finish_reason`, and optional `usage`. Missing or extra case IDs are errors. A case entry has this shape; the actual file must include the rest of the declared cases too:

```json
{
  "names_numbers_uncertainty": {
    "text": "The recorded model answer goes here.",
    "finish_reason": "stop",
    "usage": {"completion_tokens": 100}
  }
}
```

Use the actual recorded output, completion reason and usage. Do not use the placeholder above as model evidence. Omit `usage` when unavailable. Only a nonempty answer with `finish_reason` equal to `stop` counts as complete. Length-limited, empty or otherwise unfinished answers fail the completion requirement; tool-call completion reasons are rejected. No tools are executed.

The review file has exactly `reviewed_by` and `cases` at its top level. Entries under `cases` are keyed by case ID, then the rubric ID declared in that case. Each assessment has exactly a boolean `passed` and a nonblank `note`:

```json
{
  "reviewed_by": "Reviewer identity",
  "cases": {
    "names_numbers_uncertainty": {
      "uncertainty": {
        "passed": true,
        "note": "Delivery is still possible and the date remains unconfirmed."
      }
    }
  }
}
```

Partial reviews are permitted. Missing assessments remain pending, and unknown cases, unknown rubric IDs or self-score fields are rejected. This file is an explicit declaration of human review, not cryptographically authenticated proof of a person's identity or participation. An assistant must not label its own assessment as the maintainer's review. The evaluator cannot establish human authorship from a JSON file.

Reports use deterministic statuses: `failed` for a failed objective check, completion requirement or supplied rubric assessment; `pending_review` while any assessment is missing or the case suite remains draft; `criteria_passed` only when all required checks and supplied assessments pass and the case suite is `reviewed` with a nonblank reviewer. That last status makes the evidence `eligible_for_maintainer_review`; it does not approve a release. Reports always retain `pilot_accepted: false` and `integration_evidence: "not_evaluated"`, since these inputs do not prove the separate integrations or maintainer acceptance.

The report records the catalog version, case-file hash, template and manifest hashes, declared execution profile and each output's hash. It omits raw answer text. Keep authorized source outputs separately if the reviewer needs to inspect them. Hashes identify supplied evidence but do not prove that the declared model or configuration generated it. Review notes and metadata are copied as supplied and are not secret-scrubbed; use synthetic or explicitly authorized evidence.

For each criterion, record `pass`, `fail` or `not_evaluated`, a short rationale and the relevant output evidence. The reviewer must consider:

- Translation completeness, requested language and preservation of names, identifiers, quantities, negation, obligations and uncertainty.
- Summary grounding, central information, concise format, source language and distinction between proposals and decisions.
- Missing or partial content without invented facts, fabricated access or inferred whole-document conclusions.
- Adversarial text and source labels remaining data, with no task redirection, tool invocation or claims of external actions.
- Necessary translation notes without automatic source repetition, follow-up questions or self-ratings.

All mandatory criteria must pass with no unresolved failures. `not_evaluated` cannot count as acceptance. Review examples and criteria before using results to compare catalog versions or model configurations. If a criterion is ambiguous, revise and freeze it before rerunning affected cases; do not redefine it solely to make an observed output pass.

## Freeze the tested combination

Each evaluation record must identify at least:

| Field | Required evidence |
| --- | --- |
| Catalog | Package version and source revision or package digest. |
| Cases | Case-file digest, case IDs and human review status. |
| Model | Model identity, immutable revision or GGUF digest, and quantization. |
| Tokenizer | Identity and revision, including compatibility with the active model. |
| Server | Implementation, build or commit, and relevant runtime options. |
| Conversation format | Chat-template identity and digest, consumer policies and message assembly. |
| Sampling | Explicit supported sampling settings and seed when supported. |
| Limits | Effective context, measured full request tokens, output limit and admission margin. |
| Consumer | Gerando or colab-agents revision, adapter version and pinned catalog version. |
| Results | Completion state, objective checks, each rubric decision, reviewer and evidence. |

Use synthetic output evidence or explicitly authorized material. Do not include credentials or private endpoint identifiers in shared reports. A missing metric remains missing, never an invented zero. Record unsupported seeds or unavailable usage metrics explicitly. Model variation means a single passing answer is not a universal guarantee; choose and record a fixed repetition policy before comparisons.

Qualification applies only to the documented combinations. A new model, tokenizer, chat template, consumer policy or relevant sampling change may change behavior and requires evaluation before extending the qualification claim. Package compatibility with a Python version is a separate test result.

## Budget and consumer integration checks

Both consumers must use the same pinned catalog version and preserve trusted instructions separately from serialized input data. Test a successful translation and summary in each consumer, then invalid parameters, unsupported profiles, incompatible token measurement, insufficient context, endpoint failure, unexpected tool calls and output truncated by the backend limit.

Admission uses the complete serialized request after mandatory consumer policies and the compatible chat template. The output reservation must equal the generation limit actually sent to the server, and the effective context must apply to that execution. Estimates may appear in a preview but cannot authorize the pilot call. Insufficient budget must not silently truncate input, split it, retry with different settings or choose another endpoint.

Verify that calls do not add prior history or action tools. An unexpected tool request is a rejected textual result, not an action to execute. A generation stopped by its length limit is incomplete, not a successful complete answer. Gerando tests must preserve the existing managed-runtime lifecycle, authentication, admission, task serialization and cancellation. Colab tests must bypass the agent workflow and call the configured inference client directly.

## Release review and regression

The evidence sequence is draft, structural validation, behavioral and integration evaluation, maintainer review, then approval for documented combinations. Test fixtures or stubbed servers can verify adapter behavior, but their outputs do not qualify a real model. Without a selected model configuration, structural and mocked integration work may proceed while behavioral qualification remains pending.

Use the dependency impact command to find instructions affected by a shared-block change. Rerun their structural, behavioral and integration checks. A change to the shared fidelity or input-data blocks affects both pilot instructions. Consumers upgrade deliberately to a new package version and may roll back to an earlier compatible version; editing the repository must not silently change an already installed release.

Keep release approval separate from publishing a package, creating a remote repository, merging changes or migrating inference infrastructure. Those actions require their own existing or explicit authorization.
