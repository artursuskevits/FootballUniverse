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
