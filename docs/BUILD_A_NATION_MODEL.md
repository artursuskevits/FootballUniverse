# Build a Nation (v0.5 state)

Not a mode. The loops that exist: results -> standing -> market -> income -> facilities -> youth -> squads -> results; and
back: wear of infrastructure, fading interest, economic slumps, owners giving up. Staff leaving, wage pressure from rivals
and failed campaigns as separate causes are not modelled. No controlled experiment has been run, so no claim is made that a
small country can be built into a power in a given time.

## Controlled experiments (2026-12-14)

Synthetic small, seed 3, eight seasons; one control world and one world with all interventions at once
(`experiments/v05_interventions.py`, test worlds only). Countries share a world, so their markets touch. One seed: read these
as one observation each, not as effect sizes. Country codes are the synthetic world's countries, not the real ones.

| Intervention | Measure after 8 seasons | Control | Treated |
| --- | --- | --- | --- |
| EST: coaching, infrastructure, investment, interest held up | youth index | -4.3 | 6.7 |
| | league reputation (start 70.3) | 67.6 | 70.3 |
| | country strength (start 114.1) | 112.2 | 109.9 |
| GHA: academies built up once | country strength (start 110.5) | 110.8 | 118.2 |
| | league reputation (start 64.9) | 67.0 | 70.4 |
| | players sold abroad in season 8 | 30 | 15 |
| CHN: owners rich for 4 seasons, then not | league reputation, season 4 / 8 (start 52.8) | 54.1 / 59.6 | 55.9 / 56.8 |
| | country strength, season 3 / 8 (start 91.4) | 95.5 / 101.3 | 98.2 / 100.6 |

- **GHA** shows the clearest chain: better academies, stronger top-division squads, a better ranked league.
- **EST** raised the youth level but not top-division strength within eight years: a partial result.
- **CHN** rose in the boom and ended below the control's league reputation; no crisis followed the withdrawal. The effects are
  small against the difference between runs.
- **Crisis of a great club (ENG)** was not measured by the country figures; see below.
