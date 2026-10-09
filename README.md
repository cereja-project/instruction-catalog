# Instruction Catalog

Reusable, versioned text instructions and a deterministic authoring kit for Python 3.11+.
The current development version is `0.1.0.dev2`. Its translation, summary and task preparation instructions
are **drafts**, with synthetic reference cases awaiting human review and model evaluation.

The package receives text already authorized by the caller. It does not fetch websites,
call models, run tools, read project documents, discover credentials, or retain conversations.
The authoring CLI reads only explicitly supplied files and the selected catalog.

## Install and inspect

```console
uv sync --locked
uv run --locked instruction-catalog validate
uv run --locked instruction-catalog list
uv run --locked instruction-catalog describe translate_text
uv run --locked pytest -q
uv build
```

Install the resulting wheel in each consumer's environment. Gerando and colab-agents
pin a tested catalog version through their `instructions` extra. Task preparation
requires `instruction-catalog==0.1.0.dev2`; existing dev1 consumers retain their
translation and summary behavior until explicitly upgraded.
The package is not published to PyPI. Python 3.10 is unsupported.

## Prepare a task

```python
from instruction_catalog import prepare

task = prepare("translate_text", "O prazo pode mudar.", {"target_language": "English"})
assert task.profile == "medium"
# The consumer combines its own policies with task.instruction in the system message.
# Serialize task.input_data as user data, without rendering it as a template.
```

Both pilot instructions support `medium` only. Unsupported profiles are errors.
Catalog version, depth profile, and model execution profile are separate concepts.

## Author and preview

An input JSON file has exactly `content` and `parameters` fields:

```json
{"content": "Delivery may take 12 days.", "parameters": {"target_language": "Portuguese"}}
```

```console
instruction-catalog preview translate_text --input input.json
instruction-catalog new explain_text --catalog my-catalog
instruction-catalog validate --catalog my-catalog
instruction-catalog impact blocks/fidelity.md.j2
```

The creator never overwrites existing files. Replace all TODOs in generated drafts.
Structural validation is not semantic approval. Each manifest declares its complete
template dependency graph, strict input schema, profiles, output contract, and cases.
Jinja uses `SandboxedEnvironment` and `StrictUndefined`, static catalog references,
one inheritance level, and no application objects. User content is never template source.
Template restrictions are not a prompt-injection or process-isolation guarantee.

## Execution and limits

The caller owns model selection, permission checks, credentials, transport, mandatory
policies, and actual token counting. `check_budget` admits only compatible exact counts:

```text
complete request tokens + actual output token limit + safety margin <= effective context
```

An `ExecutionProfile` requires `model_id`, `model_revision`, `tokenizer_id`, `server_build`,
`chat_template`, `context_tokens`, and `max_output_tokens`. Optional fields are
`safety_margin_tokens` (default 64) and `sampling` (default empty object).
Identity labels are supplied by the operator; consumers must establish actual runtime
compatibility. The catalog cannot verify a remote model's identity or tokenizer.

The two consumer adapters require llama.cpp's exact
`POST /v1/chat/completions/input_tokens` capability and effective context metadata.
They count the same request body sent to generation. Older or incompatible builds
are blocked before generation. No automatic truncation, splitting, retries, cloud
fallback, model download, or model switch is performed by this pilot.

`make_result` rejects structured tool calls and labels empty or non-`stop` completion as
`incomplete`. Missing usage is `null`, never an invented zero. A completed response
is not a semantic quality certificate. Arbitrary text may contain sensitive data;
this package does not scrub secrets or configure consumer/server logging.

See [evaluation](docs/evaluation.md), [authoring](docs/authoring.md), and
[consumer setup](docs/consumers.md) for the qualification and integration boundaries.
