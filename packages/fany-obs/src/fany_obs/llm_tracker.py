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
        # AGENTS_28 per-run attribution: which run/deal/org/product this call
        # belongs to, so gross margin per deal is measurable. Nullable so calls
        # made outside a bound run (dev, one-off) still record.
        Column("run_id", String(64), nullable=True, index=True),
        Column("deal_id", String(64), nullable=True, index=True),
        Column("org_id", String(64), nullable=True, index=True),
        Column("product", String(32), nullable=True),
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
        run_id: str | None = None,
        deal_id: str | None = None,
        org_id: str | None = None,
        product: str | None = None,
    ) -> dict[str, Any]:
        """Record one LLM call and return the persisted row dict.

        ``run_id``/``deal_id``/``org_id``/``product`` (AGENTS_28) attribute the
        spend to a run so per-deal gross margin is computable; they are set by
        ``fany_llm.bind_run`` around the harness execution.
        """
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
            "run_id": run_id,
            "deal_id": deal_id,
            "org_id": org_id,
            "product": product,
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

    def cost_by_run(self, run_id: str | None = None) -> dict[str, float]:
        """{run_id: total_usd} for runs with attributed spend (AGENTS_28).

        Pass ``run_id`` to fetch a single run's cost without streaming the
        whole spend log (the filter is pushed down to SQL when a DB backs
        the tracker).
        """
        totals: dict[str, float] = {}
        for row in self.rows(run_id=run_id):
            rid = row.get("run_id")
            if rid:
                totals[str(rid)] = totals.get(str(rid), 0.0) + float(row["cost_usd"])
        return totals

    def cost_by_product(self) -> dict[str, dict[str, float]]:
        """Per priced line: {product: {total_usd, runs, mean_cost_usd}} (AGENTS_28).

        ``mean_cost_usd`` is the COGS number the margin conversation turns on —
        "gross margin per screening" is ``1 - mean_cost / price``.
        """
        by_run: dict[tuple[str, str], float] = {}
        for row in self.rows():
            product, run_id = row.get("product"), row.get("run_id")
            if product and run_id:
                key = (str(product), str(run_id))
                by_run[key] = by_run.get(key, 0.0) + float(row["cost_usd"])
        out: dict[str, dict[str, float]] = {}
        for (product, _run), cost in by_run.items():
            agg = out.setdefault(product, {"total_usd": 0.0, "runs": 0.0, "mean_cost_usd": 0.0})
            agg["total_usd"] += cost
            agg["runs"] += 1
        for agg in out.values():
            agg["mean_cost_usd"] = agg["total_usd"] / agg["runs"] if agg["runs"] else 0.0
        return out

    def models_by_category(
        self, *, run_id: str | None = None, deal_id: str | None = None
    ) -> dict[str, str]:
        """{category: model_id} — the real LLM model that ran per category.

        The literal model strings the EU AI Act disclosure annex (AGENTS_30)
        wants: audit rows carry component *versions*, not model IDs, so the
        annex falls back to those unless a run's actual models are recorded.
        This is that source of truth. Scoped to a run (or a deal) so the annex
        names exactly what ran for *this* deal. Last write wins if a category
        somehow used two models (unusual; the most recent call is authoritative).
        """
        out: dict[str, str] = {}
        for row in self.rows(run_id=run_id, deal_id=deal_id):
            model = row.get("model")
            if model:
                out[str(row["category"])] = str(model)
        return out

    def spend_by_org(self) -> dict[str, float]:
        """{org_id: total_usd} — monthly LLM spend by client (AGENTS_28)."""
        totals: dict[str, float] = {}
        for row in self.rows():
            org_id = row.get("org_id")
            if org_id:
                totals[str(org_id)] = totals.get(str(org_id), 0.0) + float(row["cost_usd"])
        return totals

    def attribution_stats(self) -> dict[str, Any]:
        """cost_by_run / cost_by_product / spend_by_org in ONE pass over the log.

        /stats/unit-economics needs all three; calling the individual helpers
        would stream the full spend log three times per request.
        """
        by_run: dict[str, float] = {}
        by_org: dict[str, float] = {}
        by_product_run: dict[tuple[str, str], float] = {}
        for row in self.rows():
            cost = float(row["cost_usd"])
            run_id, org_id, product = row.get("run_id"), row.get("org_id"), row.get("product")
            if run_id:
                by_run[str(run_id)] = by_run.get(str(run_id), 0.0) + cost
            if org_id:
                by_org[str(org_id)] = by_org.get(str(org_id), 0.0) + cost
            if product and run_id:
                key = (str(product), str(run_id))
                by_product_run[key] = by_product_run.get(key, 0.0) + cost
        by_product: dict[str, dict[str, float]] = {}
        for (product, _run), cost in by_product_run.items():
            agg = by_product.setdefault(
                product, {"total_usd": 0.0, "runs": 0.0, "mean_cost_usd": 0.0}
            )
            agg["total_usd"] += cost
            agg["runs"] += 1
        for agg in by_product.values():
            agg["mean_cost_usd"] = agg["total_usd"] / agg["runs"] if agg["runs"] else 0.0
        return {"cost_by_run": by_run, "cost_by_product": by_product, "spend_by_org": by_org}

    def rows(
        self,
        *,
        run_id: str | None = None,
        deal_id: str | None = None,
        org_id: str | None = None,
    ) -> Iterable[dict[str, Any]]:
        """Yield recorded rows, filtered at the source when a DB backs the tracker."""
        if self.engine is not None and self.table is not None:
            stmt = self.table.select()
            if run_id is not None:
                stmt = stmt.where(self.table.c.run_id == run_id)
            if deal_id is not None:
                stmt = stmt.where(self.table.c.deal_id == deal_id)
            if org_id is not None:
                stmt = stmt.where(self.table.c.org_id == org_id)
            with self.engine.connect() as conn:
                for r in conn.execute(stmt):
                    yield dict(r._mapping)
            return
        for row in self._rows:
            if run_id is not None and str(row.get("run_id")) != run_id:
                continue
            if deal_id is not None and str(row.get("deal_id")) != deal_id:
                continue
            if org_id is not None and str(row.get("org_id")) != org_id:
                continue
            yield row

    def metrics(self) -> bytes:
        """Return Prometheus exposition text for /metrics/llm."""
        return generate_latest(_REGISTRY)
