"""REAL football history (separate from the history of the game simulation): international results (martj42/international_results,
CC0) and club league results from OpenFootball (CC0), in one read-mostly SQLite file ``data/history/real_history.sqlite``.

Rules: nothing here is generated; a row is a record of a real match as published by the source (men's full internationals;
club results of the OpenFootball season files). No player statistics are invented - ``goalscorers`` only holds what the source
lists (scorer name, minute, own goal / penalty flags). The build is resumable/idempotent (file checksums), versions are recorded in
the ``sources`` table (git commit of the clone, sha256 of each file, licence), and nothing is ever written into a simulation save.
"""
from __future__ import annotations

import csv
import hashlib
import sqlite3
import subprocess
from pathlib import Path

from . import openfootball

LICENCE = "CC0-1.0"
SRC = "martj42/international_results"
_FILES = ("results.csv", "shootouts.csv", "goalscorers.csv", "former_names.csv")


def default_path() -> Path:
    import os
    return Path(os.environ.get("FU_HISTORY") or Path(__file__).resolve().parents[3] / "data" / "history" / "real_history.sqlite")


def intl_root() -> Path:
    import os
    return Path(os.environ.get("FU_INTL_RESULTS") or Path(__file__).resolve().parents[3] / "data" / "international_results")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _commit(root: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20).stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def _connect(path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path))
    db.executescript("""
CREATE TABLE IF NOT EXISTS sources(name TEXT, file TEXT, sha256 TEXT, version TEXT, licence TEXT, imported TEXT, PRIMARY KEY(name, file));
CREATE TABLE IF NOT EXISTS intl_results(date TEXT, home TEXT, away TEXT, hg INTEGER, ag INTEGER, tournament TEXT, city TEXT, country TEXT, neutral INTEGER);
CREATE TABLE IF NOT EXISTS intl_shootouts(date TEXT, home TEXT, away TEXT, winner TEXT, first_shooter TEXT);
CREATE TABLE IF NOT EXISTS intl_goals(date TEXT, home TEXT, away TEXT, team TEXT, scorer TEXT, minute INTEGER, own_goal INTEGER, penalty INTEGER);
CREATE TABLE IF NOT EXISTS intl_former_names(current TEXT, former TEXT, start TEXT, end TEXT);
CREATE INDEX IF NOT EXISTS ix_ir_home ON intl_results(home, date); CREATE INDEX IF NOT EXISTS ix_ir_away ON intl_results(away, date);
CREATE INDEX IF NOT EXISTS ix_ir_date ON intl_results(date);""")
    return db


def _int(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None


def build_international(db_path=None, root=None) -> dict:
    """Import the four CSV files of the martj42 repository; a file whose sha256 is unchanged is skipped (resumable, idempotent)."""
    r = Path(root) if root else intl_root()
    if not (r / "results.csv").exists():
        raise FileNotFoundError(f"{r}: clone https://github.com/martj42/international_results there first (see docs/REPRODUCIBILITY.md)")
    db = _connect(db_path or default_path())
    ver = _commit(r)
    done = []
    for f in _FILES:
        p = r / f
        if not p.exists():
            continue
        sha = _sha(p)
        row = db.execute("SELECT sha256 FROM sources WHERE name=? AND file=?", (SRC, f)).fetchone()
        if row and row[0] == sha:
            continue
        with p.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        with db:
            if f == "results.csv":
                db.execute("DELETE FROM intl_results")
                db.executemany("INSERT INTO intl_results VALUES (?,?,?,?,?,?,?,?,?)", [
                    (x["date"], x["home_team"], x["away_team"], _int(x["home_score"]), _int(x["away_score"]), x["tournament"], x["city"], x["country"], int(x["neutral"].upper() == "TRUE")) for x in rows])
            elif f == "shootouts.csv":
                db.execute("DELETE FROM intl_shootouts")
                db.executemany("INSERT INTO intl_shootouts VALUES (?,?,?,?,?)", [(x["date"], x["home_team"], x["away_team"], x["winner"], x.get("first_shooter") or None) for x in rows])
            elif f == "goalscorers.csv":
                db.execute("DELETE FROM intl_goals")
                db.executemany("INSERT INTO intl_goals VALUES (?,?,?,?,?,?,?,?)", [
                    (x["date"], x["home_team"], x["away_team"], x["team"], x["scorer"], _int(x["minute"]), int(x["own_goal"].upper() == "TRUE"), int(x["penalty"].upper() == "TRUE")) for x in rows])
            else:
                db.execute("DELETE FROM intl_former_names")
                db.executemany("INSERT INTO intl_former_names VALUES (?,?,?,?)", [(x["current"], x["former"], x["start_date"], x["end_date"]) for x in rows])
            db.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?,date('now'))", (SRC, f, sha, ver, LICENCE))
        done.append(f)
    out = {"files_imported": done, "version": ver, "counts": {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("intl_results", "intl_shootouts", "intl_goals")}}
    db.close()
    return out


def build_all(db_path=None) -> dict:
    """International results + OpenFootball club results into the same real-history file (OpenFootball tables: files/results/club_names)."""
    p = db_path or default_path()
    out = {"international": build_international(p)}
    if openfootball.available():
        out["openfootball"] = openfootball.build_history(p)
    return out


# ------------------------------------------------------------------------------------------------ read side (API)
class History:
    def __init__(self, path=None):
        self.path = Path(path) if path else default_path()

    def available(self) -> bool:
        return self.path.exists()

    def _db(self):
        db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        return db

    def summary(self) -> dict:
        if not self.available():
            return {"available": False, "how_to_build": "python -m footballuniverse.db.history  (needs data/international_results, see docs/REPRODUCIBILITY.md)"}
        db = self._db()
        has = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}

        def n(t):
            return db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] if t in has else 0
        rng = db.execute("SELECT MIN(date), MAX(date) FROM intl_results").fetchone() if "intl_results" in has else (None, None)
        club = db.execute("SELECT COUNT(DISTINCT country), COUNT(DISTINCT season), MIN(season), MAX(season) FROM results").fetchone() if "results" in has else (0, 0, None, None)
        out = {"available": True, "separate_from_simulation_history": True,
               "international": {"matches": n("intl_results"), "from": rng[0], "to": rng[1], "shootouts": n("intl_shootouts"), "goals_with_scorer": n("intl_goals"),
                                 "scope": "men's full internationals as published by the source; not every friendly is guaranteed to be listed"},
               "clubs": {"matches": n("results"), "countries": club[0], "seasons": club[1], "first_season": club[2], "last_season": club[3],
                         "scope": "OpenFootball season files present locally (not complete for every country/season); reserve teams are flagged"},
               "sources": [dict(r) for r in db.execute("SELECT name,file,sha256,version,licence,imported FROM sources ORDER BY name,file")] if "sources" in has else []}
        db.close()
        return out

    def intl_matches(self, team: str = "", tournament: str = "", year_from: int = 0, year_to: int = 9999, limit: int = 50, offset: int = 0) -> dict:
        if not self.available():
            return {"available": False, "items": [], "total": 0}
        q, p = " WHERE date >= ? AND date <= ?", [f"{year_from:04d}-01-01", f"{year_to:04d}-12-31"]
        if team:
            q += " AND (home = ? OR away = ?)"; p += [team, team]
        if tournament:
            q += " AND tournament = ?"; p.append(tournament)
        db = self._db()
        total = db.execute("SELECT COUNT(*) FROM intl_results" + q, p).fetchone()[0]
        rows = [dict(r) for r in db.execute("SELECT * FROM intl_results" + q + " ORDER BY date DESC, home LIMIT ? OFFSET ?", p + [min(limit, 200), offset])]
        db.close()
        return {"available": True, "total": total, "items": rows, "source": SRC, "licence": LICENCE}

    def intl_team(self, team: str) -> dict:
        if not self.available():
            return {"available": False}
        db = self._db()
        r = db.execute("""SELECT COUNT(*) n, SUM(CASE WHEN (home=? AND hg>ag) OR (away=? AND ag>hg) THEN 1 ELSE 0 END) w,
            SUM(CASE WHEN hg=ag THEN 1 ELSE 0 END) d, SUM(CASE WHEN home=? THEN hg ELSE ag END) gf, SUM(CASE WHEN home=? THEN ag ELSE hg END) ga,
            MIN(date) first, MAX(date) last FROM intl_results WHERE home=? OR away=?""", [team] * 6).fetchone()
        tours = [dict(x) for x in db.execute("SELECT tournament, COUNT(*) n FROM intl_results WHERE home=? OR away=? GROUP BY tournament ORDER BY n DESC LIMIT 12", (team, team))]
        names = [dict(x) for x in db.execute("SELECT former, start, end FROM intl_former_names WHERE current=?", (team,))]
        db.close()
        if not r["n"]:
            return {"available": True, "team": team, "matches": 0, "former_names": names}
        return {"available": True, "team": team, "matches": r["n"], "wins": r["w"], "draws": r["d"], "losses": r["n"] - r["w"] - r["d"], "goals_for": r["gf"], "goals_against": r["ga"],
                "first": r["first"], "last": r["last"], "tournaments": tours, "former_names": names}

    def tournaments(self) -> list:
        if not self.available():
            return []
        db = self._db()
        out = [dict(r) for r in db.execute("SELECT tournament, COUNT(*) n, MIN(date) first, MAX(date) last FROM intl_results GROUP BY tournament ORDER BY n DESC")]
        db.close()
        return out

    def club_matches(self, country: str = "", season: str = "", competition: str = "", team: str = "", limit: int = 50, offset: int = 0) -> dict:
        if not self.available():
            return {"available": False, "items": [], "total": 0}
        db = self._db()
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='results'").fetchone():
            db.close()
            return {"available": True, "total": 0, "items": [], "note": "OpenFootball club history not built yet"}
        q, p = " WHERE 1=1", []
        for col, v in (("country", country), ("season", season), ("competition", competition)):
            if v:
                q += f" AND {col} = ?"; p.append(v)
        if team:
            q += " AND (home = ? OR away = ?)"; p += [team, team]
        total = db.execute("SELECT COUNT(*) FROM results" + q, p).fetchone()[0]
        rows = [dict(r) for r in db.execute("SELECT season,country,competition,kind,tier,date,home,away,hg,ag,home_reserve,away_reserve FROM results" + q + " ORDER BY date DESC LIMIT ? OFFSET ?", p + [min(limit, 200), offset])]
        db.close()
        return {"available": True, "total": total, "items": rows, "source": "openfootball", "licence": "CC0-1.0"}


if __name__ == "__main__":
    import json
    print(json.dumps(build_all(), indent=1))
