# Fany design — "The Ledger" (impeccable redesign)

## Critique of the previous portal (what was actually wrong)

1. **P0 — most of the UI was unstyled.** Components were written against
   Tailwind-style utilities (`bg-blue-600`, `text-sm`, `p-2`, `prose`… ~100
   classes, hundreds of usages) but Tailwind was never installed. Whole
   screens rendered with browser defaults. Several semantic blocks
   (bridge panel, flag board, evidence panel, deal Q&A, stage tracker,
   share manager, portfolio table) had no CSS at all.
2. **P1 — generic SaaS identity.** Indigo→violet gradient text, glassmorphism
   header/cards, glow shadows, Plus Jakarta Sans: indistinguishable from any
   AI dashboard, wrong register for PE diligence.
3. **P1 — hierarchy by accident.** Stat cards, pipeline, findings and
   documents all competed at the same visual weight; the active deal was a
   tinted banner, not the dossier cover it is.
4. **P2 — dark mode would have broken** the moment utilities worked
   (`bg-white`/`text-gray-*` are theme-blind).
5. **P2 — numbers** were not consistently tabular outside the markdown tables.

Heuristic read (Nielsen, pre-redesign): consistency 1/4, aesthetic 1/4,
visibility of status 2/4, recognition 3/4. Cognitive load: high extraneous
load from inconsistent, half-styled components.

## The replacement world: a diligence dossier

- **Palette.** Warm paper (`#f4f0e6`) / surface (`#fdfbf5`), ledger-green ink
  (`#1e563f`) as the single primary, brass (`#a8741a`) reserved for "needs a
  human eye" (hints, deltas, selection), oxblood (`#9c2b1f`) for danger.
  Dark = the reading room at night (deep green-charcoal, parchment text).
  No gradients as identity, no glass decoration.
- **Type.** Fraunces (display: brand, deal names, section titles, stat
  values, document headings, evidence quotes) + Inter (all UI work) +
  IBM Plex Mono (citations, ids, code). Loaded in `index.html`.
  Tabular numerals globally.
- **Shape.** Crisp dossier corners (4/6/8px), hairline rules, a ledger-green tint + full border on the active-deal strip. Shadows warm-tinted, offset.
- **Buttons.** One vocabulary: solid ledger-green primary, paper secondary
  with hairline border, ghost, oxblood danger; same for utility-written
  buttons. Focus-visible ring everywhere; reduced-motion respected.
- **Utilities.** `src/styles/utilities.css` defines exactly the utility
  vocabulary the codebase uses, mapped to tokens (theme-aware), instead of
  adding a framework dependency. New code: prefer `fany-` classes.

## Per-screen

- **Login:** dossier cover — ledger-green panel (brand, promise, what's
  inside) beside the form; labelled inputs, alert-styled error.
- **Shell:** brand mark (ledger "F"), tagline, deal switcher, grouped tabs as
  a dossier index with a 2px rule; active deal strip with Fraunces company
  name, status stamp, EBITDA Δ.
- **Dashboard:** stats as one ledger strip divided by hairlines (Fraunces
  figures), pipeline columns on muted paper, deal cards lift on hover.
- **Workspace/diligence:** findings as dossier entries with citation blocks
  on muted paper, review actions separated by a rule; workstream cards with
  definition-list figures; readiness/open-items as ruled rows.
- **Documents/markdown:** printed-page treatment — Fraunces headings, ledger
  tables (right-aligned tabular figures, first column inked), quote blocks.
- **Bridge/flags/evidence/Q&A/stage/share/portfolio:** styled for the first
  time (bridge as a ruled ledger with brass deltas; evidence quote in
  Fraunces; Q&A as dossier correspondence).
- **States:** dashed-paper empty states with a next action, three-dot pulse
  loading, stamped badges, toasts tinted by kind.

## Storyboard changes

Same routes/tabs/flows (no behaviour change). Hierarchy now reads:
where am I (header + deal strip) → what section (grouped index, disabled
Deal group explains itself) → what needs me (brass) → evidence one click
from every claim. Responsive: cover stacks, stats 2-up, user chip/tagline
drop on small screens, tables scroll within their frame.
