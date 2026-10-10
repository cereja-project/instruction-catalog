# Contract integrity implementation record

Reviewed request: `instruction-catalog-plano-dev4.md`, dated 2026-10-09. Baseline:
[`e0a358cd63350b8dadbd92ae59dcd99daa9162d4`](https://github.com/cereja-project/instruction-catalog/commit/e0a358cd63350b8dadbd92ae59dcd99daa9162d4).
Engineering tracking: [issue #3](https://github.com/cereja-project/instruction-catalog/issues/3).
The maintainer authorized branch/issue/PR delivery to the verified private repository on
2026-10-09. No EDD registry or consumer repository is changed. The source checkout's existing branch
is preserved; this change uses `cerejo/contract-integrity-dev4` from the baseline.

## Reviewed decisions

- Retain eight instruction IDs and ten instruction/profile pairs, textual transport and
  generic string `content`. No runtime, inference, dynamic plugins or mandatory dependency is added.
- Resolve omitted profiles from manifests. Public JSON fields return copies from private
  snapshots, preserving dataclass construction, equality, replacement and serialization.
- Reuse the existing strict JSON loader, JSON-data checks, local-schema checks and schema
  validator. Close structured validation over two explicit versioned invariant functions.
- Copy the observed colab-agents output field types and limits. Gerando has no planning
  parser. Catalog readiness is intentionally broader than colab-agents: an unready brief
  without questions is valid catalog data. That state requires consumer adaptation;
  do not silently claim compatibility or replace it with implicit readiness.
- Review/report schema v2 is separate from manifest/case schema v1 and digest serialization
  v1. Bind each case independently; keep whole-suite hashes as traceability only.
- Required semantic rubrics are the union of shared and case criteria. Keep all case
  suites draft pending maintainer review. Coverage tables and synthetic tests are not efficacy evidence.
- Freeze the candidate package before any behavioral evaluation. Preserve a baseline
  wheel separately for rollback. Approval, pin upgrades and publication remain distinct.

## Verification and remaining acceptance

T01-T03: seven expected regression failures were observed, then 101 focused tests passed.
T04: new strict-output tests failed before the API existed, then 95 focused tests passed.
T05: legacy review and changed-response acceptance failures were reproduced; 102 focused
checks passed after binding and structural gating. T06: shared-rubric acceptance failed
on the old schema, then 46 focused checks passed. Additional schema/digest edge tests
produced three failures, then 120 focused checks passed after correction.
T07: reviewed synthetic cases and shared rubrics are present for all eight instructions;
structural validation and dependency impact passed. Both shared-template edits affect
all eight instructions. Cases remain unreviewed drafts.

T00 source contracts and compatibility matrix are recorded in
[consumers](../consumers.md). T08: the final common suite passed 194 tests on Windows/Python 3.11.15; structural
validation reported eight draft instructions and ten pairs. The candidate wheel built
successfully and passed one clean-install smoke outside the checkout. Local verification
receipts retain the commands, package digests and observed consumer source identities. The CI matrix remains
Python 3.11-3.14 on Ubuntu/Windows, with wheel smoke only on the two Python 3.11 jobs.
Configured CI is not a claim of observed remote CI success.

T09 consumer changes and exact pin upgrades are not authorized by this catalog change.
Observed mock integrations against the installed candidate wheel: colab-agents passed
68 focused tests; Gerando passed 30 and failed two fixed dev1 version expectations.
Gerando sources include uncommitted integration work (see file digests in the consumer
matrix), so its base HEAD alone does not identify the tested source. Neither consumer
source was changed. Both catalog/colab parsers accepted the valid synthetic proposals;
the unready/no-question planning divergence was directly observed. These bounded results
do not verify all request-mutation cases or authorize production upgrades;
new consumers must adopt `validate_output` before treating proposals as structurally valid.
T10 is pending a selected immutable model/configuration, inference authorization,
frozen human-reviewed criteria and a repetition policy. No model has been qualified.
T11 engineering readiness, consumer compatibility, qualification and publication must
be reported separately. No merge, tag, release or publication approval is claimed.

Next: verify the implementation PR and its CI, then scope the required adapter/pin
changes and model qualification under their own acceptance. Continue from this worktree
and its local verification receipt; no separate application chat is needed for code review.

## Artifact identity and rollback

Candidate wheel SHA-256: `127764fdad0b22c8c0f99535b07bba35e3c2941eb8b1a48c7d70d87dd21057f2`.
Reconstructed dev3 baseline wheel SHA-256: `3f04afe86ddeaf1302921bf43f08a5ec5b81e82d47da398538c77fb076b98041`.
Both are retained locally; the baseline wheel comes from the exact Git archive and is
not represented as a previously distributed binary. Engineering tests and wheel checks
are observed on Windows only. Ubuntu and the rest of the configured matrix await CI.
Consumer compatibility is partial and behavioral qualification is pending. Remote code
delivery is authorized; merge, release approval and package publication remain absent. Preserve legacy review files and verify an older consumer pin's
contract before rollback; a new review file cannot be silently interpreted by an old evaluator.
