"""LLM cost tracker.

Records per-call LLM spend (tokens + cost estimate + latency) to a Postgres
table ``llm_spend_log`` and exposes a Prometheus gauge
``fany_llm_spend_dollars_total{category}`` for scraping at /metrics/llm.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from fany_config import LLM_CATEGORIES, get_settings
from prometheus_client import CollectorRegistry, Gauge, generate_latest

# Module-level registry so multiple trackers share the same metrics surface.
_REGISTRY = CollectorRegistry()
_GAUGE: Gauge | None = None


def _gauge() -> Gauge:
    global _GAUGE
    if _GAUGE is None:
        _GAUGE = Gauge(
            "fany_llm_spend_dollars_total",
            "Total estimated LLM spend in USD by category",
            ["category"],
            registry=_REGISTRY,
        )
    return _GAUGE


# SQLAlchemy metadata for the llm_spend_log table; created lazily so unit
# tests that don't have a DB can still construct a tracker.
_METADATA: Any = None
_TABLE: Any = None


def _ensure_table(metadata: Any) -> Any:
    global _METADATA, _TABLE
    if _TABLE is not None and _METADATA is metadata:
        return _TABLE
    from sqlalchemy import Column, DateTime, Float, Integer, MetaData, String, Table

    if not isinstance(metadata, MetaData):
        metadata = MetaData()
    _METADATA = metadata
    _TABLE = Table(
        "llm_spend_log",
        metadata,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("category", String(32), nullable=False, index=True),
        Column("input_tokens", Integer, nullable=False),
        Column("output_tokens", Integer, nullable=False),
        Column("cost_usd", Float, nullable=False),
        Column("latency_ms", Integer, nullable=False),
        Column("model", String(128), nullable=True),
        Column("created_at", DateTime, nullable=False, default=lambda: datetime.now(UTC)),
    )
    return _TABLE


class LLMCostTracker:
    """Persist LLM spend rows and expose them via Prometheus."""

    def __init__(self, engine: Any | None = None, metadata: Any | None = None) -> None:
        self.engine = engine
        self.metadata = metadata
        if engine is not None:
            from sqlalchemy import MetaData

            md = metadata if metadata is not None else MetaData()
            self.table = _ensure_table(md)
            md.create_all(engine, tables=[self.table])
        else:
            # In-memory fallback for tests / dev without a DB.
            self.table = None
        self._rows: list[dict[str, Any]] = []

    def record(
        self,
        category: str,
        input_tokens: int,
        output_tokens: int,
        *,
        latency_ms: int | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Record one LLM call and return the persisted row dict."""
        if category not in LLM_CATEGORIES:
            raise ValueError(f"Unknown LLM category {category!r}; expected one of {LLM_CATEGORIES}")
        settings = get_settings()
        in_rate, out_rate = settings.rate_card(category)
        cost_usd = (input_tokens / 1000.0) * in_rate + (output_tokens / 1000.0) * out_rate
        if latency_ms is None:
            latency_ms = int((time.perf_counter() % 1) * 1000)
        row = {
            "category": category,
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "cost_usd": float(cost_usd),
            "latency_ms": int(latency_ms),
            "model": model,
            "created_at": datetime.now(UTC),
        }
        self._rows.append(row)
        if self.engine is not None and self.table is not None:
            with self.engine.begin() as conn:
                conn.execute(self.table.insert().values(**{k: v for k, v in row.items()}))
        # Prom gauge: running total spend per category.
        _gauge().labels(category=category).inc(cost_usd)
        return row

    def get_spend_by_category(self) -> dict[str, float]:
        """Return {category: total_usd} summed across recorded calls."""
        totals: dict[str, float] = {c: 0.0 for c in LLM_CATEGORIES}
        if self.engine is not None and self.table is not None:
            from sqlalchemy import func, select

            with self.engine.connect() as conn:
                for category in LLM_CATEGORIES:
                    stmt = select(func.sum(self.table.c.cost_usd)).where(
                        self.table.c.category == category
                    )
                    total = conn.execute(stmt).scalar()
                    if total is not None:
                        totals[category] = float(total)
            return totals
        for row in self._rows:
            totals[row["category"]] += row["cost_usd"]
        return totals

    def rows(self) -> Iterable[dict[str, Any]]:
        """Yield recorded rows (in-memory only when no engine is set)."""
        if self.engine is not None and self.table is not None:
            with self.engine.connect() as conn:
                for r in conn.execute(self.table.select()):
                    yield dict(r._mapping)
            return
        yield from self._rows

    def metrics(self) -> bytes:
        """Return Prometheus exposition text for /metrics/llm."""
        return generate_latest(_REGISTRY)
