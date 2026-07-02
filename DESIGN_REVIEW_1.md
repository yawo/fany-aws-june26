# DESIGN_REVIEW_1 — Fany Portal UI/UX

**Reviewer:** Opus 4.8 · **Date:** 2026-07-02 · **Builder:** Sonnet
**Scope:** `portal/` (React + Vite, `fany-*` CSS design system in `src/styles/design-system.css`)

> Read this top-to-bottom, then implement in priority order (P0 → P2). Each item has a
> **Why**, a **Change**, and where useful a code sketch. Acceptance criteria are at the end.
> Do **not** rewrite the design system — it's good. The wins here are structural (how the app
> is navigated) and consistency, not new visual language.

---

## 0. Product context (so design decisions have a north star)

Fany turns reported financials into auditable, investment-grade adjusted financials for
**European mid-market PE**. The user is a **VP/Principal billing €500–2,000/hr** doing financial
due diligence. That persona wants: **density without clutter, provenance always one click away,
zero ceremony to get into a deal, and a UI that reads as investment-grade** — restrained, precise,
trustworthy. Not a consumer SaaS with big friendly buttons.

Design principle for every decision below: **"Would a Principal trust this with a €30k deal?"**

---

## 1. What's already good — keep it

- **Token system** (`design-system.css`): light/dark parity, sensible radius/shadow/transition
  scales, glass surfaces, semantic colors. Keep the token architecture as-is.
- **Component vocabulary**: `fany-card`, `fany-stat`, `fany-badge`, `fany-tab`, `fany-btn`,
  `fany-progress` are coherent. Extend them, don't replace them.
- **Dashboard information architecture**: stats → quick actions → pipeline → recent → usage is
  the right order.
- **Degraded-data badges** and per-section error/loading states — genuinely good, keep.

---

## 2. P0 — Structural UX (the real problems)

### 2.1 The Deal ULID paste is the single worst UX flaw — replace with a deal switcher

**Where:** `App.tsx` lines 113–134. To open Workspace/Checklist/Graph/Simulator/Flags/Audit the
user must **hand-type a raw ULID** (`01J0DEAL000000000000000001`) into a global input that sits
above the tabs. No human remembers a ULID. This field is also shown on Dashboard/Settings/Admin
where it does nothing.

**Why it's bad:** breaks the core loop (get into a deal). It leaks a database primary key into the
primary navigation surface. It's the opposite of investment-grade.

**Change — introduce a "current deal" context model:**

1. **Deals become clickable.** Pipeline cards (`Dashboard.tsx:150`) and Recent-analysis rows
   (`:176`) get an `onClick`/`role="button"` that sets the active deal and routes to Workspace.
   This is how ~90% of deal-opens should happen.
2. **A deal switcher** in the header replaces the global ULID input: a button showing the current
   deal (`Acme Robotics · in progress`) that opens a **searchable command-palette-style picker**
   (search by company name, backed by the pipeline/recent lists you already fetch). Keyboard: `⌘K`.
   Free-text ULID entry stays available *inside* the picker as a power-user fallback — not as the
   front door.
3. **A persistent deal context bar** (below the header, above deal-scoped content) showing the
   active deal: company name, status badge, EBITDA Δ, and a "Switch deal" affordance. This is the
   "you are here" that's completely missing today.

```tsx
// Sketch: header deal switcher (replaces the ULID <input> block in App.tsx)
<button className="fany-deal-switcher" onClick={openDealPalette} aria-haspopup="dialog">
  {activeDeal
    ? <><strong>{activeDeal.company}</strong><span className="fany-badge fany-badge--info">{activeDeal.status}</span></>
    : <span>Select a deal…</span>}
  <kbd>⌘K</kbd>
</button>
```

Lift `activeDeal` into `Shell` state (replacing the raw `dealId` string with
`{ deal_id, company, status } | null`). Deal-scoped tabs read `activeDeal.deal_id`.

### 2.2 Split navigation into global vs. deal-scoped — the flat 11-tab bar hides the model

**Where:** `App.tsx:34–46, 136–149`. Eleven tabs in one flat wrapping row. Two problems:

- **Global and deal-scoped tabs are mixed.** Dashboard/Teams/Notifications/Settings/Admin are
  *global*; Workspace/Checklist/Graph/Simulator/Flags/Audit only mean anything *inside a deal*.
  Today a deal-scoped tab with no deal just dead-ends on "Enter a deal ULID above."
- Eleven equal-weight tabs is a lot of undifferentiated choice for a data-dense tool.

**Change — a persistent left sidebar with two groups + a deal sub-nav:**

```
┌────────────┬─────────────────────────────────────────────┐
│  Fany      │  [ Deal context bar: Acme Robotics · active ]│
│            │                                              │
│  OVERVIEW  │  ┌ Workspace │ Checklist │ Graph │ Sim │ …┐  │  ← deal sub-nav
│  ▸ Dashboard│ │                                       │  │     (only when a
│            │  │           panel content               │  │      deal is active)
│  DEAL      │  └───────────────────────────────────────┘  │
│  ▸ Workspace                                              │
│  ▸ Checklist                                              │
│  ▸ Graph … │                                              │
│            │                                              │
│  ORG       │                                              │
│  ▸ Teams   │                                              │
│  ▸ Settings│                                              │
│  ▸ Admin   │                                              │
└────────────┴─────────────────────────────────────────────┘
```

- Sidebar groups: **Overview** (Dashboard) · **Deal** (the 6 deal-scoped views, disabled/greyed
  with a tooltip "Select a deal first" when no deal is active) · **Org** (Teams, Notifications,
  Settings, Admin). Admin still filtered by `role === "admin"` (`App.tsx:91`).
- On mobile the sidebar collapses to a top bar + slide-over drawer (hamburger). Reuse the existing
  `768px` breakpoint.
- Keep the `role="tablist"` semantics for the **deal sub-nav** row; the primary sidebar is
  `<nav>` with a list of links/buttons, not tabs.

If a full sidebar is too large a change for one pass, the **minimum viable** version is: keep the
top tab bar but **visually group it into three segments** (Overview | Deal | Org) with the Deal
segment disabled until a deal is active, plus the deal context bar from 2.1. Ship that first.

### 2.3 Delete `responsive.css` — it's dead code

**Where:** `portal/src/styles/responsive.css`. Every selector targets **Tailwind classes**
(`.max-w-6xl`, `.flex-wrap`, `input.max-w-md`, `header .flex`) that **do not exist in this app** —
the portal uses `fany-*` classes and inline styles. This file styles nothing.

**Change:** delete the file and its import. Real responsive rules already live in
`design-system.css` (`@media (max-width: 768px)` at line 891). Add any new breakpoints there.
Don't forget to remove the `import` if one exists in `main.tsx`/`styles.css`.

---

## 3. P1 — Consistency & accessibility

### 3.1 Extract repeated inline styles into design-system classes

86 inline `style={{…}}` across components (Dashboard 23, Workspace 21, AppearanceSection 19…).
This is where drift starts. Promote the recurring patterns to classes:

| Repeated inline pattern | New class |
|---|---|
| stat grid `grid, auto-fit minmax(10rem,1fr), gap` | `.fany-grid--stats` |
| section header row `flex, align, gap, margin-bottom` | `.fany-section-head` |
| card-empty prompt `card, center, padding 3rem` | `.fany-empty` (icon + text + action) |
| download link `color: var(--text-accent)` | `.fany-link` |
| vertical stack `flex column gap` | `.fany-stack` (or a couple of `--gap` variants) |

Keep one-off positional styles inline; only promote what appears 3+ times.

### 3.2 Tab/keyboard accessibility

`App.tsx` tabs set `role="tab"`/`aria-selected` but are missing: roving `tabIndex` (only the
active tab should be `0`), **arrow-key navigation**, and `aria-controls`/`id` wiring to the
`tabpanel`s. Add a small `useTablist` hook or handle `onKeyDown` (Left/Right/Home/End). Same for
the settings nav.

### 3.3 Global focus-visible ring

Only `.fany-input:focus` has a visible ring. Buttons, tabs, links, cards-as-buttons need one for
keyboard users. Add once:

```css
:where(button, a, [role="tab"], [role="button"], input, select, textarea):focus-visible {
  outline: 2px solid var(--border-accent);
  outline-offset: 2px;
  border-radius: var(--radius-sm);
}
```

Also add a real **skip link** — `#main` exists (`App.tsx:113`) but nothing targets it.

### 3.4 Remove dev leakage from the Login screen

`Login.tsx:64–66` ships a developer note in the product UI:
*"v1 uses a signed bearer token · OIDC is the production path."* Remove it (or gate behind a dev
flag). Users at a PE firm should never see internal auth-roadmap notes.

### 3.5 Font loading

`design-system.css:5` pulls Plus Jakarta Sans via `@import` (render-blocking, and CSP-hostile if
the portal ever tightens headers). And `--font-mono` names **JetBrains Mono** which is never
loaded, so mono text silently falls back. Either: (a) self-host the two families and drop the
`@import`, or (b) at minimum move the font to a `<link rel="preconnect">`+`<link>` in
`index.html` and fix the mono stack to a font that's actually present. Prefer (a).

---

## 4. P2 — Elegance / polish

- **Stat cards** (`Dashboard.tsx:97–113`): add a delta/trend line (e.g. `▲ 12% vs last quarter`)
  using the existing `--text-success/danger`. Give "Credits Left" a mini `fany-progress` inline so
  the number has context without scrolling to the Usage section. Right now every stat is a bare
  number — flat hierarchy.
- **Skeletons over dot-spinners** for content regions (Dashboard, lists, graph). The dot loader is
  fine for the initial auth check; for content it causes layout shift. Add a `.fany-skeleton`
  shimmer (reuse the `progress-shimmer` keyframe) sized to the real content.
- **Empty states** (`App.tsx:177`, `Workspace.tsx:113`, pipeline "No deals"): upgrade bare text to
  `.fany-empty` = muted icon + one line + a primary action ("Upload the first document").
- **Type scale**: sizes are ad hoc (0.68 → 1.5rem sprinkled inline). Define tokens
  (`--text-xs: .72rem … --text-2xl: 1.5rem`) and use them. Tightens vertical rhythm and makes the
  density intentional rather than accidental.
- **Optional restrained palette** (only if you want more "investment-grade" than the current
  indigo/violet): keep the token *names*, swap values to a deep-ink neutral + a single confident
  accent (e.g. a deep teal `#0f766e` or ink-blue `#1e3a5f`) + semantic red/amber/green. Violet
  gradients read a touch consumer-y for a €2k/hr audience. This is a **taste call — present it,
  don't force it**; the current palette is competent.
- **Graph explorer** (`GraphExplorer.tsx`): deterministic circular layout is a fine lean choice
  (keep — no react-flow). Add hover highlighting of connected edges and a legend for node types;
  that's the cheap 80% of "feels premium" without a physics dependency.

---

## 5. Implementation order for Sonnet

1. **P0.1 + P0.2-minimum + P0.3** in one pass: deal-context model (clickable deals + header
   switcher + context bar), group the tabs into Overview/Deal/Org with Deal disabled until a deal
   is active, delete `responsive.css`. This is the highest-leverage change — do it first.
2. **P0.2-full** (sidebar) if time allows after 1 lands and tests pass.
3. **P1** consistency/a11y batch (classes, focus ring, tab keyboard nav, login note, fonts).
4. **P2** polish, cherry-picking by effort. Palette change last and only with sign-off.

Keep every change inside the existing `fany-*` system. No new UI dependency (bundle-lean is a PRD
constraint — see `GraphExplorer.tsx` header comment). Update/add component tests
(`*.test.tsx` already exist for Dashboard, Upload, etc.) for the new deal-switcher and disabled
deal-tab behavior.

---

## 6. Acceptance criteria

- [ ] A user can open any deal **without typing a ULID** — via clicking a pipeline/recent card and
      via the header deal switcher (search by company). ULID entry survives only as a fallback.
- [ ] The **active deal is always visible** (company + status) while in a deal-scoped view.
- [ ] Deal-scoped nav items are **visibly disabled** (with reason) when no deal is active — no more
      "Enter a deal ULID above" dead-end.
- [ ] Global vs deal-scoped navigation is **visually distinct** (groups or sidebar).
- [ ] `responsive.css` is **deleted**; no dead selectors remain.
- [ ] Every interactive element shows a **visible focus ring**; tabs are **arrow-key navigable**;
      a working **skip link** targets `#main`.
- [ ] The **dev auth note is gone** from Login.
- [ ] No raw `style={{…}}` for any pattern that now has a class; repeated patterns are classes.
- [ ] Light **and** dark themes both pass a manual contrast check on new surfaces.
- [ ] `npm test` and typecheck pass; new behavior has tests.
```
