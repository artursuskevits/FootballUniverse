# Football Universe — DESIGN.md

Design system of the Football Browser (`web/`). **All frontend changes must conform to this file.** Tokens live in
`web/src/tokens.css`; components in `web/src/ui.tsx`. If a rule here and the code disagree, fix the code or change this file in
the same commit.

## 1. Concept

A professional football-analytics workstation that is also a deep strategy game: dense, calm, readable for multi-hour sessions.
Working name of the look: **"Floodlight"** — near-black pitch-tinted neutrals, one turf-green accent, numbers first.

Research basis (VoltAgent/awesome-design-md, MIT; tokens there are extracted from public CSS, not official brand specs — we take
*principles*, never logos, proprietary fonts or assets):

| Reference | What we take |
|---|---|
| Linear | surface ladder instead of shadows, 1px hairlines, scarce accent, 4px base unit, 56px chrome |
| Raycast | command palette (Ctrl+K), keycap glyphs, 36px controls, tight 6×10 row padding, active row = filled surface |
| Airtable | filter rail with counts, hairline rows, horizontal scroll tables, column configuration |
| Sentry | dense information panels; one canvas polarity per page; accent used for one element per viewport |
| Spotify | profile pages with an identity colour per entity; fixed sidebar + content; density over air |
| Vercel | component consistency, mono for technical labels/table headers, weight ceiling 600 |
| Kraken | restrained accent reserved for actions; tabular numerals for statistics |
| PostHog / Supabase | dark dashboard patterns for analytics |

**Avoid**: oversized cards, large empty areas, decorative gradients, radius above 10px, hero/marketing blocks, duplicated
information, animation without function, shadows as the main depth device.

## 2. Tokens

Dark is the default; light is supported through the same semantic tokens (`:root[data-theme="light"]`, plus
`prefers-color-scheme` when no explicit choice). Never use raw hex in components — only `var(--token)`.

### Colour (dark)
| Token | Value | Use |
|---|---|---|
| `--bg` | `#0c0f12` | canvas |
| `--surface-1` | `#12161b` | sidebar, top bar, table body |
| `--surface-2` | `#181d24` | cards, inputs |
| `--surface-3` | `#1f2630` | hover, active row, popovers |
| `--line` | `#252d38` | 1px hairlines |
| `--line-strong` | `#364252` | input borders, focus-adjacent |
| `--text` | `#e6ebf1` | primary text |
| `--text-2` | `#a3afbe` | secondary text |
| `--text-3` | `#6f7c8d` | tertiary, disabled labels |
| `--accent` | `#3fb68b` | primary action, active nav, links to entities in headers |
| `--accent-weak` | `#3fb68b22` | selected row tint, focus ring fill |
| `--link` | `#6aa9ff` | entity links inside tables |
| `--win` / `--draw` / `--loss` | `#3fb68b` / `#d9a441` / `#e06666` | results, form guides |
| `--warn` / `--err` / `--info` | `#d9a441` / `#e06666` / `#6aa9ff` | notices |
| `--promo` / `--relg` | `#3fb68b` / `#e06666` | promotion / relegation zone markers |
| `--cont-1..3` | `#4a90e2`, `#8a6ae0`, `#c07a3a` | continental places (reserved) |

Light theme overrides every token with the same names (canvas `#f4f6f8`, surfaces white / `#eef1f5`, text `#18202a`).
Accent on light is `#1f8f69`. Contrast rules in §13.

### Rating colours (perceived rating 1–20; **public estimate only**)
`--r-low #8a97a8` (1–9) · `--r-mid #c9d3df` on `--surface-3` (10–12) · `--r-good #4a90e2` (13–15) · `--r-high #3fb68b` (16–17) ·
`--r-elite #e8c24a` (18–20). Always accompanied by the number; never colour alone.

### Typography
Font stack (no proprietary or downloaded fonts): `Inter, "Segoe UI Variable", "Segoe UI", system-ui, sans-serif`; mono:
`"Cascadia Mono", "JetBrains Mono", ui-monospace, monospace`. Numbers in tables use `font-variant-numeric: tabular-nums`.

| Token | Size / weight / line | Use |
|---|---|---|
| `--fs-page` | 20 / 600 / 28 | page title (one per page) |
| `--fs-section` | 13 / 600 / 18, uppercase `+0.04em` | card and section headers |
| `--fs-body` | 13 / 400 / 20 | default UI and table text |
| `--fs-small` | 12 / 400 / 16 | meta, captions |
| `--fs-micro` | 11 / 500 / 14, mono | table headers, keycaps, badges |
| `--fs-stat` | 22 / 600 / 26 tabular | headline numbers in profile headers |
Weight ceiling 600. Sentence case everywhere except section headers.

### Spacing, radius, elevation
- Base unit 4px: `--s-1 4, --s-2 8, --s-3 12, --s-4 16, --s-5 24, --s-6 32`. Page gutter 16 (desktop 20). Card padding 12–16
  (**never above 16**). Table cell padding 6×10 (normal) / 3×8 (compact).
- Radius: `--r-1 3` (badges, keycaps) · `--r-2 6` (inputs, buttons, rows) · `--r-3 8` (cards, popovers). Nothing above 10.
- Elevation by surface ladder and hairline, not shadow. Only popovers/modals use one shadow: `0 8px 24px #0008`.
- Control heights: 28 (compact), 32 (default), 36 (primary/search).
- Motion: `--t-fast 100ms`, `--t-base 160ms`, easing `cubic-bezier(.2,0,0,1)`.

## 3. Layout and page construction
```
┌ sidebar 208px (collapsible to 56) ┬ topbar 48px: back/forward · breadcrumbs · [Ctrl+K search] · date · time controls ┐
│ World / Associations / Players /   ├ content (max 1680px, gutter 16–20) ──────────────────────────────────────────┤
│ Staff / Bookmarks / Recent / Saves │  page header (title + meta chips + actions)                                  │
└────────────────────────────────────┴──  main area + optional right rail 300px (related, quick facts)              ┘
```
Rules: one `h1` per page; header = identity + 3–6 key facts inline (not a hero); content in 12-column CSS grid with 12px gaps;
tables go full width of their column; secondary information goes to a right rail, not below the fold; no information is shown
twice on one page. Every entity name anywhere is a link to its page.

## 4. Navigation
- Persistent left sidebar: World, Associations, Competitions (planned), Players, Staff, then **Bookmarks** and **Recent** lists,
  then Worlds & saves. Active item: `--surface-3` fill + 2px accent bar on the left.
- Top bar: back/forward buttons (browser history), breadcrumbs (Confederation › Association › Competition › Club), global
  search trigger, **current game date** (always visible, mono) and time controls (1 day / 1 week / 1 month / 3 months / 1 year)
  with job progress inline.
- Ctrl+K command palette (see §5); `g` then `p`/`a`/`s`/`h` navigation shortcuts; `[`/`]` back/forward; `\` toggle compact.
- Bookmarks: star button in every entity header; stored in `localStorage` (per world name). Recent: last 12 visited entities.

## 5. Search / command palette
Centered popover 560px wide, input 36px, rows 6×10 padding, active row `--surface-3`. Groups (Players, Clubs, Competitions,
Countries, Staff) with counts; each row: name, secondary meta (country · club), keycap hint on the active row (`↵`). Also
commands: "Advance 1 day/week/month", "Toggle compact", "Toggle theme", "Go to …". Up/Down/Enter/Esc; results < 150 ms
(server-side, never the whole list). Empty state: recent entities.

## 6. Tables and filters (Airtable/Linear)
- Header row: mono micro text, `--text-3`, sticky; sortable columns show ▲▼ and `aria-sort`. Rows hairline-separated, hover
  `--surface-3`, selected `--accent-weak`. Numeric columns right-aligned tabular.
- Density toggle: **Normal** (row 32) / **Compact** (row 24). Persisted.
- Column chooser (⚙) per table; choice persisted per table id. Server-side paging/sorting/filtering only (no list of
  hundreds of thousands of rows in the browser).
- Filter bar above the table: chips for active filters (`position: FWD ✕`), "Save filter" stores named presets (localStorage).
- Row selection checkbox → **Compare** (up to 4 players) opens side-by-side view.
- Hidden attributes (true ability/potential) are never columns, filters or sort keys. Only the public perceived rating exists.

## 7. Buttons and forms
Primary (accent fill, dark text, one per view), secondary (surface-2 + line-strong border), ghost (text only), danger (text
`--err`). Radius `--r-2`; height 32 (28 compact). Focus: 2px `--accent` ring with 2px offset. Inputs: surface-2, 1px
`--line-strong`, label above in `--fs-small`; inline validation message under the field in `--err`; disabled at 50%.

## 8. Charts
Minimal axes, hairline gridlines, direct labels over legends, no 3D, no gradients fills (flat 12% tint under lines only).
Series colours: `--accent`, `--info`, `--warn`, `--text-2`; max 4 series. Always show values on hover and in a data table
fallback; tabular numerals. Sparkline for form (last 5 results as W/D/L squares `--win/--draw/--loss`).

## 9. Competition views
- **League table**: columns `# | club | P W D L | GF GA GD | Pts | form`. Position cell carries a 3px left zone marker
  (`--promo`, continental `--cont-*`, `--relg`) with a legend under the table. Leader row tinted `--accent-weak`.
  Tie-break rule shown as a caption.
- **Fixtures/results**: grouped by date; score centred in mono; `aet`, `(4–3 pens)`, aggregate for two legs.
- **Knockout bracket**: columns per round (left→right), tie boxes 28px per leg line, winner bold, loser `--text-3`;
  horizontal scroll with sticky round headers; final highlighted with accent border.
- **Groups / league phase**: one compact table per group in a responsive grid (2–4 columns).
- Season selector always at the top right of the competition header.

## 10. Entity profiles (Spotify-inspired identity, restrained)
- Header band (not a hero): 56px square initials/crest tile with an **identity colour derived from the entity name hash** (hue,
  fixed saturation/lightness so contrast holds), name (`--fs-page`), meta chips (country, league, age, position), headline
  stats in `--fs-stat`, actions (bookmark, compare).
- **Player**: tabs Overview · Stats · History · (Scouting — marked *Not implemented* until real). Public perceived rating with
  its error band (“≈ 14 ± 3”); attributes section per §11; origin chip (`synthetic` / `real`, estimated fields flagged).
- **Club**: tabs Squad · Fixtures · Table · Staff · History; squad table with position grouping (GK/DEF/MID/FWD), apps/goals/ratings.
- **Association/country**: competitions list with tier, calendar state, clubs, national team (when implemented).

## 11. Game attributes display
Attributes are 1–20 (technical, mental, physical, goalkeeping). Display as a 2–3 column list: label left, value right in a
24px tinted box (rating palette), sorted by group; hidden/unknown values show `?`, never a guess. Scouting-derived values carry
a confidence dot (●●●○) and tooltip "estimate". Position proficiency as a pitch mini-map (heat tint by proficiency) plus a
list (`Natural`, `Accomplished`, `Competent`, `Unconvincing`). **True ability and potential are never rendered or exposed.**

## 12. News feed and transfers (specification for future screens; do not mock with fake data)
- **News**: single-column list, 12px gaps, each item: 20px category glyph, one-line headline, meta (date · entities as links),
  optional 2-line body. Filter chips by category. Items come only from real simulation events.
- **Transfers**: master list (filterable table) + right detail rail (player summary, contract, valuation, bids timeline).
  Negotiation as a vertical timeline with clear state chips (`Offer`, `Counter`, `Agreed`, `Rejected`); money right-aligned
  tabular with currency; destructive actions need confirmation.

## 13. States and accessibility
- **Loading**: skeleton rows matching the final layout (no spinners longer than 400 ms without text); progress bars for jobs show
  `done/total · date`.
- **Empty**: one line explaining why + the action that fills it (“No matches yet — advance time”). **Unimplemented
  mechanic**: dashed notice “Not implemented yet” — never fake data.
- **Error**: notice with message, retry action, and the request id/status; never a blank page.
- Contrast ≥ 4.5:1 for text, ≥ 3:1 for UI borders/indicators; colour never the only signal (icons/labels/numbers accompany).
- Full keyboard operation, visible focus ring, semantic landmarks (`nav`, `main`, `header`), `aria-label`s on icon buttons,
  `aria-sort` on tables, `aria-live="polite"` for time-advance progress. Target size ≥ 24px.
- Respect `prefers-reduced-motion` (disable all transitions) and `prefers-color-scheme`.

## 14. Responsive
Primary target desktop ≥ 1280. ≥ 1024: sidebar expanded; 768–1023: sidebar collapsed to icons, right rail moves below;
< 768: sidebar becomes a drawer, tables scroll horizontally with a sticky first column, filters collapse into a sheet.

## 15. Animation
Only functional: 100–160 ms fades/slides for popovers, 160 ms bar-width for progress, row hover colour. No page-transition
animation, no looping animation, no number count-ups. All disabled under `prefers-reduced-motion`.

## 16. Implementation rules for agents
1. Use tokens (`web/src/tokens.css`) and shared components (`web/src/ui.tsx`); no inline hex, no one-off paddings.
2. Change one component at a time; keep API/data contracts; verify in a real browser at 1440×900 and 1024×768, dark and light.
3. Never reproduce third-party logos, proprietary fonts or protected assets.
4. Anything not covered here: choose the denser, quieter option and add it to this file.
