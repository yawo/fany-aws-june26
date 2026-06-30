# AGENTS_13 — Settings Service & UI

> **Milestone**: M8.7
> **Depends on**: AGENTS_12 (Dashboard), AGENTS_15 (Auth & RBAC)
> **Layer**: L1
> **Owner**: Settings Team

## 1. Scope

Build the user settings service and UI for personalizing the Fany experience.

## 2. Deliverables

### 2.1 Settings Service (Python)

Location: `services/settings/`

```
services/settings/
  __init__.py
  main.py                 # FastAPI app
  routes/
    __init__.py
    preferences.py        # GET/PUT /settings
    notifications.py      # PUT /settings/notifications
    analysis.py           # PUT /settings/analysis
    exports.py            # PUT /settings/exports
    appearance.py         # PUT /settings/appearance
  models/
    __init__.py
    preferences.py        # Pydantic models for all preference sections
  storage/
    __init__.py
    repository.py         # database operations
  tests/
    test_preferences.py
    test_notifications.py
```

### 2.2 Database Schema

```sql
-- Already defined in PLAN_ADDITION_1.md
CREATE TABLE user_preferences (
  user_id ULID PRIMARY KEY REFERENCES users(id),
  notifications JSONB NOT NULL DEFAULT '{}',
  analysis_defaults JSONB NOT NULL DEFAULT '{}',
  export_formats JSONB NOT NULL DEFAULT '{}',
  appearance JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Default values on insert
-- notifications: {"email_on_complete": true, "email_on_flag": false, "flag_threshold": "high", "weekly_digest": false, "deal_status_change": true}
-- analysis_defaults: {"depth": "standard", "currency": "EUR", "confidence_threshold": "medium", "auto_excel": true, "include_management_agent": true}
-- export_formats: {"pdf_layout": "full", "excel_template": "standard", "include_audit_json": false}
-- appearance: {"theme": "system", "date_format": "DD/MM/YYYY", "number_format": "european"}
```

### 2.3 API Endpoints

```
GET  /settings
  Response: {
    notifications: {
      email_on_complete: bool,
      email_on_flag: bool,
      flag_threshold: "low" | "medium" | "high",
      weekly_digest: bool,
      deal_status_change: bool
    },
    analysis_defaults: {
      depth: "standard" | "deep" | "comprehensive",
      currency: "EUR" | "USD" | "GBP",
      confidence_threshold: "low" | "medium" | "high",
      auto_excel: bool,
      include_management_agent: bool
    },
    export_formats: {
      pdf_layout: "compact" | "full",
      excel_template: "standard" | "custom",
      include_audit_json: bool
    },
    appearance: {
      theme: "light" | "dark" | "system",
      date_format: "DD/MM/YYYY" | "MM/DD/YYYY",
      number_format: "european" | "us"
    }
  }

PUT /settings/notifications
  Body: {
    email_on_complete: bool,
    email_on_flag: bool,
    flag_threshold: "low" | "medium" | "high",
    weekly_digest: bool,
    deal_status_change: bool
  }
  Response: { success: true }

PUT /settings/analysis
  Body: {
    depth: "standard" | "deep" | "comprehensive",
    currency: "EUR" | "USD" | "GBP",
    confidence_threshold: "low" | "medium" | "high",
    auto_excel: bool,
    include_management_agent: bool
  }
  Response: { success: true }

PUT /settings/exports
  Body: {
    pdf_layout: "compact" | "full",
    excel_template: "standard" | "custom",
    include_audit_json: bool
  }
  Response: { success: true }

PUT /settings/appearance
  Body: {
    theme: "light" | "dark" | "system",
    date_format: "DD/MM/YYYY" | "MM/DD/YYYY",
    number_format: "european" | "us"
  }
  Response: { success: true }
```

### 2.4 Portal UI Components

Location: `portal/src/routes/settings/`

```
portal/src/routes/settings/
  +page.svelte            # main settings page
  +page.ts                # load functions
  +layout.svelte          # settings layout with nav
  components/
    NotificationsSection.svelte
    AnalysisDefaultsSection.svelte
    ExportFormatsSection.svelte
    AppearanceSection.svelte
    IntegrationsSection.svelte    # placeholder for M11+ features
```

### 2.5 UI Specifications

**NotificationsSection**:
- Toggle switches for each boolean option
- Flag threshold: dropdown (Low/Medium/High)
- Save button with loading state
- Success/error toast on save

**AnalysisDefaultsSection**:
- Analysis depth: radio buttons with descriptions
  - Standard: "Quick analysis, 24h turnaround"
  - Deep: "Comprehensive review, 48h turnaround"
  - Comprehensive: "Full due diligence, 72h turnaround"
- Currency: dropdown
- Confidence threshold: slider with labels
- Checkboxes for auto_excel and include_management_agent

**ExportFormatsSection**:
- PDF layout: radio buttons
- Excel template: dropdown (Standard / Custom - file upload button disabled until M11)
- Checkbox for audit JSON

**AppearanceSection**:
- Theme: radio buttons with preview swatches
- Date format: radio buttons with example dates
- Number format: radio buttons with example numbers

**IntegrationsSection** (placeholder):
- "API Keys" card: "Coming soon - Manage your API keys for programmatic access"
- "Webhooks" card: "Coming soon - Configure webhook endpoints for event notifications"
- "Data Room Connectors" card: "Coming soon - Connect Datasite, Intralinks, and more"

## 3. Preference Application Logic

### 3.1 Analysis Defaults

When a user starts a new analysis (POST /deals/{id}/analyze):
1. Fetch user preferences from settings service
2. Apply defaults to analysis request
3. User can override per-analysis

### 3.2 Appearance

- Theme: Apply CSS class to `<html>` element (`light`, `dark`, or follow system)
- Date format: Use in all date displays via `formatDate()` utility
- Number format: Use in all number displays via `formatNumber()` utility

### 3.3 Notifications

- Settings consumed by AGENTS_15 (Auth) notification dispatch logic
- Email on complete: trigger when analysis.status → "completed"
- Email on flag: trigger when flag.confidence >= threshold

## 4. Dependencies

| Service | Usage |
| :-- | :-- |
| AGENTS_15 (Auth) | User context, notification dispatch |
| AGENTS_06 (Agents) | Consumes analysis_defaults on analysis start |
| AGENTS_09 (Output) | Consumes export_formats for PDF/Excel generation |

## 5. Environment Variables

```
SETTINGS_DATABASE_URL=postgresql://fany:password@postgres:5432/fany
```

## 6. Tests

```python
# tests/test_preferences.py
def test_get_preferences_returns_defaults(client, new_user):
    resp = client.get("/settings")
    assert resp.status_code == 200
    data = resp.json()
    assert data["notifications"]["email_on_complete"] == True
    assert data["appearance"]["theme"] == "system"

def test_update_notifications(client, user_with_prefs):
    resp = client.put("/settings/notifications", json={
        "email_on_complete": False,
        "email_on_flag": True,
        "flag_threshold": "low",
        "weekly_digest": True,
        "deal_status_change": False
    })
    assert resp.status_code == 200
    
    # Verify persistence
    resp = client.get("/settings")
    assert resp.json()["notifications"]["email_on_complete"] == False
    assert resp.json()["notifications"]["flag_threshold"] == "low"

def test_update_appearance(client, user_with_prefs):
    resp = client.put("/settings/appearance", json={
        "theme": "dark",
        "date_format": "MM/DD/YYYY",
        "number_format": "us"
    })
    assert resp.status_code == 200

def test_invalid_theme_rejected(client, user_with_prefs):
    resp = client.put("/settings/appearance", json={
        "theme": "invalid",
        "date_format": "DD/MM/YYYY",
        "number_format": "european"
    })
    assert resp.status_code == 422
```

## 7. Success Criteria

- [ ] `docker compose up` brings settings service online
- [ ] `/healthz` returns 200
- [ ] GET /settings returns defaults for new user
- [ ] PUT for each section persists changes
- [ ] Invalid values are rejected with 422
- [ ] Portal renders settings page with all sections
- [ ] Theme toggle changes UI immediately
- [ ] Settings are applied to new analyses (integration test with AGENTS_06)
