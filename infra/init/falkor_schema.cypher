// Fany financial-entity graph schema (AGENTS_02).
// Idempotent init script for FalkorDB. Safe to re-run: MERGE is idempotent.
//
// FalkorDB uses Cypher with redis-graph semantics. Constraints are created
// once; re-running CREATE CONSTRAINT would error, so we guard with
// IF NOT EXISTS (supported by FalkorDB >= 4.0).
//
// Node labels (additive only across schema versions):
//   Company, ReportingPeriod, Statement, LineItem, Footnote, Disclosure,
//   ManagementStatement, Adjustment, Flag, SourceDocument, ExternalSignal.
//
// Edge types:
//   REPORTS, CONTAINS, QUALIFIES, CONTRADICTS, EXPLAINS, ADJUSTED_TO,
//   SOURCED_FROM, REFERS_TO.

// Unique constraints on ULID for every node label (the write API MERGEs on ulid).
CREATE CONSTRAINT company_ulid_unique IF NOT EXISTS FOR (n:Company) REQUIRE n.ulid IS UNIQUE;
CREATE CONSTRAINT reportingperiod_ulid_unique IF NOT EXISTS FOR (n:ReportingPeriod) REQUIRE n.ulid IS UNIQUE;
CREATE CONSTRAINT statement_ulid_unique IF NOT EXISTS FOR (n:Statement) REQUIRE n.ulid IS UNIQUE;
CREATE CONSTRAINT lineitem_ulid_unique IF NOT EXISTS FOR (n:LineItem) REQUIRE n.ulid IS UNIQUE;
CREATE CONSTRAINT footnote_ulid_unique IF NOT EXISTS FOR (n:Footnote) REQUIRE n.ulid IS UNIQUE;
CREATE CONSTRAINT disclosure_ulid_unique IF NOT EXISTS FOR (n:Disclosure) REQUIRE n.ulid IS UNIQUE;
CREATE CONSTRAINT managementstatement_ulid_unique IF NOT EXISTS FOR (n:ManagementStatement) REQUIRE n.ulid IS UNIQUE;
CREATE CONSTRAINT adjustment_ulid_unique IF NOT EXISTS FOR (n:Adjustment) REQUIRE n.ulid IS UNIQUE;
CREATE CONSTRAINT flag_ulid_unique IF NOT EXISTS FOR (n:Flag) REQUIRE n.ulid IS UNIQUE;
CREATE CONSTRAINT sourcedocument_ulid_unique IF NOT EXISTS FOR (n:SourceDocument) REQUIRE n.ulid IS UNIQUE;
CREATE CONSTRAINT externalsignal_ulid_unique IF NOT EXISTS FOR (n:ExternalSignal) REQUIRE n.ulid IS UNIQUE;

// Lookup indexes for the read API (GET /graph/query filters on these).
CREATE INDEX company_deal_idx IF NOT EXISTS FOR (n:Company) ON (n.deal_id);
CREATE INDEX statement_deal_idx IF NOT EXISTS FOR (n:Statement) ON (n.deal_id);
CREATE INDEX lineitem_deal_idx IF NOT EXISTS FOR (n:LineItem) ON (n.deal_id);
CREATE INDEX lineitem_canonical_idx IF NOT EXISTS FOR (n:LineItem) ON (n.canonical_ifrs);
CREATE INDEX node_source_doc_idx IF NOT EXISTS FOR (n:LineItem) ON (n.source_document_ulid);

// Sanity check: a query against an empty graph returns 0 (success criterion:
// "MATCH (n) RETURN count(n) works").
MATCH (n) RETURN count(n) AS node_count;
