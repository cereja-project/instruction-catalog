# Consumer setup

For the current canonical identity/lock model and coordinated update/recovery
procedure, see [versioned consumption](versioned-consumption.md). The integration
observations below retain their dated revisions and do not describe a current
consumer upgrade. The dev5 integrations are reviewed with their consumer PRs.

Build with `uv build`; the wheel contains schemas, templates and synthetic cases.
For candidate verification, install the exact wheel in a disposable environment:

```console
python -m pip install /absolute/path/to/instruction_catalog-0.1.0.dev4-py3-none-any.whl
```

Both observed consumers require Python 3.11+. Their existing `instructions` extras
retain older exact pins. Combining those unchanged extras with dev4 is a dependency
conflict, not an upgrade procedure. Consumer changes and pin upgrades require their
own verified delivery. colab-agents has a development-only uv source mapping;
production/evaluation evidence should identify an immutable installed wheel.

## Input

```json
{"content": "Delivery may take 12 days.", "parameters": {"target_language": "Portuguese"}}
```

For `summarize_text`, `parameters` may be empty or contain declared `source` and
`completeness` values. The content is supplied by the application, never fetched by
the instruction. Do not put credentials in an execution profile or input file.

## Execution profile

```json
{
  "model_id": "your-selected-model-id",
  "model_revision": "your-recorded-model-revision-or-digest",
  "tokenizer_id": "your-recorded-tokenizer-identity",
  "server_build": "your-recorded-llama-build",
  "chat_template": "your-recorded-template-identity",
  "context_tokens": 4096,
  "max_output_tokens": 512,
  "safety_margin_tokens": 64,
  "sampling": {}
}
```

These numbers illustrate the format, not calibrated task recommendations. Replace
identity labels with the configuration actually selected. Exact token measurement is
performed by that live llama.cpp server, using
`POST /v1/chat/completions/input_tokens` with the full generation body. The adapters
also require effective context from `/props`. Unsupported servers are blocked; they
are not upgraded or reconfigured automatically.

The operator must record the actual model revision and tokenizer. Operator labels
alone are not independently verified provenance. The colab adapter records exposed
server/template metadata and rejects detectable mismatches. Gerando binds execution
to its loaded model/settings snapshot and retains its own resource limits.

## Gerando

Load the selected model through the existing authorized Gerando lifecycle first.
Use the current service session token through `GERANDO_SESSION_TOKEN` and an explicit
service URL. The execution profile's model ID is the selected Gerando model key;
supplied sampling must match the active settings and output cannot exceed their cap.

```console
gerando instruction translate_text --input input.json --execution-profile execution.json --service-url http://127.0.0.1:8123
```

The service admits and serializes one textual operation with its existing resource
coordinator. The result is held temporarily in memory, without conversation history.
Cancellation signals the active operation and preserves resident models. If a blocking
HTTP request is already in flight, the service remains busy until it returns or times
out. See the Gerando `INSTRUCTIONS.md` for its complete service contract.

## colab-agents

```console
colab-agents instruction translate_text --input input.json --execution-profile execution.json --server-url http://127.0.0.1:8088
```

The pilot requires an explicitly chosen loopback endpoint. It calls `LlamaClient`
directly, without the agent graph, shell, tools, history, or checkpoints. Proxy environment
variables and redirects are disabled for this path. It does not launch a browser or
download a model. See colab-agents `docs/instructions.md` for sampling and credentials.

Both adapters return `complete` only for a normal stop. A length limit or unknown finish
state remains `incomplete`; a structured tool request is rejected. Metrics absent from
the backend stay absent. Consumer/server logs and their protection remain separate.

## Observed integration contracts (2026-10-09)

Sources were read at the following committed baseline or observed working-copy state. These are source observations and
bounded mock-test targets, not qualification of any real model or live server.

| Consumer | Revision | Source symbols | Observed catalog pin and exposed scope |
| --- | --- | --- | --- |
| Gerando | Base HEAD `fb5e229571638eed75b47e97f84520492895f4c0`; locally modified integration | `media_assistant/instructions.py`: `prepare_instruction`, `execute_instruction`; `media_assistant/runtime.py`: `measure_instruction`, `complete_instruction` | `0.1.0.dev1`; generic text adapter, translation/summary pilot; no planning/task-proposal parser or approval lifecycle. |
| colab-agents | `36c82cb915a31660212cbe1178b7acc02bc89ea5` | `packages/lab_core/inference/instructions.py`: `execute_instruction`; `packages/lab_core/task_authoring/planning.py`: `PLAN_SCHEMA`, `validate_plan`, `continue_planning`, `approve_plan`; `packages/lab_core/task_authoring/schema.py`: `TASK_DRAFT_SCHEMA`; `lifecycle.py`: `validate_draft`, `prepare_task` | `0.1.0.dev3`; text operations and guided planning/task preparation, with consumer-owned conversation, review, freeze and isolated verification. |

Gerando's observed runtime and pin are modified, and its adapter/test file are untracked.
That HEAD does not identify the integration source. These exact working-copy digests
identify the bounded test inputs; the local verification receipt retains the other files:

| Gerando source | SHA-256 |
| --- | --- |
| `media_assistant/instructions.py` | `506588610170dd16e29307d8cdf71ef599890e557f3fd49c32b6777942b0b523` |
| `media_assistant/runtime.py` | `7455e2729c8cda5fcd3c7e7e287669ad329ed7ee0bf84c960ec35a4026fbab10` |
| `tests/test_instructions.py` | `daf2859bd0403a84a4edee7f674273f7358815b8f2ff6edc90145b2d479ddc06` |
| `pyproject.toml` | `355b307f904c0f1ed551402faed1a98345781b80223770f396087c2ba8f484cb` |

Planning output alternatives are strings (zero to four per question), not label/value
objects. The six output fields, question limits and text lengths are copied from
`PLAN_SCHEMA`. Task output fields/types come from `TASK_DRAFT_SCHEMA`; criterion
coverage, integer budgets and portable file maps come from `validate_draft`.
Catalog validators do not approve or execute the proposed verifier/reference/control code.

The planning input is a string containing serialized consumer data. Actual envelopes
from `continue_planning` contain `original_request` and `conversation`. User turn
`content` is a string; assistant turn `content` is the validated proposal object.
Repair adds `validation_feedback` with the exact rejected output string, `issues`
(schema-error records with `path`, `rule`, `constraint`, or fallback diagnostic strings)
and a repair instruction. This material is data, not approval. An observed example:

```json
{
  "original_request": "Build a game with keyboard and touch.",
  "conversation": [
    {"role": "assistant", "content": {"understanding": "A collection game", "questions": [], "proposed_brief": "Build the requested collection game", "assumptions": [], "tradeoffs": [], "ready_for_review": true}},
    {"role": "user", "content": "Correction: progress lasts only for this session."}
  ],
  "validation_feedback": {
    "proposal": "{\"questions\":[1,2,3,4]}",
    "issues": [{"path": ["questions"], "rule": "maxItems", "constraint": 3}],
    "instruction": "Repair the rejected structure; preserve user decisions."
  }
}
```

This is a synthetic shape example, not live model evidence. The package intentionally
does not require this envelope inside generic `content`; consumers validate it.
`prepare_from_plan` supplies a different envelope (`original_request`, `reviewed_design`,
`planning_revision`, `approval_scope`), with design-only approval and separate code review.

## Candidate compatibility and required adaptation

| Contract | Candidate dev4 | Observed consumer handling | Disposition |
| --- | --- | --- | --- |
| Public snapshot JSON, constructors and dataclass replacement | Independent JSON copies | Both serialize dictionaries; colab replaces execution sampling | Verify against exact wheel; no mapping proxies or public type migration. |
| Planning fields/questions | Observed six-field schema, unique IDs, three questions/four string alternatives | colab `PLAN_SCHEMA` and `validate_plan`; absent in Gerando | Existing valid colab proposals retain shape; Gerando guided lifecycle unsupported. |
| `ready_for_review=false`, empty questions | Valid with a nonblank brief; never implicit approval/readiness | colab rejects because it requires a question or readiness | Explicit adaptation required before claiming full compatibility; do not silently widen the consumer or change readiness. |
| Invalid JSON, references, coverage, paths, budgets | `validate_output` returns `invalid_output`; never repairs or executes | colab has separate parsers; Gerando normalizes transport only | Adapt supported consumers to call the catalog validator before accepting a proposal; retain lifecycle-specific authority checks. |
| Review/report v2 | Digest-bound per case; partial assessments remain pending | Offline evaluation clients must migrate explicitly | Preserve old files; create new reviews from the exact report/evidence, without synthesizing positive assessments. |
| Pins and candidate acceptance | `0.1.0.dev4` engineering candidate | Gerando dev1; colab dev3 | No production pin changed. Version-specific consumer tests may need their expected-version fixture changed in a separate delivery. |

Gerando retains a measured request body and runtime identity; completion reuses that
body and checks the process/port/model-load key. The observed colab path measures a
payload, then asks `generate` to reconstruct it from the same messages/profile/schema.
Source inspection alone does not prove immunity to mutation after measurement. Preserve
that gap until request/configuration identity checks and failure tests are verified.
`check_budget` checks compatible declared labels and arithmetic, not a request digest
or independently established model identity.

Remaining consumer tests must cover exact/over-budget admission, changed body/config/model,
measurement mismatch, outage, truncation, unexpected tools, invalid JSON, corrected
conversation and approval tied to the actual proposal revision. Mock servers establish
integration behavior only. No adapter, production pin or live model is changed here.

## Candidate test receipt

Against the exact dev4 wheel in a disposable Windows/Python 3.11 environment,
colab-agents `tests/test_instructions.py`, `tests/test_task_planning.py` and
`tests/test_task_authoring.py` passed 68 tests. Gerando `tests/test_instructions.py`
passed 30 tests and failed two assertions requiring the old dev1 version. Execution
preceded those assertions, but checks later in those two tests were not reached;
this is a partial result, not complete Gerando acceptance. No consumer source or pin
was edited. Captured source digests were rechecked after execution and remained equal.
Test dependencies included httpx 0.28.1, FastAPI 0.143.0, Pydantic 2.14.0 and PyYAML 6.0.3.

The valid planning/task fixtures were accepted by both the catalog and observed colab
parsers; an unready/no-question brief was accepted by the catalog and rejected by colab,
confirming the documented adaptation need. Invalid output fixtures and failure tests
remain executable in the catalog suite. These synthetic/mock checks establish no real
model efficacy, production pin compatibility or complete request-mutation coverage.
