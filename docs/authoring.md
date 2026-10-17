# Authoring contract

The canonical source is this repository. Package version, catalog metadata, templates,
schemas, blocks, and reference cases ship together. Consumers pin the complete version.
Do not distribute mutable shared directories as an implicit production dependency.

The [source and consumption model](versioned-consumption.md) additionally versions
each canonical instruction and its declared contract. Template instructions use
`instruction_version`, `kind`, `origin` and `contract_version` together; legacy
local drafts can omit all four until an owner declares a canonical identity.

## Files

```text
src/instruction_catalog/data/
  catalog.json
  manifests/<instruction_id>.json
  templates/<instruction_id>.md.j2
  templates/base.md.j2
  blocks/*.md.j2
  cases/<instruction_id>.json
```

Run `instruction-catalog new ID --catalog DIRECTORY` to create a deterministic draft.
For an existing checkout, select `src/instruction_catalog/data` explicitly. The command
reuses existing common files and refuses to replace an instruction. `base` is reserved;
planned destination collisions are rejected before creating directories. This is not a
filesystem transaction or a guarantee against concurrent filesystem changes. Its TODOs are
intentional: a scaffold cannot supply a reviewed behavioral contract.

The manifest must declare a strict JSON input schema with `content` and `parameters`.
Reject unknown fields. Define observable output requirements and insufficient-information
behavior. Declare each supported depth profile and a supported `default_profile`.
Omitted/`None` API profiles and omitted CLI `--profile` use that default; an explicit
unsupported profile is an error. Bundled defaults remain `medium`.
The `dependencies` list is the complete transitive graph below the profile root templates.
The validator checks it against actual includes and the single inheritance level.

Only `profile` is exposed to templates. All other caller values stay in the prepared
task's `input_data`, serialized by the consumer. Never render user content twice or use
it for include paths. Includes are static and required. Imports, cycles, missing
references, external JSON Schema references, and undeclared template variables fail.

## Review cycle

1. Write the task and synthetic cases with explicit observable rubrics.
2. Run `validate` and inspect `preview` with representative authorized inputs.
3. Run `impact` for changed common files and re-evaluate every affected instruction.
4. Review and freeze the cases before comparing model configurations.
5. Capture actual output, request settings, tokenizer/server identity, and budget.
6. Review semantic criteria, inspect integration evidence, and obtain maintainer approval.
7. Change the complete package version and explicitly update each consumer's pin.

Manifest state is `draft` or `candidate`. Model qualification is recorded separately
for specific execution profiles, never as a universal `approved` flag on an instruction.
Structural validation can succeed with a draft or TODOs; it reports that no model
qualification occurred. AI-authored instructions, tests, and scores do not approve themselves.

Source data must be synthetic or separately authorized. Do not add private content,
tokens, browser session data, machine-specific paths, or raw production traces to this
repository. Runtime permissions and secrecy controls belong to each consumer.

## Version changes and rollback

Before packaging a change, update `project.version`, `instruction_catalog.__version__`,
and `data/catalog.json` together, regenerate `uv.lock`, and run tests and the wheel smoke
check. Keep a brief entry in `CHANGELOG.md`. A shared-block change affects every
dependent instruction even when its individual manifest is unchanged.
Increase the individual version of every affected canonical instruction, generate
a candidate consumer lock against its previous lock, and verify each consumer's
declared set. Keep instruction identity separate from the package release number.

Install a previously validated wheel and restore the consumer's exact version pin to
roll back. Re-run integration checks for its contract. Creating a remote repository,
publishing a wheel, tagging, or merging is a separate maintainer action.

## Structured textual output

`output_contract.format` remains `text`. An optional `json_schema` embeds an object
schema using Draft 2020-12 and document-local references. `$id` relocation and external
references are rejected. An optional `validator` requires that schema and accepts only
`guided_task_v1` or `task_proposal_v1`. These identifiers select pure built-in invariants,
never imports or callbacks. Custom contracts without an identifier use only their schema.

Use `validate_output(prepared_task, text=raw_response)`. Plain-text contracts return
`None`; structured contracts return independently owned JSON. Invalid output raises
`CatalogError` with `invalid_output` and no source content. Markdown fences, extra text,
duplicate keys, nonfinite values and numeric overflow are rejected, without repair.
`make_result` still describes transport completion, not structural validity or approval.

Planning uses string alternatives, unique question IDs, zero to three questions and
zero to four alternatives each. A ready proposal needs no questions and a nonblank brief.
An unready brief with no questions is permitted by the catalog (see consumer compatibility).
Task proposals require covered requirement/criterion IDs, automated and manual methods,
positive integer budgets and portable noncolliding file maps. Candidate code and controls
remain data; structural validity does not demonstrate their behavioral correctness.

`content` remains a generic nonempty string. Its optional planning/history envelope is
owned by the consumer, as documented in [consumers](consumers.md). No mandatory internal
JSON input migration is introduced. JSON fields of public snapshots return independent
copies; constructor names, equality, `dataclasses.replace` and `to_dict()` remain usable.
Private Python attribute manipulation is outside this public integrity guarantee.
