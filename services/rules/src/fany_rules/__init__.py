"""fany-rules: versioned, auditable rules engine (Layer 4, AGENTS_04).

Owns the CFI base rule pack, the SEC/ESMA ingestion pipeline, the execution
engine that emits Adjustment[] + Flag[] for AGENTS_06/09, and the practitioner
feedback loop that stages new rule versions for AGENTS_08.

DSL decision: Python DSL with declarative YAML manifests — see
``docs/rules_dsl_decision.md`` (M4 gate).
"""

from fany_rules.api import create_app
from fany_rules.confidence import compute_confidence, data_quality_signal
from fany_rules.consumer import (
    FEEDBACK_STREAM,
    FeedbackConsumer,
    NullFeedbackConsumer,
    RedisFeedbackConsumer,
    build_feedback_consumer,
)
from fany_rules.evaluator import AuditEvent, Engine, RunResult
from fany_rules.operators import REGISTRY, Context, evaluate
from fany_rules.pack import default_data_root, load_manifest, load_pack
from fany_rules.rule import (
    Adjustment,
    FeedbackRecord,
    FeedbackRequest,
    Flag,
    Release,
    Rule,
    RuleAction,
    RuleActionType,
    RuleSource,
    RuleStatus,
)
from fany_rules.runner import (
    AuditBus,
    NullAuditBus,
    NullFeedbackStream,
    RedisFeedbackStream,
    RedisStreamAuditBus,
    RulesRunner,
)
from fany_rules.sec_esma import RuleCandidate, parse_esma_decision, parse_sec_letter
from fany_rules.sec_ingest import DEFAULT_CORPUS_ROOT, ingest_sec_batch, ingest_sec_corpus
from fany_rules.store import InMemoryRuleStore, PostgresRuleStore, RuleStore, build_store
from fany_rules.training import build_training_records, export_enabled, to_jsonl

__all__ = [
    "Adjustment",
    "FeedbackConsumer",
    "AuditBus",
    "AuditEvent",
    "Context",
    "Engine",
    "FEEDBACK_STREAM",
    "FeedbackRecord",
    "FeedbackRequest",
    "Flag",
    "InMemoryRuleStore",
    "NullAuditBus",
    "NullFeedbackConsumer",
    "NullFeedbackStream",
    "PostgresRuleStore",
    "RedisFeedbackConsumer",
    "RedisFeedbackStream",
    "RedisStreamAuditBus",
    "Release",
    "Rule",
    "RuleAction",
    "RuleActionType",
    "RuleCandidate",
    "RuleSource",
    "RuleStatus",
    "RuleStore",
    "RunResult",
    "RulesRunner",
    "DEFAULT_CORPUS_ROOT",
    "REGISTRY",
    "build_feedback_consumer",
    "build_store",
    "build_training_records",
    "compute_confidence",
    "create_app",
    "data_quality_signal",
    "default_data_root",
    "evaluate",
    "export_enabled",
    "ingest_sec_batch",
    "ingest_sec_corpus",
    "load_manifest",
    "load_pack",
    "parse_esma_decision",
    "parse_sec_letter",
    "to_jsonl",
]
