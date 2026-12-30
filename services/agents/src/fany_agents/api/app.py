"""FastAPI application for the agent harness service (AGENTS_05).

Exposes:
    GET  /healthz /readyz        Liveness + readiness (via fany_obs).
    POST /agents/run?deal_id=... Start a pipeline run; returns the run envelope.
    GET  /agents/runs/{id}       Return run state (resumable).

The harness runs deer-flow in-process (no per-subagent docker) and dispatches
to specialist agents registered in the in-process registry. AGENTS_06 registers
AGENTS_06's default specialists are registered on boot via
`fany_agents.specialists.default_registry`; with no specialists registered
a valid (empty) AdjustedFinancials.
"""

from __future__ import annotations

import logging
import os
from typing import Annotated, Any, cast

from fany_config import (
    AdjustedFinancials,
    AnalysisVersion,
    DealMode,
    DiligenceRequest,
    FindingStatus,
    ScreeningPolicy,
    diff_analyses,
    document_set_hash,
    document_type_hashes,
)
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from fany_agents.harness import AgentsRunner
from fany_agents.harness.audit import NullAuditBus
from fany_agents.harness.runner import AgentsRunner as _Runner  # noqa: F401  (re-export)
from fany_agents.incremental import blast_radius, filter_slice_to_specialists
from fany_agents.signal import compute_signal
from fany_agents.specialists import default_registry
from fany_agents.versions import ProgressTracker, get_version_store

# --------------------------------------------------------------------------- models


def merge_graph_slices(
    parent: dict[str, Any] | None, child: dict[str, Any] | None
) -> dict[str, Any] | None:
    """AGENTS_24 upgrade carry-over: union of the screening run's extracted
    nodes and the upgrade body's nodes, keyed by ULID (child wins — a re-sent
    ULID means the caller re-extracted it). The upgrade only needs to send
    documents new since the screen; unchanged extractions carry over
    server-side instead of by caller convention."""
    if not parent:
        return child
    if not child:
        return parent
    merged: dict[str, dict[str, Any]] = {}
    extra: list[dict[str, Any]] = []  # nodes without a ulid keep insertion order
    for n in list(parent.get("nodes", [])) + list(child.get("nodes", [])):
        if isinstance(n, dict) and n.get("ulid"):
            merged[str(n["ulid"])] = n
        else:
            extra.append(n)
    child_edges = list(child.get("edges", []))
    edges = child_edges + [e for e in parent.get("edges", []) if e not in child_edges]
    return {**parent, **child, "nodes": list(merged.values()) + extra, "edges": edges}


class RunRequest(BaseModel):
    graph_slice: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional deal graph slice as returned by AGENTS_02 GET /graph/query. "
            "When omitted the harness fetches it from the graph service."
        ),
    )
    rule_adjustments: list[dict[str, Any]] | None = Field(
        default=None,
        description="Optional rule adjustments (AGENTS_04). Fetched from the rules service when omitted.",
    )
    rule_flags: list[dict[str, Any]] | None = Field(
        default=None,
        description="Optional rule flags (AGENTS_04). Fetched from the rules service when omitted.",
    )
    organization_id: str | None = Field(
        default=None,
        description="Organization ID for billing (forwarded by the portal BFF from the principal's client_id).",
    )
    mode: str = Field(
        default="full",
        description="'screening' (doc cap + fast tier + no models) | 'full' (AGENTS_24).",
    )
    sector: str | None = Field(
        default=None, description="Deal sector — anonymised benchmark dimension (AGENTS_25)."
    )
    size_band: str | None = Field(
        default=None, description="Deal size band — anonymised benchmark dimension (AGENTS_25)."
    )
    changed_document_types: list[str] | None = Field(
        default=None,
        description=(
            "AGENTS_23 incremental re-run: document types that changed since the "
            "last version. Only affected specialists re-run (full re-run when the "
            "blast radius is too wide or a type is unknown)."
        ),
    )
    diligence: DiligenceRequest | None = Field(
        default=None,
        description=(
            "Optional due-diligence workflow (DD plan §4.1). Separate from "
            "billing mode; omitted = legacy behaviour."
        ),
    )
    detect_changed_documents: bool = Field(
        default=False,
        description=(
            "AGENTS_23 auto-detection (P2 #14): derive changed_document_types by "
            "diffing this slice's per-type fingerprint against the deal's latest "
            "version, instead of the caller saying what changed. Ignored when "
            "changed_document_types is supplied or no prior version exists."
        ),
    )


class RunResponse(BaseModel):
    run_id: str
    deal_id: str
    status: str
    confidence: float | None
    adjusted_financials: dict[str, Any] | None
    started_at: str
    finished_at: str | None
    mode: str = "full"
    deal_credit_fraction: float = 1.0
    diligence: dict[str, Any] | None = None


class RunDetailResponse(BaseModel):
    run_id: str
    deal_id: str
    status: str
    started_at: str
    finished_at: str | None
    dispatched: list[str]
    failed_agents: list[str]
    results_count: int
    adjusted_financials: dict[str, Any] | None
    confidence: float | None
    transitions: list[dict[str, Any]]
    diligence_request: dict[str, Any] | None = None
    diligence_result: dict[str, Any] | None = None


log = logging.getLogger("fany_agents.api")


class FindingReviewRequest(BaseModel):
    """DD M5 internal review body (portal-supplied reviewer; never browser).

    Only review fields are accepted — generated facts (amount, source refs,
    rationale) cannot be overwritten through review (extra="forbid").
    ``reviewer_note`` omitted keeps the note; explicit null clears it.
    """

    model_config = ConfigDict(extra="forbid")

    status: FindingStatus
    reviewer: str = Field(min_length=1)
    reviewer_note: str | None = None


def _default_benchmark_sink() -> Any | None:
    """Production sink: POST the completed analysis to the rules benchmark hook.

    Returns ``None`` when ``RULES_BASE_URL`` is unset (dev/hermetic) so the
    harness stays self-contained; the HTTP call fires only when configured.
    """
    base = os.environ.get("RULES_BASE_URL")
    if not base:
        return None

    def _post(payload: dict[str, Any]) -> None:  # pragma: no cover - needs live rules
        import httpx

        try:
            httpx.post(f"{base.rstrip('/')}/benchmarks/record-analysis", json=payload, timeout=5.0)
        except Exception:
            # Benchmark accrual is best-effort; never fail a run over it.
            pass

    return _post


class _GraphService:
    """A run's graph input in production: extract the deal's documents, read the slice.

    Without this the deployed runner had no graph client, so every run
    analysed an empty slice and still reported ``completed``.
    """

    def __init__(self, base_url: str) -> None:
        self._base = base_url.rstrip("/")

    def query(self, *, deal_id: str, depth: int, limit: int) -> dict[str, Any]:
        import httpx

        # ponytail: extraction runs inside the agents run (one call, up to 15 min);
        # trigger it on document.extracted instead if runs outgrow that.
        resp = httpx.post(f"{self._base}/extraction/run", json={"deal_id": deal_id}, timeout=900)
        resp.raise_for_status()
        try:
            body = resp.json()
        except Exception:
            body = {}
        counts = body.get("counts") or {}
        if not counts.get("line_items"):
            log.warning(
                "extraction for deal %s produced 0 line items "
                "(documents=%s counts=%s errors=%s)",
                deal_id,
                body.get("documents"),
                counts,
                body.get("errors"),
            )
        # Every page: one 500-node page silently dropped most of a real deal.
        nodes: dict[str, Any] = {}
        edges: dict[tuple[Any, ...], Any] = {}
        offset = 0
        while True:
            resp = httpx.get(
                f"{self._base}/graph/query",
                params={"deal_id": deal_id, "depth": depth, "limit": limit, "offset": offset},
                timeout=60,
            )
            resp.raise_for_status()
            page = resp.json()
            for node in page["nodes"]:
                nodes.setdefault(node["ulid"], node)
            for edge in page["edges"]:
                edges.setdefault((edge["from"], edge["to"], edge["type"]), edge)
            if len(page["nodes"]) < limit:
                return {"nodes": list(nodes.values()), "edges": list(edges.values())}
            offset += limit


class _RulesService:
    """The active rules release, evaluated by the rules service (POST /rules/run)."""

    def __init__(self, base_url: str) -> None:
        self._base = base_url.rstrip("/")

    def run(self, deal_id: str, graph_slice: dict[str, Any]) -> dict[str, Any]:
        import httpx

        resp = httpx.post(
            f"{self._base}/rules/run",
            params={"deal_id": deal_id},
            json={"graph_slice": graph_slice},
            timeout=120,
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())


class _IngestionService:
    """M7 wiring: a deal's workbook extraction payloads from ingestion.

    Lists the deal's documents, drops superseded ones (a replaced workbook
    must not double-count against its successor), and fetches the
    extraction payload of each workbook document. A workbook without an
    extraction yet is returned with ``extraction=None`` so the feed gates
    it as missing evidence instead of skipping it silently.
    """

    def __init__(self, base_url: str) -> None:
        self._base = base_url.rstrip("/")

    def __call__(self, deal_id: str) -> list[dict[str, Any]]:
        import httpx

        from fany_agents.diligence.reconciliation_feed import is_workbook_filename

        documents: list[dict[str, Any]] = []
        offset = 0
        while True:
            resp = httpx.get(
                f"{self._base}/documents",
                params={"deal_id": deal_id, "limit": 1000, "offset": offset},
                timeout=60,
            )
            resp.raise_for_status()
            page = resp.json()
            rows = page.get("documents", [])
            documents.extend(rows)
            offset += len(rows)
            if len(rows) < 1000 or offset >= int(page.get("total", offset)):
                break
        feed: list[dict[str, Any]] = []
        for doc in documents:
            filename = str(doc.get("filename") or "")
            if not is_workbook_filename(filename):
                continue
            if doc.get("superseded_by_ulid"):
                continue
            extraction: dict[str, Any] | None = None
            resp = httpx.get(f"{self._base}/documents/{doc['ulid']}/extraction", timeout=60)
            if resp.status_code == 200:
                extraction = resp.json()
            elif resp.status_code != 404:
                resp.raise_for_status()
            feed.append(
                {
                    "document_id": doc["ulid"],
                    "filename": filename,
                    "entity_name": doc.get("entity_name"),
                    "extraction": extraction,
                }
            )
        return feed


# --------------------------------------------------------------------------- app


def create_app(
    runner: AgentsRunner | None = None,
    *,
    benchmark_sink: Any | None = None,
) -> FastAPI:
    from fany_obs import LLMCostTracker, build_health_app, mount_llm_metrics

    base = build_health_app("agents", ready_fn=lambda: True)
    app = base
    app.state.runner = runner
    # Persist the append-only version log to postgres when AGENTS_DATABASE_URL
    # is set (Fable review P0 #1: version history must survive a restart);
    # in-memory otherwise (hermetic tests + dev).
    app.state.versions = get_version_store(os.environ.get("AGENTS_DATABASE_URL"))
    app.state.progress = ProgressTracker()
    # AGENTS_25 write-on-completion: a callable that receives the completed
    # analysis payload and records benchmark observations (production = an HTTP
    # POST to the rules service; tests inject a capturing sink). ``None`` in dev
    # keeps the harness self-contained.
    app.state.benchmark_sink = benchmark_sink or _default_benchmark_sink()
    # FULL_REVIEW_1 D3: mount /metrics/llm on every LLM-calling service so the
    # cost moat is observable per service. AGENTS_28: writes go through the
    # fany_llm process-global tracker, so create_app must NOT clobber one that
    # production already wired (e.g. a postgres-backed tracker set at startup);
    # it only installs a fresh in-memory tracker when none exists. Reads
    # (/stats/unit-economics) resolve the global first for the same reason.
    try:
        from fany_llm import get_tracker, set_tracker

        existing = get_tracker()
        app.state.cost_tracker = existing if existing is not None else LLMCostTracker()
        if existing is None:
            set_tracker(app.state.cost_tracker)
        mount_llm_metrics(app, app.state.cost_tracker)
    except Exception:  # pragma: no cover - mount must never break boot
        app.state.cost_tracker = LLMCostTracker()

    def _runner() -> AgentsRunner:
        if app.state.runner is not None:
            return app.state.runner  # type: ignore[no-any-return]
        graph_url = os.environ.get("GRAPH_BASE_URL")
        rules_url = os.environ.get("RULES_BASE_URL")
        ingestion_url = os.environ.get("INGESTION_BASE_URL")
        judgment_fn = None
        if os.environ.get("FANY_SPECIALIST_LLM") == "1":  # set by infra/app_main.py
            from fany_llm import chat_complete

            judgment_fn = chat_complete
        r = AgentsRunner(
            registry=default_registry(judgment_fn=judgment_fn),
            audit_bus=NullAuditBus(),
            graph_client=_GraphService(graph_url) if graph_url else None,
            rules_runner=_RulesService(rules_url) if rules_url else None,
            reconciliation_loader=(_IngestionService(ingestion_url) if ingestion_url else None),
        )
        app.state.runner = r
        return r

    def _run_store() -> Any:
        # FULL_REVIEW_1 G1: persist runs to postgres when AGENTS_DATABASE_URL (or
        # the shared POSTGRES_DSN) is set, so a restart does not lose the run
        # list + adjusted_financials. Falls back to the in-memory store (hermetic
        # tests / dev) when neither is configured.
        import os

        from fany_agents.harness import get_run_store

        # FULL_REVIEW_1 G1: only persist when AGENTS_DATABASE_URL is explicitly
        # set (production compose). Do not fall back to POSTGRES_DSN (hermetic
        # tests set it but have no agent_runs table).
        dsn = os.environ.get("AGENTS_DATABASE_URL")
        return get_run_store(dsn)

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "agents"}

    def _run_and_record(
        deal_id: str,
        body: RunRequest,
        *,
        parent_mode: DealMode | None = None,
    ) -> Any:
        """Run the pipeline under the mode's policy, record a version + progress."""
        policy = ScreeningPolicy(DealMode(body.mode))
        graph_slice = body.graph_slice
        # AGENTS_23 auto-detection (P2 #14): diff this slice's per-type
        # fingerprint against the latest version's to derive what changed —
        # the caller opts in instead of hand-writing changed_document_types.
        # An empty diff (identical data room) keeps the existing contract:
        # falsy changed types -> no pruning -> full re-run.
        changed_types = body.changed_document_types
        if graph_slice is not None and changed_types is None and body.detect_changed_documents:
            prior = app.state.versions.latest(deal_id)
            if prior is not None and prior.document_type_hashes:
                current = document_type_hashes(graph_slice.get("nodes", []))
                changed_types = sorted(
                    {t for t, h in current.items() if prior.document_type_hashes.get(t) != h}
                    | {t for t in prior.document_type_hashes if t not in current}
                )
        # AGENTS_23: incremental re-run — prune the slice to only the specialists
        # whose inputs changed, so a drip of new documents does not re-run all
        # five agents. A wide/unknown blast radius falls back to a full re-run.
        if graph_slice is not None and changed_types:
            affected = blast_radius(changed_types)
            if affected is not None:
                graph_slice = filter_slice_to_specialists(graph_slice, affected)
        # AGENTS_24: screening caps the document set — the same engine, fewer docs.
        if graph_slice is not None and policy.max_documents is not None:
            nodes = graph_slice.get("nodes", [])
            doc_nodes = [
                n for n in nodes if isinstance(n, dict) and n.get("label") == "SourceDocument"
            ]
            if len(doc_nodes) > policy.max_documents:
                keep = {id(n) for n in doc_nodes[: policy.max_documents]}
                graph_slice = {
                    **graph_slice,
                    "nodes": [
                        n
                        for n in nodes
                        if not (isinstance(n, dict) and n.get("label") == "SourceDocument")
                        or id(n) in keep
                    ],
                }
        # AGENTS_24 upgrade credit note: a screening→full upgrade credits back the
        # 0.1 already spent, so the deal pays 1.0 in total, not 1.1.
        credit_fraction = policy.deal_credit_fraction
        if parent_mode is DealMode.SCREENING and not policy.is_screening:
            credit_fraction = ScreeningPolicy.upgrade_credit_fraction()
        return _runner().start_run(
            deal_id,
            graph_slice=graph_slice,
            rule_adjustments=body.rule_adjustments,
            rule_flags=body.rule_flags,
            organization_id=body.organization_id,
            deal_credit_fraction=credit_fraction,
            llm_category=policy.llm_category,
            # The priced line comes from the run's authoritative mode, not the
            # LLM tier (a tier re-route must never change what a run bills as).
            product="screening" if policy.is_screening else "full",
            progress_sink=_progress_sink,
            diligence=body.diligence,
        )

    def _progress_sink(run_id: str, stage: str, **detail: Any) -> None:
        """AGENTS_23 live progress: called by the runner/router DURING the run.

        Each ``agents`` event carries the specialist's flags; the first
        specialist to surface any becomes the preliminary answer — visible in
        the portal stage tracker before the run completes."""
        progress: ProgressTracker = app.state.progress
        flags = detail.pop("flags", None)
        progress.emit(run_id, stage, **detail)
        if flags and not progress.snapshot(run_id)["preliminary_flags"]:
            progress.add_preliminary_flags(run_id, flags)

    def _record_benchmarks(state: Any, body: RunRequest) -> None:
        """AGENTS_25 write-on-completion: forward the analysis to the benchmark
        hook (anonymised dims only). No-op unless a sink + sector/size_band."""
        sink = app.state.benchmark_sink
        if sink is None or not body.sector or not body.size_band:
            return
        af = state.adjusted_financials or {}
        if not isinstance(af, dict):
            return
        reported = (af.get("reported") or {}).get("ebitda")
        sink(
            {
                "adjustments": af.get("adjustments", []),
                "reported_ebitda": reported,
                "sector": body.sector,
                "size_band": body.size_band,
                "source": "engagement",
            }
        )

    def _emit_progress_and_version(state: Any, deal_id: str, body: RunRequest) -> None:
        # AGENTS_23: record an append-only analysis version + finish the
        # progress trail. The upstream + per-specialist stages were emitted
        # LIVE during the run via _progress_sink; only the tail (outputs,
        # completed) belongs here. The replay below is a fallback for a runner
        # that did not call the sink (e.g. an injected stub).
        progress: ProgressTracker = app.state.progress
        node_ulids = [
            str(n.get("ulid"))
            for n in (state.graph_slice.get("nodes", []) if state.graph_slice else [])
            if isinstance(n, dict) and n.get("ulid")
        ]
        if not progress.snapshot(state.run_id)["stages"]:
            af = state.adjusted_financials or {}
            flags = af.get("flags", []) if isinstance(af, dict) else []
            for stage in ("ingested", "extracted", "linked"):
                progress.emit(state.run_id, stage, deal_id=deal_id)
            for i, agent in enumerate(state.dispatched, start=1):
                progress.emit(
                    state.run_id, "agents", agent=agent, index=i, total=len(state.dispatched)
                )
                if i == 1 and flags:
                    progress.add_preliminary_flags(state.run_id, flags)
        progress.emit(state.run_id, "outputs", deal_id=deal_id)
        if state.status in ("completed", "partial"):
            progress.emit(state.run_id, "completed", status=state.status)
        # Fingerprint the ORIGINAL body slice when present, not the pruned run
        # slice — an incremental run must not shrink the recorded fingerprint
        # or the next auto-detection would see phantom changes.
        fp_slice = body.graph_slice if body.graph_slice is not None else (state.graph_slice or {})
        app.state.versions.record(
            deal_id,
            run_id=state.run_id,
            document_set_hash=document_set_hash(node_ulids),
            adjusted_financials=state.adjusted_financials,
            status=state.status,
            mode=body.mode,
            sector=body.sector,
            size_band=body.size_band,
            document_type_hashes=document_type_hashes(fp_slice.get("nodes", [])),
            diligence_result=getattr(state, "diligence_result", None),
        )

    @app.post(
        "/agents/run", response_model=RunResponse, status_code=201, response_model_exclude_none=True
    )
    async def start_run(
        body: RunRequest,
        deal_id: Annotated[str, "Deal ULID to run the pipeline for"],
    ) -> RunResponse:
        state = _run_and_record(deal_id, body)
        _emit_progress_and_version(state, deal_id, body)
        _record_benchmarks(state, body)
        policy = ScreeningPolicy(DealMode(body.mode))
        return RunResponse(
            run_id=state.run_id,
            deal_id=state.deal_id,
            status=state.status,
            confidence=state.confidence,
            adjusted_financials=state.adjusted_financials,
            started_at=state.started_at,
            finished_at=state.finished_at,
            mode=body.mode,
            deal_credit_fraction=policy.deal_credit_fraction,
            diligence=getattr(state, "diligence_result", None),
        )

    @app.post(
        "/deals/{deal_id}/upgrade",
        response_model=RunResponse,
        status_code=201,
        response_model_exclude_none=True,
    )
    async def upgrade_to_full(deal_id: str, body: RunRequest | None = None) -> RunResponse:
        """AGENTS_24: promote a screening deal to a full FDD run.

        The full run is an incremental re-run flavoured as a mode upgrade —
        the screening run's extracted slice is merged into the upgrade's slice
        server-side (union by node ULID, upgrade body wins), so the caller only
        sends documents new since the screen and unchanged documents are not
        re-extracted.
        """
        base = body or RunRequest()
        update: dict[str, Any] = {"mode": "full"}
        # Carry-over: only when the caller sends a slice. A body-less upgrade
        # keeps loading the full slice from the graph service — defaulting to
        # the screen's stored slice would freeze the run at the screening
        # document cap.
        if base.graph_slice is not None:
            screen = next(
                (
                    v
                    for v in reversed(app.state.versions.list(deal_id))
                    if v.mode == DealMode.SCREENING.value
                ),
                None,
            )
            parent_state = _runner().get_run(screen.run_id) if screen else None
            if parent_state is not None:
                update["graph_slice"] = merge_graph_slices(
                    parent_state.graph_slice, base.graph_slice
                )
        full_body = base.model_copy(update=update)
        state = _run_and_record(deal_id, full_body, parent_mode=DealMode.SCREENING)
        _emit_progress_and_version(state, deal_id, full_body)
        # A screening->full upgrade is a completed full run: it must accrue to the
        # benchmark corpus too, or converted deals silently under-feed the moat.
        _record_benchmarks(state, full_body)
        return RunResponse(
            run_id=state.run_id,
            deal_id=state.deal_id,
            status=state.status,
            confidence=state.confidence,
            adjusted_financials=state.adjusted_financials,
            started_at=state.started_at,
            finished_at=state.finished_at,
            mode="full",
            deal_credit_fraction=ScreeningPolicy.upgrade_credit_fraction(),
            diligence=getattr(state, "diligence_result", None),
        )

    @app.get(
        "/agents/runs/{run_id}", response_model=RunDetailResponse, response_model_exclude_none=True
    )
    async def get_run(run_id: str) -> RunDetailResponse:
        state = _runner().get_run(run_id)
        if state is None:
            raise HTTPException(404, f"run {run_id!r} not found")
        data = state.to_dict()
        return RunDetailResponse(**data)

    @app.get("/deals/{deal_id}/runs/{run_id}/diligence")
    async def get_diligence(deal_id: str, run_id: str) -> dict[str, Any]:
        """DD M5: deal+run-scoped diligence result (internal, portal-only)."""
        state = _runner().get_run(run_id)
        if state is None or state.deal_id != deal_id or not state.diligence_result:
            raise HTTPException(404, "diligence result not found for deal/run")
        return {
            "deal_id": deal_id,
            "run_id": run_id,
            "diligence_result": state.diligence_result,
        }

    @app.patch("/deals/{deal_id}/runs/{run_id}/diligence/findings/{finding_id}")
    async def review_finding(
        deal_id: str, run_id: str, finding_id: str, body: FindingReviewRequest
    ) -> dict[str, Any]:
        """DD M5: apply one finding review decision (idempotent).

        Ownership: agents owns the mutation + persistence (agent_runs.payload
        is the single source of truth); the portal authorizes the deal,
        supplies the reviewer identity and appends the audit event.
        """
        from fany_agents.diligence.review import FindingNotFoundError

        try:
            outcome = _runner().run_store.apply_diligence_review(
                deal_id=deal_id,
                run_id=run_id,
                finding_id=finding_id,
                status=body.status,
                reviewer=body.reviewer,
                reviewer_note=body.reviewer_note,
                note_provided="reviewer_note" in body.model_fields_set,
            )
        except FindingNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if outcome is None:
            raise HTTPException(404, "run not found for deal")
        finding, previous_status, changed = outcome
        return {
            "deal_id": deal_id,
            "run_id": run_id,
            "finding": finding,
            "previous_status": previous_status,
            "changed": changed,
        }

    @app.get("/agents/runs")
    async def list_runs() -> dict[str, Any]:
        store = _run_store()
        return {"runs": [r.to_dict() for r in store.all_runs()], "count": len(store.all_runs())}

    # -------------------------------------------------- living deal (AGENTS_23)

    @app.get("/deals/{deal_id}/versions")
    async def list_versions(deal_id: str) -> dict[str, Any]:
        versions: list[AnalysisVersion] = app.state.versions.list(deal_id)
        return {"deal_id": deal_id, "versions": [v.summary() for v in versions]}

    @app.get("/deals/{deal_id}/mode")
    async def deal_mode(deal_id: str) -> dict[str, str]:
        """The deal's current mode from its latest version (AGENTS_24).

        The system-of-record other services gate on — e.g. the portal refuses
        DCF/LBO for a screening deal. A deal that has never run is treated as
        ``full`` (it can't be a screen if there is no screening run)."""
        latest = app.state.versions.latest(deal_id)
        return {"deal_id": deal_id, "mode": latest.mode if latest else "full"}

    @app.get("/stats/screening-conversion")
    async def screening_conversion() -> dict[str, Any]:
        """AGENTS_24/25 funnel metric: screened→full conversion (the sales stat)."""
        stats: dict[str, Any] = app.state.versions.conversion_stats()
        return stats

    @app.get("/stats/usage-rollup")
    async def usage_rollup(deal_ids: str = "") -> dict[str, Any]:
        """AGENTS_29.1: per-org usage rollup (runs by mode, QoQ) for a renewal deck.

        Org-scoped by the caller-supplied comma-separated ``deal_ids`` (the BFF
        passes the principal's deals — same posture as the rules changelog).
        """
        ids = [d for d in (deal_ids.split(",") if deal_ids else []) if d.strip()]
        rollup: dict[str, Any] = app.state.versions.usage_rollup([d.strip() for d in ids])
        return rollup

    @app.get("/stats/quote")
    async def quote(
        revenue_band: str, doc_count: int = 0, depth: str = "standard"
    ) -> dict[str, Any]:
        """AGENTS_28.4: deterministic engagement quote (the sales tool).

        Revenue band × doc volume × depth → EUR price, clamped to the PRD's
        published EUR 4.5–38k band. Pure function, no Stripe dependency.
        """
        from fany_config import quote_cents

        try:
            price = quote_cents(revenue_band, doc_count, depth)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {
            "revenue_band": revenue_band,
            "doc_count": doc_count,
            "depth": depth,
            "quote_cents": price,
        }

    @app.get("/stats/unit-economics")
    async def unit_economics() -> dict[str, Any]:
        """AGENTS_28: cost-per-run + gross margin per product line.

        Margin per product is ``1 - mean_cost / price`` in EUR: the screening
        line is priced at ``SCREENING_PRICE_CENTS`` (EUR 750); the full line's
        price is deal-scoped so its margin is reported against a reference
        quote (mid-band, standard depth). Monthly LLM spend by org rides along.
        """
        from fany_config import (
            gross_margin_pct,
            reference_price_cents,
            usd_to_eur_cents,
        )
        from fany_llm import get_tracker

        tracker = get_tracker() or app.state.cost_tracker
        stats = tracker.attribution_stats()  # one pass over the spend log
        lines: dict[str, Any] = {}
        for product, agg in stats["cost_by_product"].items():
            try:
                price = reference_price_cents(product)
            except ValueError:
                price = None  # unpriced product line: report cost, no margin
            mean_cost_cents = usd_to_eur_cents(agg["mean_cost_usd"])
            lines[product] = {
                "runs": int(agg["runs"]),
                "mean_cost_eur_cents": mean_cost_cents,
                "total_cost_eur_cents": usd_to_eur_cents(agg["total_usd"]),
                "price_eur_cents": price,
                "gross_margin_pct": (gross_margin_pct(price, mean_cost_cents) if price else None),
            }
        return {
            "products": lines,
            "cost_by_run_eur_cents": {
                run: usd_to_eur_cents(usd) for run, usd in stats["cost_by_run"].items()
            },
            "spend_by_org_eur_cents": {
                org: usd_to_eur_cents(usd) for org, usd in stats["spend_by_org"].items()
            },
            "reference_full_price_eur_cents": reference_price_cents("full"),
        }

    @app.get("/deals/{deal_id}/diff")
    async def deal_diff(
        deal_id: str,
        from_version: Annotated[int, "Base version"],
        to_version: Annotated[int, "Compare version"],
    ) -> dict[str, Any]:
        """Structured 'what changed' between two analysis versions."""
        v1 = app.state.versions.get(deal_id, from_version)
        v2 = app.state.versions.get(deal_id, to_version)
        if v1 is None or v2 is None:
            raise HTTPException(404, "one or both versions not found")
        if v1.adjusted_financials is None or v2.adjusted_financials is None:
            raise HTTPException(422, "version has no adjusted-financials snapshot to diff")
        before = AdjustedFinancials.model_validate(v1.adjusted_financials)
        after = AdjustedFinancials.model_validate(v2.adjusted_financials)
        diff = diff_analyses(
            before,
            after,
            from_version=from_version,
            to_version=to_version,
            before_diligence=v1.diligence_result,
            after_diligence=v2.diligence_result,
        )
        return diff.model_dump(mode="json")

    @app.get("/deals/{deal_id}/runs/{run_id}/progress")
    async def run_progress(deal_id: str, run_id: str) -> dict[str, Any]:
        """Stage tracker + preliminary flags for a run (portal polls or streams)."""
        tracker: ProgressTracker = app.state.progress
        return tracker.snapshot(run_id)

    @app.get("/deals/{deal_id}/runs/{run_id}/progress/stream")
    async def run_progress_stream(deal_id: str, run_id: str) -> Any:
        """SSE stream of the run's progress snapshots until completion."""
        import asyncio
        import json as _json

        from fastapi.responses import StreamingResponse

        progress: ProgressTracker = app.state.progress

        async def _events() -> Any:
            # Replay the current state, then poll until complete. Bounded so a
            # never-completing run cannot hold the connection forever.
            for _ in range(600):
                snap = progress.snapshot(run_id)
                yield f"data: {_json.dumps(snap)}\n\n"
                if snap["complete"]:
                    return
                await asyncio.sleep(0.5)

        return StreamingResponse(_events(), media_type="text/event-stream")

    @app.get("/agents/signal/{deal_id}")
    async def get_signal(deal_id: str) -> dict[str, Any]:
        """Investment signal for a deal — PROCEED / CAUTION / DO_NOT_PROCEED.

        Derives from the latest run's per-agent confidence scores and
        the red-flag count (flags with materiality='high').
        """
        # ponytail: reuse _runner() to find the latest run for the deal
        store = _run_store()
        runs = [r for r in store.all_runs() if r.deal_id == deal_id]
        if not runs:
            raise HTTPException(404, f"no runs found for deal {deal_id!r}")
        latest = max(runs, key=lambda r: r.started_at)
        # Extract confidence scores from component breakdown
        components = latest.to_dict().get("components", []) if hasattr(latest, "to_dict") else []
        af = latest.to_dict().get("adjusted_financials") if hasattr(latest, "to_dict") else None
        # Gather per-agent confidence values
        confidence_scores: list[float] = []
        for comp in components:
            if isinstance(comp, dict) and "value" in comp:
                confidence_scores.append(float(comp["value"]))
        # ponytail: fall back to overall confidence if no component breakdown
        if not confidence_scores and latest.confidence is not None:
            confidence_scores = [latest.confidence]
        # Count red flags (materiality=high flags from adjusted financials)
        red_flags = 0
        if isinstance(af, dict):
            for flag in af.get("flags", []):
                if isinstance(flag, dict) and flag.get("materiality") == "high":
                    red_flags += 1
        signal = compute_signal(confidence_scores, red_flags)
        avg = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0.0
        return {
            "signal": signal.value,
            "confidence_avg": round(avg, 4),
            "red_flags": red_flags,
        }

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("AGENTS_PORT", "8085")))
