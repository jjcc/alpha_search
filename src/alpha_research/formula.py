"""Typed, canonical, bounded formula grammar used by discovery search."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from types import MappingProxyType
from typing import Any, Mapping


class FormulaError(ValueError):
    """A formula is outside the fixed discovery grammar."""


FEATURE_NAMESPACES = frozenset({"price", "volume", "trend", "emergence", "relative_strength", "options", "gex"})
COMMUTATIVE = frozenset({"add", "mul", "min", "max"})
OPERATOR_ARITY = {
    "neg": 1, "abs": 1, "ts_mean": 1, "ts_std": 1, "ts_zscore": 1,
    "delta": 1, "cs_rank": 1, "cs_zscore": 1, "clip": 1,
    "add": 2, "sub": 2, "mul": 2, "safe_div": 2, "min": 2, "max": 2,
}
LOOKBACK_OPS = frozenset({"ts_mean", "ts_std", "ts_zscore", "delta"})
MAX_DEPTH = 4
MAX_NODES = 15
MIN_LOOKBACK = 2
MAX_LOOKBACK = 252


@dataclass(frozen=True)
class Formula:
    """A signal AST; leaves are features and all non-leaf values are signals.

    ``params`` is immutable-by-convention and emitted in sorted order.  Formulae
    must be constructed through ``from_dict`` or validated before persistence.
    """

    op: str
    args: tuple["Formula", ...] = ()
    params: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Frozen dataclasses do not recursively freeze a supplied dict/sequence.
        object.__setattr__(self, "args", tuple(self.args))
        object.__setattr__(self, "params", MappingProxyType(dict(self.params)))

    @classmethod
    def feature(cls, name: str) -> "Formula":
        return cls("feature", (), {"name": name})

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "Formula":
        try:
            args = tuple(cls.from_dict(arg) for arg in value.get("args", []))
            params = dict(value.get("params", {}))
            formula = cls(str(value["op"]), args, params).canonical()
        except (KeyError, TypeError) as exc:
            raise FormulaError("formula must contain op, args, and optional params") from exc
        formula.validate()
        return formula

    def canonical(self) -> "Formula":
        args = tuple(arg.canonical() for arg in self.args)
        if self.op in COMMUTATIVE:
            args = tuple(sorted(args, key=lambda item: item.canonical_json()))
        return Formula(self.op, args, dict(sorted(self.params.items())))

    def to_dict(self) -> dict[str, Any]:
        return {"op": self.op, "args": [arg.to_dict() for arg in self.args], "params": dict(sorted(self.params.items()))}

    def canonical_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False)

    @property
    def formula_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode()).hexdigest()

    def complexity(self) -> tuple[int, int, int]:
        """Return (nodes, depth, maximum declared lookback)."""
        children = [arg.complexity() for arg in self.args]
        nodes = 1 + sum(item[0] for item in children)
        depth = 1 + max((item[1] for item in children), default=0)
        lookback = max([int(self.params.get("lookback", 0)), *(item[2] for item in children)], default=0)
        return nodes, depth, lookback

    def validate(self) -> None:
        if self.op == "feature":
            name = self.params.get("name")
            if not isinstance(name, str) or "." not in name or name.split(".", 1)[0] not in FEATURE_NAMESPACES:
                raise FormulaError("feature name must use an approved namespace, e.g. price.close")
            if self.args or set(self.params) != {"name"}:
                raise FormulaError("feature leaves require only a name parameter")
        else:
            if self.op not in OPERATOR_ARITY or len(self.args) != OPERATOR_ARITY.get(self.op):
                raise FormulaError(f"invalid operator or arity: {self.op}")
            if self.op in LOOKBACK_OPS:
                lookback = self.params.get("lookback")
                if not isinstance(lookback, int) or not MIN_LOOKBACK <= lookback <= MAX_LOOKBACK:
                    raise FormulaError("lookback must be an integer in the configured range")
            elif self.op == "clip":
                lower, upper = self.params.get("lower"), self.params.get("upper")
                if not all(isinstance(x, (int, float)) for x in (lower, upper)) or lower >= upper:
                    raise FormulaError("clip requires numeric lower < upper")
            elif self.params:
                raise FormulaError(f"operator {self.op} does not accept parameters")
            for arg in self.args:
                arg.validate()
        nodes, depth, _ = self.complexity()
        if nodes > MAX_NODES or depth > MAX_DEPTH:
            raise FormulaError("formula exceeds fixed complexity limits")
