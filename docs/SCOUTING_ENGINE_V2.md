# Scouting Engine 2.0

Code: `knowledge.py` (what anyone knows), `scouting.py` (the director's department). Save schema 16.

## Layers
1. **Truth** (`ability`, `potential`, hidden traits): read by the simulation only.
2. **Public opinion**: a noisy signal whose error depends on visibility (club reputation, minutes over two seasons, age,
   national team). The prior is the mean public signal of the club's squad plus an age offset.
3. **Club knowledge** (`know` table, one row per club × observer × player, sparse): decayed running mean of what was seen,
   number of viewings (`views` is their weight, `looks` their count), systematic error, last day.
4. **Interpretation**: precision-weighted combination of public opinion and every observer. Repeated viewings by one observer
   share his bias, so they never remove it; a second observer does.

Own players are known well (truth plus a small stable error). AI clubs and the user go through the same functions.

## Ageing of knowledge
Error grows with time at a rate set by age (under 21: 14 ability points a year, under 24: 10, under 31: 5, older: 7).
Observations older than three years are forgotten.

## Scouts
Skill, countries known from their own career, a position and an age speciality, potential judging, weekly capacity. A player
who played this week tells more than one who only trained.

## Reports
Level and potential as ranges, confidence, disagreement between scouts, attributes with their reliability, strengths,
weaknesses, role and foot, place in the squad, expected wage, public value, adaptation, risks, resale, fit with the transfer
policy, recommendation with reasons. True values never appear in the API.

## Assignments
Player, country, competition, club, profile, free agents, expiring contracts, replacement; filters for position, role, age,
rating, potential, value and wage; at most six followed players per scout; travel costs money. Optional automation gives idle
scouts searches for the weakest positions; it never bids.

## Measured (synthetic small world, seeds 3, 11, 23; 1,500 players; error in ability points, scale 1-200)
| | RMSE after 1 / 4 / 8 / 12 viewings |
|---|---|
| public opinion only | 16.5 (80% range covers 79%) |
| scout 6, unfamiliar football | 13.8 / 12.7 / 12.4 / 12.3 |
| scout 10 | 13.1 / 10.8 / 10.1 / 9.8 |
| scout 18 | 12.9 / 9.8 / 8.6 / 8.2 |
| scout 18, at home | 12.7 / 9.4 / 8.0 / 7.4 |

Before v0.4: public 17.8; AI clubs effectively 6.6 with no observation at all.

## Limits
No separate video, data-analysis or training-observation modes; no per-position attribute knowledge; a new club starts with
no observations of the world and learns by watching.
