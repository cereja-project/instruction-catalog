"""Validate and prepare catalog-owned templates without executing user content."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from importlib.resources import files
import json
from pathlib import Path, PurePosixPath
import re

from jinja2 import DictLoader, StrictUndefined, meta, nodes, TemplateError
from jinja2.sandbox import SandboxedEnvironment
from jsonschema import Draft202012Validator, SchemaError
from referencing.exceptions import Unresolvable

from .contracts import PreparedTask, json_data
from .errors import CatalogError
from .sources import make_reference


def loads(text: str):
    """Strict JSON: no duplicate keys, NaN, or Infinity."""
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise CatalogError("invalid_json", "JSON contains a duplicate field.")
            result[key] = value
        return result

    def invalid_constant(_value):
        raise CatalogError("invalid_json", "JSON contains a nonfinite number.")

    try:
        return json_data(json.loads(text, object_pairs_hook=pairs, parse_constant=invalid_constant))
    except (ValueError, RecursionError) as exc:
        if isinstance(exc, CatalogError):
            if exc.code == "invalid_input":
                raise CatalogError("invalid_json", "JSON contains invalid or nonfinite data.") from None
            raise
        raise CatalogError("invalid_json", "Invalid JSON document.") from None


def _safe_name(name: str) -> bool:
    if type(name) is not str or not name or "\\" in name or ":" in name:
        return False
    path = PurePosixPath(name)
    return not path.is_absolute() and all(part not in ("", ".", "..") for part in name.split("/"))


def _read_tree(root) -> dict[str, str]:
    result = {}

    def walk(directory, prefix=""):
        for child in sorted(directory.iterdir(), key=lambda item: item.name):
            name = prefix + child.name
            if isinstance(child, Path) and child.is_symlink():
                raise CatalogError("invalid_catalog", "Symlinks are not supported in catalog data.")
            if child.is_dir():
                walk(child, name + "/")
            elif child.is_file() and (name.endswith(".json") or name.endswith(".md.j2")):
                result[name] = child.read_text(encoding="utf-8")
    try:
        walk(root)
    except OSError:
        raise CatalogError("catalog_unavailable", "Catalog data cannot be read.") from None
    return result


def _validate_json(schema: dict, instance, code: str, description: str) -> None:
    try:
        error = next(Draft202012Validator(schema).iter_errors(instance), None)
    except (Unresolvable, RecursionError):
        raise CatalogError(code, f"{description} contains an unresolved or recursive schema reference.") from None
    if error:
        # Do not leak user content, secrets, or unknown property names in errors.
        location = "/".join(str(item) for item in error.absolute_schema_path)
        raise CatalogError(code, f"{description} violates schema rule {location}.")


def _local_schema(schema, *, document_only: bool = False) -> None:
    if isinstance(schema, dict):
        for key, value in schema.items():
            if document_only and key == "$id":
                raise CatalogError("invalid_catalog", "Embedded output schemas cannot relocate document references.")
            if key in ("$ref", "$dynamicRef") and (not isinstance(value, str) or not value.startswith("#")):
                raise CatalogError("invalid_catalog", "Schemas may reference only the current document.")
            _local_schema(value, document_only=document_only)
    elif isinstance(schema, list):
        for item in schema:
            _local_schema(item, document_only=document_only)


class Catalog:
    """A validated snapshot. The default reads only installed package resources."""

    def __init__(self, resources: dict[str, str] | None = None):
        self._resources = dict(resources) if resources is not None else _read_tree(files("instruction_catalog").joinpath("data"))
        if any(not _safe_name(name) for name in self._resources):
            raise CatalogError("invalid_catalog", "Catalog resource path is outside its root.")
        header = self._json("catalog.json")
        if (type(header) is not dict or set(header) != {"schema_version", "version"}
                or type(header["schema_version"]) is not int or header["schema_version"] != 1
                or not isinstance(header["version"], str)
                or not re.fullmatch(r"\d+\.\d+\.\d+(?:(?:\.dev|a|b|rc)\d+)?", header["version"])):
            raise CatalogError("invalid_catalog", "Catalog metadata has an unsupported schema or version.")
        self.version = header["version"]
        self._templates = {name: content for name, content in self._resources.items() if name.endswith(".md.j2")}
        self._environment = SandboxedEnvironment(loader=DictLoader(self._templates), undefined=StrictUndefined,
                                                autoescape=False, keep_trailing_newline=True)
        self._environment.globals.clear()
        self._edges: dict[str, set[str]] = {}
        self._extends: dict[str, str] = {}
        self._parse_templates()
        manifest_schema = loads(files("instruction_catalog").joinpath("schema.json").read_text(encoding="utf-8"))
        self._case_schema = loads(files("instruction_catalog").joinpath("cases.schema.json").read_text(encoding="utf-8"))
        self._manifests: dict[str, dict] = {}
        for name in sorted(self._resources):
            if not name.startswith("manifests/") or not name.endswith(".json"):
                continue
            manifest = self._json(name)
            _validate_json(manifest_schema, manifest, "invalid_catalog", "Instruction manifest")
            identifier = manifest["id"]
            if identifier in self._manifests:
                raise CatalogError("duplicate_instruction", "Instruction identifiers must be unique.")
            if name != f"manifests/{identifier}.json":
                raise CatalogError("invalid_catalog", "Manifest filename must match its instruction identifier.")
            self._validate_manifest(manifest)
            self._manifests[identifier] = manifest
        if not self._manifests:
            raise CatalogError("invalid_catalog", "Catalog must contain at least one instruction.")

    @classmethod
    def from_path(cls, path: str | Path) -> Catalog:
        return cls(_read_tree(Path(path)))

    def _json(self, name: str):
        if not _safe_name(name) or name not in self._resources:
            raise CatalogError("missing_resource", "A required catalog resource is missing.")
        return loads(self._resources[name])

    def _parse_templates(self) -> None:
        for name, source in self._templates.items():
            try:
                tree = self._environment.parse(source)
                if meta.find_undeclared_variables(tree) - {"profile"}:
                    raise CatalogError("invalid_template", "Templates may access only the declared depth profile.")
                dependencies = set()
                parents = list(tree.find_all(nodes.Extends))
                if len(parents) > 1:
                    raise CatalogError("invalid_template", "Multiple template parents are not supported.")
                for reference in tree.find_all((nodes.Include, nodes.Extends, nodes.Import, nodes.FromImport)):
                    if isinstance(reference, (nodes.Import, nodes.FromImport)):
                        raise CatalogError("invalid_template", "Use explicit includes instead of template imports.")
                    if not isinstance(reference.template, nodes.Const) or not _safe_name(reference.template.value):
                        raise CatalogError("invalid_template", "Template dependencies must be static catalog paths.")
                    dependency = reference.template.value
                    if dependency not in self._templates:
                        raise CatalogError("missing_template", "Template dependency is missing.")
                    if isinstance(reference, nodes.Include) and reference.ignore_missing:
                        raise CatalogError("invalid_template", "Optional template dependencies are not supported.")
                    dependencies.add(dependency)
                self._edges[name] = dependencies
                if parents:
                    self._extends[name] = parents[0].template.value
            except TemplateError:
                raise CatalogError("invalid_template", "Template syntax is invalid.") from None
        for name in self._templates:
            self._closure(name)
            if name in self._extends and self._extends[name] in self._extends:
                raise CatalogError("invalid_template", "Only one level of template inheritance is supported.")

    def _closure(self, name: str, visiting: frozenset = frozenset()) -> set[str]:
        if name not in self._edges:
            raise CatalogError("missing_template", "Instruction template is missing.")
        if name in visiting:
            raise CatalogError("template_cycle", "Template dependencies contain a cycle.")
        result = set()
        for dependency in self._edges[name]:
            result.add(dependency)
            result.update(self._closure(dependency, visiting | {name}))
        return result

    def _validate_manifest(self, manifest: dict) -> None:
        if manifest["default_profile"] not in manifest["profiles"]:
            raise CatalogError("invalid_catalog", "Default profile is not declared.")
        dependencies = set()
        for profile, settings in manifest["profiles"].items():
            dependencies.update(self._closure(settings["template"]))
            self._render(settings["template"], profile)
        if dependencies != set(manifest["dependencies"]):
            raise CatalogError("invalid_catalog", "Declared dependencies must match the complete template dependency graph.")
        schema = manifest["input_schema"]
        _local_schema(schema)
        try:
            Draft202012Validator.check_schema(schema)
        except SchemaError:
            raise CatalogError("invalid_catalog", "Instruction input schema is invalid.") from None
        if (schema.get("type") != "object" or schema.get("additionalProperties") is not False
                or set(schema.get("properties", {})) != {"content", "parameters"}
                or set(schema.get("required", [])) != {"content", "parameters"}
                or not isinstance(schema["properties"]["content"], dict)
                or not isinstance(schema["properties"]["parameters"], dict)
                or schema["properties"]["content"].get("type") != "string"
                or schema["properties"]["parameters"].get("type") != "object"
                or schema["properties"]["parameters"].get("additionalProperties") is not False):
            raise CatalogError("invalid_catalog", "Input contract requires content and strict parameters objects.")
        output_schema = manifest["output_contract"].get("json_schema")
        if output_schema is not None:
            _local_schema(output_schema, document_only=True)
            try:
                Draft202012Validator.check_schema(output_schema)
            except SchemaError:
                raise CatalogError("invalid_catalog", "Instruction output schema is invalid.") from None
            if output_schema.get("type") != "object":
                raise CatalogError("invalid_catalog", "Structured outputs require an object schema.")
        suite = self._json(manifest["cases"])
        _validate_json(self._case_schema, suite, "invalid_cases", "Reference cases")
        if suite["instruction_id"] != manifest["id"]:
            raise CatalogError("invalid_cases", "Reference cases identify a different instruction.")
        identifiers = set()
        for case in suite["cases"]:
            if case["id"] in identifiers or case["profile"] not in manifest["profiles"]:
                raise CatalogError("invalid_cases", "Case identifiers must be unique and use supported profiles.")
            identifiers.add(case["id"])
            rubric_ids = [item["id"] for item in suite.get("shared_rubric", []) + case["rubric"]]
            if len(set(rubric_ids)) != len(rubric_ids):
                raise CatalogError("invalid_cases", "Shared and case rubric identifiers must be unique within each effective case.")
            _validate_json(schema, case["input"], "invalid_cases", "Case input")

    def _render(self, name: str, profile: str) -> str:
        try:
            rendered = self._environment.get_template(name).render(profile=profile).strip()
        except TemplateError:
            raise CatalogError("invalid_template", "Template cannot be rendered with the declared context.") from None
        if not rendered:
            raise CatalogError("invalid_template", "Instruction template must not be empty.")
        return rendered

    def list_instructions(self) -> list[dict]:
        return [{"id": item["id"], "title": item["title"], "description": item["description"],
                 "profiles": list(item["profiles"]), "status": item["status"]}
                for item in self._manifests.values()]

    def describe(self, instruction_id: str) -> dict:
        if type(instruction_id) is not str or instruction_id not in self._manifests:
            raise CatalogError("unknown_instruction", "Instruction is not present in this catalog version.")
        return deepcopy(self._manifests[instruction_id])

    def reference(self, instruction_id: str) -> dict:
        """Identity of the effective instruction, distinct from the package release."""
        manifest = self.describe(instruction_id)
        if "instruction_version" not in manifest:
            raise CatalogError("unversioned_instruction", "This authoring draft has no declared canonical identity.")
        paths = {f"manifests/{instruction_id}.json", manifest["cases"], *manifest["dependencies"]}
        paths.update(value["template"] for value in manifest["profiles"].values())
        contract = {key: manifest[key] for key in ("input_schema", "output_contract", "default_profile")}
        contract["profiles"] = sorted(manifest["profiles"])
        contract["interaction"] = manifest.get("interaction", "single_turn")
        return make_reference(identifier=instruction_id, version=manifest["instruction_version"],
                              kind=manifest["kind"], origin=manifest["origin"],
                              contract_version=manifest["contract_version"], contract=contract,
                              resources={path: self._resources[path] for path in sorted(paths)})

    def references(self, ids: list[str] | None = None) -> list[dict]:
        return [self.reference(key) for key in (sorted(self._manifests) if ids is None else ids)]

    def prepare(self, instruction_id: str, content: str, parameters: dict | None = None,
                profile: str | None = None) -> PreparedTask:
        manifest = self.describe(instruction_id)
        if profile is None:
            profile = manifest["default_profile"]
        if type(profile) is not str or profile not in manifest["profiles"]:
            raise CatalogError("unsupported_profile", "Requested depth profile is not supported by this instruction.")
        data = json_data({"content": content, "parameters": {} if parameters is None else parameters})
        _validate_json(manifest["input_schema"], data, "invalid_input", "Instruction input")
        if not content.strip():
            raise CatalogError("invalid_input", "Content must include non-whitespace text.")
        name = manifest["profiles"][profile]["template"]
        templates = sorted({name} | self._closure(name))
        provenance = {"templates": {item: sha256(self._templates[item].encode()).hexdigest() for item in templates},
                      "manifest_sha256": sha256(self._resources[f"manifests/{instruction_id}.json"].encode()).hexdigest(),
                      "cases_sha256": sha256(self._resources[manifest["cases"]].encode()).hexdigest()}
        rendered = self._render(name, profile)
        provenance["rendered_sha256"] = sha256(rendered.encode("utf-8")).hexdigest()
        if "instruction_version" in manifest:
            provenance["identity"] = self.reference(instruction_id)
        return PreparedTask(instruction_id, self.version, profile, rendered,
                            data, deepcopy(manifest["output_contract"]), provenance)

    def impact(self, changed: list[str]) -> list[str]:
        if any(not _safe_name(name) for name in changed):
            raise CatalogError("invalid_path", "Changed resources must use relative catalog paths.")
        affected = []
        for identifier, manifest in self._manifests.items():
            resources = {"catalog.json", f"manifests/{identifier}.json", manifest["cases"], *manifest["dependencies"]}
            resources.update(profile["template"] for profile in manifest["profiles"].values())
            if resources.intersection(changed):
                affected.append(identifier)
        return affected

    def cases(self, instruction_id: str) -> dict:
        return deepcopy(self._json(self.describe(instruction_id)["cases"]))


def list_instructions() -> list[dict]:
    return Catalog().list_instructions()


def describe(instruction_id: str) -> dict:
    return Catalog().describe(instruction_id)


def prepare(instruction_id: str, content: str, parameters: dict | None = None,
            profile: str | None = None) -> PreparedTask:
    return Catalog().prepare(instruction_id, content, parameters, profile)
