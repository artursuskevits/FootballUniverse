# v0.5 gameplay check through the interface (2026-12-14)

Own QA server on port 8765 with its own saves folder; synthetic small world, seed 1. Time was skipped with the same requests the
"advance" button sends. This is a check by the developer in a browser, not a play test by a real player.

| Scenario | Result |
|---|---|
| New world, director of Lefava FC (Estonia) | works; neglected for two years, the director was dismissed |
| Unemployed director: job market, apply, two offers, accept (Zozeca FC, Nigeria) | works |
| Scouting Ghana with money "mostly players we can get" | 65 studied players; statuses affordable / beyond our means; budget and wage room shown |
| World trends page (RU, dark) | leaders, rising, falling, rich, crises (8), investment programmes (33), transfer flows |
| Club history (RU, light), country history (EN, dark) | work after two recorded seasons |
| News: owner investment lines | present |
| Save and load | see below |

Found and fixed: long money labels clipped on line charts; "Change" column used a verb in Russian.
Found, not fixed: the synthetic generator gives some clubs of tiny countries reputation 99 (same in v0.4); end labels of a
line chart can overlap when values are close; the first history point appears only after the first 1 July.

Not checked in the interface: mid-size and top European club, South American and Asian club, negotiations to the end, academy,
owner objectives, resolutions other than the default pane, real and hybrid data.

Screenshots: `docs/screenshots/v05/`.

## Second manual pass (2026-12-14, synthetic tiny, own save folder)

| Scenario | Result |
| --- | --- |
| New world, club choice by country (Argentina, Japan) | **Defect found and fixed:** youth sides ("U19") could be chosen for a career; now only first teams are offered and the rest refused |
| Director at an Asian club (Japan) | career starts; overview, squad planner, academy, transfers open |
| Owner goals | goal shown; "propose a youth project" answered with a refusal and recorded |
| Academy | one U19 player; potential shown as a range, no hidden values |
| Budget search and player profile | list filters and opens |
| Negotiation | fee offered, club accepted after six days, contract form appeared and time stopped on it. **The signing was not completed:** the reply deadline passed during the next advance and the deal closed |
| Free-agent list | the career-path column shows; the list was empty at that date |
| World trends at 1024x768 | renders, no console errors |

Not covered by hand: a completed signing, a South American career, a mid and a big European club, real and hybrid data in the
interface, English and light theme in this pass (checked on some pages in the first pass).
