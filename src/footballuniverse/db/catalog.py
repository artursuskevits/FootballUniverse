"""SQLite canonical catalog (indexed metadata): confederations, associations, competitions, clubs, persons,
external references and field provenance. Separate from the world save: it describes *who exists at start*; the live
world state lives in ``footballuniverse.state``. Versioned with ``PRAGMA user_version``."""
from __future__ import annotations

import sqlite3
from pathlib import Path

CATALOG_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS confederations(id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS associations(id INTEGER PRIMARY KEY, confed_id INTEGER NOT NULL REFERENCES confederations(id),
    code TEXT NOT NULL UNIQUE, name TEXT NOT NULL UNIQUE, status TEXT NOT NULL, strength REAL NOT NULL DEFAULT 50);
CREATE TABLE IF NOT EXISTS competitions(id INTEGER PRIMARY KEY, assoc_id INTEGER REFERENCES associations(id),
    confed_id INTEGER REFERENCES confederations(id), name TEXT NOT NULL, kind TEXT NOT NULL, tier INTEGER NOT NULL,
    strength REAL NOT NULL, origin TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS clubs(id INTEGER PRIMARY KEY, assoc_id INTEGER NOT NULL REFERENCES associations(id),
    competition_id INTEGER REFERENCES competitions(id), name TEXT NOT NULL, reputation INTEGER NOT NULL, origin TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS persons(id INTEGER PRIMARY KEY, name TEXT NOT NULL, birth_day INTEGER NOT NULL,
    nation_assoc_id INTEGER REFERENCES associations(id), role TEXT NOT NULL, position TEXT NOT NULL,
    club_id INTEGER REFERENCES clubs(id), origin TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS external_refs(provider TEXT NOT NULL, entity_type TEXT NOT NULL, external_id TEXT NOT NULL,
    internal_id INTEGER NOT NULL, method TEXT NOT NULL, confidence REAL NOT NULL,
    PRIMARY KEY(provider, entity_type, external_id));
CREATE INDEX IF NOT EXISTS ix_refs_internal ON external_refs(internal_id);
CREATE TABLE IF NOT EXISTS provenance(entity_id INTEGER NOT NULL, field TEXT NOT NULL, source TEXT NOT NULL,
    retrieved_at TEXT NOT NULL, license TEXT NOT NULL, confidence REAL NOT NULL, raw_ref TEXT NOT NULL,
    PRIMARY KEY(entity_id, field, source));
CREATE TABLE IF NOT EXISTS person_extra(person_id INTEGER PRIMARY KEY, market_value REAL, contract_end_year INTEGER,
    height_cm INTEGER, foot TEXT, position_detail TEXT, birth_estimated INTEGER NOT NULL DEFAULT 0,
    ability_est INTEGER, potential_est INTEGER, estimate_basis TEXT);
CREATE TABLE IF NOT EXISTS citizenships(person_id INTEGER NOT NULL, assoc_id INTEGER NOT NULL, rank INTEGER NOT NULL,
    PRIMARY KEY(person_id, assoc_id));
CREATE INDEX IF NOT EXISTS ix_clubs_assoc ON clubs(assoc_id);
CREATE INDEX IF NOT EXISTS ix_persons_club ON persons(club_id);
CREATE INDEX IF NOT EXISTS ix_persons_nation ON persons(nation_assoc_id);
CREATE INDEX IF NOT EXISTS ix_comp_assoc ON competitions(assoc_id);
"""


class CatalogError(RuntimeError):
    pass


class Catalog:
    def __init__(self, path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        ver = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if ver > CATALOG_VERSION:
            raise CatalogError(f"catalog version {ver} is newer than supported {CATALOG_VERSION}")
        self.conn.executescript(_SCHEMA)
        self.conn.execute(f"PRAGMA user_version={CATALOG_VERSION}")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # --- bulk inserts (callers pass tuples; IDs always come from the world's IdAllocator)
    def _many(self, sql: str, rows) -> None:
        with self.conn:
            self.conn.executemany(sql, rows)

    def insert_confederations(self, rows) -> None:
        self._many("INSERT INTO confederations VALUES (?,?,?)", rows)

    def insert_associations(self, rows) -> None:
        self._many("INSERT INTO associations VALUES (?,?,?,?,?,?)", rows)

    def insert_competitions(self, rows) -> None:
        self._many("INSERT INTO competitions VALUES (?,?,?,?,?,?,?,?)", rows)

    def insert_clubs(self, rows) -> None:
        self._many("INSERT INTO clubs VALUES (?,?,?,?,?,?)", rows)

    def insert_persons(self, rows) -> None:
        self._many("INSERT INTO persons VALUES (?,?,?,?,?,?,?,?)", rows)

    def insert_person_extra(self, rows) -> None:
        self._many("INSERT INTO person_extra VALUES (?,?,?,?,?,?,?,?,?,?)", rows)

    def insert_citizenships(self, rows) -> None:
        self._many("INSERT OR IGNORE INTO citizenships VALUES (?,?,?)", rows)

    def insert_refs(self, rows) -> None:
        self._many("INSERT INTO external_refs VALUES (?,?,?,?,?,?)", rows)

    def insert_provenance(self, rows) -> None:
        self._many("INSERT OR REPLACE INTO provenance VALUES (?,?,?,?,?,?,?)", rows)

    def resolve_ref(self, provider: str, entity_type: str, external_id: str):
        r = self.conn.execute("SELECT internal_id FROM external_refs WHERE provider=? AND entity_type=? AND external_id=?",
                              (provider, entity_type, str(external_id))).fetchone()
        return r[0] if r else None

    def scalar(self, sql: str, args=()):
        return self.conn.execute(sql, args).fetchone()[0]

    def counts(self) -> dict:
        return {t: self.scalar(f"SELECT COUNT(*) FROM {t}") for t in
                ("confederations", "associations", "competitions", "clubs", "persons", "external_refs", "provenance")}

    # --- integrity
    def integrity_check(self, expect_complete_reference: bool = True) -> list:
        """Return a list of problems; empty means the catalog is consistent."""
        q = self.scalar
        p: list = []
        if self.conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            p.append("sqlite integrity_check failed")
        if expect_complete_reference:
            if q("SELECT COUNT(*) FROM confederations") != 6:
                p.append("confederation count != 6")
            if q("SELECT COUNT(*) FROM associations") != 211:
                p.append("association count != 211")
        checks = {
            "association with unknown confederation":
                "SELECT COUNT(*) FROM associations a LEFT JOIN confederations c ON a.confed_id=c.id WHERE c.id IS NULL",
            "confederation without associations":
                "SELECT COUNT(*) FROM confederations c WHERE NOT EXISTS (SELECT 1 FROM associations a WHERE a.confed_id=c.id)",
            "competition with unknown owner":
                "SELECT COUNT(*) FROM competitions c WHERE (c.kind IN ('league','cup') AND c.assoc_id IS NULL) "
                "OR (c.kind='continental' AND c.confed_id IS NULL) "
                "OR (c.assoc_id IS NOT NULL AND c.assoc_id NOT IN (SELECT id FROM associations)) "
                "OR (c.confed_id IS NOT NULL AND c.confed_id NOT IN (SELECT id FROM confederations))",
            "club with unknown association":
                "SELECT COUNT(*) FROM clubs c LEFT JOIN associations a ON c.assoc_id=a.id WHERE a.id IS NULL",
            "club with unknown competition":
                "SELECT COUNT(*) FROM clubs c WHERE c.competition_id IS NOT NULL AND c.competition_id NOT IN (SELECT id FROM competitions)",
            "person with unknown club":
                "SELECT COUNT(*) FROM persons p WHERE p.club_id IS NOT NULL AND p.club_id NOT IN (SELECT id FROM clubs)",
            "person with unknown nation":
                "SELECT COUNT(*) FROM persons p WHERE p.nation_assoc_id IS NOT NULL AND p.nation_assoc_id NOT IN (SELECT id FROM associations)",
            "external ref to missing entity":
                "SELECT COUNT(*) FROM external_refs r WHERE r.internal_id NOT IN "
                "(SELECT id FROM clubs UNION SELECT id FROM persons UNION SELECT id FROM competitions UNION SELECT id FROM associations)",
            "provenance for missing entity":
                "SELECT COUNT(*) FROM provenance v WHERE v.entity_id NOT IN "
                "(SELECT id FROM clubs UNION SELECT id FROM persons UNION SELECT id FROM competitions UNION SELECT id FROM associations)",
            "duplicate club name within association":
                "SELECT COUNT(*) FROM (SELECT 1 FROM clubs GROUP BY assoc_id, name HAVING COUNT(*)>1)",
            "duplicate person (name+birth+nation+role)":
                "SELECT COUNT(*) FROM (SELECT 1 FROM persons GROUP BY name, birth_day, nation_assoc_id, role HAVING COUNT(*)>1)",
            "entity id used in two tables":
                "SELECT COUNT(*) FROM (SELECT id FROM (SELECT id FROM clubs UNION ALL SELECT id FROM persons UNION ALL "
                "SELECT id FROM competitions UNION ALL SELECT id FROM associations UNION ALL SELECT id FROM confederations) "
                "GROUP BY id HAVING COUNT(*)>1)",
            "external ref linking one provider id to a wrong-typed entity":
                "SELECT COUNT(*) FROM external_refs r WHERE r.entity_type='person' AND r.internal_id NOT IN (SELECT id FROM persons)",
            "internal entity with two refs of the same provider+type":
                "SELECT COUNT(*) FROM (SELECT 1 FROM external_refs GROUP BY provider, entity_type, internal_id HAVING COUNT(*)>1)",
        }
        for msg, sql in checks.items():
            n = q(sql)
            if n:
                p.append(f"{msg}: {n}")
        return p
