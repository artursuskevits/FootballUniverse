# Data accuracy, v0.3

Measured on a real world built from the pinned local snapshot, start date 1 July 2026. All changes apply to new worlds.

## Divisions (QA-002)

Where OpenFootball has a participant list for the starting season, promoted and relegated clubs are swapped, but only if
every participant matches a club one to one and as many go up as come down.

| Result | Associations |
|---|---|
| Updated (2026/27 lists) | CZE, FRA, GRE, POR, SCO, SUI, TUR |
| Checked, no change (2026) | BRA |
| Not applied | NED: a participant is missing from the world |
| No list for the start season | all others: they keep the latest completed season in the data |

The club page says which of these applies. The squad snapshot date and the division season are shown separately.

## Duplicate clubs

The same club imported twice under different spellings is now matched across the divisions of one association. Name
pairs fell from 41 to about 10; the rest (for example some Brazilian and Moroccan clubs) are ambiguous and left alone.

## Free agents at the start (QA-006)

* Real worlds: still **0**. A player without a club in the data is not proof that he is a free agent, and no real player
  is invented.
* Synthetic and hybrid worlds: some spare synthetic squad players start without a contract (309 of 29,596 in a small
  synthetic world).

## Youth and reserve teams

Teams appear where the data has them (for example Flora U21, Bayern II and Bayern U19). Ajax and Barcelona have no linked
youth or reserve team in the data, and none was invented. A missing team means "not in the data", not "does not exist".

## Unusual records

214,089 players: 196,029 real, 18,060 synthetic; 25,520 birth dates are estimates.

| Case | Count | Action |
|---|---|---|
| Older than 45 | 132 (real records) | kept; likely stale source records |
| Younger than 15 | 31 (real records) | kept |
| Aged 41-45 | 803 | kept |
| League clubs without a goalkeeper | 10 of 6,193 | kept; the match engine copes |
| League clubs with fewer than 14 players | 16 | kept |
| Largest squad | 45 | |
| Senior clubs without a division | 943 | kept, play no league |
| Same name and birth date | 3 groups | kept: not enough evidence to merge |

No real record was deleted or "corrected" without a source.

## Continental competitions (QA-024)

The 2026 Copa Libertadores, Copa Sudamericana and OFC Champions League now exist in a world starting in July 2026.
Participants are taken from OpenFootball where listed (they come first; the order among them is estimated from
reputation). Their matches are **simulated**, not real results. In the checked run all three finished and the 2027
editions opened.

## Registration rules and windows

| Association | Squad rules | Window dates |
|---|---|---|
| EST | PARTIAL, from the federation's regulations | PARTIAL, from the same document |
| ENG | PARTIAL, general knowledge | PARTIAL, press |
| ESP, GER, KSA | PARTIAL, general knowledge | PARTIAL, press |
| USA, JPN | PARTIAL, general knowledge | SYNTHETIC |
| ITA, FRA | UNKNOWN (unrestricted) | PARTIAL, press |
| everyone else | UNKNOWN (unrestricted) | SYNTHETIC |

Nothing is VERIFIED: the game's model is a simplification even where the source is official. For Estonia the real limit
counts players not trained in Estonia; the game counts players without Estonian citizenship, and the match-day rules are
not modelled.

## Not accurate and why

* Wages, contracts, owners, sponsors, playing status and most revenue are simulated.
* Clubs with published revenue are calibration points (see FINANCIAL_DATA_SOURCES.md).
* Player levels are estimates derived from market values and are never shown exactly.
