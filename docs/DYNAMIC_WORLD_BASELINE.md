# What was really dynamic in v0.4 (audit before v0.5)

| Thing | v0.4 behaviour | Effect |
|---|---|---|
| `clubs.level_anchor` | set once at creation | youth potential, wage scale, AI targets and retirement anchored: frozen hierarchy |
| Club reputation | league place vs standing, +-2, zero-sum inside a league; no cups, no continental | no club could rise far |
| League reputation | mean of the top eight club reputations, moved by 0.25 of its own change | static |
| Income per head | grew every year, at least 1.2% | no bad times; inflation and growth mixed |
| Youth index | noise around zero plus infrastructure | no cause and effect |
| Club facilities and academies | drifted to reputation / 5.5 | academies locked to today's name |
| Owners | random gifts from wealthy, keen owners | no plan, nothing to stop or resume |
| Dynamic already | TV deals, sponsors, following, crises, distress and successor clubs, owner sales | kept |

    matches -> prizes -> reputation -> (anchor fixed) -> squad targets
                              \-> league reputation (almost constant) -> market size -> revenue

## Baseline runs (v0.4, synthetic small, seed 3)
Free players 0 -> 2108 -> 7610 -> 11772 -> 14975 -> 17244 over five seasons; active players 29190 -> 48752. About half of the
free are under 21. Intake is well above retirement while the pool fills, and free players include semi-professionals and
amateurs (`labour.py`), who are not deleted. Season time grew 158 s -> 483 s in that run; it shared the processor with tests, so
only the direction is meaningful. **This is not fixed in v0.5**: see TECH_DEBT.
