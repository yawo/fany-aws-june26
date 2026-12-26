"""Deterministic account mapping (DD Milestone 7).

Rules only, versioned in code (``map-v1``); no fuzzy matching, no LLM:
exact account-code prefix (French PCG classes where the category is safe)
at confidence 1.0, exact normalized label at 0.9, label prefix at 0.8.
Below 0.7 / unmapped rows go to the review queue ordered by absolute
amount descending. Canonical names are only assigned where the prefix or
label is unambiguous, and are validated against the IFRS vocabulary by the
contract. Balance-sheet tie-outs use categories, never a canonical
``TotalAssets`` subtotal.
"""

from __future__ import annotations

import unicodedata
from decimal import Decimal

from fany_config.reconciliation import (
    MAPPING_VERSION,
    AccountMapping,
    MappingStatus,
    NormalizedRecord,
    RowType,
)

# Longest prefix wins. (prefix, category, canonical-or-None)
_CODE_RULES: tuple[tuple[str, str, str | None], ...] = (
    ("101", "equity", "SubscribedCapital"),
    ("104", "equity", "SharePremium"),
    ("106", "equity", "OtherReserves"),
    ("110", "equity", "RetainedEarnings"),
    ("119", "equity", "RetainedEarnings"),
    ("120", "equity", None),
    ("129", "equity", None),
    ("13", "equity", None),
    ("14", "equity", None),
    ("15", "liabilities", None),
    ("164", "liabilities", None),
    ("16", "liabilities", None),
    ("17", "liabilities", None),
    ("10", "equity", None),
    ("11", "equity", None),
    ("12", "equity", None),
    ("20", "assets", "IntangibleAssets"),
    ("21", "assets", "PropertyPlantAndEquipment"),
    ("22", "assets", None),
    ("23", "assets", None),
    ("26", "assets", None),
    ("27", "assets", None),
    ("28", "assets", "AccumulatedDepreciation"),
    ("29", "assets", None),
    ("31", "assets", "RawMaterials"),
    ("32", "assets", None),
    ("33", "assets", None),
    ("35", "assets", "FinishedGoods"),
    ("37", "assets", "Inventories"),
    ("39", "assets", None),
    ("3", "assets", "Inventories"),
    ("401", "liabilities", "TradePayables"),
    ("403", "liabilities", "TradePayables"),
    ("404", "liabilities", "OtherPayables"),
    ("408", "liabilities", "TradePayables"),
    ("411", "assets", "TradeReceivables"),
    ("413", "assets", "TradeReceivables"),
    ("416", "assets", "TradeReceivables"),
    ("418", "assets", "TradeReceivables"),
    ("419", "liabilities", "ContractLiabilities"),
    ("421", "liabilities", "OtherPayables"),
    ("428", "liabilities", "OtherPayables"),
    ("431", "liabilities", "OtherPayables"),
    ("438", "liabilities", "OtherPayables"),
    ("444", "liabilities", "TaxPayables"),
    ("445", "assets", None),
    ("447", "liabilities", "TaxPayables"),
    ("455", "liabilities", None),
    ("467", "assets", "OtherReceivables"),
    ("486", "assets", "PrepaidExpenses"),
    ("487", "liabilities", "ContractLiabilities"),
    ("491", "assets", None),
    ("40", "liabilities", "TradePayables"),
    ("41", "assets", "TradeReceivables"),
    ("42", "liabilities", None),
    ("43", "liabilities", None),
    ("44", "liabilities", None),
    ("45", "liabilities", None),
    ("48", "assets", None),
    ("49", "assets", None),
    ("512", "assets", "CashAndCashEquivalents"),
    ("53", "assets", "CashAndCashEquivalents"),
    ("54", "assets", None),
    ("50", "assets", None),
    ("51", "assets", "CashAndCashEquivalents"),
    ("58", "assets", None),
    ("601", "expenses", "CostOfMaterials"),
    ("602", "expenses", "CostOfMaterials"),
    ("603", "expenses", "CostOfSales"),
    ("604", "expenses", "CostOfServices"),
    ("605", "expenses", "CostOfServices"),
    ("606", "expenses", "CostOfMaterials"),
    ("607", "expenses", "CostOfSales"),
    ("61", "expenses", "OtherOperatingExpense"),
    ("62", "expenses", "OtherOperatingExpense"),
    ("63", "expenses", "OtherOperatingExpense"),
    ("641", "expenses", "PersonnelExpense"),
    ("645", "expenses", "PersonnelExpense"),
    ("64", "expenses", "PersonnelExpense"),
    ("65", "expenses", "OtherOperatingExpense"),
    ("661", "expenses", "InterestExpense"),
    ("66", "expenses", "FinancialExpense"),
    ("67", "expenses", "OtherOperatingExpense"),
    ("681", "expenses", "DepreciationAndAmortisation"),
    ("68", "expenses", "DepreciationAndAmortisation"),
    ("69", "expenses", "IncomeTaxExpense"),
    ("60", "expenses", "CostOfSales"),
    ("701", "revenue", "SalesRevenue"),
    ("706", "revenue", "Revenue"),
    ("707", "revenue", "SalesRevenue"),
    ("708", "revenue", "OtherOperatingIncome"),
    ("709", "revenue", None),
    ("713", "revenue", None),
    ("72", "revenue", None),
    ("74", "revenue", "OtherOperatingIncome"),
    ("75", "revenue", "OtherOperatingIncome"),
    ("761", "revenue", "FinancialIncome"),
    ("76", "revenue", "FinancialIncome"),
    ("77", "revenue", "OtherOperatingIncome"),
    ("78", "revenue", None),
    ("79", "revenue", None),
    ("70", "revenue", "Revenue"),
    ("2", "assets", None),
    ("5", "assets", None),
    ("6", "expenses", None),
    ("7", "revenue", None),
)

# Exact normalized label -> (category, canonical-or-None)
_LABEL_RULES: dict[str, tuple[str, str | None]] = {
    "cash": ("assets", "CashAndCashEquivalents"),
    "cash and cash equivalents": ("assets", "CashAndCashEquivalents"),
    "tresorerie": ("assets", "CashAndCashEquivalents"),
    "banque": ("assets", "CashAndCashEquivalents"),
    "trade receivables": ("assets", "TradeReceivables"),
    "receivables": ("assets", "TradeReceivables"),
    "clients": ("assets", "TradeReceivables"),
    "inventories": ("assets", "Inventories"),
    "inventory": ("assets", "Inventories"),
    "stock": ("assets", "Inventories"),
    "stocks": ("assets", "Inventories"),
    "property plant and equipment": ("assets", "PropertyPlantAndEquipment"),
    "immobilisations corporelles": ("assets", "PropertyPlantAndEquipment"),
    "intangible assets": ("assets", "IntangibleAssets"),
    "immobilisations incorporelles": ("assets", "IntangibleAssets"),
    "goodwill": ("assets", "Goodwill"),
    "total assets": ("assets", "TotalAssets"),
    "trade payables": ("liabilities", "TradePayables"),
    "payables": ("liabilities", "TradePayables"),
    "fournisseurs": ("liabilities", "TradePayables"),
    "borrowings": ("liabilities", None),
    "debt": ("liabilities", None),
    "emprunts": ("liabilities", None),
    "share capital": ("equity", "SubscribedCapital"),
    "capital social": ("equity", "SubscribedCapital"),
    "capital": ("equity", "SubscribedCapital"),
    "retained earnings": ("equity", "RetainedEarnings"),
    "report a nouveau": ("equity", "RetainedEarnings"),
    "reserves": ("equity", "OtherReserves"),
    "total equity": ("equity", "TotalEquity"),
    "revenue": ("revenue", "Revenue"),
    "sales": ("revenue", "SalesRevenue"),
    "chiffre d'affaires": ("revenue", "Revenue"),
    "personnel expense": ("expenses", "PersonnelExpense"),
    "charges de personnel": ("expenses", "PersonnelExpense"),
    "depreciation": ("expenses", "DepreciationAndAmortisation"),
    "interest expense": ("expenses", "InterestExpense"),
    "cost of sales": ("expenses", "CostOfSales"),
}


def _normalize_label(label: str) -> str:
    decomposed = unicodedata.normalize("NFKD", label.strip().lower())
    ascii_label = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(ascii_label.replace("_", " ").split())


def map_record(record: NormalizedRecord) -> AccountMapping:
    """Map one record deterministically; unmapped stays visible."""

    def build(
        *,
        canonical: str | None = None,
        category: str | None = None,
        rule_id: str | None = None,
        confidence: float = 0.0,
        status: MappingStatus = MappingStatus.UNMAPPED,
    ) -> AccountMapping:
        return AccountMapping(
            record_id=record.id,
            source_account_code=record.account_code,
            source_account_label=record.account_label,
            amount=record.amount,
            canonical=canonical,
            category=category,
            rule_id=rule_id,
            mapping_version=MAPPING_VERSION,
            confidence=confidence,
            status=status,
        )

    if record.account_code:
        code = record.account_code.strip()
        matches = [rule for rule in _CODE_RULES if code.startswith(rule[0])]
        if matches:
            prefix, category, canonical = max(matches, key=lambda rule: len(rule[0]))
            return build(
                canonical=canonical,
                category=category,
                rule_id=f"pcg:{prefix}",
                confidence=1.0,
                status=MappingStatus.MAPPED,
            )
    label = _normalize_label(record.account_label)
    if label in _LABEL_RULES:
        category, canonical = _LABEL_RULES[label]
        return build(
            canonical=canonical,
            category=category,
            rule_id=f"label_exact:{label}",
            confidence=0.9,
            status=MappingStatus.MAPPED,
        )
    prefix_matches = [key for key in _LABEL_RULES if label.startswith(key + " ")]
    if prefix_matches:
        key = max(prefix_matches, key=len)
        category, canonical = _LABEL_RULES[key]
        return build(
            canonical=canonical,
            category=category,
            rule_id=f"label_prefix:{key}",
            confidence=0.8,
            status=MappingStatus.MAPPED,
        )
    return build()


def map_records(records: list[NormalizedRecord]) -> list[AccountMapping]:
    return [map_record(record) for record in records]


def review_queue(
    records: list[NormalizedRecord], mappings: list[AccountMapping]
) -> list[AccountMapping]:
    """Unmapped / low-confidence detail mappings, |amount| descending."""
    detail_ids = {r.id for r in records if r.row_type is RowType.DETAIL}
    queue = [
        m
        for m in mappings
        if m.record_id in detail_ids
        and (m.status is not MappingStatus.MAPPED or m.confidence < 0.7)
    ]
    return sorted(
        queue,
        key=lambda m: abs(Decimal(m.amount)) if m.amount is not None else Decimal(0),
        reverse=True,
    )


__all__ = ["map_record", "map_records", "review_queue"]
