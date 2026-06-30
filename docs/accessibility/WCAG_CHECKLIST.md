# WCAG 2.1 AA Compliance Checklist -- Fany Portal

**Last updated:** 2026-06-30  
**Scope:** Portal SPA (React + Vite) at `portal/`

---

## Status Key

- PASS -- Verified compliant
- FAIL -- Known non-compliant, fix required
- UNTESTED -- Not yet audited

---

## 1. Perceivable

### 1.1 Text Alternatives (1.1.1)

| Criterion | Status | Notes |
|-----------|--------|-------|
| All images have alt text | UNTESTED | Audit img/svg elements in portal components |
| Decorative images use alt="" | UNTESTED | |
| Complex charts have text descriptions | UNTESTED | Dashboard charts need aria-label |

### 1.3 Adaptable (1.3.1 - 1.3.5)

| Criterion | Status | Notes |
|-----------|--------|-------|
| Semantic HTML headings (h1-h6 hierarchy) | UNTESTED | |
| Form inputs have associated labels | UNTESTED | Check login, upload, settings forms |
| Tables use th/scope for headers | UNTESTED | Admin user/org tables |
| Meaningful sequence preserved | UNTESTED | |

### 1.4 Distinguishable

| Criterion | Status | Notes |
|-----------|--------|-------|
| Color contrast >= 4.5:1 (normal text) | UNTESTED | Run Lighthouse/axe on all pages |
| Color contrast >= 3:1 (large text) | UNTESTED | |
| Color not sole means of conveying info | UNTESTED | Status indicators, alerts |
| Text resizable to 200% without loss | UNTESTED | |
| Non-text contrast >= 3:1 (UI components) | UNTESTED | Buttons, form borders, icons |

---

## 2. Operable

### 2.1 Keyboard Accessible

| Criterion | Status | Notes |
|-----------|--------|-------|
| All functionality via keyboard | UNTESTED | Tab through all flows |
| No keyboard traps | UNTESTED | Modal dialogs, dropdowns |
| Skip navigation link | UNTESTED | Add if missing |

### 2.4 Navigable

| Criterion | Status | Notes |
|-----------|--------|-------|
| Focus order logical and intuitive | UNTESTED | |
| Focus indicators visible | UNTESTED | Check :focus-visible styles |
| Link purpose clear from text | UNTESTED | Avoid "click here" |
| Page titles descriptive | UNTESTED | React Helmet/document.title |
| Multiple ways to locate pages | UNTESTED | Nav + search/breadcrumbs |

### 2.5 Input Modalities

| Criterion | Status | Notes |
|-----------|--------|-------|
| Touch target >= 44x44 CSS px | UNTESTED | Mobile viewport |
| Motion-based input has alternatives | UNTESTED | |

---

## 3. Understandable

### 3.1 Readable

| Criterion | Status | Notes |
|-----------|--------|-------|
| Page lang attribute set | UNTESTED | Check html[lang="en"] |
| Abbreviations explained | UNTESTED | DCF, LBO, EBITDA tooltips |

### 3.2 Predictable

| Criterion | Status | Notes |
|-----------|--------|-------|
| No unexpected context changes on focus | UNTESTED | |
| Consistent navigation across pages | UNTESTED | |

### 3.3 Input Assistance

| Criterion | Status | Notes |
|-----------|--------|-------|
| Error identification (aria-invalid) | UNTESTED | Form validation messages |
| Labels or instructions for input | UNTESTED | |
| Error suggestions provided | UNTESTED | |
| Error prevention (confirm destructive) | UNTESTED | Delete deal, deactivate user |

---

## 4. Robust

### 4.1 Compatible

| Criterion | Status | Notes |
|-----------|--------|-------|
| Valid HTML (no duplicate IDs) | UNTESTED | |
| ARIA roles/properties correct | UNTESTED | |
| Status messages use aria-live | UNTESTED | Toast notifications, upload progress |

---

## Automated Audit Commands

### axe-core (via @axe-core/cli)

```bash
# Install
npm install -g @axe-core/cli

# Run against local dev server
axe http://localhost:5173 --tags wcag2a,wcag2aa --show-errors

# Run against specific pages
axe http://localhost:5173/deals http://localhost:5173/settings --tags wcag2aa
```

### Lighthouse

```bash
# CLI audit
npx lighthouse http://localhost:5173 --only-categories=accessibility --output=json --output-path=./a11y-report.json

# Chrome DevTools
# 1. Open DevTools > Lighthouse tab
# 2. Check "Accessibility" category
# 3. Run audit
```

### eslint-plugin-jsx-a11y (static analysis)

```bash
# Add to portal devDependencies
cd portal && npm install -D eslint-plugin-jsx-a11y

# Add to .eslintrc
# "extends": ["plugin:jsx-a11y/recommended"]

# Run
npx eslint src/ --ext .tsx,.jsx
```

### Manual Testing

```bash
# Screen reader testing (Linux)
orca  # GNOME screen reader

# Keyboard-only navigation
# Tab through all interactive elements, verify focus ring visible
# Shift+Tab for reverse, Enter/Space for activation, Escape for dismiss
```
