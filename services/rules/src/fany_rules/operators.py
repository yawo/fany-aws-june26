"""Operator vocabulary for the rule DSL (AGENTS_04).

The condition/action blocks of a rule are operator dicts of the shape::

    { "op": <name>, ...args }

The evaluator (``fany_rules.evaluator``) walks the tree, calling the matching
``Operator`` implementation. Each operator records the graph ULIDs it touched
on the evaluation ``Context`` so every rule firing is audit-loggable without
the rule author doing anything (EU AI Act art. 12 logging, automatic).

The vocabulary is intentionally small and frozen. Adding an operator is an
additive, versioned change to the engine; rules written against an older
vocabulary keep working because operators are looked up by name.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Context:
    """Per-evaluation scratch space.

    ``node`` is the candidate line item the rule is being tested against
    (``self`` in DSL terms). ``graph_slice`` is the deal's full subgraph the
    rule may reach into for aggregates / relatives. ``touched`` accumulates
    the ULIDs the operators read so the audit row records every input ref
    automatically.
    """

    node: dict[str, Any]
    graph_slice: dict[str, Any]
    deal_id: str
    touched: list[str] = field(default_factory=list)

    def touch(self, ulid: str | None) -> None:
        if ulid and ulid not in self.touched:
            self.touched.append(ulid)


Operator = Callable[[Any, Context], Any]


def _arg(value: Any, ctx: Context) -> Any:
    """Resolve a DSL argument: operator dicts are evaluated, literals pass through."""
    if isinstance(value, dict) and "op" in value:
        return evaluate(value, ctx)
    return value


def _node_value(node: dict[str, Any], ctx: Context) -> float | None:
    ctx.touch(node.get("ulid"))
    return node.get("value")


# --------------------------------------------------------------------------- ops


def op_and(spec: dict[str, Any], ctx: Context) -> bool:
    args = spec.get("args", [])
    if not isinstance(args, list) or not args:
        return False
    return all(bool(_arg(a, ctx)) for a in args)


def op_or(spec: dict[str, Any], ctx: Context) -> bool:
    args = spec.get("args", [])
    if not isinstance(args, list) or not args:
        return False
    return any(bool(_arg(a, ctx)) for a in args)


def op_not(spec: dict[str, Any], ctx: Context) -> bool:
    return not bool(_arg(spec.get("arg"), ctx))


def op_constant(spec: dict[str, Any], ctx: Context) -> Any:
    return spec.get("value")


def op_equals(spec: dict[str, Any], ctx: Context) -> bool:
    return bool(_arg(spec.get("left"), ctx) == _arg(spec.get("right"), ctx))


def op_gt(spec: dict[str, Any], ctx: Context) -> bool:
    left = _arg(spec.get("left"), ctx)
    right = _arg(spec.get("right"), ctx)
    if left is None or right is None:
        return False
    try:
        return float(left) > float(right)
    except (TypeError, ValueError):
        return False


def op_lt(spec: dict[str, Any], ctx: Context) -> bool:
    left = _arg(spec.get("left"), ctx)
    right = _arg(spec.get("right"), ctx)
    if left is None or right is None:
        return False
    try:
        return float(left) < float(right)
    except (TypeError, ValueError):
        return False


def op_ratio_gt(spec: dict[str, Any], ctx: Context) -> bool:
    """True when (numerator / denominator) > threshold."""
    num = _arg(spec.get("numerator"), ctx)
    den = _arg(spec.get("denominator"), ctx)
    thr = _arg(spec.get("threshold"), ctx)
    try:
        if num is None or den in (None, 0) or thr is None:
            return False
        return float(num) / float(den) > float(thr)
    except (TypeError, ValueError, ZeroDivisionError):
        return False


def op_line_item_value(spec: dict[str, Any], ctx: Context) -> float | None:
    return _node_value(ctx.node, ctx)


def op_line_item_canonical(spec: dict[str, Any], ctx: Context) -> str | None:
    ctx.touch(ctx.node.get("ulid"))
    return ctx.node.get("canonical_ifrs")


def op_line_item_extra(spec: dict[str, Any], ctx: Context) -> Any:
    ctx.touch(ctx.node.get("ulid"))
    key = spec.get("key")
    extra = ctx.node.get("extra") or {}
    if not isinstance(extra, dict):
        return None
    return extra.get(key)


def op_line_item_matches_canonical(spec: dict[str, Any], ctx: Context) -> bool:
    ctx.touch(ctx.node.get("ulid"))
    canonical = ctx.node.get("canonical_ifrs")
    wanted = spec.get("canonical") or []
    if isinstance(wanted, str):
        wanted = [wanted]
    return canonical in wanted


def op_line_item_reported_label_contains(spec: dict[str, Any], ctx: Context) -> bool:
    ctx.touch(ctx.node.get("ulid"))
    needle = str(spec.get("needle", "")).lower()
    label = str(ctx.node.get("reported_label") or ctx.node.get("name") or "").lower()
    return bool(needle) and needle in label


def op_relative_value(spec: dict[str, Any], ctx: Context) -> float | None:
    """Value of the line item(s) with ``canonical`` reported alongside ``self``.

    Scoped to ``self``'s period (and, among documents reporting that period,
    ``self``'s own document first) so a ratio never divides one year's figure
    by several years summed. ``canonical`` may be a list: the matching values
    of the chosen document are summed (e.g. current + non-current debt).
    """
    canonical = spec.get("canonical")
    if isinstance(canonical, dict) and "op" in canonical:
        canonical = _arg(canonical, ctx)
    wanted = {canonical} if isinstance(canonical, str) else set(canonical or [])
    nodes = ctx.graph_slice.get("nodes", [])
    if not isinstance(nodes, list):
        return None
    period = ctx.node.get("period")
    own_doc = ctx.node.get("source_document_ulid")
    self_notes = ctx.node.get("statement_kind") == "notes"
    by_doc: dict[str, list[dict[str, Any]]] = {}
    for n in nodes:
        if not isinstance(n, dict) or n.get("label", "LineItem") != "LineItem":
            continue
        # Primary-statement figures only (unless self is itself a notes line):
        # a segment table's revenue must not become a ratio's denominator.
        if not self_notes and n.get("statement_kind") == "notes":
            continue
        if n.get("canonical_ifrs") not in wanted or not isinstance(n.get("value"), int | float):
            continue
        if period is not None and n.get("period") != period:
            continue
        if period is None and n.get("source_document_ulid") != own_doc:
            continue
        by_doc.setdefault(str(n.get("source_document_ulid") or ""), []).append(n)
    if not by_doc:
        return None
    doc = str(own_doc) if own_doc in by_doc else min(by_doc)
    # One line per canonical: the one on self's page (same statement), else
    # the earliest page — a filing printing revenue twice is not 2x revenue.
    own_page = ctx.node.get("page")
    chosen: dict[str, dict[str, Any]] = {}
    for n in sorted(by_doc[doc], key=lambda n: (n.get("page") != own_page, n.get("page") or 0)):
        chosen.setdefault(str(n.get("canonical_ifrs")), n)
    total = 0.0
    for n in chosen.values():
        ctx.touch(n.get("ulid"))
        total += float(n["value"])
    return total


#: Node labels whose text a ``disclosure.text_contains`` rule reads.
TEXT_LABELS: frozenset[str] = frozenset(
    {"Footnote", "Disclosure", "ManagementStatement", "ExternalSignal"}
)


def op_disclosure_text_contains(spec: dict[str, Any], ctx: Context) -> bool:
    """True when ``self`` is a footnote/disclosure/MD&A node mentioning any needle.

    Lets a rule fire on what the notes *say* (going-concern uncertainty, an
    unrecognised exposure, a CFO departure) — facts no line item carries.
    """
    if ctx.node.get("label") not in TEXT_LABELS:
        return False
    extra = ctx.node.get("extra") or {}
    text = " ".join(
        str(part)
        for part in (ctx.node.get("name"), extra.get("text") if isinstance(extra, dict) else None)
        if part
    ).lower()
    needles = spec.get("needles") or []
    if isinstance(needles, str):
        needles = [needles]
    hit = any(str(n).lower() in text for n in needles)
    if hit:
        ctx.touch(ctx.node.get("ulid"))
    return hit


def op_negate(spec: dict[str, Any], ctx: Context) -> float | None:
    val = _arg(spec.get("value"), ctx)
    try:
        return -float(val)
    except (TypeError, ValueError):
        return None


def op_abs(spec: dict[str, Any], ctx: Context) -> float | None:
    val = _arg(spec.get("value"), ctx)
    try:
        return abs(float(val))
    except (TypeError, ValueError):
        return None


def op_multiply(spec: dict[str, Any], ctx: Context) -> float | None:
    left = _arg(spec.get("left"), ctx)
    right = _arg(spec.get("right"), ctx)
    try:
        return float(left) * float(right)
    except (TypeError, ValueError):
        return None


def op_ratio(spec: dict[str, Any], ctx: Context) -> float | None:
    num = _arg(spec.get("numerator"), ctx)
    den = _arg(spec.get("denominator"), ctx)
    try:
        if num is None or den in (None, 0):
            return None
        return float(num) / float(den)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


#: The frozen operator registry. Adding an operator is an additive engine
#: version bump; existing operators are never removed or renamed.
REGISTRY: dict[str, Operator] = {
    "and": op_and,
    "or": op_or,
    "not": op_not,
    "constant": op_constant,
    "equals": op_equals,
    "gt": op_gt,
    "lt": op_lt,
    "ratio_gt": op_ratio_gt,
    "line_item.value": op_line_item_value,
    "line_item.canonical": op_line_item_canonical,
    "line_item.extra": op_line_item_extra,
    "line_item.matches_canonical": op_line_item_matches_canonical,
    "line_item.reported_label_contains": op_line_item_reported_label_contains,
    "relative.value": op_relative_value,
    "disclosure.text_contains": op_disclosure_text_contains,
    "negate": op_negate,
    "abs": op_abs,
    "multiply": op_multiply,
    "ratio": op_ratio,
}


def evaluate(spec: dict[str, Any], ctx: Context) -> Any:
    """Evaluate a DSL operator tree against ``ctx``.

    Raises ``KeyError`` for an unknown operator name so a malformed manifest
    fails loud at load time (``fany_rules.pack.load_pack`` validates every
    rule's condition/action tree against this registry before a release can
    include it).
    """
    if not isinstance(spec, dict) or "op" not in spec:
        raise ValueError(f"expected an operator dict, got {spec!r}")
    name = spec["op"]
    op = REGISTRY.get(name)
    if op is None:
        raise KeyError(f"unknown rule DSL operator: {name!r}")
    return op(spec, ctx)
