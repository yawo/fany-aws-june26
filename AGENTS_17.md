# AGENTS_17 — Teams

> **Milestone**: M11
> **Depends on**: AGENTS_16 (Billing & MFA)
> **Layer**: L1
> **Owner**: Teams Team

## 1. Scope

Build team management with sub-organizations, team leads, granular permissions, and deal assignment.

## 2. Deliverables

### 2.1 Teams Service (Python)

Location: `services/teams/`

```
services/teams/
  __init__.py
  main.py                 # FastAPI app
  routes/
    __init__.py
    teams.py              # team CRUD
    members.py            # membership management
    deals.py              # team deal assignment
    permissions.py        # permission resolution
  models/
    __init__.py
    team.py
    member.py
    permission.py
  services/
    __init__.py
    team_service.py
    membership_service.py
    permission_resolver.py
  tests/
    test_teams.py
    test_members.py
    test_permissions.py
```

### 2.2 Database Schema

```sql
CREATE TABLE teams (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  organization_id ULID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  name VARCHAR(255) NOT NULL,
  description TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE(organization_id, name)
);

CREATE INDEX idx_teams_org ON teams(organization_id);

CREATE TABLE team_members (
  team_id ULID NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
  user_id ULID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role VARCHAR(50) NOT NULL DEFAULT 'member',
  joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (team_id, user_id)
);

CREATE INDEX idx_team_members_user ON team_members(user_id);

CREATE TABLE permissions (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  name VARCHAR(100) UNIQUE NOT NULL,
  category VARCHAR(50) NOT NULL,
  description TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE role_permissions (
  role_name VARCHAR(50) NOT NULL,
  permission_id ULID NOT NULL REFERENCES permissions(id),
  PRIMARY KEY (role_name, permission_id)
);

CREATE TABLE team_permissions (
  team_id ULID NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
  permission_id ULID NOT NULL REFERENCES permissions(id),
  PRIMARY KEY (team_id, permission_id)
);

-- Add team_id to deals
ALTER TABLE deals ADD COLUMN team_id ULID REFERENCES teams(id) ON DELETE SET NULL;
CREATE INDEX idx_deals_team ON deals(team_id);

-- Seed permissions
INSERT INTO permissions (id, name, category, description) VALUES
  ('01HPERM...', 'deals.read', 'deals', 'View team deals'),
  ('01HPERM...', 'deals.write', 'deals', 'Create and edit team deals'),
  ('01HPERM...', 'deals.delete', 'deals', 'Delete team deals'),
  ('01HPERM...', 'deals.export', 'deals', 'Export deal analysis'),
  ('01HPERM...', 'members.read', 'members', 'View team members'),
  ('01HPERM...', 'members.invite', 'members', 'Invite new team members'),
  ('01HPERM...', 'members.remove', 'members', 'Remove team members'),
  ('01HPERM...', 'members.manage_role', 'members', 'Change member roles'),
  ('01HPERM...', 'analyses.read', 'analyses', 'View analyses'),
  ('01HPERM...', 'analyses.run', 'analyses', 'Run new analyses'),
  ('01HPERM...', 'documents.upload', 'documents', 'Upload documents'),
  ('01HPERM...', 'documents.delete', 'documents', 'Delete documents');

-- Seed role permissions
-- Member role
INSERT INTO role_permissions (role_name, permission_id) VALUES
  ('member', '01HPERM...'),  -- deals.read
  ('member', '01HPERM...'),  -- deals.write
  ('member', '01HPERM...'),  -- deals.export
  ('member', '01HPERM...'),  -- analyses.read
  ('member', '01HPERM...'),  -- analyses.run
  ('member', '01HPERM...'),  -- documents.upload;
-- Lead role (member + member management)
INSERT INTO role_permissions (role_name, permission_id) VALUES
  ('lead', '01HPERM...'),  -- deals.read
  ('lead', '01HPERM...'),  -- deals.write
  ('lead', '01HPERM...'),  -- deals.delete
  ('lead', '01HPERM...'),  -- deals.export
  ('lead', '01HPERM...'),  -- members.read
  ('lead', '01HPERM...'),  -- members.invite
  ('lead', '01HPERM...'),  -- members.remove
  ('lead', '01HPERM...'),  -- members.manage_role
  ('lead', '01HPERM...'),  -- analyses.read
  ('lead', '01HPERM...'),  -- analyses.run
  ('lead', '01HPERM...'),  -- documents.upload
  ('lead', '01HPERM...'); -- documents.delete
```

### 2.3 API Endpoints

#### Team Management

```
GET  /teams
  Response: {
    teams: [
      {
        id: ulid,
        name: str,
        description: str | null,
        member_count: int,
        deal_count: int,
        my_role: "member" | "lead" | null
      }
    ]
  }

POST /teams
  Body: {
    name: str,
    description: str | null
  }
  Response: { id: ulid, name: str }

GET  /teams/{id}
  Response: {
    id: ulid,
    name: str,
    description: str | null,
    organization_id: ulid,
    created_at: datetime,
    members: [
      {
        user_id: ulid,
        name: str,
        email: str,
        role: "member" | "lead",
        joined_at: datetime
      }
    ],
    deal_count: int,
    my_role: str,
    my_permissions: [str]
  }

PUT /teams/{id}
  Body: { name: str, description: str | null }
  Response: { success: true }

DELETE /teams/{id}
  Response: { success: true }
```

#### Team Membership

```
GET  /teams/{id}/members
  Response: {
    members: [
      {
        user_id: ulid,
        name: str,
        email: str,
        avatar_url: str | null,
        role: "member" | "lead",
        joined_at: datetime,
        last_active_at: datetime | null
      }
    ],
    total: int
  }

POST /teams/{id}/members
  Body: {
    user_id: ulid,
    role: "member" | "lead"
  }
  Response: { success: true, joined_at: datetime }

PUT /teams/{id}/members/{user_id}
  Body: { role: "member" | "lead" }
  Response: { success: true }

DELETE /teams/{id}/members/{user_id}
  Response: { success: true }

GET  /teams/{id}/members/available
  Response: {
    users: [
      {
        id: ulid,
        name: str,
        email: str,
        is_member: bool
      }
    ]
  }
```

#### Team Deals

```
GET  /teams/{id}/deals
  Response: {
    deals: [
      {
        id: ulid,
        company_name: str,
        status: str,
        created_at: datetime,
        assigned_by: { name: str },
        analysis_count: int
      }
    ]
  }

POST /teams/{id}/deals
  Body: { deal_ids: [ulid] }
  Response: { assigned_count: int }

DELETE /teams/{id}/deals/{deal_id}
  Response: { success: true }
```

### 2.4 Permission Resolution

```python
# services/teams/services/permission_resolver.py
from typing import List

class PermissionResolver:
    def __init__(self, db):
        self.db = db
    
    async def get_user_permissions(
        self, 
        user_id: str, 
        team_id: str = None
    ) -> List[str]:
        """
        Resolve effective permissions for a user.
        
        Order of precedence:
        1. Organization-level role (admin has all permissions)
        2. Team-level role + role-based permissions
        3. Direct team-level permission grants
        """
        user = await self.get_user(user_id)
        
        # Admin has all permissions
        if user.role == "admin":
            return await self.get_all_permissions()
        
        # If no team context, return basic org-level permissions
        if not team_id:
            return self._get_org_permissions(user)
        
        # Get team membership
        membership = await self.get_team_membership(user_id, team_id)
        if not membership:
            return []
        
        # Get role-based permissions
        role_perms = await self.get_role_permissions(membership.role)
        
        # Get direct team grants
        team_perms = await self.get_team_permissions(team_id)
        
        # Merge and return
        return list(set(role_perms + team_perms))
    
    async def check_permission(
        self, 
        user_id: str, 
        permission: str,
        team_id: str = None
    ) -> bool:
        permissions = await self.get_user_permissions(user_id, team_id)
        return permission in permissions
```

### 2.5 Middleware Integration

```python
# Extend AGENTS_15 middleware
from services.teams.middleware import require_team_permission

@router.post("/teams/{team_id}/members")
async def add_member(
    team_id: str,
    body: AddMemberRequest,
    user = Depends(require_team_permission("members.invite"))
):
    ...
```

### 2.6 Portal UI Components

```
portal/src/routes/teams/
  +page.svelte             # team list
  +page.ts
  [id]/
    +page.svelte           # team detail
    components/
      TeamHeader.svelte
      MembersTable.svelte
      DealsTable.svelte
      AddMemberModal.svelte
      ChangeRoleModal.svelte
  new/
    +page.svelte           # create team

portal/src/lib/
  permissions.ts           # permission checking utilities
```

**Permission Guard Usage**:
```svelte
<!-- portal/src/routes/teams/[id]/+page.svelte -->
<script>
  import { hasPermission } from '$lib/permissions';
  import { page } from '$app/stores';
  
  $: canInvite = hasPermission($page.data.myPermissions, 'members.invite');
</script>

{#if canInvite}
  <button on:click={openInviteModal}>Invite Member</button>
{/if}
```

### 2.7 Team Selector Component

For deal assignment and filtering:

```svelte
<!-- portal/src/lib/components/TeamSelector.svelte -->
<script>
  export let selectedTeamId: string | null = null;
  export let onChange: (teamId: string) => void;
  
  const { teams } = await fetch('/api/teams').then(r => r.json());
</script>

<select bind:value={selectedTeamId} on:change={() => onChange(selectedTeamId)}>
  <option value={null}>All deals</option>
  {#each teams as team}
    <option value={team.id}>{team.name} ({team.member_count} members)</option>
  {/each}
</select>
```

## 3. Integration Points

| System | Integration |
| :-- | :-- |
| AGENTS_01 (Ingestion) | Documents inherit deal's team_id |
| AGENTS_06 (Agents) | Analyses inherit deal's team_id |
| AGENTS_08 (Audit) | Team actions emit audit events |
| AGENTS_12 (Dashboard) | Filter pipeline by team |
| AGENTS_14 (Admin) | Manage teams across org |
| AGENTS_15 (Auth) | Permission checks include team context |

## 4. Environment Variables

```
TEAMS_DATABASE_URL=postgresql://fany:password@postgres:5432/fany
```

## 5. Tests

```python
# tests/test_teams.py
def test_create_team(client, user):
    resp = client.post("/teams", json={
        "name": "M&A Team",
        "description": "Mergers and acquisitions focus"
    })
    assert resp.status_code == 200
    assert resp.json()["name"] == "M&A Team"

def test_list_teams(client, org_with_teams):
    resp = client.get("/teams")
    assert resp.status_code == 200
    assert len(resp.json()["teams"]) >= 1

def test_only_admin_can_create_team(analyst_client):
    resp = analyst_client.post("/teams", json={
        "name": "New Team"
    })
    assert resp.status_code == 403

# tests/test_members.py
def test_add_member(client, team, user):
    resp = client.post(f"/teams/{team.id}/members", json={
        "user_id": user.id,
        "role": "member"
    })
    assert resp.status_code == 200

def test_lead_can_add_member(lead_client, team, user):
    resp = lead_client.post(f"/teams/{team.id}/members", json={
        "user_id": user.id,
        "role": "member"
    })
    assert resp.status_code == 200

def test_member_cannot_add_member(member_client, team, user):
    resp = member_client.post(f"/teams/{team.id}/members", json={
        "user_id": user.id,
        "role": "member"
    })
    assert resp.status_code == 403

def test_change_member_role(client, team, member_user):
    resp = client.put(f"/teams/{team.id}/members/{member_user.id}", json={
        "role": "lead"
    })
    assert resp.status_code == 200
    
    # Verify role changed
    members = client.get(f"/teams/{team.id}/members").json()["members"]
    member = next(m for m in members if m["user_id"] == member_user.id)
    assert member["role"] == "lead"

def test_remove_member(client, team, member_user):
    resp = client.delete(f"/teams/{team.id}/members/{member_user.id}")
    assert resp.status_code == 200
    
    # Verify removed
    members = client.get(f"/teams/{team.id}/members").json()["members"]
    assert not any(m["user_id"] == member_user.id for m in members)

# tests/test_permissions.py
def test_member_has_basic_permissions(user, team):
    resolver = PermissionResolver(db)
    perms = resolver.get_user_permissions(user.id, team.id)
    assert "deals.read" in perms
    assert "members.invite" not in perms

def test_lead_has_member_management_permissions(lead_user, team):
    resolver = PermissionResolver(db)
    perms = resolver.get_user_permissions(lead_user.id, team.id)
    assert "members.invite" in perms
    assert "members.remove" in perms

def test_admin_has_all_permissions(admin_user, team):
    resolver = PermissionResolver(db)
    perms = resolver.get_user_permissions(admin_user.id, team.id)
    assert "deals.delete" in perms
    assert "members.manage_role" in perms

def test_non_member_has_no_permissions(user, other_team):
    resolver = PermissionResolver(db)
    perms = resolver.get_user_permissions(user.id, other_team.id)
    assert len(perms) == 0

# tests/test_deals.py
def test_assign_deals_to_team(client, team, deals):
    resp = client.post(f"/teams/{team.id}/deals", json={
        "deal_ids": [d.id for d in deals]
    })
    assert resp.json()["assigned_count"] == len(deals)
    
    # Verify assignment
    team_deals = client.get(f"/teams/{team.id}/deals").json()["deals"]
    assert len(team_deals) == len(deals)

def test_member_can_only_view_team_deals(member_client, team, team_deal, other_deal):
    # Can see team deal
    resp = member_client.get(f"/deals/{team_deal.id}")
    assert resp.status_code == 200
    
    # Cannot see other team's deal
    resp = member_client.get(f"/deals/{other_deal.id}")
    assert resp.status_code == 403
```

## 6. Success Criteria

- [ ] `docker compose up` brings teams service online
- [ ] `/healthz` returns 200
- [ ] Admin can create teams
- [ ] Lead can add/remove members
- [ ] Member can view team members
- [ ] Role permissions correctly assigned
- [ ] Permission resolver returns correct permissions
- [ ] Deals can be assigned to teams
- [ ] Non-members cannot access team resources
- [ ] Dashboard filters by team
- [ ] Portal renders team pages with all functionality
- [ ] Team selector component works in deal creation
