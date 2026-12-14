"""How standing in world football is earned and lost (v0.5). All numbers are a SIMULATION model.

Separate things, never one "reputation":
* sporting strength: what the public sees of a squad today (``knowledge.public``); not stored;
* international form: ``clubs.elo``, moved by every competitive result against the expectation; only matches between
  countries say anything about one league against another, and ``clubs.intl_n`` counts them;
* standing: ``clubs.reputation`` (1-100), the club's present pull; follows the two above with inertia;
* brand: ``clubs.brand`` (1-100), history and following; slow to earn, slower to lose;
* league standing: ``economy.league_rep``, from the international form, strength and names of its leading clubs;
* level anchor: ``clubs.level_anchor``, the level a club is built around (academy, pay scale). It follows the squad.

Standing is measured against the world: the same level is worth the same reputation wherever it is, so one country's
rise is not paid for by its own clubs and nobody is capped.
"""
from __future__ import annotations

import numpy as np

from . import knowledge
from .ids import Kind
from .state import ACTIVE, ROLE_PLAYER, World

ELO_PER_LEVEL = 8.0               # rating points per ability point when the world starts
HOME_ADVANTAGE = 60.0
K_DOMESTIC, K_CONTINENTAL = 16.0, 32.0
CONTINENTAL_KIND = 2              # comps.kind of international club competitions
STANDING_WEIGHTS = (0.55, 0.25, 0.20)      # strength, international form, brand
STANDING_RATE = 0.25              # share of the gap closed in a season
LEAGUE_RATE = 0.20
BRAND_UP, BRAND_DOWN = 0.06, 0.025
ANCHOR_RATE = 0.25
INTL_HALF = 20.0                  # international matches at which a league's results count as much as its squads
HISTORY_CLUBS = 400               # clubs whose seasons are kept for the history pages (plus every club abroad that season)
_Q = np.linspace(0.0, 1.0, 101)


def _clubs(w: World) -> np.ndarray:
    """Rows of the living first teams that are run as clubs."""
    ct = w.tables["clubs"]
    return np.nonzero((ct.col("alive") == 1) & (ct.col("team_type") == 0) & (ct.col("borrowed") == 0) & (ct.col("owner") > 0))[0]


def squad_levels(w: World) -> tuple:
    """(best-16 level as the public sees it, best-16 true level) per club row; zero where a club has no players. The first is
    what standing is built on; the second only moves the hidden anchor."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0))[0]
    cr = knowledge.club_rows(w, pt.cols["club_id"][rows])
    rows, cr = rows[cr >= 0], cr[cr >= 0]
    out = []
    for value in (knowledge.public(w, rows)[0], pt.cols["ability"][rows].astype(float)):
        order = np.lexsort((-value, cr))
        club, v = cr[order], value[order]
        rank = np.arange(len(club)) - np.searchsorted(club, club, "left")
        best = rank < 16
        total = np.bincount(club[best], v[best], minlength=ct.n)
        count = np.bincount(club[best], minlength=ct.n)
        out.append(np.where(count > 0, total / np.maximum(count, 1), 0.0))
    return out[0], out[1]


def ensure(w: World) -> None:
    """Start values for a world (or an older save) that has none: brand is today's reputation, form follows the level, and
    the scale that turns a level or a rating into a standing is read from the world as it is."""
    ct = w.tables["clubs"]
    rows = _clubs(w)
    if not len(rows):
        return
    fresh = rows[ct.cols["elo"][rows] == 0]
    if len(fresh):
        ct.cols["elo"][fresh] = 1000.0 + ELO_PER_LEVEL * (ct.cols["level_anchor"][fresh] - 90.0)
        ct.cols["brand"][fresh] = ct.cols["reputation"][fresh]
    if "rep_scale" not in w.meta:
        level = squad_levels(w)[0][rows]
        have = level > 0
        if have.sum() < 10:
            return
        rep = np.quantile(ct.cols["reputation"][rows][have].astype(float), _Q)
        w.meta["rep_scale"] = {"level": np.quantile(level[have], _Q).round(3).tolist(),
                               "elo": np.quantile(ct.cols["elo"][rows][have].astype(float), _Q).round(2).tolist(),
                               "rep": rep.round(3).tolist()}


def _standing(w: World, what: str, values: np.ndarray) -> np.ndarray:
    """A level or a rating on the reputation scale of the world as it started. Beyond the ends of the scale the slope of the
    ends goes on, within 1..100: nothing that was not there at the start is ruled out."""
    s = w.meta["rep_scale"]
    x, y = np.asarray(s[what]), np.asarray(s["rep"])
    out = np.interp(values, x, y)
    step = max((x[-1] - x[0]) / max(y[-1] - y[0], 1.0), 1e-6)
    out = np.where(values > x[-1], y[-1] + (values - x[-1]) / step, out)
    return np.clip(out, 1.0, 100.0)


def on_matches(w: World, match_rows: np.ndarray) -> None:
    """Move the rating of both sides of every club match just played, by how far the result was from the expectation."""
    mt, ct, co = w.tables["matches"], w.tables["clubs"], w.tables["comps"]
    if not len(match_rows) or "rep_scale" not in w.meta:
        return
    lookup = knowledge.club_rows(w, mt.cols["home"][match_rows]), knowledge.club_rows(w, mt.cols["away"][match_rows])
    h, a = lookup
    ok = (h >= 0) & (a >= 0)
    if not ok.any():
        return
    kinds = dict(zip(co.ids().tolist(), co.col("kind").tolist()))
    idx, h, a = match_rows[ok], h[ok], a[ok]
    cup = np.array([kinds.get(int(c), 0) for c in mt.cols["comp_id"][idx]], dtype=np.int64)
    senior = (ct.cols["elo"][h] > 0) & (ct.cols["elo"][a] > 0)
    idx, h, a, cup = idx[senior], h[senior], a[senior], cup[senior]
    if not len(idx):
        return
    rh, ra = ct.cols["elo"][h].astype(float), ct.cols["elo"][a].astype(float)
    expected = 1.0 / (1.0 + 10.0 ** ((ra - rh - HOME_ADVANTAGE) / 400.0))
    hg, ag = mt.cols["hg"][idx], mt.cols["ag"][idx]
    result = np.where(hg > ag, 1.0, np.where(hg == ag, 0.5, 0.0))
    margin = np.clip(np.abs(hg.astype(float) - ag), 1.0, 3.0) ** 0.5
    continental = cup == CONTINENTAL_KIND
    delta = np.where(continental, K_CONTINENTAL, K_DOMESTIC) * margin * (result - expected)
    ct.cols["elo"][:ct.n] += (np.bincount(h, delta, minlength=ct.n) - np.bincount(a, delta, minlength=ct.n)).astype(np.float32)
    if continental.any():
        both = np.append(h[continental], a[continental])
        ct.cols["intl_n"][:ct.n] += np.bincount(both, minlength=ct.n).astype(np.float32)


def league_targets(w: World) -> dict:
    """{association id: (standing the top division has earned, strength part, international part)}."""
    ct, co = w.tables["clubs"], w.tables["comps"]
    rows = _clubs(w)
    tier = dict(zip(co.ids().tolist(), co.col("tier").tolist()))
    rows = rows[np.array([tier.get(int(c), 0) == 1 for c in ct.cols["comp_id"][rows]], dtype=bool)] if len(rows) else rows
    if not len(rows) or "rep_scale" not in w.meta:
        return {}
    strength = _standing(w, "level", squad_levels(w)[0][rows])
    form = _standing(w, "elo", ct.cols["elo"][rows].astype(float))
    brand, played = ct.cols["brand"][rows].astype(float), ct.cols["intl_n"][rows].astype(float)
    out = {}
    assoc = ct.cols["assoc_id"][rows]
    for aid in np.unique(assoc).tolist():
        sel = np.nonzero(assoc == aid)[0]
        top = lambda v, k: float(np.sort(v[sel])[::-1][:k].mean())       # noqa: E731
        squads = top(strength, 8)
        weight = float(played[sel].sum()) / (float(played[sel].sum()) + INTL_HALF)      # little seen abroad, little moved
        abroad = weight * top(form, 4) + (1.0 - weight) * squads
        out[int(aid)] = (0.40 * squads + 0.45 * abroad + 0.15 * top(brand, 8), squads, abroad)
    return out


def season(w: World) -> None:
    """Once a year, before the countries and the budgets move: standing, brand and anchor of every club."""
    ensure(w)
    if "rep_scale" not in w.meta:
        return
    ct = w.tables["clubs"]
    rows = _clubs(w)
    seen, true = squad_levels(w)
    have = rows[seen[rows] > 0]
    rng = w.rng.get("reputation")
    old = ct.cols["reputation"][have].astype(float)
    brand = ct.cols["brand"][have].astype(float)
    sw, fw, bw = STANDING_WEIGHTS
    target = sw * _standing(w, "level", seen[have]) + fw * _standing(w, "elo", ct.cols["elo"][have].astype(float)) + bw * brand
    new = old + STANDING_RATE * (target - old)
    ct.cols["reputation"][have] = np.clip(np.floor(new + rng.random(len(have))), 1, 100)       # fractions are kept on average
    rep = ct.cols["reputation"][have].astype(float)
    step = np.where(rep > brand, BRAND_UP, BRAND_DOWN) * (rep - brand)
    ct.cols["brand"][have] = np.clip(brand + step + _trophies(w, have), 1.0, 100.0)
    # the anchor follows the squad, relative to the world: a club that has built a better side is from now on a better club,
    # and the level of the world as a whole does not creep up or down because of it
    move = ANCHOR_RATE * (true[have] - ct.cols["level_anchor"][have])
    ct.cols["level_anchor"][have] = np.clip(ct.cols["level_anchor"][have] + move - move.mean(), 30.0, 185.0)
    ct.cols["intl_n"][:ct.n] *= 0.6                                                      # old nights fade
    _keep_history(w, have, seen)


def champion(w: World, club_row: int) -> None:
    """A national top-flight title: part of the club's history from now on."""
    ct = w.tables["clubs"]
    if ct.cols["brand"][club_row] > 0:
        ct.cols["brand"][club_row] = min(100.0, ct.cols["brand"][club_row] + 0.4 + 1.6 * ct.cols["reputation"][club_row] / 100.0)


def _trophies(w: World, rows: np.ndarray) -> np.ndarray:
    """What an international title adds to a brand, once for each edition."""
    ct = w.tables["clubs"]
    gain = np.zeros(len(rows))
    winners = {int(e["champion"]): key for key, e in w.meta.get("intl", {}).get("editions", {}).items() if e.get("champion")}
    done = w.meta.setdefault("brand_titles", [])
    at = {int(i): k for k, i in enumerate(ct.id[rows].tolist())}
    for club, key in sorted(winners.items()):
        if key not in done and club in at:
            gain[at[club]] += 6.0 if key.split(":")[0] == "UEFA" else 3.0
            done.append(key)
    return gain


def _keep_history(w: World, rows: np.ndarray, seen: np.ndarray) -> None:
    ct, h = w.tables["clubs"], w.tables["clubhist"]
    lead = rows[np.lexsort((ct.id[rows], -ct.cols["reputation"][rows].astype(float)))][:HISTORY_CLUBS]
    abroad = rows[ct.cols["intl_n"][rows] > 0]
    keep = np.union1d(lead, abroad)
    career = w.meta.get("career")
    if career and career.get("club_id") and ct.has(int(career["club_id"])):
        keep = np.union1d(keep, [ct.row(int(career["club_id"]))])
    n = len(keep)
    h.append(w.ids.allocate_many(Kind.RECORD, n), year=np.full(n, w.calendar.date.year), club_id=ct.id[keep],
             reputation=ct.cols["reputation"][keep], brand=ct.cols["brand"][keep], strength=seen[keep] / 10.0,
             elo=ct.cols["elo"][keep], revenue=ct.cols["revenue"][keep])
