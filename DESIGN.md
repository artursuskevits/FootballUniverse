# Football Universe — DESIGN.md

Design system of the Football Browser (`web/`). **All frontend changes must conform to this file.** Tokens live in
`web/src/tokens.css`; components in `web/src/ui.tsx`. If a rule here and the code disagree, fix the code or change this file in
the same commit.

## 1. Concept — "Matchday"

A football strategy game that happens to run in a browser, not an admin panel. Three things give it its identity:

1. **The club is on screen.** A profile or a workspace opens with a header painted in the club's two colours, its crest,
   its name in large condensed capitals and the numbers that matter.
2. **The pitch is a tool.** Squad depth is shown on a drawn pitch, results as coloured form squares and scoreboards,
   money as rings and bars, development as lines.
3. **One broadcast-style voice.** Dark navy surfaces, turf-green action colour, gold for decisions, condensed display
   type, a slanted green stripe on every panel header.

References: Football Manager, FotMob, EA FC Career Mode, Transfermarkt, Linear (principles only, nothing copied).

**Avoid**: generic SaaS dashboards, radius above 12px, gradients that carry no meaning, marketing blocks, empty areas,
duplicated information.

## 2. Tokens

`web/src/tokens.css` is the single source of values. Dark is the default; light overrides the same names
(`:root[data-theme="light"]`). Components use `var(--token)` only. The one exception is data that *is* a colour: club kits
and national flags in `web/src/gfx.tsx`.

| Group | Tokens |
|---|---|
| Surfaces | `--bg` (`#080c14`), `--surface-1..4`, `--line`, `--line-strong` |
| Text | `--text`, `--text-2`, `--text-3` |
| Meaning | `--accent` (turf green `#2ee08a`: primary action, active navigation), `--gold` (needs your decision), `--info`, `--warn`, `--err`, `--win/--draw/--loss` |
| Positions | `--pos-gk`, `--pos-def`, `--pos-mid`, `--pos-fwd` |
| Pitch | `--pitch-*` |
| Club identity | `--club-a`, `--club-b`, set per block with `clubStyle(name)` |

Rating colours follow the 1–20 **public estimate** bands (≤9, 10–12, 13–15, 16–17, 18–20) and always carry the number.

**Typography**: display face `--display` = Bahnschrift (ships with Windows; falls back to a condensed system face) for titles,
numbers and tabs; body = the system UI stack. Body 13px, hero title `--fs-hero`. No downloaded or proprietary fonts.

**Spacing**: 4px base (`--s-1..6`). Radius `--rad-1..3`. Motion `--t-fast/--t-base/--t-slow`.

## 3. Layout

```
┌ rail 92px ┬ topbar: back/forward · section · search (Ctrl K) · bookmarks · my club · inbox(badge) · date · Save · Continue ┐
│ КЛУБ      ├ sub-navigation tabs of the section ····························· breadcrumbs ──────────────────────────────┤
│ FOOTBALL  │ page                                                                                                        │
│ Settings  │                                                                                                             │
└───────────┴─────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```
The rail keeps two worlds apart: **Club** (the director's work: office, inbox, squad, transfers) and **Football** (the global
browser: world, cups, players, news). Without a career only the Football group is shown.

## 4. Navigation

Date, Inbox, Save and Continue are always visible. Continue is a split button (skip steps, to next match, window, season end).
Bookmarks and recent pages live in the star menu; the crest button jumps to your club. Every entity name is a link.

## 5. Search / command palette

Ctrl+K opens a centred palette: players, clubs, competitions, countries, staff and commands; arrows + Enter; it says when it is
searching and when a search failed.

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

## 8. Charts and graphics (`web/src/gfx.tsx`)

Everything is drawn in SVG by the game; nothing is downloaded.

- `Crest` — a **generated** shield in the club's colours with initials. Real club badges are protected and are not used.
- `Flag` — simplified drawings without emblems; a country without a drawing gets a tile with its initials.
- `Shirt`, `Icon`, `Logo`.
- `LineChart` (development; fixed 1–20 axis so players compare by eye), `Radar` (attribute groups), `Donut` (budget use).
Charts show their values as text too; at most four series.

## 9. Competition views
- **League table**: columns `# | club | P W D L | GF GA GD | Pts | form`. Position cell carries a 3px left zone marker
  (`--promo`, continental `--cont-*`, `--relg`) with a legend under the table. Leader row tinted `--accent-weak`.
  Tie-break rule shown as a caption.
- **Fixtures/results**: grouped by date; score centred in mono; `aet`, `(4–3 pens)`, aggregate for two legs.
- **Knockout bracket**: columns per round (left→right), tie boxes 28px per leg line, winner bold, loser `--text-3`;
  horizontal scroll with sticky round headers; final highlighted with accent border.
- **Groups / league phase**: one compact table per group in a responsive grid (2–4 columns).
- Season selector always at the top right of the competition header.

## 10. Identity headers and profiles

`Hero` (ui.tsx): club colour bands, crest, kicker, title, meta, up to four large numbers and an optional strip of facts.
Used by the director's office, squad planner, club and player pages. Pages without a club identity use `PageHeader`
(with a flag for countries). The match page uses the two clubs' colours around the scoreboard, then a two-sided timeline and
mirrored statistic bars. Hidden ability and potential are never rendered.

## 11. Attributes

Three or four columns (technical, mental, physical, goalkeeping), each row: name, bar, value in the rating colour. A radar
summarises the groups. Public estimates only, with the margin of error stated.

## 12. Localisation (rules)

- Interface strings: `t("English text")` / `tn(n, one, other)` / `N_()` from `web/src/i18n`; Russian in
  `i18n/locales/ru/ui.json`. `python scripts/i18n_keys.py` lists what is missing; `tests/test_i18n.py` fails on it.
- Text composed by the server goes through `srv()`: templates in `i18n/locales/ru/server.json` turn a stored English
  sentence back into a message with parameters, so old saves are translated too.
- Names of people and clubs are never translated; countries are (`country()`).
- Dates, numbers, money and plurals go through `date()`, `fmt()`, `money()`, `tn()`.
- Internal identifiers are never shown to the player.

## 13. States and accessibility

- **Long operations** (create world, load, start career) have a full screen with the real stages reported by the server,
  elapsed time and cancel where it is safe. A percentage appears only when the stage knows its total.
- **Continue** shows a panel with the simulated date and days done; "stop after this day" is always safe.
- **Loading** is a skeleton plus a sentence after 3 seconds; **errors** say what happened and offer "Try again" / "Main menu".
- **Empty** states say why and what fills them. Unimplemented mechanics are labelled, never faked.
- Contrast ≥ 4.5:1, visible focus ring, `aria-label` on icon buttons, colour is never the only signal.

## 14. Responsive

Targets: 1920×1080, 1440×900, 1024×768. Below 1100px side columns move under the main column and the topbar drops labels;
below 760px the rail compacts and tables scroll inside their own container. The page itself never scrolls sideways.

## 15. Animation

Short functional motion: page entrance, hover lift on actionable tiles, bar growth, the loading ball. All of it is disabled
under `prefers-reduced-motion`.

## 16. Implementation rules for agents
1. Use tokens (`web/src/tokens.css`) and shared components (`web/src/ui.tsx`, `web/src/gfx.tsx`); no raw hex, no one-off paddings.
2. Every new string goes through `t()` and gets a Russian entry in the same commit.
3. Verify in a real browser at 1440×900 and 1024×768, dark and light, in Russian (the longer language).
4. Never reproduce third-party logos, proprietary fonts or protected assets.
