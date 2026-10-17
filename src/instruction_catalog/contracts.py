"""Pure data contracts. No provider, filesystem, or network dependencies."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
import math
from typing import Any, ClassVar

from .errors import CatalogError


def json_data(value: Any, depth: int = 0) -> Any:
    """Accept only JSON data, never application objects or template callables."""
    if depth > 64:
        raise CatalogError("invalid_input", "JSON data exceeds the supported nesting depth.")
    if value is None or type(value) in (str, bool, int):
        return value
    if type(value) is float and math.isfinite(value):
        return value
    if type(value) is list:
        return [json_data(item, depth + 1) for item in value]
    if type(value) is dict and all(type(key) is str for key in value):
        return {key: json_data(item, depth + 1) for key, item in value.items()}
    raise CatalogError("invalid_input", "Only finite JSON values are accepted.")


def _label(value: Any, name: str) -> None:
    if type(value) is not str or not value.strip():
        raise CatalogError("invalid_profile", f"{name} must be a nonempty string.")


def _integer(value: Any, name: str, minimum: int) -> None:
    if type(value) is not int or value < minimum:
        raise CatalogError("invalid_profile", f"{name} must be an integer >= {minimum}.")


class _JsonSnapshot:
    """Keep JSON privately; supported field reads return independent JSON copies.

    Public dataclass fields retain their constructor, equality, asdict and
    replace contracts. Private Python attributes are not a security boundary.
    """
    _json_fields: ClassVar[tuple[str, ...]] = ()

    def _snapshot(self) -> None:
        for name in self._json_fields:
            object.__setattr__(self, "_" + name, json_data(getattr(self, name)))
            object.__delattr__(self, name)

    def __getattr__(self, name: str):
        if name in self._json_fields:
            return deepcopy(object.__getattribute__(self, "_" + name))
        raise AttributeError(name)


@dataclass(frozen=True)
class PreparedTask(_JsonSnapshot):
    instruction_id: str
    catalog_version: str
    profile: str
    instruction: str
    input_data: dict
    output_contract: dict
    provenance: dict
    _json_fields: ClassVar = ("input_data", "output_contract", "provenance")

    def __post_init__(self) -> None:
        self._snapshot()

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ExecutionProfile(_JsonSnapshot):
    model_id: str
    model_revision: str
    tokenizer_id: str
    server_build: str
    chat_template: str
    context_tokens: int
    max_output_tokens: int
    safety_margin_tokens: int = 64
    sampling: dict = field(default_factory=dict)
    _json_fields: ClassVar = ("sampling",)

    def __post_init__(self) -> None:
        for name in ("model_id", "model_revision", "tokenizer_id", "server_build", "chat_template"):
            _label(getattr(self, name), name)
        for name in ("context_tokens", "max_output_tokens"):
            _integer(getattr(self, name), name, 1)
        _integer(self.safety_margin_tokens, "safety_margin_tokens", 0)
        if type(self.sampling) is not dict:
            raise CatalogError("invalid_profile", "sampling must be a JSON object.")
        self._snapshot()

    @classmethod
    def from_dict(cls, value: dict) -> ExecutionProfile:
        if type(value) is not dict:
            raise CatalogError("invalid_profile", "Execution profile must be a JSON object.")
        try:
            return cls(**value)
        except TypeError:
            raise CatalogError("invalid_profile", "Execution profile has missing or unknown fields.") from None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TokenMeasurement:
    prompt_tokens: int | None
    model_id: str
    tokenizer_id: str
    server_build: str
    chat_template: str
    exact: bool = True

    def __post_init__(self) -> None:
        if self.prompt_tokens is not None:
            _integer(self.prompt_tokens, "prompt_tokens", 0)
        if type(self.exact) is not bool:
            raise CatalogError("invalid_measurement", "exact must be a boolean.")
        for name in ("model_id", "tokenizer_id", "server_build", "chat_template"):
            _label(getattr(self, name), name)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    code: str
    message: str
    required_tokens: int | None
    available_tokens: int

    def to_dict(self) -> dict:
        return asdict(self)


def check_budget(measurement: TokenMeasurement, execution_profile: ExecutionProfile) -> BudgetDecision:
    """Admit only compatible exact measurements of the consumer's final request."""
    context = execution_profile.context_tokens
    if not measurement.exact or measurement.prompt_tokens is None:
        return BudgetDecision(False, "measurement_unavailable", "Compatible exact token measurement is required.", None, context)
    if any(getattr(measurement, name) != getattr(execution_profile, name)
           for name in ("model_id", "tokenizer_id", "server_build", "chat_template")):
        return BudgetDecision(False, "measurement_mismatch", "Measurement identity differs from the execution profile.", None, context)
    required = measurement.prompt_tokens + execution_profile.max_output_tokens + execution_profile.safety_margin_tokens
    allowed = required <= context
    return BudgetDecision(allowed, "ok" if allowed else "budget_exceeded",
                          "Request fits the effective context." if allowed else "Request and output reservation exceed the effective context.",
                          required, context)


@dataclass(frozen=True)
class ExecutionResult(_JsonSnapshot):
    instruction_id: str
    catalog_version: str
    profile: str
    model_id: str
    text: str
    status: str
    finish_reason: str | None
    usage: dict | None
    execution_profile: dict
    provenance: dict = field(default_factory=dict)
    _json_fields: ClassVar = ("usage", "execution_profile", "provenance")

    def __post_init__(self) -> None:
        self._snapshot()

    def to_dict(self) -> dict:
        return asdict(self)


def make_result(task: PreparedTask, execution_profile: ExecutionProfile, *, text: str,
                finish_reason: str | None, usage: dict | None = None,
                tool_calls: Any = None) -> ExecutionResult:
    if tool_calls or finish_reason in ("tool_calls", "function_call"):
        raise CatalogError("unexpected_tool_call", "Text instructions cannot request or execute tools.")
    if type(text) is not str or (finish_reason is not None and type(finish_reason) is not str):
        raise CatalogError("invalid_response", "Inference response has invalid text or completion metadata.")
    if usage is not None and type(usage) is not dict:
        raise CatalogError("invalid_response", "Usage must be an object when reported.")
    return ExecutionResult(task.instruction_id, task.catalog_version, task.profile,
                           execution_profile.model_id, text,
                           "complete" if finish_reason == "stop" and text.strip() else "incomplete",
                           finish_reason, None if usage is None else json_data(usage),
                           deepcopy(execution_profile.to_dict()), task.provenance)
