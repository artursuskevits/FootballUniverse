# Global scouting networks

`knowledge.network(club)` returns a strength 0..1 per country, derived daily from what really happened:

| source | weight |
|---|---|
| nationality of a squad player | 1 |
| nationality of a staff member and countries of his earlier clubs | 3 |
| country a signing came from | 1 |
| watched player in that country | 0.2 |

Sum / 8, capped at 1; the home country is 1. Nothing is assigned permanently and there are no quotas.

The network is used twice:
- **familiarity**: a club judges players from known countries more accurately (`knowledge.familiarity`);
- **search**: `market.Index.candidates` adds candidates from the strongest network countries according to the club's reach,
  plus a few from the whole world, without scanning all players for every club.

The effect on the number and geography of international moves is measured in `V04_GAMEPLAY_QA_REPORT.md`.
