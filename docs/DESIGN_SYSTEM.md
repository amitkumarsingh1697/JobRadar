# JobRadar — Design System (dark-first)

Direction: a calm, information-dense personal command centre. Dense tables and clear hierarchy; little decoration. Dark is the default. Light mode is **deferred** (ADR-010) so the dark-first MVP is not delayed. Tokens are structured so that light mode only needs a second token set later.

Implementation: Tailwind CSS v4 `@theme` variables in `web/src/styles/tokens.css`, consumed by shadcn/ui components through CSS variables. Components must use tokens. Arbitrary values (`text-[13px]`, `bg-[#123]`) are banned by an ESLint rule (`no-restricted-syntax` on className literals matching `\[#|\[\d+px`), with an allowlist file for justified exceptions.

## 1. Colour tokens

All contrast ratios were **computed** (WCAG 2.x relative luminance) in Phase 0. They are not measured in a browser yet.

| Token | Value | Use | Contrast (verified by computation) |
|---|---|---|---|
| `--bg` | `#0E1116` | App background (deep slate, not black) | — |
| `--surface-1` | `#151A21` | Cards, sidebar | — |
| `--surface-2` | `#1C222B` | Raised: popovers, table header, drawer | — |
| `--surface-3` | `#232B36` | Hover rows, selected nav item | — |
| `--border-subtle` | `#2A3340` | Dividers, card outlines (decorative) | 1.4.11 does not apply to decorative borders |
| `--border-input` | `#626E80` | Inputs, checkboxes, essential boundaries | 3.38:1 on surface-1, 3.66:1 on bg (passes the 3:1 non-text rule) |
| `--text-primary` | `#E6EAF0` | Body text, headings | 15.66 on bg; 13.25 on surface-2 |
| `--text-secondary` | `#A9B2C0` | Labels, metadata | 8.84 on bg; 7.48 on surface-2 |
| `--text-muted` | `#8A94A3` | Hints, timestamps (never essential info alone) | 5.70 on surface-1 |
| `--accent` | `#5B5BD6` | Primary buttons, active nav indicator (indigo/violet) | white text on it 5.37 |
| `--accent-text` | `#A5A8FF` | Links, accent text on dark | 8.69 on bg |
| `--focus-ring` | `#8B8EFF` | 2 px outline + 2 px offset | 6.67 on bg |
| `--success` | `#4CC38A` | Restrained emerald (text/icon); solid bg uses 15% tint | 8.54 on bg |
| `--warning` | `#E5A54B` | Amber | 8.84 on bg |
| `--danger` | `#F07178` | Muted red text; solid destructive button `#C2414B` with white text 5.06 | 6.61 on bg |
| `--info` | `#6CB6FF` | Informational | 8.80 on bg |
| Tints | `color-mix(in oklab, <token> 15%, transparent)` | Badge backgrounds | Text on tints uses the full-strength token |

**Semantic status colours** (badges always include a text label or icon, never colour alone):
- Verification: `verified_open` success · `likely_open` info · `unverified` muted · `temporarily_unavailable` warning · `restricted` warning · `closed` danger.
- Eligibility: `confirmed` success · `likely` info · `unknown` muted (dashed outline) · `excluded` danger.
- Application status: New muted · Shortlisted accent · Applied info · Assessment/Interview warning · Offer success · Rejected/Withdrawn/Closed danger-muted · Skipped muted · Follow-up due warning · No response muted.
- Data provenance: **FIXTURE / TEST DATA** striped amber badge on any fixture record and run.

**Chart palette** (categorical, in order): `#8B8EFF`, `#4CC38A`, `#E5A54B`, `#6CB6FF`, `#F07178`, `#C084FC`. Every colour is ≥6:1 on surface-1. Gridlines use `--border-subtle`. Series also differ by marker or label so they can be told apart without colour.

## 2. Typography
- **Typeface: Geist** (locked, ADR-009) via `@fontsource-variable/geist`, self-hosted, so no third-party font CDN loads at runtime. **Geist Mono** for IDs, cron and numbers in tables (tabular figures).
- Reason: Geist was the spec's preferred choice, and its tabular numerals and compact width suit dense tables. Inter was the alternative.

| Token | Size / line-height | Weight | Use |
|---|---|---|---|
| `text-xs` | 12 / 16 | 450 | Badges, table meta |
| `text-sm` | 13 / 20 | 450 | Table cells, dense UI (default in tables) |
| `text-base` | 14 / 22 | 450 | Body default |
| `text-md` | 16 / 24 | 500 | Card titles |
| `text-lg` | 18 / 26 | 600 | Section headings |
| `text-xl` | 22 / 30 | 600 | Page titles |
| `text-2xl` | 28 / 36 | 600 | Dashboard KPIs |
Minimum interactive text 13 px. Users can zoom to 200% without loss (no fixed-height text containers).

## 3. Spacing, radius, elevation
- Spacing scale (4 px base): `0, 1=4, 2=8, 3=12, 4=16, 5=20, 6=24, 8=32, 10=40, 12=48, 16=64`.
- Density: table row 40 px (comfortable) / 32 px (compact toggle). Card padding 16 px (mobile) / 20 px (desktop). Page gutter 16 px mobile, 24 px tablet, 32 px desktop.
- Radius: `--radius-sm 6px` (badges, inputs), `--radius-md 8px` (buttons, cards), `--radius-lg 12px` (dialogs, drawers).
- Elevation (dark UIs show depth by surface colour more than shadow): `shadow-1: 0 1px 0 0 rgb(255 255 255 / 0.03) inset, 0 1px 2px rgb(0 0 0 / 0.4)`; `shadow-2` for popovers/drawers: `0 8px 24px rgb(0 0 0 / 0.45)`. No glow, glass or gradients. The only gradient allowed is a 1 px accent hairline on the active nav item.

## 4. Interaction states
| State | Treatment |
|---|---|
| Hover | surface step up (surface-1 → surface-2 → surface-3) |
| Active/pressed | surface-3 + 1 px inset border-input |
| Focus-visible | 2 px `--focus-ring` outline, 2 px offset, on every focusable element. Never removed. |
| Selected (row/nav) | surface-3 + 2 px accent left bar |
| Disabled | 50% opacity text, `cursor: not-allowed`, still reachable by keyboard when it is an explanation trigger |
| Loading | skeletons matching final layout. Spinners only inside buttons. Delayed 200 ms to avoid flash. |
| Error | danger text + icon + message next to the field. A form-level summary links to fields. |

## 5. Motion
- Durations: `--dur-1 120ms` (hover/press), `--dur-2 200ms` (popovers, toasts), `--dur-3 280ms` (drawers). Easing `cubic-bezier(0.2, 0, 0, 1)`.
- Only opacity and transform. No parallax, no looping animation except progress indicators.
- `@media (prefers-reduced-motion: reduce)` sets all durations to 0 ms and disables the skeleton shimmer.

## 6. Breakpoints & layout
| Name | Min width | Layout |
|---|---|---|
| `sm` | 0 | Bottom tab bar (5 items: Dashboard, Jobs, Tracker, Runs, More). Jobs as cards. Drawers become full-screen sheets. |
| `md` | 768 | Collapsible icon rail sidebar (64 px). Tables with priority columns only. |
| `lg` | 1024 | Full sidebar (240 px). Job detail opens as a right drawer (560 px) over the list. |
| `xl` | 1440 | Job detail can be pinned as a split pane. |
Core workflows must have no horizontal page overflow at 360 px width. Wide tables scroll inside their own container with a sticky first column.

## 7. Component inventory (shadcn/ui base → JobRadar compositions)
Base (copied via shadcn CLI): Button, Input, Textarea, Select, Combobox (Command + Popover), Checkbox, Switch, RadioGroup, Slider, Tabs, Dialog, AlertDialog, Sheet/Drawer, DropdownMenu, Tooltip, Popover, Badge, Card, Table, Skeleton, Separator, ScrollArea, Toggle, Form (RHF bindings), Sonner Toaster, Breadcrumb, Pagination, Calendar/DatePicker.

JobRadar compositions:
| Component | Purpose |
|---|---|
| `AppShell` | Sidebar / rail / bottom tabs, top bar with search, run status pill, owner menu |
| `PageHeader` | Title, description, primary action, secondary actions |
| `KpiTile` | Number + delta + sparkline (sparkline hidden when < 7 data points) |
| `ScoreMeter` | 0–100 horizontal meter with numeric label and coverage hatch for unknown share |
| `ScoreBreakdown` | Component table: score, weight, known/unknown, evidence chips |
| `EvidenceQuote` | Quoted source text + source badge + "open source" link |
| `StatusBadge` / `VerificationBadge` / `EligibilityBadge` / `ConfidenceBadge` / `FixtureBadge` | Semantic badges |
| `SalaryDisplay` | Raw string, then normalized values in muted text with FX date; "Not disclosed" if unknown |
| `DataTable` | TanStack Table wrapper: column visibility, sort, row selection, sticky header, keyboard row nav, URL-synced state |
| `FilterBar` | Chips + "Filters" sheet. Shows the active filter count and has "Clear all". State lives in URL search params. |
| `JobCard` | Mobile job representation |
| `RunProgress` | Stage stepper with per-stage counts and status |
| `SourceHealthList` | Per source: status dot + text, last success, error |
| `CronField` | Friendly preset picker ↔ cron text with next-5 preview in timezone |
| `EmptyState` | Icon, one-line explanation, primary action |
| `ConfirmAction` | AlertDialog with typed confirmation for destructive actions |
| `SecretStatus` | "Configured · fingerprint ab12" or "Not configured", never the value |

## 8. Accessibility rules (acceptance-level)
- Landmarks: `header`, `nav` (labelled), `main`, `aside` (drawer). One `h1` per page. Logical heading order.
- All interactive elements reachable and operable by keyboard. Drawers and dialogs trap focus and return it on close. `Esc` closes.
- Tables: real `<table>` semantics. Sortable headers are buttons with `aria-sort`. Row actions reachable by Tab, not hover only.
- Kanban drag and drop is optional. Every status change is also available from a menu (spec requirement).
- Live regions: run progress announces stage changes politely. Toasts use `role=status` (errors use `role=alert`).
- Charts include a visually hidden data table or `aria-label` summary.
- Contrast per §1. Target size ≥ 24×24 px (≥ 44×44 on touch layouts).
- Language `en-IN`. Dates are displayed as `30 Nov 2026, 18:25 IST`, with a relative time in a tooltip.
- Automated checks: `@axe-core/playwright` on every primary route in CI (0 serious/critical violations).

## 9. Content & tone
Plain, specific and honest. "Remote eligibility unknown: the posting says 'Remote' without listing countries" is preferred to "Remote ✓". The UI never shows an uncertain value as certain. Numbers include units and currency.
