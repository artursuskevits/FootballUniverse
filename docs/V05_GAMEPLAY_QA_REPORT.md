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

## Third pass on the final code (2026-12-18, own QA server on port 8765, own saves folder, synthetic tiny world, then hybrid)
A developer's check in the built-in browser, not a play test by a real player. Time was skipped with the interface's own buttons (continue, one year, until the window opens). Screenshots: `docs/screenshots/v05/third-pass-*`.

| Scenario | Result |
| --- | --- |
| New synthetic tiny world, club from CONCACAF (Henejo FC, Panama), career start | works; 612 clubs, 7,385 people made in 2 seconds, progress list shown |
| Academy of the club | young players shown with U17/U19/U21 side, level and potential as ranges, no hidden values; after the first season the intake appears (two U17, two U19), ages in order |
| Free-agent search in the first month | empty (all 6,736 players under contract); filled after the January contracts ended |
| Incoming offer for one of our players (€11m for a public value of €8.2m), counter-offer | works; **defect found, fixed** (see below) |
| Buy a player under contract while the window is shut (offer, club agrees, contract terms, wait) | works; time stops on the contract form; **defect found, fixed**: the page said "waiting for the other side" for months, and the talk then vanished without a letter |
| Sign a free agent (talks, contract, next day) | completed: "joined our club", status "Completed", the player is in the squad |
| Save through the button, close the server, load the save from the start page | works; open talks are kept |
| World overview and world trends after a year | work; rich clubs, a club in financial trouble, owner investments (academy), buyer and seller countries filled; "leading countries" and career-trajectory charts stay empty until two yearly points exist (known) |
| Hybrid world (real data plus synthetic fill), small scale, created from the start page | works: 6 min 39 s, 10,637 clubs, 261,860 people, a step list is shown while it is made; career at Arsenal FC (real squad names, wage bill €462.6m, budget, owner trust); a month of play; incoming offer from Real Madrid (€154.4m) for a goalkeeper; a counter of "170" is refused with a message in Russian and the offer stays open; accepted offer: "the player refused" and the letter arrived |

### Found and fixed in this pass
1. **A counter-offer typed in millions sold nothing but looked like a sale price of 13 euros.** The counter field of an incoming offer had no unit, and the server took any positive number. Now: the field says "(€)", every money field shows what will be sent next to it ("3500000" reads "€3.5m"), and the server refuses a counter below the buyer's own offer (the offer stays open).
2. **A deal waiting for a closed transfer window looked frozen.** It now reads "waiting for the transfer window to open · opens 1 Jan 2027".
3. **A deal that waited months for the window was dropped the day it closed, with no letter.** Cause: the monthly clean-up counted 120 days from the day the talk began, not from the day it closed. The clean-up now counts from the closing day, and the inbox tells the user how it ended (here: "no longer available", the player was not free to move).

### Observed, not fixed
- The "public value" of a free agent (€382k) is about a hundred times lower than the same player's value after he joins (€36.6m); not investigated.
- On the free-agent negotiation page the labels "selling club" and "offer" stay with empty values.
- The staff opinion "ready for the first team" is shown for most young players, including a 16-year-old rated 10.
- After a year of play the "leading countries" and "career trajectories" charts are still empty (they need two yearly points; this was known in the first pass).

Not covered by hand in this pass: the full real world (9,043 clubs) in the interface (made and played by script, see YOUTH_AND_LABOUR_ARCHITECTURE), a completed sale (the one tried ended with the player's refusal), English and the light theme, a South American and an Asian club, owner objectives, resolutions other than the default pane.
