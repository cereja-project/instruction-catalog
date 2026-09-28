# Consumer setup

Build the catalog with `uv build`. The wheel contains the schemas, canonical templates,
and reference cases. Install it into the environment running each consumer, together
with that consumer's `instructions` extra:

```console
uv pip install /absolute/path/to/instruction_catalog-0.1.0.dev1-py3-none-any.whl "/absolute/path/to/consumer[instructions]"
```

Replace both paths explicitly. No public package upload is required. The Gerando
consumer needs Python 3.11+; colab-agents keeps Python 3.13+.
colab-agents also declares a development-only uv source at `../../instruction-catalog`,
matching a sibling catalog checkout two directories above its project root. Its wheel
metadata retains the exact version dependency. Adjust the local source only if your
checkout layout differs; production consumers should install an immutable wheel.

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
