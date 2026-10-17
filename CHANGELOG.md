# Changelog

## 0.1.0.dev6 (candidate, not published)

- Add read-only instruction evolution verification against an accepted lock or explicit Git revision, reusing the existing identity/version rules.
- Verify actual resources and both consumer locks for owner-maintained sources; fail on unavailable baselines, unsafe resources and version reuse even after candidate lock regeneration.
- Enforce the Git comparison in CI, report additions/removals and contract/owner changes for review, and preserve correctly versioned updates and coherent recovery.
- Keep existing consumer pins, lock schemas and candidate-creation acknowledgements unchanged. A single compared revision is not a historical version ledger, semantic approval or protection against changes to the checker itself.

## 0.1.0.dev5 (candidate, not published)

- Add canonical source declarations for content transformations, work procedures and agent guidance, with owner-maintained files and explicit dependency closures.
- Identify each bundled instruction independently of the package version and bind its origin, contract and effective resources to consumer locks.
- Add offline source inspection, candidate lock creation, comparison and exact verification; reject changed content under the same version and require acknowledgement for contract/owner changes.
- Preserve rendered instruction identity in preparation and execution results, legacy authoring and per-case evidence binding.
- Document coordinated Git pin/lock upgrades and recovery, with application and plugin integrations retaining their runtime and policy responsibilities.
- Instructions remain drafts. Integrity verification does not establish semantic quality, approval, installation or publication.

## 0.1.0.dev4 (candidate, not published)

- Honor each manifest's omitted profile default in the API and CLI; reject reserved authoring destinations before writing.
- Protect prepared, execution and result JSON snapshots while retaining serializable fields and dataclass replacement.
- Embed local output schemas for planning and task proposals; add pure `validate_output` with closed versioned invariants.
- Bind review v2 to each effective case, rendered instruction, contract, execution profile and exact supplied response metadata.
- Require shared and case rubrics; add focused synthetic cases and clarify consequential planning questions.
- Smoke the actual wheel in a clean external environment on Python 3.11 in both CI operating systems.
- All eight instructions remain drafts. Consumer upgrades, model qualification, approval and publication are separate pending decisions.

## 0.1.0.dev3 (development)

- Add draft guided planning with light, medium and deep profiles.
- Add draft explanation, friendly rewriting, shortening and outlining instructions.
- Add optional manifest categories while preserving text input/output contracts.
- Declare guided interaction independently of category so consumers can choose
  the conversation interface without treating every planning recipe as a chat.
- Structural checks and synthetic cases do not establish semantic model quality.

## 0.1.0.dev2

- Add the draft `prepare_task` instruction for task rewriting, criterion mapping,
  candidate independent validation code and separate positive/negative controls.
- Add synthetic preparation cases; no model or task acceptance is implied.

## 0.1.0.dev1

- Add provider-independent preparation, explicit execution profiles, and exact budget admission.
- Add strict catalog schemas, static Jinja composition, deterministic authoring and previews.
- Add draft translation and summary instructions with synthetic reference cases.
- Add offline evaluation evidence with objective checks and explicit human-review requirements.
- Add pinned consumer integrations for Gerando and colab-agents.

This development version is not a model-qualified release.
