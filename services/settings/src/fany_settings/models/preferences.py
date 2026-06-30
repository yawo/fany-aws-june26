"""Pydantic preference sections for the settings service (AGENTS_13).

Each section mirrors the AGENTS_13 ``GET /settings`` / ``PUT /settings/<section>``
contracts. Literal types give FastAPI 422 rejection of invalid enum values
exactly the way AGENTS_13's success criteria require ("Invalid values are
rejected with 422"). Defaults match the documented DB insert defaults so the
first ``GET /settings`` for a brand-new user returns the documented values.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FlagThreshold = Literal["low", "medium", "high"]
AnalysisDepth = Literal["standard", "deep", "comprehensive"]
Currency = Literal["EUR", "USD", "GBP"]
ConfidenceThreshold = Literal["low", "medium", "high"]
PdfLayout = Literal["compact", "full"]
ExcelTemplate = Literal["standard", "custom"]
Theme = Literal["light", "dark", "system"]
DateFormat = Literal["DD/MM/YYYY", "MM/DD/YYYY"]
NumberFormat = Literal["european", "us"]

#: The four sections the storage layer persists. ``Section`` is the type the
#: store keys on; each maps to a :class:`BaseModel` below.
Section = Literal["notifications", "analysis_defaults", "export_formats", "appearance"]


class Notifications(BaseModel):
    """Email/push notification preferences (AGENTS_13 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    email_on_complete: bool = True
    email_on_flag: bool = False
    flag_threshold: FlagThreshold = "high"
    weekly_digest: bool = False
    deal_status_change: bool = True


class AnalysisDefaults(BaseModel):
    """Defaults applied to a new ``POST /agents/run`` (AGENTS_13 §3.1)."""

    model_config = ConfigDict(extra="forbid")

    depth: AnalysisDepth = "standard"
    currency: Currency = "EUR"
    confidence_threshold: ConfidenceThreshold = "medium"
    auto_excel: bool = True
    include_management_agent: bool = True


class ExportFormats(BaseModel):
    """PDF/Excel/audit-JSON output preferences (AGENTS_09 + AGENTS_13 §3)."""

    model_config = ConfigDict(extra="forbid")

    pdf_layout: PdfLayout = "full"
    excel_template: ExcelTemplate = "standard"
    include_audit_json: bool = False


class Appearance(BaseModel):
    """Theme + date/number format preferences (AGENTS_13 §3.2)."""

    model_config = ConfigDict(extra="forbid")

    theme: Theme = "system"
    date_format: DateFormat = "DD/MM/YYYY"
    number_format: NumberFormat = "european"


class Preferences(BaseModel):
    """The full preference envelope returned by ``GET /settings``."""

    model_config = ConfigDict(extra="forbid")

    notifications: Notifications = Field(default_factory=Notifications)
    analysis_defaults: AnalysisDefaults = Field(default_factory=AnalysisDefaults)
    export_formats: ExportFormats = Field(default_factory=ExportFormats)
    appearance: Appearance = Field(default_factory=Appearance)


#: Default per-section payloads (used by the store when seeding a new user).
DEFAULTS: Preferences = Preferences()


__all__ = [
    "AnalysisDefaults",
    "Appearance",
    "ConfidenceThreshold",
    "Currency",
    "DEFAULTS",
    "ExportFormats",
    "FlagThreshold",
    "Notifications",
    "Preferences",
    "Section",
]
