# AGENTS_15 — Auth & RBAC

> **Milestone**: M8.5
> **Depends on**: AGENTS_10 (Portal)
> **Layer**: L0
> **Owner**: Auth Team

## 1. Scope

Build authentication with email/password, Google OAuth, JWT session management, and role-based access control.

## 2. Deliverables

### 2.1 Auth Service (Python)

Location: `services/auth/`

```
services/auth/
  __init__.py
  main.py                 # FastAPI app
  routes/
    __init__.py
    session.py            # login, logout, refresh, me
    password.py           # forgot, reset
    google.py             # OAuth flow
    register.py           # self-registration (if enabled)
  models/
    __init__.py
    user.py
    session.py
    token.py
  services/
    __init__.py
    password_service.py   # hash, verify
    jwt_service.py        # create, verify, refresh
    google_oauth.py       # OAuth exchange
    session_service.py    # create, validate, revoke
  middleware/
    __init__.py
    auth_middleware.py    # extract and validate JWT
    rbac_middleware.py    # role and permission checks
  tests/
    test_session.py
    test_google_oauth.py
    test_rbac.py
```

### 2.2 Database Schema

```sql
CREATE TABLE users (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  email VARCHAR(255) UNIQUE NOT NULL,
  name VARCHAR(255),
  password_hash VARCHAR(255),
  role VARCHAR(50) NOT NULL DEFAULT 'analyst',
  organization_id ULID REFERENCES organizations(id),
  auth_provider VARCHAR(50) NOT NULL DEFAULT 'email',
  provider_id VARCHAR(255),
  avatar_url VARCHAR(500),
  status VARCHAR(50) NOT NULL DEFAULT 'pending',
  last_login_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE sessions (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  user_id ULID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  refresh_token_hash VARCHAR(255) NOT NULL,
  user_agent TEXT,
  ip_address INET,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_sessions_user ON sessions(user_id);
CREATE INDEX idx_sessions_expires ON sessions(expires_at);

CREATE TABLE password_resets (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  user_id ULID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash VARCHAR(255) NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  used_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE organizations (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  name VARCHAR(255) NOT NULL,
  slug VARCHAR(100) UNIQUE NOT NULL,
  license_tier VARCHAR(50) NOT NULL DEFAULT 'starter',
  deal_credits_remaining INTEGER NOT NULL DEFAULT 3,
  deal_credits_reset_at TIMESTAMPTZ,
  features JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 2.3 API Endpoints

#### Session Management

```
POST /auth/login
  Body: {
    email: str,
    password: str
  }
  Response: {
    access_token: str,
    refresh_token: str,
    token_type: "bearer",
    expires_in: 900,
    user: {
      id: ulid,
      email: str,
      name: str,
      role: str,
      organization_id: ulid,
      organization_name: str
    }
  }

POST /auth/logout
  Headers: Authorization: Bearer <access_token>
  Body: { refresh_token: str }
  Response: { success: true }

POST /auth/refresh
  Body: { refresh_token: str }
  Response: {
    access_token: str,
    refresh_token: str,
    token_type: "bearer",
    expires_in: 900
  }

GET  /auth/me
  Headers: Authorization: Bearer <access_token>
  Response: {
    id: ulid,
    email: str,
    name: str,
    role: str,
    organization_id: ulid,
    organization_name: str,
    permissions: [str]
  }
```

#### Password Management

```
POST /auth/forgot-password
  Body: { email: str }
  Response: { reset_sent: bool }

POST /auth/reset-password
  Body: {
    token: str,
    new_password: str
  }
  Response: { success: true }

POST /auth/change-password
  Headers: Authorization: Bearer <access_token>
  Body: {
    current_password: str,
    new_password: str
  }
  Response: { success: true }
```

#### Google OAuth

```
GET  /auth/google
  Response: 302 Redirect to Google OAuth consent

GET  /auth/google/callback?code=...&state=...
  Response: {
    access_token: str,
    refresh_token: str,
    token_type: "bearer",
    expires_in: 900,
    user: {...},
    is_new_user: bool
  }

POST /auth/google/mobile
  Body: { id_token: str }
  Response: {
    access_token: str,
    refresh_token: str,
    ...
  }
```

### 2.4 JWT Structure

**Access Token Claims**:
```json
{
  "sub": "user_ulid",
  "email": "user@example.com",
  "role": "analyst",
  "org_id": "org_ulid",
  "permissions": ["read:deals", "write:deals", "read:analyses"],
  "iat": 1234567890,
  "exp": 1234568790
}
```

**Token Configuration**:
- Access token expiry: 15 minutes
- Refresh token expiry: 7 days
- Signing algorithm: RS256 (RSA) or HS256 (HMAC with secret)

### 2.5 Permission System

**Permissions by Role**:

| Permission | Analyst | Admin |
| :-- | :-- | :-- |
| `read:own_profile` | ✓ | ✓ |
| `write:own_profile` | ✓ | ✓ |
| `read:own_org` | ✓ | ✓ |
| `read:deals` | ✓ | ✓ |
| `write:deals` | ✓ | ✓ |
| `read:analyses` | ✓ | ✓ |
| `read:own_settings` | ✓ | ✓ |
| `write:own_settings` | ✓ | ✓ |
| `read:all_orgs` | ✗ | ✓ |
| `write:orgs` | ✗ | ✓ |
| `read:all_users` | ✗ | ✓ |
| `write:users` | ✗ | ✓ |
| `manage:licenses` | ✗ | ✓ |
| `manage:features` | ✗ | ✓ |
| `read:audit_logs` | ✗ | ✓ |
| `manage:system` | ✗ | ✓ |

### 2.6 Middleware

```python
# middleware/auth_middleware.py
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer
from services.auth.jwt_service import verify_token

security = HTTPBearer()

async def get_current_user(
    request: Request,
    credentials = Depends(security)
) -> dict:
    token = credentials.credentials
    payload = verify_token(token)
    if not payload:
        raise HTTPException(401, "Invalid or expired token")
    return payload

async def get_optional_user(
    request: Request,
    credentials = Depends(security, use_cache=False)
) -> dict | None:
    if not credentials:
        return None
    return verify_token(credentials.credentials)
```

```python
# middleware/rbac_middleware.py
from fastapi import Depends, HTTPException

def require_permission(permission: str):
    async def checker(user = Depends(get_current_user)):
        if permission not in user.get("permissions", []):
            raise HTTPException(403, f"Missing permission: {permission}")
        return user
    return checker

def require_role(role: str):
    async def checker(user = Depends(get_current_user)):
        if user["role"] != role and user["role"] != "admin":
            raise HTTPException(403, f"Requires role: {role}")
        return user
    return checker

def require_org_access(org_id_param: str = "org_id"):
    async def checker(
        request: Request,
        user = Depends(get_current_user)
    ):
        target_org_id = request.path_params.get(org_id_param)
        if user["role"] != "admin" and user["org_id"] != target_org_id:
            raise HTTPException(403, "Cannot access other organization's resources")
        return user
    return checker
```

### 2.7 Portal Auth Integration

Location: `portal/src/lib/auth/`

```
portal/src/lib/auth/
  index.ts                # auth store, login, logout, refresh
  session.ts              # session management
  tokens.ts               # token storage (localStorage or memory)
  guards.ts               # route guards
```

**Auth Store (Svelte)**:
```typescript
// portal/src/lib/auth/index.ts
import { writable } from 'svelte/store';

interface User {
  id: string;
  email: string;
  name: string;
  role: string;
  organization_id: string;
  permissions: string[];
}

interface AuthState {
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;
}

function createAuthStore() {
  const { subscribe, set, update } = writable<AuthState>({
    user: null,
    isAuthenticated: false,
    isLoading: true
  });

  return {
    subscribe,
    async login(email: string, password: string) {
      const resp = await fetch('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password })
      });
      if (!resp.ok) throw new Error('Login failed');
      const data = await resp.json();
      set({ user: data.user, isAuthenticated: true, isLoading: false });
      localStorage.setItem('refresh_token', data.refresh_token);
    },
    async logout() {
      await fetch('/api/auth/logout', { method: 'POST' });
      set({ user: null, isAuthenticated: false, isLoading: false });
      localStorage.removeItem('refresh_token');
    },
    async refresh() {
      const refreshToken = localStorage.getItem('refresh_token');
      if (!refreshToken) {
        set({ user: null, isAuthenticated: false, isLoading: false });
        return;
      }
      try {
        const resp = await fetch('/api/auth/refresh', {
          method: 'POST',
          body: JSON.stringify({ refresh_token: refreshToken })
        });
        const data = await resp.json();
        set({ user: data.user, isAuthenticated: true, isLoading: false });
      } catch {
        set({ user: null, isAuthenticated: false, isLoading: false });
      }
    }
  };
}

export const auth = createAuthStore();
```

**Route Guards**:
```typescript
// portal/src/lib/auth/guards.ts
import { auth } from './index';
import { redirect } from '@sveltejs/kit';

export function requireAuth() {
  if (!$auth.isAuthenticated) {
    throw redirect(302, '/login');
  }
}

export function requireRole(role: string) {
  requireAuth();
  if ($auth.user.role !== role && $auth.user.role !== 'admin') {
    throw redirect(302, '/unauthorized');
  }
}
```

### 2.8 Login Page UI

```
portal/src/routes/login/
  +page.svelte
  components/
    LoginForm.svelte
    GoogleSignInButton.svelte
```

## 3. Google OAuth Integration

### 3.1 Configuration

```python
# services/auth/services/google_oauth.py
from authlib.integrations.starlette_client import OAuth

oauth = OAuth()
oauth.register(
    name='google',
    client_id=settings.GOOGLE_CLIENT_ID,
    client_secret=settings.GOOGLE_CLIENT_SECRET,
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'}
)
```

### 3.2 OAuth Flow

```python
@router.get("/auth/google")
async def google_login(request: Request):
    redirect_uri = settings.GOOGLE_REDIRECT_URI
    return await oauth.google.authorize_redirect(request, redirect_uri)

@router.get("/auth/google/callback")
async def google_callback(request: Request):
    token = await oauth.google.authorize_access_token(request)
    userinfo = token.get('userinfo')
    
    if not userinfo:
        raise HTTPException(400, "Failed to get user info")
    
    # Verify token claims
    if userinfo['iss'] not in ['accounts.google.com', 'https://accounts.google.com']:
        raise HTTPException(400, "Invalid issuer")
    if userinfo['aud'] != settings.GOOGLE_CLIENT_ID:
        raise HTTPException(400, "Invalid audience")
    
    # Find or create user
    user = await find_or_create_user(
        email=userinfo['email'],
        name=userinfo.get('name'),
        provider='google',
        provider_id=userinfo['sub'],
        avatar_url=userinfo.get('picture')
    )
    
    # Issue tokens
    access_token = create_access_token(user)
    refresh_token = await create_session(user.id, request)
    
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "user": user_to_dict(user)
    }
```

### 3.3 Domain Validation (Optional)

```python
def validate_email_domain(email: str, org: Organization) -> bool:
    if not org.allowed_domains:
        return True  # No restriction
    
    domain = email.split('@')[1]
    return domain in org.allowed_domains
```

## 4. Environment Variables

```
# Auth
AUTH_JWT_SECRET=your-secret-key-min-32-chars
AUTH_JWT_ALGORITHM=HS256
AUTH_ACCESS_TOKEN_EXPIRE_MINUTES=15
AUTH_REFRESH_TOKEN_EXPIRE_DAYS=7

# Google OAuth
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=https://fany.example.com/auth/google/callback

# Database
AUTH_DATABASE_URL=postgresql://fany:password@postgres:5432/fany
```

## 5. Tests

```python
# tests/test_session.py
def test_login_success(client, user_with_password):
    resp = client.post("/auth/login", json={
        "email": user_with_password.email,
        "password": "correct-password"
    })
    assert resp.status_code == 200
    assert "access_token" in resp.json()
    assert "refresh_token" in resp.json()

def test_login_wrong_password(client, user_with_password):
    resp = client.post("/auth/login", json={
        "email": user_with_password.email,
        "password": "wrong-password"
    })
    assert resp.status_code == 401

def test_refresh_token(client, logged_in_user):
    refresh_token = logged_in_user["refresh_token"]
    resp = client.post("/auth/refresh", json={
        "refresh_token": refresh_token
    })
    assert resp.status_code == 200
    assert "access_token" in resp.json()

def test_logout_invalidates_session(client, logged_in_user):
    refresh_token = logged_in_user["refresh_token"]
    access_token = logged_in_user["access_token"]
    
    # Logout
    resp = client.post("/auth/logout", 
        headers={"Authorization": f"Bearer {access_token}"},
        json={"refresh_token": refresh_token}
    )
    assert resp.status_code == 200
    
    # Refresh should fail
    resp = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert resp.status_code == 401

# tests/test_google_oauth.py
def test_google_callback_creates_user(client, mock_google_oauth, org):
    # Mock Google token response
    mock_google_oauth.set_userinfo({
        "sub": "google-123",
        "email": "newuser@gmail.com",
        "name": "New User",
        "picture": "https://example.com/avatar.jpg"
    })
    
    resp = client.get("/auth/google/callback?code=test-code&state=test-state")
    assert resp.status_code == 200
    assert resp.json()["is_new_user"] == True

# tests/test_rbac.py
def test_analyst_cannot_access_admin(admin_endpoint, analyst_client):
    resp = analyst_client.get("/admin/users")
    assert resp.status_code == 403

def test_admin_can_access_admin(admin_endpoint, admin_client):
    resp = admin_client.get("/admin/users")
    assert resp.status_code == 200

def test_user_cannot_access_other_org_resources(analyst_client, other_org_deal):
    resp = analyst_client.get(f"/deals/{other_org_deal.id}")
    assert resp.status_code == 403
```

## 6. Email Templates

Password reset email:
```html
Subject: Reset your Fany password

Hi {{name}},

Click the link below to reset your password:
{{reset_url}}

This link expires in 1 hour.

If you didn't request this, ignore this email.
```

User invitation email:
```html
Subject: You've been invited to Fany

Hi {{name}},

You've been invited to join {{organization_name}} on Fany.

Click the link below to set up your account:
{{invite_url}}

This invitation expires in 7 days.
```

## 7. Success Criteria

- [ ] `docker compose up` brings auth service online
- [ ] `/healthz` returns 200
- [ ] Login with valid credentials returns tokens
- [ ] Login with invalid credentials returns 401
- [ ] Refresh token exchange works
- [ ] Logout invalidates session
- [ ] Google OAuth flow completes successfully
- [ ] JWT middleware rejects expired tokens
- [ ] RBAC middleware enforces role permissions
- [ ] Resource-level org isolation works
- [ ] Portal login page renders with Google button
- [ ] Route guards redirect unauthenticated users
- [ ] Token refresh happens automatically before expiry
