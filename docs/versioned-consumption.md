# Canonical sources and consumer locks

Instruction Catalog owns the identity schemas, deterministic rendering and lock
tooling. Each instruction's owner retains its canonical files. A plugin does not
need a catalog runtime to activate a skill, and the catalog does not execute a
procedure, adopt agent policy, fetch a repository or update an installation.

The reusable kinds are `content_transform`, `work_procedure` and `agent_guidance`.
They describe the instruction's role. Existing `category`, interaction, depth
profiles, package release and model execution profiles retain their separate meanings.
The eight bundled instructions produce text/proposals and are content transformations.
The application's conversation and approval procedures remain application-owned.

## Identity and ownership

A reference contains `id`, instruction `version`, `kind`, canonical
`origin.repository`/`origin.path`, `contract_version`, `contract_sha256`,
`content_sha256` and per-resource hashes. Instruction versions are independent of
the package version. All eight bundled instructions begin at `0.1.0` and remain
drafts; adding identity does not qualify their behavior.

Resource hashing v1 reads UTF-8 text, normalizes CRLF and CR to LF, and otherwise
preserves content, including whitespace and Unicode composition. Aggregate and
contract digests use finite JSON, sorted keys, compact separators and ASCII UTF-8
serialization. References cover declared templates, dependencies, manifests and
cases. Prepared tasks additionally bind the rendered instruction and selected
profile; execution results preserve that provenance.

Hashes prove correspondence to the expected declaration. They do not authenticate
a repository, independently inspect a Git server or certify semantic compatibility.
Keep the consumer's immutable Git dependency pin or the plugin's existing
`SOURCE.json` commit receipt with the lock. A changed file with an unchanged
instruction version is rejected when preparing an update against a previous lock.

## Owner-maintained file instructions

An owner declares `instructions.json` in its repository, for example:

```json
{
  "schema_version": 1,
  "source": {"repository": "https://github.com/example/workflows"},
  "instructions": [{
    "id": "example.review",
    "version": "1.0.0",
    "kind": "work_procedure",
    "entrypoint": "skills/review/SKILL.md",
    "dependencies": ["references/review-policy.md"],
    "contract_version": "1",
    "contract": {"trigger": "requested review", "writes": "requires implementation authority"}
  }]
}
```

Paths must be contained relative files. Symlinks and reparse points are rejected.
Declare all effective dependencies, including transitive guidance. The owner
verifies dependency completeness using its own file/link contracts; a universal
Markdown resolver is not part of the catalog. Source declarations support all
three kinds without forcing templates or model execution onto procedures/guidance.

```python
from instruction_catalog import InstructionSource, create_lock, verify_lock

source = InstructionSource.from_path("/explicit/owner-checkout")
refs = source.references(["example.review"])
lock = create_lock("example-consumer", refs)
verify_lock(lock, refs, consumer="example-consumer")
guidance = source.load("example.review", lock=lock)  # text and identity, no execution
```

`Catalog.reference(id)` and `Catalog.references(ids)` provide the same reference
format for bundled transformations. Existing local authoring catalogs still load
and prepare without identity metadata. Asking for their canonical reference fails
with `unversioned_instruction` until the owner declares all identity fields.

## Reviewable update

1. Select and inspect an exact owner revision or installed wheel using existing
   Git/package mechanisms. Keep the currently accepted revision and lock.
2. Generate a new candidate for the consumer's explicitly declared instruction set.
   Do not derive that declaration solely from the lock being checked.
3. Compare identities/contracts and run the affected consumer checks. Contract,
   kind or origin changes require explicit acknowledgement during candidate creation;
   this acknowledgement is not consumer acceptance or permission to execute.
4. Commit the pin, declaration, candidate lock and necessary adapter changes together.
   Adoption occurs only when the consumer selects that reviewed revision.

```console
instruction-catalog source
instruction-catalog lock --consumer example-app --instruction translate_text --output candidate.lock.json
instruction-catalog lock --consumer example-app --instruction translate_text --previous accepted.lock.json --output candidate.lock.json
instruction-catalog compare-locks accepted.lock.json candidate.lock.json
instruction-catalog verify-lock candidate.lock.json --consumer example-app --instruction translate_text
```

For owner files add `--source /explicit/owner-checkout` to `source`, `lock` or
`verify-lock`. For a custom template catalog use `--catalog /explicit/data`.
Candidate output uses exclusive creation and never overwrites an existing file.
`--allow-contract-change` and `--allow-origin-change` acknowledge the respective
changes; neither permits reassigning changed content to the same version.

Verification requires the exact declared set, consumer, origins, versions,
contracts and effective resources. New upstream instructions are not implicitly
consumed. Missing, altered or duplicated entries fail instead of falling back.
Loaded sources/catalogs are snapshots: verify and prepare/load using the same object.

## Recovery and integration boundaries

Restore the preceding consumer commit (or revert the complete upgrade commit),
including its dependency pin, declaration, adapter and lock. Reinstall the retained
exact wheel/source, then run `verify-lock` and the consumer checks before use.
Restoring a lock alone does not restore its instruction files. Recovery does not
require a remote service if the prior artifacts have been retained.

The Cerejo application consumes the eight bundled transformations and records their
actual preparation/execution identities. Cerejo Plugin owns and declares six work
procedures plus its shared agent guidance; its package includes its source
declaration and consumption lock, both covered by its existing Git/file receipt.
The plugin's catalog dependency is development/CI tooling only. Existing repository
discovery records and external user stores remain separate responsibilities.

Deterministic tests cover integrity, contract drift, candidate updates and recovery.
No real-model quality, human approval, host installation update, publication or
deployment follows from these checks.
