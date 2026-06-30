# AGENTS_16 — Billing & MFA

> **Milestone**: M10
> **Depends on**: AGENTS_15 (Auth & RBAC)
> **Layer**: L0
> **Owner**: Billing & Security Team

## 1. Scope

Build Stripe billing integration, subscription management, TOTP multi-factor authentication, and SSO (SAML/OIDC) support.

## 2. Deliverables

### 2.1 Billing Service (Python)

Location: `services/billing/`

```
services/billing/
  __init__.py
  main.py                 # FastAPI app
  routes/
    __init__.py
    subscription.py       # subscription management
    checkout.py           # Stripe checkout
    portal.py             # Stripe customer portal
    history.py            # invoice history
    webhooks.py           # Stripe webhook handling
    admin.py              # admin billing endpoints
  models/
    __init__.py
    subscription.py
    invoice.py
    tier.py
  services/
    __init__.py
    stripe_client.py      # Stripe API wrapper
    subscription_service.py
    credit_service.py     # credit allocation
    invoice_service.py
  tests/
    test_checkout.py
    test_webhooks.py
    test_subscription.py
```

### 2.2 MFA Service (Python)

Location: `services/auth/routes/mfa.py` (extends AGENTS_15)

```
services/auth/routes/mfa.py
services/auth/services/totp_service.py
services/auth/services/backup_codes_service.py
```

### 2.3 SSO Service (Python)

Location: `services/auth/routes/sso.py`

```
services/auth/routes/sso.py
services/auth/services/saml_service.py
services/auth/services/oidc_service.py
```

### 2.4 Database Schema

```sql
-- Billing tables
CREATE TABLE billing_accounts (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  organization_id ULID NOT NULL REFERENCES organizations(id),
  stripe_customer_id VARCHAR(255) UNIQUE NOT NULL,
  stripe_subscription_id VARCHAR(255),
  billing_email VARCHAR(255),
  billing_address JSONB,
  payment_method_last4 VARCHAR(4),
  payment_method_brand VARCHAR(50),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE billing_history (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  billing_account_id ULID NOT NULL REFERENCES billing_accounts(id),
  stripe_invoice_id VARCHAR(255) UNIQUE NOT NULL,
  amount_cents INTEGER NOT NULL,
  currency VARCHAR(3) NOT NULL DEFAULT 'EUR',
  status VARCHAR(50) NOT NULL,
  invoice_pdf_url VARCHAR(500),
  invoice_date TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE license_tiers (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  name VARCHAR(50) UNIQUE NOT NULL,
  stripe_price_id VARCHAR(255) NOT NULL,
  monthly_price_cents INTEGER NOT NULL,
  included_deals INTEGER NOT NULL,
  overage_price_cents INTEGER NOT NULL,
  features JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- MFA table
CREATE TABLE user_mfa (
  user_id ULID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  mfa_enabled BOOLEAN NOT NULL DEFAULT false,
  mfa_secret_encrypted TEXT,
  backup_codes JSONB,
  verified_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- SSO tables
CREATE TABLE sso_configurations (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  organization_id ULID NOT NULL REFERENCES organizations(id),
  provider_type VARCHAR(50) NOT NULL,
  name VARCHAR(255) NOT NULL,
  config_encrypted TEXT NOT NULL,
  attribute_mapping JSONB NOT NULL DEFAULT '{}',
  enabled BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE users ADD COLUMN sso_id ULID REFERENCES sso_configurations(id);

-- Seed license tiers
INSERT INTO license_tiers (id, name, stripe_price_id, monthly_price_cents, included_deals, overage_price_cents, features) VALUES
  ('01HTIER...', 'starter', 'price_starter', 50000, 3, 20000, '{"max_users": 1, "portfolio_monitoring": false, "sso": false}'),
  ('01HTIER...', 'professional', 'price_professional', 200000, 10, 15000, '{"max_users": 5, "portfolio_monitoring": true, "sso": false}'),
  ('01HTIER...', 'enterprise', 'price_enterprise', 800000, 50, 10000, '{"max_users": -1, "portfolio_monitoring": true, "sso": true}');
```

### 2.5 API Endpoints

#### Billing Public Endpoints

```
GET  /billing/subscription
  Response: {
    tier: "starter" | "professional" | "enterprise",
    status: "active" | "past_due" | "canceled" | "trialing",
    current_period_start: datetime,
    current_period_end: datetime,
    cancel_at_period_end: bool,
    deals_used: int,
    deals_included: int
  }

POST /billing/checkout
  Body: {
    tier: "starter" | "professional" | "enterprise",
    success_url: str,
    cancel_url: str
  }
  Response: {
    checkout_url: str
  }

POST /billing/portal
  Response: {
    portal_url: str
  }

GET  /billing/history
  Response: {
    invoices: [
      {
        id: ulid,
        amount_cents: int,
        currency: str,
        status: str,
        invoice_date: datetime,
        invoice_pdf_url: str | null
      }
    ]
  }
```

#### Stripe Webhooks

```
POST /billing/webhooks/stripe
  Events handled:
    - invoice.paid → allocate credits
    - invoice.payment_failed → notify, flag account
    - customer.subscription.updated → sync tier
    - customer.subscription.deleted → suspend or downgrade
    - checkout.session.completed → create billing account
```

#### Billing Admin Endpoints

```
GET  /admin/billing/accounts
  Response: {
    accounts: [
      {
        id: ulid,
        organization_id: ulid,
        organization_name: str,
        stripe_customer_id: str,
        tier: str,
        subscription_status: str,
        total_revenue_cents: int
      }
    ]
  }

PUT  /admin/billing/tiers/{tier_name}
  Body: {
    monthly_price_cents: int,
    included_deals: int,
    overage_price_cents: int,
    features: {...}
  }
  Response: { success: true }

POST /admin/billing/refund
  Body: {
    billing_account_id: ulid,
    invoice_id: ulid,
    amount_cents: int,
    reason: str
  }
  Response: {
    refund_id: str,
    status: str
  }
```

#### MFA Endpoints

```
POST /auth/mfa/enable
  Headers: Authorization: Bearer <token>
  Response: {
    secret: str,            -- base32 encoded TOTP secret
    qr_code_url: str,       -- otpauth:// URL
    backup_codes: [str]     -- 8 backup codes (shown once)
  }

POST /auth/mfa/verify
  Headers: Authorization: Bearer <token>
  Body: { code: str }
  Response: {
    verified: bool,
    recovery_codes_remaining: int
  }

POST /auth/mfa/disable
  Headers: Authorization: Bearer <token>
  Body: { password: str, code: str }
  Response: { success: true }

POST /auth/mfa/backup-codes
  Headers: Authorization: Bearer <token>
  Body: { password: str }
  Response: {
    backup_codes: [str]
  }

POST /auth/login/mfa
  Body: {
    email: str,
    password: str,
    mfa_code: str
  }
  Response: { access_token, refresh_token, ... }
```

#### SSO Endpoints

```
GET  /auth/sso/{org_slug}
  Response: 302 Redirect to SSO provider

GET  /auth/sso/{org_slug}/callback
  Response: { access_token, refresh_token, user }

POST /admin/sso
  Body: {
    organization_id: ulid,
    provider_type: "saml" | "oidc",
    name: str,
    config: {
      // SAML
      entry_point: str,
      certificate: str,
      issuer: str,
      
      // or OIDC
      discovery_url: str,
      client_id: str,
      client_secret: str
    },
    attribute_mapping: {
      email: str,
      name: str,
      groups: str
    }
  }
  Response: { id: ulid }

PUT  /admin/sso/{id}
  Response: { success: true }

DELETE /admin/sso/{id}
  Response: { success: true }
```

### 2.6 Stripe Integration

#### Checkout Session Creation

```python
# services/billing/services/stripe_client.py
import stripe

stripe.api_key = settings.STRIPE_SECRET_KEY

async def create_checkout_session(
    org_id: str,
    tier_name: str,
    success_url: str,
    cancel_url: str
) -> str:
    tier = await get_tier_by_name(tier_name)
    customer = await get_or_create_customer(org_id)
    
    session = stripe.checkout.Session.create(
        customer=customer.stripe_customer_id,
        mode="subscription",
        line_items=[{
            "price": tier.stripe_price_id,
            "quantity": 1
        }],
        success_url=success_url,
        cancel_url=cancel_url,
        metadata={
            "org_id": org_id,
            "tier": tier_name
        }
    )
    
    return session.url
```

#### Webhook Handler

```python
# services/billing/routes/webhooks.py
from fastapi import Request, HTTPException
import stripe

@router.post("/billing/webhooks/stripe")
async def handle_stripe_webhook(request: Request):
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature")
    
    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
        )
    except ValueError:
        raise HTTPException(400, "Invalid payload")
    except stripe.SignatureVerificationError:
        raise HTTPException(400, "Invalid signature")
    
    if event["type"] == "invoice.paid":
        await handle_invoice_paid(event["data"]["object"])
    elif event["type"] == "invoice.payment_failed":
        await handle_payment_failed(event["data"]["object"])
    elif event["type"] == "customer.subscription.updated":
        await handle_subscription_updated(event["data"]["object"])
    elif event["type"] == "customer.subscription.deleted":
        await handle_subscription_deleted(event["data"]["object"])
    
    return {"received": True}

async def handle_invoice_paid(invoice: dict):
    org_id = invoice["metadata"]["org_id"]
    tier = await get_tier_by_stripe_price(invoice["lines"]["data"][0]["price"]["id"])
    
    # Allocate credits
    await allocate_credits(org_id, tier.included_deals)
    
    # Record billing history
    await create_billing_history(org_id, invoice)

async def allocate_credits(org_id: str, amount: int):
    await db.execute("""
        UPDATE organizations 
        SET deal_credits_remaining = deal_credits_remaining + $1,
            deal_credits_reset_at = NOW() + INTERVAL '1 month'
        WHERE id = $2
    """, amount, org_id)
```

### 2.7 TOTP MFA Implementation

```python
# services/auth/services/totp_service.py
import pyotp
import qrcode
from io import BytesIO
import base64

class TOTPService:
    def __init__(self):
        self.issuer = "Fany"
    
    def generate_secret(self) -> str:
        return pyotp.random_base32()
    
    def get_qr_code_url(self, email: str, secret: str) -> str:
        return pyotp.totp.TOTP(secret).provisioning_uri(
            name=email,
            issuer_name=self.issuer
        )
    
    def generate_qr_code_image(self, url: str) -> str:
        qr = qrcode.make(url)
        buffer = BytesIO()
        qr.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode()
    
    def verify_code(self, secret: str, code: str) -> bool:
        totp = pyotp.TOTP(secret)
        return totp.verify(code, valid_window=1)
    
    def generate_backup_codes(self, count: int = 8) -> list[str]:
        return [secrets.token_hex(4).upper() for _ in range(count)]
```

### 2.8 SAML Integration (Okta, Azure AD)

```python
# services/auth/services/saml_service.py
from onelogin.saml2.auth import OneLogin_Saml2_Auth
from onelogin.saml2.settings import OneLogin_Saml2_Settings

class SAMLService:
    def __init__(self, config: dict):
        self.settings = OneLogin_Saml2_Settings(config)
    
    def get_login_url(self, relay_state: str = None) -> str:
        auth = OneLogin_Saml2_Ach(self.settings)
        return auth.login(return_to=relay_state)
    
    def process_response(self, request_data: dict) -> dict:
        auth = OneLogin_Saml2_Auth(request_data, self.settings)
        auth.process_response()
        
        if auth.get_errors():
            raise ValueError(auth.get_last_error_reason())
        
        return {
            "name_id": auth.get_nameid(),
            "attributes": auth.get_attributes(),
            "session_index": auth.get_session_index()
        }
```

### 2.9 Portal UI Components

```
portal/src/routes/settings/
  billing/
    +page.svelte           # subscription management
    components/
      CurrentPlanCard.svelte
      TierUpgradeModal.svelte
      InvoiceHistoryTable.svelte
      CheckoutButton.svelte
  
  security/
    +page.svelte           # MFA settings
    components/
      MFASetupFlow.svelte
      BackupCodesDisplay.svelte
      MFAStatusCard.svelte

portal/src/routes/admin/
  billing/
    +page.svelte           # admin billing overview
    components/
      RevenueCard.svelte
      AccountsTable.svelte
  
  sso/
    +page.svelte           # SSO configuration
    components/
      SSOConfigForm.svelte
      ProviderCard.svelte
```

### 2.10 Notification Integration

Billing events emit notifications:

```python
# On payment failure
await emit_notification(
    user_id=org_admin.id,
    type="billing.payment_failed",
    title="Payment Failed",
    body=f"Payment for your {tier} subscription failed. Please update your payment method."
)

# On credit low
if credits_remaining < included_deals * 0.2:
    await emit_notification(
        user_id=org_admin.id,
        type="credit.low",
        title="Credits Running Low",
        body=f"You have {credits_remaining} deal credits remaining."
    )
```

## 3. Environment Variables

```
# Stripe
STRIPE_SECRET_KEY=sk_live_xxx
STRIPE_PUBLISHABLE_KEY=pk_live_xxx
STRIPE_WEBHOOK_SECRET=whsec_xxx

# Encryption
BILLING_ENCRYPTION_KEY=32-byte-hex-key
MFA_ENCRYPTION_KEY=32-byte-hex-key
SSO_ENCRYPTION_KEY=32-byte-hex-key

# SSO (optional)
SAML_IDP_METADATA_URL=...
```

## 4. Tests

```python
# tests/test_checkout.py
def test_create_checkout_session(client, logged_in_user, tier):
    resp = client.post("/billing/checkout", json={
        "tier": "professional",
        "success_url": "https://example.com/success",
        "cancel_url": "https://example.com/cancel"
    })
    assert resp.status_code == 200
    assert "checkout_url" in resp.json()
    assert "stripe.com" in resp.json()["checkout_url"]

# tests/test_webhooks.py
def test_invoice_paid_allocates_credits(mock_stripe, org_without_credits):
    event = create_stripe_event("invoice.paid", {
        "metadata": {"org_id": org_without_credits.id},
        "lines": {"data": [{"price": {"id": "price_professional"}}]}
    })
    
    resp = client.post("/billing/webhooks/stripe", 
        content=event.toJson(),
        headers={"stripe-signature": "valid-sig"}
    )
    assert resp.status_code == 200
    
    # Verify credits allocated
    org = get_org(org_without_credits.id)
    assert org.deal_credits_remaining == 10  # professional tier

# tests/test_mfa.py
def test_enable_mfa_generates_secret(client, user):
    resp = client.post("/auth/mfa/enable")
    assert resp.status_code == 200
    assert "secret" in resp.json()
    assert "backup_codes" in resp.json()
    assert len(resp.json()["backup_codes"]) == 8

def test_verify_mfa_code(client, user_with_mfa):
    code = generate_valid_totp_code(user_with_mfa.mfa_secret)
    resp = client.post("/auth/mfa/verify", json={"code": code})
    assert resp.json()["verified"] == True

def test_login_requires_mfa_code(client, user_with_mfa_enabled):
    # Login without MFA code
    resp = client.post("/auth/login", json={
        "email": user_with_mfa_enabled.email,
        "password": "password"
    })
    assert resp.status_code == 200
    assert resp.json()["mfa_required"] == True
    
    # Login with MFA code
    resp = client.post("/auth/login/mfa", json={
        "email": user_with_mfa_enabled.email,
        "password": "password",
        "mfa_code": "123456"
    })
    assert "access_token" in resp.json()

# tests/test_sso.py
def test_saml_login_redirect(client, org_with_saml):
    resp = client.get(f"/auth/sso/{org_with_saml.slug}")
    assert resp.status_code == 302
    assert "sso.okta.com" in resp.headers["location"]

def test_sso_callback_creates_session(client, mock_saml_response, org_with_saml):
    resp = client.get(f"/auth/sso/{org_with_saml.slug}/callback?SAMLResponse=...")
    assert resp.status_code == 200
    assert "access_token" in resp.json()
```

## 5. Security Considerations

1. **MFA Secret Storage**: Encrypt with AES-256-GCM before storing
2. **Backup Codes**: Hash with bcrypt before storing, return plaintext once
3. **SSO Config**: Encrypt SAML certificates and OIDC secrets
4. **Stripe Signatures**: Always verify webhook signatures
5. **Idempotency**: Use Stripe idempotency keys for duplicate protection

## 6. Success Criteria

- [ ] `docker compose up` brings billing service online
- [ ] Checkout creates Stripe session with correct tier
- [ ] Webhook handlers update subscription state
- [ ] Invoice history displays correctly
- [ ] Customer portal link works
- [ ] MFA enable generates valid QR code
- [ ] TOTP verification accepts valid codes
- [ ] MFA required on login if enabled
- [ ] Backup codes work as fallback
- [ ] SAML SSO redirects to IdP
- [ ] SSO callback creates user session
- [ ] OIDC flow works for Google/Microsoft
- [ ] Admin can configure SSO per org
- [ ] Credit allocation updates on payment
