"""Permission resolver tests (AGENTS_17 S5 + S2.4)."""

from __future__ import annotations

from fany_teams import PERMISSIONS, InMemoryTeamsStore, PermissionResolver

from tests.teams.conftest import ADMIN_USER, ANALYST_USER, SEED_ORG_ID


def _seed_team_with_member(store, role):
    team = store.create_team(organization_id=SEED_ORG_ID, name="Team", description=None)
    store.add_member(team_id=team.id, user_id=ANALYST_USER, role=role)
    return team.id, ANALYST_USER


def test_member_has_basic_permissions():
    store = InMemoryTeamsStore()
    resolver = PermissionResolver(store)
    team_id, user_id = _seed_team_with_member(store, "member")
    perms = resolver.get_user_permissions(user_id=user_id, team_id=team_id, org_role="analyst")
    assert "deals.read" in perms
    assert "deals.write" in perms
    assert "analyses.run" in perms
    assert "members.invite" not in perms
    assert "members.remove" not in perms
    assert "deals.delete" not in perms


def test_lead_has_member_management_permissions():
    store = InMemoryTeamsStore()
    resolver = PermissionResolver(store)
    team_id, user_id = _seed_team_with_member(store, "lead")
    perms = resolver.get_user_permissions(user_id=user_id, team_id=team_id, org_role="analyst")
    assert "members.invite" in perms
    assert "members.remove" in perms
    assert "members.manage_role" in perms
    assert "deals.delete" in perms
    assert "documents.delete" in perms


def test_admin_has_all_permissions():
    store = InMemoryTeamsStore()
    resolver = PermissionResolver(store)
    team = store.create_team(organization_id=SEED_ORG_ID, name="Team", description=None)
    perms = resolver.get_user_permissions(user_id=ADMIN_USER, team_id=team.id, org_role="admin")
    assert "deals.delete" in perms
    assert "members.manage_role" in perms
    assert "documents.delete" in perms
    assert set(perms) == set(PERMISSIONS)


def test_non_member_has_no_permissions():
    store = InMemoryTeamsStore()
    resolver = PermissionResolver(store)
    team_a = store.create_team(organization_id=SEED_ORG_ID, name="Team A", description=None)
    team_b = store.create_team(organization_id=SEED_ORG_ID, name="Team B", description=None)
    store.add_member(team_id=team_a.id, user_id=ANALYST_USER, role="lead")
    perms = resolver.get_user_permissions(
        user_id=ANALYST_USER, team_id=team_b.id, org_role="analyst"
    )
    assert perms == []


def test_no_team_context_returns_empty_for_non_admin():
    store = InMemoryTeamsStore()
    resolver = PermissionResolver(store)
    perms = resolver.get_user_permissions(user_id=ANALYST_USER, org_role="analyst")
    assert perms == []


def test_direct_team_grant_adds_permission():
    store = InMemoryTeamsStore()
    resolver = PermissionResolver(store)
    team_id, user_id = _seed_team_with_member(store, "member")
    store.grant_team_permission(team_id=team_id, permission="deals.delete")
    perms = resolver.get_user_permissions(user_id=user_id, team_id=team_id, org_role="analyst")
    assert "deals.delete" in perms


def test_check_permission_short_circuits_for_admin():
    store = InMemoryTeamsStore()
    resolver = PermissionResolver(store)
    assert resolver.check_permission(
        user_id=ADMIN_USER, permission="documents.delete", org_role="admin"
    )


def test_closed_permission_vocabulary_seeded():
    store = InMemoryTeamsStore()
    perms = store.list_permissions()
    names = {p.name for p in perms}
    assert "deals.read" in names
    assert "members.manage_role" in names
    assert "documents.delete" in names
    assert len(names) == 12
