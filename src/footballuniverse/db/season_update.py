"""Bring division membership up to the season the world starts in, where a local source lists it.

Most sources of a new world describe the last COMPLETED season (2025/26 for a July 2026 start). OpenFootball also has the
participant lists of some seasons that begin in the start year. For those top divisions the clubs that came up take the
places of the clubs that went down. Only the list of participants is used: no result, so nothing that happens after the
start date enters the world.

A league is changed only when EVERY listed participant is matched to exactly one club of that country and as many come up as
go down. Otherwise it keeps its older membership and the report says why. Clubs keep their identity, squad and ids."""
from __future__ import annotations

from . import openfootball as of
from .tm_world import loose_key


def _aliases(root=None) -> dict:
    """normalised name -> every name OpenFootball's club list gives the same club."""
    out: dict = {}
    base = (of.default_root() if root is None else root) / "clubs"
    for path in sorted(base.rglob("*.txt")) if base.is_dir() else ():
        if ".lang." in path.name or ".git" in path.parts:
            continue
        group = None
        for line in path.read_text(encoding="utf-8").splitlines():
            text = line.split("#")[0].rstrip()
            if not text.strip() or text.startswith(("=", "[")):
                continue
            if text.lstrip().startswith("|"):
                for alias in (a.strip() for a in text.split("|")):
                    if alias and group is not None:
                        group.add(alias)
                        out[of.norm(alias)] = group
            elif not text.startswith(" "):
                name = text.split(",")[0].strip()
                group = out.get(of.norm(name)) or {name}
                out[of.norm(name)] = group
    return out


def _words(name: str) -> frozenset:
    words = frozenset(t for t in loose_key(name).split() if not t.isdigit() and t not in of._NOISE) or frozenset(of.norm(name).split())
    return frozenset(t.replace("k", "c") for t in words)          # transliterations differ in this letter ("Olympiakos")


def match(team: str, clubs: dict, aliases: dict) -> int | None:
    """The one club of ``clubs`` ({id: (name, tier)}) that ``team`` names, or None when there is none or more than one."""
    own = [_words(team)]
    others = [_words(n) for n in aliases.get(of.norm(team), ())]
    same, within = (lambda a, b: a == b), (lambda a, b: a <= b or b <= a)
    # the name as written first: a short alias ("Paris") may fit several clubs of a town
    for wanted, test in ((own, same), (own + others, same), (own, within), (own + others, within)):
        found = [k for k, (name, _) in clubs.items() if any(test(w, _words(name)) for w in wanted)]
        for tier in (1, 2, None):                       # among several, the one already in the top divisions
            narrowed = [k for k in found if tier is None or clubs[k][1] == tier]
            if len(narrowed) == 1:
                return narrowed[0]
            if narrowed:
                break
    return None


def apply(cat, start_year: int, root=None) -> dict:
    report: dict = {"season_start_year": start_year, "updated": {}, "skipped": {}}
    if not of.available(root):
        return report
    codes = of._assoc_codes()
    aliases = _aliases(root)
    assoc_id = {c: i for i, c in cat.conn.execute("SELECT id, code FROM associations")}
    for season in of.scan(root):
        if season.kind != "league" or season.tier != 1 or season.start_year != start_year:
            continue
        code = of.resolve_code(season.country, codes)
        aid = assoc_id.get(code)
        if aid is None:
            continue
        top = cat.conn.execute("SELECT id FROM competitions WHERE assoc_id=? AND kind='league' AND tier=1 ORDER BY id", (aid,)).fetchall()
        if len(top) != 1:
            report["skipped"][code] = "no single top division in the world"
            continue
        top = top[0][0]
        clubs = {i: (n, t) for i, n, t in cat.conn.execute(
            "SELECT c.id, c.name, COALESCE(k.tier, 9) FROM clubs c LEFT JOIN competitions k ON k.id = c.competition_id WHERE c.assoc_id=?", (aid,))
            if not of.is_reserve(n)}
        teams = sorted(t for t in season.teams if not of.is_reserve(t))
        found = {t: match(t, clubs, aliases) for t in teams}
        unknown = [t for t, k in found.items() if k is None]
        if unknown or len(set(found.values())) != len(found):
            report["skipped"][code] = f"participants not matched one to one: {', '.join(unknown) or 'two names for one club'}"
            continue
        now = {r[0] for r in cat.conn.execute("SELECT id FROM clubs WHERE competition_id=?", (top,))}
        new = set(found.values())
        up, down = sorted(new - now, key=lambda k: (clubs[k][1], k)), sorted(now - new)
        if len(up) != len(down):
            report["skipped"][code] = f"{len(up)} clubs would come up and {len(down)} go down"
            continue
        with cat.conn:
            for u, d in zip(up, down):
                below = cat.conn.execute("SELECT competition_id FROM clubs WHERE id=?", (u,)).fetchone()[0]
                cat.conn.execute("UPDATE clubs SET competition_id=? WHERE id=?", (top, u))
                cat.conn.execute("UPDATE clubs SET competition_id=? WHERE id=?", (below, d))
        report["updated"][code] = {"competition_id": top, "season": season.label, "source": "openfootball participant list",
                                   "up": [clubs[k][0] for k in up], "down": [clubs[k][0] for k in down]}
    return report
