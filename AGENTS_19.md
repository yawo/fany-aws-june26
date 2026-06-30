# AGENTS_19 — White-Label

> **Milestone**: M12
> **Depends on**: AGENTS_18 (Integrations)
> **Layer**: L1
> **Owner**: White-Label Team

## 1. Scope

Build custom branding, custom domains, and email templates for white-label deployments.

## 2. Deliverables

### 2.1 White-Label Service (Python)

Location: `services/branding/`

```
services/branding/
  __init__.py
  main.py                 # FastAPI app
  routes/
    __init__.py
    branding.py           # brand configuration
    domains.py            # custom domain management
    templates.py          # email template management
  models/
    __init__.py
    brand_config.py
    custom_domain.py
    email_template.py
  services/
    __init__.py
    domain_verifier.py    # DNS verification
    tls_provisioner.py    # Let's Encrypt
    template_renderer.py  # Jinja2 rendering
  tests/
    test_branding.py
    test_domains.py
    test_templates.py
```

### 2.2 Database Schema

```sql
CREATE TABLE brand_configurations (
  organization_id ULID PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  logo_url VARCHAR(500),
  logo_url_dark VARCHAR(500),
  primary_color VARCHAR(7) DEFAULT '#0F172A',
  secondary_color VARCHAR(7) DEFAULT '#3B82F6',
  accent_color VARCHAR(7) DEFAULT '#10B981',
  font_family VARCHAR(100) DEFAULT 'Inter',
  custom_css TEXT,
  report_footer_text TEXT,
  report_footer_logo_url VARCHAR(500),
  email_from_name VARCHAR(100),
  email_reply_to VARCHAR(255),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE custom_domains (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  organization_id ULID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  domain VARCHAR(255) UNIQUE NOT NULL,
  verification_token VARCHAR(255) NOT NULL,
  cname_target VARCHAR(255) NOT NULL,
  verified_at TIMESTAMPTZ,
  tls_provisioned_at TIMESTAMPTZ,
  tls_certificate TEXT,
  tls_private_key_ref VARCHAR(255),
  status VARCHAR(50) NOT NULL DEFAULT 'pending',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_custom_domains_org ON custom_domains(organization_id);
CREATE INDEX idx_custom_domains_status ON custom_domains(status);

CREATE TABLE custom_email_templates (
  organization_id ULID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  template_type VARCHAR(50) NOT NULL,
  subject_template TEXT NOT NULL,
  body_template TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (organization_id, template_type)
);

CREATE TABLE brand_assets (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  organization_id ULID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  asset_type VARCHAR(50) NOT NULL,
  filename VARCHAR(255) NOT NULL,
  content_type VARCHAR(100) NOT NULL,
  size_bytes INTEGER NOT NULL,
  storage_key VARCHAR(500) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_brand_assets_org ON brand_assets(organization_id);
```

### 2.3 API Endpoints

#### Branding Configuration

```
GET  /settings/branding
  Response: {
    logo_url: str | null,
    logo_url_dark: str | null,
    primary_color: str,
    secondary_color: str,
    accent_color: str,
    font_family: str,
    custom_css: str | null,
    report_footer_text: str | null,
    report_footer_logo_url: str | null,
    email_from_name: str | null,
    email_reply_to: str | null
  }

PUT /settings/branding
  Body: {
    primary_color: str,
    secondary_color: str,
    accent_color: str,
    font_family: str,
    custom_css: str | null,
    report_footer_text: str | null,
    email_from_name: str | null,
    email_reply_to: str | null
  }
  Response: { success: true }

POST /settings/branding/logo
  Body: multipart/form-data { file: image }
  Response: {
    logo_url: str,
    size_bytes: int
  }

POST /settings/branding/logo-dark
  Body: multipart/form-data { file: image }
  Response: {
    logo_url: str,
    size_bytes: int
  }

DELETE /settings/branding/logo
  Response: { success: true }

DELETE /settings/branding/logo-dark
  Response: { success: true }
```

#### Custom Domains

```
GET  /settings/domains
  Response: {
    domains: [
      {
        id: ulid,
        domain: str,
        status: "pending" | "verified" | "active" | "failed",
        verified_at: datetime | null,
        tls_provisioned_at: datetime | null,
        dns_instructions: {
          type: "CNAME",
          name: str,
          value: str
        }
      }
    ]
  }

POST /settings/domains
  Body: { domain: str }
  Response: {
    id: ulid,
    domain: str,
    verification_token: str,
    dns_instructions: {
      type: "TXT",
      name: "_fany-verify",
      value: str
    },
    cname_target: str
  }

POST /settings/domains/{id}/verify
  Response: {
    verified: bool,
    status: str,
    dns_records: [...],
    next_step: str | null
  }

DELETE /settings/domains/{id}
  Response: { success: true }

GET  /settings/domains/{id}/tls-status
  Response: {
    provisioned: bool,
    certificate_expiry: datetime | null,
    next_renewal_at: datetime | null
  }
```

#### Email Templates

```
GET  /settings/email-templates
  Response: {
    templates: [
      {
        type: "analysis_complete" | "invite" | "alert" | "password_reset",
        subject: str,
        has_custom: bool,
        last_updated: datetime | null
      }
    ]
  }

GET  /settings/email-templates/{type}
  Response: {
    type: str,
    subject_template: str,
    body_template: str,
    variables: [str]
  }

PUT /settings/email-templates/{type}
  Body: {
    subject_template: str,
    body_template: str
  }
  Response: { success: true }

DELETE /settings/email-templates/{type}
  Response: { success: true }

POST /settings/email-templates/{type}/preview
  Body: {
    subject_template: str,
    body_template: str,
    sample_data: {...}
  }
  Response: {
    subject: str,
    body_html: str
  }
```

### 2.4 Brand Configuration Resolution

```python
# services/branding/services/brand_resolver.py
from functools import lru_cache
from typing import Optional

class BrandResolver:
    def __init__(self, db, storage):
        self.db = db
        self.storage = storage
    
    async def get_brand_config(self, organization_id: str) -> dict:
        config = await self.db.get(BrandConfiguration, organization_id)
        
        if not config:
            return self.get_default_brand()
        
        return {
            "logo_url": config.logo_url,
            "logo_url_dark": config.logo_url_dark,
            "primary_color": config.primary_color or "#0F172A",
            "secondary_color": config.secondary_color or "#3B82F6",
            "accent_color": config.accent_color or "#10B981",
            "font_family": config.font_family or "Inter",
            "custom_css": config.custom_css,
            "report_footer_text": config.report_footer_text,
            "report_footer_logo_url": config.report_footer_logo_url,
            "email_from_name": config.email_from_name or "Fany",
            "email_reply_to": config.email_reply_to
        }
    
    def get_default_brand(self) -> dict:
        return {
            "logo_url": "/static/logo.svg",
            "logo_url_dark": "/static/logo-dark.svg",
            "primary_color": "#0F172A",
            "secondary_color": "#3B82F6",
            "accent_color": "#10B981",
            "font_family": "Inter",
            "custom_css": None,
            "report_footer_text": "Generated by Fany",
            "report_footer_logo_url": None,
            "email_from_name": "Fany",
            "email_reply_to": "noreply@fany.ai"
        }
    
    async def resolve_by_domain(self, domain: str) -> Optional[dict]:
        custom_domain = await self.db.execute(
            "SELECT organization_id FROM custom_domains WHERE domain = ? AND status = 'active'",
            domain
        )
        
        if not custom_domain:
            return None
        
        return await self.get_brand_config(custom_domain.organization_id)
```

### 2.5 Domain Verification

```python
# services/branding/services/domain_verifier.py
import dns.resolver
import secrets

class DomainVerifier:
    TXT_PREFIX = "_fany-verify"
    
    def __init__(self, db):
        self.db = db
        self.resolver = dns.resolver.Resolver()
        self.resolver.timeout = 10
        self.resolver.lifetime = 10
    
    async def create_verification(self, domain: str, org_id: str) -> CustomDomain:
        token = secrets.token_urlsafe(32)
        cname_target = f"{org_id[:8]}.custom.fany.ai"
        
        custom_domain = CustomDomain(
            organization_id=org_id,
            domain=domain,
            verification_token=token,
            cname_target=cname_target,
            status="pending"
        )
        
        await self.db.insert(custom_domain)
        return custom_domain
    
    async def verify(self, domain_id: str) -> dict:
        custom_domain = await self.db.get(CustomDomain, domain_id)
        
        # Check TXT record
        txt_verified = await self._check_txt_record(
            custom_domain.domain, 
            custom_domain.verification_token
        )
        
        # Check CNAME record
        cname_verified = await self._check_cname_record(
            custom_domain.domain,
            custom_domain.cname_target
        )
        
        if txt_verified and cname_verified:
            custom_domain.verified_at = datetime.utcnow()
            custom_domain.status = "verified"
            await self.db.update(custom_domain)
            
            # Trigger TLS provisioning
            await self._provision_tls(custom_domain)
        
        return {
            "verified": txt_verified and cname_verified,
            "txt_check": txt_verified,
            "cname_check": cname_verified,
            "status": custom_domain.status
        }
    
    async def _check_txt_record(self, domain: str, expected_token: str) -> bool:
        try:
            answers = self.resolver.resolve(f"{self.TXT_PREFIX}.{domain}", "TXT")
            for rdata in answers:
                if expected_token in str(rdata):
                    return True
            return False
        except dns.resolver.NXDOMAIN:
            return False
        except Exception:
            return False
    
    async def _check_cname_record(self, domain: str, expected_target: str) -> bool:
        try:
            answers = self.resolver.resolve(domain, "CNAME")
            for rdata in answers:
                if expected_target in str(rdata).rstrip("."):
                    return True
            return False
        except Exception:
            return False
```

### 2.6 TLS Certificate Provisioning

```python
# services/branding/services/tls_provisioner.py
import acme.client
import acme.messages
from cryptography import x509
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import josepy as jose

class TLSProvisioner:
    ACME_DIRECTORY = "https://acme-v02.api.letsencrypt.org/directory"
    
    def __init__(self, db, storage):
        self.db = db
        self.storage = storage
        self.account_key = self._load_or_create_account_key()
    
    async def provision(self, custom_domain: CustomDomain) -> bool:
        try:
            # Create ACME client
            client = await self._create_acme_client()
            
            # Generate CSR
            csr = self._generate_csr(custom_domain.domain)
            
            # Request certificate
            cert = await client.request_certificate(csr)
            
            # Store certificate
            await self._store_certificate(custom_domain, cert)
            
            custom_domain.tls_provisioned_at = datetime.utcnow()
            custom_domain.status = "active"
            await self.db.update(custom_domain)
            
            return True
            
        except Exception as e:
            custom_domain.status = "failed"
            await self.db.update(custom_domain)
            return False
    
    def _generate_csr(self, domain: str) -> x509.CertificateSigningRequest:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        
        csr = x509.CertificateSigningRequestBuilder().subject_name(x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, domain)
        ])).add_extension(
            x509.SubjectAlternativeName([x509.DNSName(domain)]),
            critical=False
        ).sign(key, hashes.SHA256())
        
        return csr
```

### 2.7 Email Template Rendering

```python
# services/branding/services/template_renderer.py
from jinja2 import Environment, FileSystemLoader, Template
from typing import Any
import re

class EmailTemplateRenderer:
    DEFAULT_TEMPLATES = {
        "analysis_complete": {
            "subject": "Analysis Complete: {{ company_name }}",
            "body": """
<h2>Analysis Completed</h2>
<p>Your analysis of {{ company_name }} is complete.</p>
<p><strong>Signal:</strong> {{ signal }}</p>
<p><a href="{{ analysis_url }}">View Analysis</a></p>
"""
        },
        "invite": {
            "subject": "You've been invited to {{ organization_name }}",
            "body": """
<h2>Welcome to {{ organization_name }}</h2>
<p>{{ inviter_name }} has invited you to join Fany.</p>
<p><a href="{{ invite_url }}">Accept Invitation</a></p>
<p>This invitation expires in 7 days.</p>
"""
        },
        "alert": {
            "subject": "{{ alert_title }}",
            "body": """
<h2>{{ alert_title }}</h2>
<p>{{ alert_message }}</p>
{% if alert_url %}
<p><a href="{{ alert_url }}">View Details</a></p>
{% endif %}
"""
        },
        "password_reset": {
            "subject": "Reset your password",
            "body": """
<h2>Password Reset</h2>
<p>Click the link below to reset your password:</p>
<p><a href="{{ reset_url }}">Reset Password</a></p>
<p>This link expires in 1 hour.</p>
<p>If you didn't request this, ignore this email.</p>
"""
        }
    }
    
    def __init__(self, db):
        self.db = db
        self.env = Environment(autoescape=True)
    
    async def render(
        self, 
        template_type: str, 
        org_id: str,
        context: dict[str, Any]
    ) -> tuple[str, str]:
        custom = await self.db.get(CustomEmailTemplate, (org_id, template_type))
        
        if custom:
            subject_template = custom.subject_template
            body_template = custom.body_template
        else:
            default = self.DEFAULT_TEMPLATES[template_type]
            subject_template = default["subject"]
            body_template = default["body"]
        
        subject = self.env.from_string(subject_template).render(**context)
        body = self.env.from_string(body_template).render(**context)
        
        return subject, body
    
    def extract_variables(self, template: str) -> list[str]:
        pattern = r'\{\{\s*(\w+)\s*\}\}'
        return list(set(re.findall(pattern, template)))
```

### 2.8 Portal UI Components

```
portal/src/routes/settings/
  branding/
    +page.svelte
    components/
      BrandConfigForm.svelte
      LogoUploader.svelte
      ColorPicker.svelte
      FontSelector.svelte
      CssEditor.svelte
      PreviewCard.svelte
  
  domains/
    +page.svelte
    components/
      DomainList.svelte
      AddDomainModal.svelte
      DnsInstructions.svelte
      TlsStatusBadge.svelte
  
  email-templates/
    +page.svelte
    [type]/
      +page.svelte
      components/
        TemplateEditor.svelte
        VariableList.svelte
        PreviewModal.svelte
```

**Brand Preview Component**:

```svelte
<!-- portal/src/routes/settings/branding/components/PreviewCard.svelte -->
<script>
  export let brandConfig;
</script>

<div class="preview-card" style="--primary: {brandConfig.primary_color}; --secondary: {brandConfig.secondary_color}">
  <header class="preview-header">
    {#if brandConfig.logo_url}
      <img src={brandConfig.logo_url} alt="Logo" height="40" />
    {:else}
      <span class="default-logo">Fany</span>
    {/if}
  </header>
  
  <main class="preview-content">
    <h1 style="color: var(--primary)">Sample Deal Report</h1>
    <p>Analysis for Example Corp</p>
    
    <div class="signal-badge" style="background: var(--secondary)">
      Proceed
    </div>
    
    <button style="background: var(--primary)">
      View Details
    </button>
  </main>
  
  <footer class="preview-footer">
    {#if brandConfig.report_footer_text}
      <p>{brandConfig.report_footer_text}</p>
    {/if}
  </footer>
</div>

<style>
  .preview-card {
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    font-family: var(--font-family, Inter), sans-serif;
  }
</style>
```

### 2.9 Report Integration

Apply branding to PDF reports:

```python
# services/output/services/pdf_generator.py
from services.branding.services.brand_resolver import BrandResolver

class PDFGenerator:
    def __init__(self, db, storage):
        self.brand_resolver = BrandResolver(db, storage)
    
    async def generate_one_page(self, analysis: Analysis, org_id: str) -> bytes:
        brand = await self.brand_resolver.get_brand_config(org_id)
        
        html = self.template.render(
            analysis=analysis,
            brand=brand
        )
        
        # Add custom CSS
        if brand.get("custom_css"):
            html = html.replace("</head>", f"<style>{brand['custom_css']}</style></head>")
        
        return self._html_to_pdf(html)
```

## 3. Domain Routing

```nginx
# nginx configuration for custom domains
server {
    listen 443 ssl;
    server_name ~^(?<subdomain>.+)\.custom\.fany\.ai$;
    
    ssl_certificate /etc/letsencrypt/live/$subdomain/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/$subdomain/privkey.pem;
    
    location / {
        proxy_pass http://portal:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Organization-Id $org_id;
    }
}
```

## 4. Environment Variables

```
# Branding
BRANDING_ASSETS_STORAGE=s3://fany-brand-assets
BRANDING_MAX_LOGO_SIZE_MB=5

# Custom domains
CUSTOM_DOMAIN_BASE=custom.fany.ai
ACME_ACCOUNT_KEY_PATH=/etc/fany/acme-key.pem
ACME_DIRECTORY=https://acme-v02.api.letsencrypt.org/directory

# Email
EMAIL_DEFAULT_FROM="Fany <noreply@fany.ai>"
```

## 5. Tests

```python
# tests/test_branding.py
def test_update_brand_colors(client, org):
    resp = client.put("/settings/branding", json={
        "primary_color": "#FF0000",
        "secondary_color": "#00FF00",
        "accent_color": "#0000FF",
        "font_family": "Roboto"
    })
    assert resp.status_code == 200
    
    # Verify in PDF output
    brand = client.get("/settings/branding").json()
    assert brand["primary_color"] == "#FF0000"

def test_upload_logo(client, org, logo_file):
    resp = client.post("/settings/branding/logo", files={
        "file": ("logo.png", logo_file, "image/png")
    })
    assert resp.status_code == 200
    assert "logo_url" in resp.json()

def test_brand_applied_to_pdf(client, org_with_brand, analysis):
    resp = client.get(f"/analyses/{analysis.id}/one-page.pdf")
    assert resp.status_code == 200
    # Could verify PDF content contains brand colors

# tests/test_domains.py
def test_add_domain(client, org):
    resp = client.post("/settings/domains", json={
        "domain": "deals.mycompany.com"
    })
    assert resp.status_code == 200
    assert "dns_instructions" in resp.json()

def test_dns_verification(mock_dns, client, pending_domain):
    mock_dns.add_txt_record(
        f"_fany-verify.{pending_domain.domain}",
        pending_domain.verification_token
    )
    mock_dns.add_cname_record(
        pending_domain.domain,
        pending_domain.cname_target
    )
    
    resp = client.post(f"/settings/domains/{pending_domain.id}/verify")
    assert resp.json()["verified"] == True

def test_tls_provision_after_verification(client, verified_domain):
    # Wait for TLS provisioning
    resp = client.get(f"/settings/domains/{verified_domain.id}/tls-status")
    assert resp.json()["provisioned"] == True

# tests/test_templates.py
def test_custom_email_template(client, org):
    resp = client.put("/settings/email-templates/analysis_complete", json={
        "subject_template": "Your analysis for {{ company_name }} is ready",
        "body_template": "<h1>Analysis Complete</h1><p>Signal: {{ signal }}</p>"
    })
    assert resp.status_code == 200

def test_template_preview(client, org):
    resp = client.post("/settings/email-templates/analysis_complete/preview", json={
        "subject_template": "Analysis: {{ company_name }}",
        "body_template": "<p>{{ signal }}</p>",
        "sample_data": {
            "company_name": "Test Corp",
            "signal": "Proceed"
        }
    })
    assert resp.json()["subject"] == "Analysis: Test Corp"
    assert "Proceed" in resp.json()["body_html"]

def test_invalid_template_variable(client, org):
    resp = client.put("/settings/email-templates/analysis_complete", json={
        "subject_template": "{{ undefined_var }}",
        "body_template": "<p>Test</p>"
    })
    # Variables not validated at save, only at render
    assert resp.status_code == 200
```

## 6. Success Criteria

- [ ] `docker compose up` brings branding service online
- [ ] `/healthz` returns 200
- [ ] Brand colors update portal theme
- [ ] Logo upload stores and serves correctly
- [ ] Custom CSS applies to report PDFs
- [ ] Domain addition creates DNS instructions
- [ ] DNS verification checks TXT and CNAME
- [ ] TLS certificate provisions automatically
- [ ] Custom domain serves portal
- [ ] Custom email templates render correctly
- [ ] Template preview works with sample data
- [ ] Brand applies to one-page PDF
- [ ] Brand applies to analysis pack PDF
- [ ] Email from name customizable
- [ ] Portal renders all branding settings
