"""Shared fixtures for the Wirecard E2E suite (AGENTS_11).

Hermetic by default: every service is wired in-process with its in-memory
backend, the repo's IFRS data + CFI rule pack + Damodaran fixtures, and a
deterministic ``judgment`` stand-in (no live LLM). The full pipeline
(ingestion -> extraction -> IFRS -> rules -> specialists -> models -> audit ->
output) runs without ``REQUIRES_INFRA=1`` so the M9 gate is runnable in CI.

Live-container variants are gated by ``REQUIRES_INFRA=1`` (see
``test_wirecard_synthetic.py::test_*_live_containers``).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fany_agents.harness import AgentsRunner, CapturingAuditBus
from fany_agents.harness.checkpointer import build_sqlite_checkpointer
from fany_agents.specialists import default_registry
from fany_audit import InMemoryAuditStore, ProvenanceWalker
from fany_audit.bus import CapturingFeedbackStream
from fany_audit.export import AuditExporter
from fany_audit.feedback import FeedbackPipeline
from fany_config import AuditEvent, AuditEventType
from fany_graph.ifrs import IFRSNormaliser
from fany_graph.linker.embeddings import LocalHashEmbedder
from fany_graph.registry import GraphRegistry
from fany_graph.run import DocumentRecord, ExtractionPipeline, RunTracker
from fany_graph.store import InMemoryGraphStore
from fany_models.damodaran_loader import DamodaranLoader
from fany_models.dcf import DCFModel
from fany_models.lbo import LBOModel
from fany_models.runners import ModelsRunner
from fany_output.contracts import SourceRef
from fany_output.pack_service import (
    NullPackStore,
    OutputPackService,
)
from fany_output.render import PackRenderer
from fany_rules.pack import default_data_root, load_pack
from fany_rules.runner import NullAuditBus, NullFeedbackStream, RulesRunner
from fany_rules.store import InMemoryRuleStore

#: Repo paths.
REPO_ROOT = Path(__file__).resolve().parents[2]
WIRECARD_ROOT = REPO_ROOT / "data" / "datasets" / "wirecard"
IFRS_DATA_ROOT = REPO_ROOT / "data" / "ifrs"
DAMODARAN_FIXTURES = REPO_ROOT / "data" / "datasets" / "damodaran" / "fixtures"

#: The demo deal + run ULIDs (stable so the golden snapshot is reproducible).
DEAL_ID = "01J0DEALWIRE0000000000001"
RUN_ID = "01J0RUNWIRE0000000000001"


def judgment_fn(category: str, messages: list[dict[str, str]]) -> str:
    """Deterministic LLM stand-in (mirrors tests/extraction/conftest.py).

    Returns the ``RELATION=<...>;CONF=<0-1>`` contract the linker parses, and
    a critical_flag verdict for the revenue/auditor specialists when they probe.
    """
    content = messages[-1]["content"] if messages else ""
    lowered = content.lower()
    if "contradict" in lowered or "overstat" in lowered or "inconsistent" in lowered:
        return "RELATION=CONTRADICTS;CONF=0.85"
    if "comprises" in lowered or "qualifies" in lowered or "includes" in lowered:
        return "RELATION=QUALIFIES;CONF=0.85"
    if "due to" in lowered or "because" in lowered or "driven" in lowered:
        return "RELATION=EXPLAINS;CONF=0.85"
    if "risk=" in lowered or "restatement" in lowered or "going-concern" in lowered:
        return "RISK=high;RATIONALE=deterministic;ACTION=verify"
    return "RELATION=NONE;CONF=0.0"


def load_wirecard_records() -> list[DocumentRecord]:
    """Load the Wirecard dataset Docling payloads as DocumentRecords."""
    manifest = json.loads((WIRECARD_ROOT / "manifest.json").read_text())
    records: list[DocumentRecord] = []
    for doc in manifest["documents"]:
        payload = json.loads((WIRECARD_ROOT / "annual_reports" / doc["filename"]).read_text())
        records.append(
            DocumentRecord(
                document_ulid=doc["source_document_ulid"],
                deal_id=DEAL_ID,
                kind=doc["kind"],
                jurisdiction=doc["jurisdiction"],
                payload=payload,
            )
        )
    return records


class StubAdjustedFinancialsLoader:
    """Models-side loader that returns a captured AdjustedFinancials payload."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def load(self, deal_id: str) -> Any:
        from fany_config import AdjustedFinancials

        return AdjustedFinancials.model_validate(self._payload)


class StubCoverageLoader:
    def load(self, deal_id: str) -> dict[str, Any]:
        return {
            "deal_id": deal_id,
            "analysed": [
                {
                    "ulid": "01J0DOCWIREAR201700000001",
                    "kind": "annual_report",
                    "status": "extracted",
                },
                {
                    "ulid": "01J0DOCWIREAR201800000001",
                    "kind": "annual_report",
                    "status": "extracted",
                },
            ],
            "missing": [{"kind": "audit_opinion"}],
            "requested": [{"kind": "covenant_compliance"}],
            "not_applicable": [],
            "counts": {
                "analysed": 2,
                "missing": 1,
                "requested": 1,
                "not_applicable": 0,
                "checklist_types": 3,
            },
        }


class StubAuditExportLoader:
    def __init__(self, exporter: AuditExporter) -> None:
        self._exporter = exporter

    def load(self, deal_id: str) -> dict[str, Any]:
        return self._exporter.export(deal_id)


@pytest.fixture
def wirecard_records() -> list[DocumentRecord]:
    return load_wirecard_records()


@pytest.fixture
def ifrs() -> IFRSNormaliser:
    return IFRSNormaliser(data_root=IFRS_DATA_ROOT)


@pytest.fixture
def graph_store() -> InMemoryGraphStore:
    return InMemoryGraphStore()


@pytest.fixture
def registry(graph_store: InMemoryGraphStore, ifrs: IFRSNormaliser) -> GraphRegistry:
    return GraphRegistry(store=graph_store, ifrs=ifrs)


@pytest.fixture
def embedder() -> LocalHashEmbedder:
    return LocalHashEmbedder()


@pytest.fixture
def rules_store() -> InMemoryRuleStore:
    store = InMemoryRuleStore()
    for rule in load_pack(default_data_root() / "cfi"):
        store.upsert_rule(rule)
    keys = [r.key for r in store.list_rules()]
    store.create_release("1.0.0", keys, notes="CFI base release")
    store.activate_release("1.0.0")
    return store


@pytest.fixture
def rules_runner(rules_store: InMemoryRuleStore) -> RulesRunner:
    return RulesRunner(
        store=rules_store,
        audit_bus=NullAuditBus(),
        feedback_stream=NullFeedbackStream(),
    )


@pytest.fixture
def extraction_pipeline(
    registry: GraphRegistry,
    ifrs: IFRSNormaliser,
    embedder: LocalHashEmbedder,
) -> ExtractionPipeline:
    return ExtractionPipeline(
        registry=registry,
        ifrs=ifrs,
        loader=None,
        tracker=RunTracker(),
        embedder=embedder,
        judgment_fn=judgment_fn,
    )


@pytest.fixture
def audit_store() -> InMemoryAuditStore:
    return InMemoryAuditStore()


@pytest.fixture
def feedback_stream() -> CapturingFeedbackStream:
    return CapturingFeedbackStream()


@pytest.fixture
def audit_exporter(audit_store: InMemoryAuditStore) -> AuditExporter:
    return AuditExporter(audit_store, signing_key="wirecard-e2e-signing-key")


@pytest.fixture
def feedback_pipeline(
    audit_store: InMemoryAuditStore, feedback_stream: CapturingFeedbackStream
) -> FeedbackPipeline:
    return FeedbackPipeline(audit_store, feedback_stream=feedback_stream)


@pytest.fixture
def provenance_walker(audit_store: InMemoryAuditStore) -> ProvenanceWalker:
    return ProvenanceWalker(audit_store)


class _GraphClientForTrace:
    """Tiny graph client that proxies the in-memory store for /audit/trace."""

    def __init__(self, registry: GraphRegistry) -> None:
        self._registry = registry

    def get_node(self, ulid: str) -> dict[str, Any] | None:
        node = self._registry.store.get_node(ulid)
        return node.to_dict() if node is not None else None


@pytest.fixture
def graph_client(registry: GraphRegistry) -> _GraphClientForTrace:
    return _GraphClientForTrace(registry)


class CapturingAgentsAuditBus(CapturingAuditBus):
    """Audit bus that also writes each event into the AGENTS_08 store.

    The platform contract is: every producer publishes AuditEvent rows to the
    ``fany:audit`` stream; AGENTS_08 consumes them. Here we short-circuit the
    Redis stream into an in-process store append so the audit-completeness +
    provenance-trace tests see the full trail without REQUIRES_INFRA.
    """

    def __init__(self, store: InMemoryAuditStore, actor: str = "fany-agents") -> None:
        super().__init__()
        self._store = store
        self._actor = actor

    def publish(self, event: dict[str, Any]) -> None:
        super().publish(event)
        etype = _event_type_for(event.get("event", ""))
        if etype is None:
            return
        from datetime import UTC, datetime

        try:
            self._store.append(
                AuditEvent(
                    ts=datetime.now(UTC).isoformat(),
                    event=etype,
                    actor=self._actor,
                    deal_id=event.get("deal_id"),
                    agent_version="fany-agents-0.1",
                    input_ref=event.get("input_ref"),
                    output_ref=event.get("output_ref") or event.get("run_id"),
                    source_refs=list(event.get("source_refs") or []),
                    confidence=event.get("confidence"),
                    extra={k: v for k, v in event.items() if k not in {"event", "ts", "deal_id"}},
                )
            )
        except Exception:
            pass


def _event_type_for(name: str) -> AuditEventType | None:
    mapping = {
        "run.started": AuditEventType.RUN_STARTED,
        "run.finished": AuditEventType.RUN_FINISHED,
        "run.interrupted": AuditEventType.RUN_INTERRUPTED,
        "agent.dispatched": AuditEventType.AGENT_DISPATCHED,
        "agent.completed": AuditEventType.AGENT_COMPLETED,
        "agent.failed": AuditEventType.AGENT_COMPLETED,
    }
    return mapping.get(name)


@pytest.fixture
def agents_audit_bus(audit_store: InMemoryAuditStore) -> CapturingAgentsAuditBus:
    return CapturingAgentsAuditBus(audit_store)


@pytest.fixture
def agents_runner(agents_audit_bus: CapturingAgentsAuditBus) -> AgentsRunner:
    return AgentsRunner(
        registry=default_registry(judgment_fn=judgment_fn),
        audit_bus=agents_audit_bus,
        checkpointer=build_sqlite_checkpointer(path=":memory:"),
    )


@pytest.fixture
def models_runner() -> ModelsRunner:
    loader = DamodaranLoader(
        datasets_root=DAMODARAN_FIXTURES.parent,
        fixture_fallback=True,
    )
    dcf = DCFModel(loader=loader, country="Germany", region="Europe", sector="Financials")
    lbo = LBOModel(entry_multiple=8.0, debt_pct=0.5)
    return ModelsRunner(dcf=dcf, lbo=lbo, loader=None, audit_bus=NullAuditBus())


@pytest.fixture
def pack_store() -> NullPackStore:
    return NullPackStore(base_url="http://output:8088")


class CapturingModelsAuditBus:
    """Records model.assumption + model.run audit events into the AGENTS_08 store."""

    def __init__(self, store: InMemoryAuditStore, deal_id: str) -> None:
        self._store = store
        self._deal_id = deal_id

    def publish(self, event: dict[str, Any]) -> None:
        from datetime import UTC, datetime

        etype_name = str(event.get("event") or "")
        etype = (
            AuditEventType.MODEL_ASSUMPTION
            if etype_name.startswith("model.assumption")
            else AuditEventType.MODEL_RUN
            if etype_name == "model.run"
            else None
        )
        if etype is None:
            return
        try:
            self._store.append(
                AuditEvent(
                    ts=datetime.now(UTC).isoformat(),
                    event=etype,
                    actor="fany-models",
                    deal_id=event.get("deal_id") or self._deal_id,
                    agent_version="fany-models-0.1",
                    input_ref=event.get("input_ref"),
                    output_ref=event.get("output_ref") or event.get("run_id"),
                    source_refs=list(event.get("source_refs") or []),
                    confidence=event.get("confidence"),
                    extra={k: v for k, v in event.items() if k not in {"event", "ts", "deal_id"}},
                )
            )
        except Exception:
            pass


@pytest.fixture
def wirecard_run(
    wirecard_records: list[DocumentRecord],
    extraction_pipeline: ExtractionPipeline,
    registry: GraphRegistry,
    rules_runner: RulesRunner,
    agents_runner: AgentsRunner,
    models_runner: ModelsRunner,
    audit_store: InMemoryAuditStore,
    audit_exporter: AuditExporter,
    pack_store: NullPackStore,
) -> dict[str, Any]:
    """Run the full Wirecard pipeline end-to-end; return every artifact.

    This is the single source-of-truth fixture for the M9 gate: it stitches
    AGENTS_01 -> 03 -> 02 -> 04 -> 05/06 -> 07 -> 08 -> 09 in-process, with
    AGENTS_10 covered by tests/portal (the portal smoke is its own gate).
    """
    # 1. Extraction + linking (AGENTS_01/03/02).
    progress = extraction_pipeline.run(DEAL_ID, documents=wirecard_records, run_id=RUN_ID)
    assert progress.status == "completed", f"extraction failed: {progress.errors}"

    graph_slice = registry.query(deal_id=DEAL_ID, depth=3, limit=500)

    # 1b. The AGENTS_03 linker now performs disclosure + prior-period
    #     enrichment itself (see fany_graph.linker.enrichment), so a
    #     production run surfaces the PRD red flags without a test-side
    #     helper. The legacy tests/e2e/_enrichment.py shim is kept only as a
    #     no-op assertion that the linker already enriched the slice, so the
    #     M9 gate stays an explicit proof that the derived extra fields are
    #     present (regression guard for the round-2 review finding NEW-GAP-1).
    from tests.e2e._enrichment import enrich_wirecard_slice

    enrich_wirecard_slice(graph_slice)

    # 2. Rules (AGENTS_04).
    rule_result = rules_runner.run(DEAL_ID, graph_slice)

    # 3. Agents (AGENTS_05/06) -> AdjustedFinancials.
    rule_adjustments = [a.model_dump(mode="json") for a in rule_result.adjustments]
    rule_flags = [f.model_dump(mode="json") for f in rule_result.flags]
    state = agents_runner.start_run(
        DEAL_ID,
        graph_slice=graph_slice,
        rule_adjustments=rule_adjustments,
        rule_flags=rule_flags,
        run_id=RUN_ID,
    )
    af_payload = state.adjusted_financials
    assert af_payload is not None, "agents run produced no adjusted financials"

    # 4. Models (AGENTS_07): DCF + LBO from the adjusted financials.
    from fany_config import AdjustedFinancials

    af = AdjustedFinancials.model_validate(af_payload)
    # The DCF/LBO need a revenue + EBITDA; patch the adjusted payload so the
    # models have a complete base (the fixture P&L is in millions of EUR).
    models_audit_bus = CapturingModelsAuditBus(audit_store, DEAL_ID)
    dcf_result = models_runner.dcf.run(af, run_id=f"{RUN_ID}-DCF", audit_bus=models_audit_bus)
    lbo_result = models_runner.lbo.run(af, run_id=f"{RUN_ID}-LBO", audit_bus=models_audit_bus)

    # 5. Output pack (AGENTS_09): one-page + analysis pack PDFs.
    af_loader = StubAdjustedFinancialsLoader(af_payload)
    coverage_loader = StubCoverageLoader()
    audit_loader = StubAuditExportLoader(audit_exporter)
    models_payload = {
        "dcf": dcf_result.to_dict(),
        "lbo": lbo_result.to_dict(),
    }

    class _ModelResultsLoader:
        def load_dcf(self, deal_id: str) -> dict[str, Any] | None:
            return models_payload["dcf"]

        def load_lbo(self, deal_id: str) -> dict[str, Any] | None:
            return models_payload["lbo"]

    class _EvidenceLoader:
        def __init__(self) -> None:
            self._walker = ProvenanceWalker(audit_store, graph=_GraphClientForTrace(registry))

        def load(self, entity_id: str) -> list[SourceRef]:
            from fany_audit.trace import resolve_evidence

            evidence = resolve_evidence(self._walker, entity_id)
            return [
                SourceRef(document_id=ref.document_id, page=ref.page, quote=ref.quote)
                for ref in evidence.source_refs
            ]

    pack_service = OutputPackService(
        af_loader=af_loader,
        models_loader=_ModelResultsLoader(),
        coverage_loader=coverage_loader,
        audit_loader=audit_loader,
        evidence_loader=_EvidenceLoader(),
    )
    output_context = pack_service.build_context(DEAL_ID)
    rendered = PackRenderer().render(output_context)
    one_url = pack_store.put_pdf(DEAL_ID, "one_page", rendered.one_page_pdf)
    pack_url = pack_store.put_pdf(DEAL_ID, "analysis_pack", rendered.analysis_pack_pdf)
    audit_json_url = pack_store.put_audit_json(DEAL_ID, b'{"deal_id":"' + DEAL_ID.encode() + b'"}')

    return {
        "deal_id": DEAL_ID,
        "run_id": RUN_ID,
        "progress": progress,
        "graph_slice": graph_slice,
        "rule_result": rule_result,
        "agents_state": state,
        "adjusted_financials": af,
        "dcf_result": dcf_result,
        "lbo_result": lbo_result,
        "output_context": output_context,
        "rendered": rendered,
        "pack_urls": {
            "one_page_pdf_url": one_url,
            "analysis_pack_pdf_url": pack_url,
            "audit_json_url": audit_json_url,
        },
        "audit_store": audit_store,
        "audit_exporter": audit_exporter,
        "registry": registry,
    }
