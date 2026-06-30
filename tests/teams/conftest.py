"""Shared fixtures for teams-service tests (AGENTS_17).

Hermetic: in-memory teams store. The teams FastAPI app runs for real so the
/teams/* contracts are genuinely exercised, including the RBAC seam (401
without headers, 403 for non-admin create, 403 for non-member detail).
"""

from __future__ import annotations

import pytest
from fany_teams import InMemoryTeamsStore, create_app
from fastapi.testclient import TestClient

#: Org id shared with the AGENTS_14/15/16 seeds so the teams service agrees on
#: the same default org in dev (mirrors the admin/auth/billing seed ULIDs).
SEED_ORG_ID = "01HK153X000000000000000009"
ADMIN_USER = "01HK153X000000000000000008"  # seeded admin (admin store)
ANALYST_USER = "01HK153X000000000000000010"  # seeded analyst (admin store)


@pytest.fixture
def store() -> InMemoryTeamsStore:
    return InMemoryTeamsStore()


@pytest.fixture
def client(store: InMemoryTeamsStore) -> TestClient:
    app = create_app(store=store)
    return TestClient(app)


def admin_headers(user_id: str = ADMIN_USER, org_id: str = SEED_ORG_ID) -> dict[str, str]:
    return {"X-User-Id": user_id, "X-User-Role": "admin", "X-User-Org": org_id}


def analyst_headers(user_id: str = ANALYST_USER, org_id: str = SEED_ORG_ID) -> dict[str, str]:
    return {"X-User-Id": user_id, "X-User-Role": "analyst", "X-User-Org": org_id}


def lead_headers(team_id: str, user_id: str, org_id: str = SEED_ORG_ID) -> dict[str, str]:
    """Headers for a lead principal (the teams service resolves the role via
    membership; the BFF-stamped role is the org-level role, so a lead is an
    ``analyst`` at the org level + a ``lead`` membership on the team)."""
    return {"X-User-Id": user_id, "X-User-Role": "analyst", "X-User-Org": org_id}


def member_headers(user_id: str, org_id: str = SEED_ORG_ID) -> dict[str, str]:
    return {"X-User-Id": user_id, "X-User-Role": "analyst", "X-User-Org": org_id}


__all__ = [
    "ADMIN_USER",
    "ANALYST_USER",
    "SEED_ORG_ID",
    "admin_headers",
    "analyst_headers",
    "lead_headers",
    "member_headers",
]
