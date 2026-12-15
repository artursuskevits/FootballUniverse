"""International movement (v0.5). SYNTHETIC game rules; nothing here sets a quota or a minimum share of foreigners.

A route is what one club has learnt about signing from one country. It grows when the players it brought from there play,
shrinks when they do not, and is forgotten when nothing has moved along it for ``WINDOW`` days. Together with the people a
club employs and watches (``knowledge.network``), money, wage demands (``contracts.demand``) and the standing of the two
leagues, it decides where clubs look and whom they can get."""
from __future__ import annotations

import numpy as np

from .state import World

WINDOW = 4 * 365
SETTLE_DAYS = 300              # before this nobody can say whether a signing worked
PLAYED, BENCHED = 900, 300     # minutes for the buying club: a success / a failure
FIT_ROUTE = 6.0                # what a proven route is worth when a club compares candidates (ability points)
FIT_STRANGER = 3.0             # a player from another confederation who has never played abroad needs time


ADAPT_DAYS = 300               # a foreigner who has just joined needs this long to be himself (language, football culture, life)
ADAPT_POINTS = 2.0             # what he is short of in the coach's eyes on the first day, in selection points (a youth squad place is 3)


def settling(w: World, person_rows: np.ndarray, club_ids: np.ndarray) -> np.ndarray:
    """Selection points a player is short of while he is settling into a country that is not his own. Zero for a player of the
    club's own country, for one who joined more than ``ADAPT_DAYS`` ago, and for national and other non-club teams. A person
    with an adaptable character settles in half the time, another confederation costs 40% more. The coach simply trusts him less:
    it is what the minutes of foreign signings and so the clubs' routes feel."""
    from . import dna
    from .contracts import rows_of_clubs
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    out = np.zeros(len(person_rows))
    if not len(person_rows) or not ct.n:
        return out
    club = rows_of_clubs(w, club_ids)
    assoc = np.where(club >= 0, ct.cols["assoc_id"][np.maximum(club, 0)], 0)
    since = w.calendar.today - pt.cols["moved_day"][person_rows]
    near = np.nonzero((club >= 0) & (assoc != 0) & (pt.cols["nation_assoc"][person_rows] != assoc) & (since < ADAPT_DAYS) & (since >= 0)
                      & (pt.cols["moved_day"][person_rows] > 0))[0]
    if not len(near):
        return out
    adaptable = dna.hidden_traits(w, pt.id[person_rows[near]])[:, dna.HIDDEN.index("adaptability")]
    days = ADAPT_DAYS * np.clip(1.5 - adaptable / 20.0, 0.5, 1.4)
    fade = np.clip(1.0 - since[near] / days, 0.0, 1.0)
    home = np.array([at.has(int(a)) for a in pt.cols["nation_assoc"][person_rows[near]]], dtype=bool)
    far = np.zeros(len(near), dtype=bool)
    if home.any():
        mine = at.cols["confed_id"][[at.row(int(a)) for a in pt.cols["nation_assoc"][person_rows[near]][home]]]
        there = at.cols["confed_id"][[at.row(int(a)) for a in assoc[near][home]]]
        far[home] = mine != there
    out[near] = ADAPT_POINTS * fade * np.where(far, 1.4, 1.0)
    return out


def outcomes(w: World, days: int = WINDOW) -> dict:
    """Arrays for every permanent move of the last ``days`` that has had time to show: ``person, buyer, source, target``
    (countries), ``minutes`` for the buyer, ``fee``, ``age`` at the move."""
    tr, pt, ct, st = (w.tables[k] for k in ("transfers", "persons", "clubs", "pstats"))
    none = np.zeros(0, dtype=np.int64)
    empty = {k: none for k in ("person", "buyer", "source", "target", "minutes", "fee", "age")}
    if not tr.n or not ct.n:
        return empty
    day = tr.col("day")
    sel = np.nonzero((day >= w.calendar.today - days) & (day <= w.calendar.today - SETTLE_DAYS)
                     & (tr.col("from_club") != 0) & (tr.col("to_club") != 0))[0]
    if not len(sel):
        return empty
    from .contracts import rows_of_clubs
    seller, buyer = rows_of_clubs(w, tr.col("from_club")[sel]), rows_of_clubs(w, tr.col("to_club")[sel])
    ok = (seller >= 0) & (buyer >= 0)
    sel, seller, buyer = sel[ok], seller[ok], buyer[ok]
    person, to = tr.col("person_id")[sel], tr.col("to_club")[sel]
    minutes = np.zeros(len(sel), dtype=np.int64)
    if st.n and len(sel):
        # ids are large: pair them through their positions in the sorted lists of the people and clubs involved
        people, clubs = np.unique(person), np.unique(to)
        sp, sc = st.col("person_id"), st.col("club_id")
        i, j = np.minimum(np.searchsorted(people, sp), len(people) - 1), np.minimum(np.searchsorted(clubs, sc), len(clubs) - 1)
        mine = (people[i] == sp) & (clubs[j] == sc)
        key = i[mine] * len(clubs) + j[mine]
        total = np.bincount(key, st.col("minutes")[mine].astype(np.float64), minlength=len(people) * len(clubs))
        minutes = total[np.searchsorted(people, person) * len(clubs) + np.searchsorted(clubs, to)].astype(np.int64)
    rows = np.array([pt.row(int(p)) for p in person.tolist()], dtype=np.int64)
    return {"person": person, "buyer": to, "source": ct.cols["assoc_id"][seller], "target": ct.cols["assoc_id"][buyer],
            "minutes": minutes, "fee": tr.col("fee")[sel], "age": ((tr.col("day")[sel] - pt.cols["birth_day"][rows]) / 365.25).astype(np.int64)}


def yearly(w: World) -> None:
    """Once a year: what every club has learnt about the countries it signed from."""
    o = outcomes(w)
    abroad = o["source"] != o["target"]
    tally: dict = {}
    for club, source, minutes in zip(o["buyer"][abroad].tolist(), o["source"][abroad].tolist(), o["minutes"][abroad].tolist()):
        x = tally.setdefault((club, source), 0.0)
        tally[(club, source)] = x + (1.0 if minutes >= PLAYED else -0.5 if minutes < BENCHED else 0.0)
    routes: dict = {}
    for (club, source), x in sorted(tally.items()):
        if x:
            routes.setdefault(str(club), {})[str(source)] = round(float(np.clip(x / 4.0, -0.5, 1.0)), 3)
    w.meta["routes"] = routes


def routes_of(w: World, club_id: int) -> dict:
    """{association id: -0.5 .. 1}."""
    return {int(a): v for a, v in w.meta.get("routes", {}).get(str(int(club_id)), {}).items()}


def fit(w: World, club_row: int, candidates: np.ndarray) -> np.ndarray:
    """What a club adds to or takes from a candidate's appeal because of where he comes from."""
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    out = np.zeros(len(candidates))
    if not len(candidates) or not at.n:
        return out
    home = int(ct.cols["assoc_id"][club_row])
    if not home or not at.has(home):
        return out
    from .contracts import rows_of_clubs
    cr = rows_of_clubs(w, pt.cols["club_id"][candidates])
    source = np.where(cr >= 0, ct.cols["assoc_id"][np.maximum(cr, 0)], pt.cols["nation_assoc"][candidates])
    for a, score in routes_of(w, int(ct.id[club_row])).items():
        out[source == a] += FIT_ROUTE * score
    confed = dict(zip(at.ids().tolist(), at.col("confed_id").tolist()))
    mine = confed.get(home, 0)
    stranger = np.array([confed.get(int(n), mine) != mine for n in pt.cols["nation_assoc"][candidates]], dtype=bool)
    never = source == pt.cols["nation_assoc"][candidates]                # still in his own country
    out[stranger & never] -= FIT_STRANGER
    return out


def reluctance(w: World, person_rows: np.ndarray, club_rows: np.ndarray) -> np.ndarray:
    """Factor on a wage demand for moving to another country: more to drop to a league of lower standing, a little less to
    reach a higher one. Public information only."""
    pt, ct, e = w.tables["persons"], w.tables["clubs"], w.tables["economy"]
    out = np.ones(len(person_rows))
    if not e.n or not len(person_rows):
        return out
    from .contracts import rows_of_clubs
    standing = dict(zip(e.col("assoc_id").tolist(), e.col("league_rep").tolist()))
    now = rows_of_clubs(w, pt.cols["club_id"][person_rows])
    for k, (p, here, there) in enumerate(zip(person_rows.tolist(), now.tolist(), np.broadcast_to(club_rows, person_rows.shape).tolist())):
        if there < 0:
            continue
        a = int(ct.cols["assoc_id"][here]) if here >= 0 else int(pt.cols["nation_assoc"][p])
        b = int(ct.cols["assoc_id"][there])
        if a != b and a in standing and b in standing:
            out[k] = 1.0 + float(np.clip((standing[a] - standing[b]) / 100.0, -0.08, 0.35))
    return out
