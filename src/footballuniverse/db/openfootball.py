"""OpenFootball provider (CC0, https://github.com/openfootball): real leagues, divisions, participating clubs, club name
variants and historical results from Football.TXT files, read OFFLINE from local clones (no network at world creation).

Layout expected under the cache root (default ``<project>/data/openfootball``, git-ignored; override with FU_OPENFOOTBALL):
``europe/ world/ south-america/ world.more/ clubs/ leagues/ ...`` (each a ``git clone --depth 1`` of github.com/openfootball/<name>).
Licence: every used repository ships ``LICENSE.md`` = CC0 1.0 (checked 2026-12-03).

What is imported
* playable structure: the LATEST COMPLETED season of each league (association, tier) not already supplied by another real source
  -> competition + the participating (non-reserve) clubs. Squads are NOT in this data: such clubs get a labelled synthetic squad.
* history (separate SQLite file, never mixed with simulation history): every parsed result, name variants (clubs repo).
Never invented: players, minutes, goals of players. Reserve teams ("FC Vaduz II") are teams of the club organisation, not clubs.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import refdata
from .importers import _ALIASES

REPOS = ("europe", "world", "south-america", "world.more")
LICENSE = "CC0-1.0 (openfootball)"
SOURCE = "openfootball"
_MONTHS = {m: i for i, m in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), start=1)}
_SKIP_DIRS = {"champions-league", "copa-libertadores", "african-football-league", "rsssf", "0-attic", "1-wikipedia", ".git"}
_DIR_COUNTRY = {"major-league-soccer": "United States", "congo-dr": "Congo DR"}
_PREFIX_COUNTRY = {"at": "Austria", "au": "Australia", "be": "Belgium", "cy": "Cyprus", "cz": "Czech Republic", "de": "Germany", "eg": "Egypt",
                   "eng": "England", "es": "Spain", "fr": "France", "gr": "Greece", "hu": "Hungary", "it": "Italy", "lu": "Luxembourg",
                   "mx": "Mexico", "nl": "Netherlands", "pt": "Portugal", "sco": "Scotland", "tr": "Turkey", "za": "South Africa"}
_REGIONS = {"africa", "central america", "middle east", "north america", "south america", "asia", "europe", "world", "caribbean", "oceania", "pacific"}
_RESERVE = re.compile(r"\s+(?:II|III|IV|V|B|C|U-?\d{2})$|(?<=[^\W\d])-\d\b|^Jong\s+")
_CUP_WORDS = re.compile(r"cup|pokal|copa|coupe|coppa|supercup|supercopa|trophy|shield|play-?off", re.I)
MIN_TEAMS = 6
MIN_SEASON = 2023          # a competition whose last completed season is older than this is history only


def default_root() -> Path:
    return Path(os.environ.get("FU_OPENFOOTBALL") or Path(__file__).resolve().parents[3] / "data" / "openfootball")


def available(root=None) -> bool:
    r = Path(root) if root else default_root()
    return any((r / n).is_dir() for n in REPOS)


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


_NOISE = {"fc", "afc", "cf", "sc", "ac", "as", "cd", "ud", "sd", "fk", "sk", "bk", "if", "ik", "club", "football", "futbol", "calcio", "sporting"}


def core(name: str) -> str:
    """Duplicate-detection key: normalised name without club-type affixes ("Wrexham AFC" == "Wrexham"). Used ONLY together with
    the association (never across countries) - a name match alone never merges clubs of different associations."""
    toks = [t for t in norm(name).split() if t not in _NOISE]
    return " ".join(toks) or norm(name)


def is_reserve(team: str) -> bool:
    return bool(_RESERVE.search(team.strip()))


def organisation(team: str) -> str:
    return _RESERVE.sub("", team.strip())


@dataclass
class Season:
    repo: str
    path: Path
    country: str | None
    title: str
    comp_code: str
    kind: str            # league | cup
    tier: int
    start_year: int
    label: str
    teams: list = field(default_factory=list)
    matches: list = field(default_factory=list)    # (iso date, home, away, hg, ag)
    fixtures: list = field(default_factory=list)   # (iso date, home, away): listed without a result
    expected: int = 0
    declared: int = 0
    dropped_variants: list = field(default_factory=list)
    group_stages: list = field(default_factory=list)  # "Group A", "Zone B"... from the "# Stages" header: separate tables, not one league

    @property
    def played_share(self) -> float:
        return len(self.matches) / max(1, self.expected or len(self.matches))


_DATE = re.compile(r"^\s+(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+)?(?:(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2})|(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec))(?:\s+(\d{4}))?\s*$")
_MATCH = re.compile(r"^\s+(?:\d{1,2}[.:]\d{2}\s+)?(.+?)\s+v\s+(.+?)\s{2,}(\d+)-(\d+)")
_FIXTURE = re.compile(r"^\s+(?:\d{1,2}[.:]\d{2}\s+)?(.+?)\s+v\s+(.+?)\s*(?:$|\s{2,}(?:-|\d{1,2}[.:]\d{2}))")


def _season_of(rel: Path, text_head: str):
    """(start_year, label) from the file name / directory, e.g. 2024-25_eg1.txt, 2018_br1.txt, 2023-24/at.1.txt."""
    m = re.match(r"^(\d{4})(?:-(\d{2}))?", rel.name) or re.match(r"^(\d{4})(?:-(\d{2}))?$", rel.parent.name)
    if not m:
        return None
    y = int(m.group(1))
    return y, (f"{y}/{m.group(2)}" if m.group(2) else str(y))


def parse_file(root: Path, repo: str, path: Path) -> Season | None:
    rel = path.relative_to(root / repo)
    if any(p in _SKIP_DIRS for p in rel.parts):
        return None
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    head = next((ln for ln in lines if ln.startswith("=")), "")
    if not head or not lines:
        return None
    title = head.lstrip("= ").strip()
    country = None
    if "|" in title:
        country, title = (x.strip() for x in title.split("|", 1))
    se = _season_of(rel, title)
    if se is None:
        return None
    start_year, label = se
    stem = re.sub(r"^\d{4}(?:-\d{2})?[_.]?", "", path.stem)
    kind = "cup" if (re.search(r"cup|pokal|copa|supercup|\.sc$", stem, re.I) or _CUP_WORDS.search(title)) else "league"
    m = re.search(r"(\d)$", stem)
    tier = int(m.group(1)) if (m and kind == "league") else 1
    if country and country.lower() in _REGIONS:
        country = None                                   # header names a region, not a country: fall back to the directory
    if country is None:
        if repo == "world.more":
            pre = re.match(r"^([a-z]+)", path.stem)
            country = _PREFIX_COUNTRY.get(pre.group(1)) if pre else None
        else:
            d = rel.parent.name if len(rel.parts) > 1 else None
            country = _DIR_COUNTRY.get(d) or (d.replace("-", " ").title() if d else None)
    if country and country.lower() in ("uefa", "caf", "concacaf", "conmebol", "afc"):
        return None
    s = Season(repo, path, country, title, stem, kind, tier, start_year, label)
    st = next((ln for ln in lines[:15] if ln.startswith("# Stages")), "")
    s.group_stages = re.findall(r"((?:Group|Zone|Conference|Pool)\s+\w+)", st)
    # dates: year context from the "# Date" header
    year, last_month = start_year, 0
    for ln in lines[:12]:
        if ln.lstrip().startswith("# Date"):
            years = [int(y) for y in re.findall(r"\b(20\d{2}|19\d{2})\b", ln)]
            mon = re.search(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)", ln)
            if years:
                year = years[0]
                if len(years) == 1 and mon and _MONTHS[mon.group(1)] > 8 and "-" in ln and False:
                    year = years[0]
            break
    cur = None
    teams, seen, count = [], set(), {}
    declared = 0
    for ln in lines[:15]:
        mt = re.match(r"^\s*#\s*Teams\s+(\d+)", ln)
        if mt:
            declared = int(mt.group(1))
    for ln in lines:
        d = _DATE.match(ln)
        if d:
            mon = _MONTHS[d.group(1) or d.group(4)]
            day = int(d.group(2) or d.group(3))
            if d.group(5):
                year = int(d.group(5))
            elif last_month and mon < last_month:
                year += 1
            last_month = mon
            cur = f"{year:04d}-{mon:02d}-{day:02d}"
            continue
        mm = _MATCH.match(ln)
        if mm:
            h, a = mm.group(1).strip(), mm.group(2).strip()
            s.matches.append((cur, h, a, int(mm.group(3)), int(mm.group(4))))
            s.expected += 1
        else:
            fx = _FIXTURE.match(ln)
            if not fx:
                continue
            h, a = fx.group(1).strip(), re.sub(r"\s*\[[^\]]*\]\s*$", "", fx.group(2)).strip()      # "[postponed]"
            s.fixtures.append((cur, h, a))
            s.expected += 1
        for t in (h, a):
            count[t] = count.get(t, 0) + 1
            if t not in seen:
                seen.add(t)
                teams.append(t)
    if declared and len(teams) > declared:        # spelling variants of one club inside a file: keep the declared number of most frequent names
        keep = set(sorted(teams, key=lambda t: -count[t])[:declared])
        s.dropped_variants = [t for t in teams if t not in keep]
        teams = [t for t in teams if t in keep]
    if len(teams) > 8:                             # rare spelling variants appear in far fewer matches than real teams
        med = sorted(count[t] for t in teams)[len(teams) // 2]
        rare = [t for t in teams if count[t] < 0.5 * med]
        if rare:
            s.dropped_variants += rare
            teams = [t for t in teams if t not in rare]
    s.declared = declared
    s.teams = teams
    return s if teams else None


def scan(root=None):
    r = Path(root) if root else default_root()
    for repo in REPOS:
        base = r / repo
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.txt")):
            if ".git" in p.parts:
                continue
            s = parse_file(r, repo, p)
            if s:
                yield s


def _assoc_codes() -> dict:
    return {refdata.slug(n): code for _, code, n in refdata.associations_full()}


def resolve_code(country: str | None, by: dict | None = None):
    if not country:
        return None
    by = by or _assoc_codes()
    sl = refdata.slug(country)
    return by.get(_ALIASES.get(sl, sl))


@dataclass
class Plan:
    """Latest completed league season per (association code, tier) + everything unresolved (reported, never dropped silently)."""
    divisions: dict = field(default_factory=dict)         # (code, tier) -> Season
    unresolved_countries: dict = field(default_factory=dict)
    historic_only: list = field(default_factory=list)
    seasons_scanned: int = 0
    matches_parsed: int = 0


def plan(root=None) -> Plan:
    by = _assoc_codes()
    pl = Plan()
    for s in scan(root):
        pl.seasons_scanned += 1
        pl.matches_parsed += len(s.matches)
        if s.kind != "league":
            continue
        code = resolve_code(s.country, by)
        if code is None:
            pl.unresolved_countries[s.country] = pl.unresolved_countries.get(s.country, 0) + 1
            continue
        if s.played_share < 0.3 or len(s.teams) < MIN_TEAMS:
            continue
        cur = pl.divisions.get((code, s.tier))
        if cur is None or s.start_year > cur.start_year or (s.start_year == cur.start_year and s.repo == "europe"):
            pl.divisions[(code, s.tier)] = s
    for k, s in list(pl.divisions.items()):
        if s.start_year < MIN_SEASON:
            pl.historic_only.append((k, s.label))
            del pl.divisions[k]
    return pl


def covered_codes(root=None) -> set:
    """Association codes for which OpenFootball supplies at least a playable top division."""
    return {c for (c, t) in plan(root).divisions if t == 1}


# ------------------------------------------------------------------------------------------------ history database
def build_history(db_path, root=None) -> dict:
    """Resumable build of the imported-history database (separate from simulation history). Files are skipped when their
    content hash is unchanged. Returns counts."""
    r = Path(root) if root else default_root()
    db = sqlite3.connect(str(db_path))
    db.executescript("""CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, sha1 TEXT, source TEXT, licence TEXT);
        CREATE TABLE IF NOT EXISTS results(path TEXT, season TEXT, country TEXT, competition TEXT, kind TEXT, tier INTEGER,
            date TEXT, home TEXT, away TEXT, hg INTEGER, ag INTEGER, home_reserve INTEGER, away_reserve INTEGER);
        CREATE INDEX IF NOT EXISTS ix_res_country ON results(country, season);
        CREATE TABLE IF NOT EXISTS club_names(country TEXT, name TEXT, alias TEXT, city TEXT, source TEXT);""")
    done = skipped = 0
    for repo in REPOS:
        base = r / repo
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.txt")):
            if ".git" in p.parts:
                continue
            key = f"{repo}/{p.relative_to(base).as_posix()}"
            sha = hashlib.sha1(p.read_bytes()).hexdigest()
            row = db.execute("SELECT sha1 FROM files WHERE path = ?", (key,)).fetchone()
            if row and row[0] == sha:
                skipped += 1
                continue
            s = parse_file(r, repo, p)
            with db:
                db.execute("DELETE FROM results WHERE path = ?", (key,))
                if s:
                    db.executemany("INSERT INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                   [(key, s.label, s.country, s.title, s.kind, s.tier, d, h, a, hg, ag, int(is_reserve(h)), int(is_reserve(a)))
                                    for d, h, a, hg, ag in s.matches])
                db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?)", (key, sha, SOURCE, LICENSE))
            done += 1
    names = import_club_names(db, r)
    out = {"files_new_or_changed": done, "files_unchanged": skipped, "results": db.execute("SELECT COUNT(*) FROM results").fetchone()[0],
           "club_names": names}
    db.close()
    return out


def import_club_names(db, root: Path) -> int:
    """Club name variants and cities from openfootball/clubs (``Name, City › Region`` then ``| alias | alias``)."""
    base = root / "clubs"
    if not base.is_dir():
        return 0
    with db:
        db.execute("DELETE FROM club_names")
        n = 0
        for p in sorted(base.rglob("*.txt")):
            if ".git" in p.parts or ".lang." in p.name:
                continue
            country, cur, city = None, None, None
            for ln in p.read_text(encoding="utf-8").splitlines():
                if ln.startswith("="):
                    t = ln.strip("= ").strip()
                    country = t.split("|")[0].strip() if t else country
                    continue
                if not ln.strip() or ln.lstrip().startswith("#"):
                    continue
                if ln.lstrip().startswith("|"):
                    if cur:
                        for alias in (a.strip() for a in ln.split("|")[1:]):
                            alias = re.sub(r"\s*\[[a-z]{2}\]\s*$", "", alias)
                            if alias:
                                db.execute("INSERT INTO club_names VALUES (?,?,?,?,?)", (country, cur, alias, city, "openfootball/clubs"))
                                n += 1
                    continue
                m = re.match(r"^([^,#]+?),\s*(.*?)(?:\s*##.*)?$", ln)
                cur = (m.group(1) if m else ln.split("#")[0]).strip()
                city = (m.group(2).split("›")[0].strip() if m else None) or None
                db.execute("INSERT INTO club_names VALUES (?,?,?,?,?)", (country, cur, cur, city, "openfootball/clubs"))
                n += 1
    return n


def final_table(s: Season) -> list:
    """Teams of a played season ordered by points (3-1-0), goal difference, goals: used for a labelled reputation spread."""
    pts, gf, ga = {}, {}, {}
    for _, h, a, hg, ag in s.matches:
        for t, f, g in ((h, hg, ag), (a, ag, hg)):
            pts[t] = pts.get(t, 0) + (3 if f > g else 1 if f == g else 0)
            gf[t] = gf.get(t, 0) + f
            ga[t] = ga.get(t, 0) + g
    return sorted(s.teams, key=lambda t: (-pts.get(t, 0), -(gf.get(t, 0) - ga.get(t, 0)), -gf.get(t, 0), t))


# ------------------------------------------------------------------------------------------------ catalog import
@dataclass
class ImportReport:
    divisions: int = 0
    clubs: int = 0
    reserve_teams_not_clubs: int = 0
    matched_existing: int = 0
    registry_placed: dict = field(default_factory=dict)      # normalised registry club name -> (host code, tier)
    skipped_existing_division: int = 0
    skipped_gap_tier: list = field(default_factory=list)
    associations: set = field(default_factory=set)
    season_note: dict = field(default_factory=dict)
    unresolved_countries: dict = field(default_factory=dict)
    synthetic_squad_players: int = 0
    group_divisions: list = field(default_factory=list)      # (code, tier, season, groups, clubs): clubs imported WITHOUT a division

    def as_dict(self) -> dict:
        return {"group_divisions_not_simulated": self.group_divisions, "divisions": self.divisions, "clubs": self.clubs, "reserve_teams_not_clubs": self.reserve_teams_not_clubs,
                "matched_existing_clubs": self.matched_existing, "associations": sorted(self.associations),
                "skipped_division_already_supplied": self.skipped_existing_division, "skipped_tier_gap": self.skipped_gap_tier,
                "registry_clubs_found_in_league_data": {k: list(v) for k, v in self.registry_placed.items()},
                "unresolved_countries": self.unresolved_countries, "synthetic_squad_players": self.synthetic_squad_players,
                "licence": LICENSE}


def import_into_catalog(world, cat, root=None, registry_names: set | None = None) -> ImportReport:
    """Add OpenFootball divisions + clubs missing from the catalog (never duplicates a division already supplied by another
    real source; never merges clubs by name alone across associations). Clubs get labelled synthetic squads."""
    from ..ids import Kind
    from .registry import make_squad
    rep = ImportReport()
    pl = plan(root)
    rep.unresolved_countries = dict(pl.unresolved_countries)
    code_id = {r[1]: r[0] for r in cat.conn.execute("SELECT id, code FROM associations")}
    strength = {r[0]: r[1] for r in cat.conn.execute("SELECT id, strength FROM associations")}
    have_tiers: dict = {}
    for aid, tier in cat.conn.execute("SELECT assoc_id, tier FROM competitions WHERE kind = 'league'"):
        have_tiers.setdefault(aid, set()).add(tier)
    existing_clubs = {(aid, core(nm)) for aid, nm in cat.conn.execute("SELECT assoc_id, name FROM clubs")}
    registry_names = registry_names or set()
    rng = world.rng.get("worldgen")
    today = world.calendar.today
    comp_rows, club_rows, persons, prov, refs = [], [], [], [], []
    by_assoc: dict = {}
    for (code, tier), s in sorted(pl.divisions.items()):
        by_assoc.setdefault(code, {})[tier] = s
    for code, tiers in sorted(by_assoc.items()):
        aid = code_id.get(code)
        if aid is None:
            continue
        have = set(have_tiers.get(aid, set()))
        for tier in sorted(tiers):
            s = tiers[tier]
            if tier in have:
                rep.skipped_existing_division += 1
                continue
            if tier > 1 and (tier - 1) not in have:
                rep.skipped_gap_tier.append((code, tier))            # a pyramid with a missing upper tier is reported, not guessed
                continue
            grouped = len(s.group_stages) >= 2
            if grouped:                                    # e.g. Nigeria National League 2025/26 = Groups A-D: a union of groups is not one table
                rep.group_divisions.append((code, tier, s.label, s.group_stages, len(s.teams)))
                cid = None
            else:
                cid = int(world.ids.allocate(Kind.COMPETITION))
            name = re.sub(r"\s+\d{4}(?:/\d{2,4})?$", "", s.title).strip()
            if not grouped:
                comp_rows.append((cid, aid, None, name, "league", tier, float(max(1.0, strength.get(aid, 40) - 9 * (tier - 1))), f"{SOURCE}:{s.label}"))
                prov.append((cid, "*", f"{SOURCE}:{s.label}", f"file:{s.repo}/{s.path.name}", LICENSE, 0.8, "league exists; game format is NOT taken from this source"))
                have.add(tier)
                have_tiers.setdefault(aid, set()).add(tier)
                rep.divisions += 1
            rep.associations.add(code)
            rep.season_note[f"{code}-T{tier}"] = s.label
            ordered = final_table(s)
            n = len(ordered)
            for rank, team in enumerate(ordered):
                if is_reserve(team):
                    rep.reserve_teams_not_clubs += 1
                    continue
                key = core(team)
                if norm(team) in registry_names:
                    rep.registry_placed[norm(team)] = (code, tier)             # registered elsewhere (e.g. FC Vaduz, LIE): placed by the registry
                    continue
                if (aid, key) in existing_clubs:
                    rep.matched_existing += 1
                    continue
                existing_clubs.add((aid, key))
                k = int(world.ids.allocate(Kind.CLUB))
                rep_val = int(round(max(5.0, min(90.0, strength.get(aid, 40) - 9 * (tier - 1) + 12 - 24 * rank / max(1, n - 1)))))
                club_rows.append((k, aid, cid, team, rep_val, f"{SOURCE}:{s.label}"))
                prov.append((k, "*", f"{SOURCE}:{s.label}", f"file:{s.repo}/{s.path.name}", LICENSE, 0.8,
                             "club participated in this league season; reputation is a labelled spread by final position"
                             + ("; season played in separate groups: club placed without a division" if grouped else "")))
                refs.append((SOURCE, "club", f"{code}:{key}", k, "name-key", 0.7))
                make_squad(world, rng, k, aid, aid, today, persons, prov, "synthetic:openfootball-club-squad",
                           "real club, real squad unknown: synthetic squad")
                rep.clubs += 1
    cat.insert_competitions(comp_rows)
    cat.insert_clubs(club_rows)
    cat.insert_persons(persons)
    cat.insert_refs(refs)
    cat.insert_provenance(prov)
    rep.synthetic_squad_players = sum(1 for p in persons if p[4] == "player")
    return rep
