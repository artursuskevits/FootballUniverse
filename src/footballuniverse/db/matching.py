"""Cross-provider identity resolution. Players are NEVER merged by name alone.

Order of evidence: (1) an existing external reference for (provider, id); (2) exact key = normalised name + KNOWN birth
date + nationality, unique among catalog persons; (3) otherwise candidates are returned for manual review and no link is
created. A person may hold one reference per provider, so Transfermarkt and Sofascore ids end up on the same internal id.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from .catalog import Catalog


def normalise_name(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    toks = "".join(c if c.isalnum() else " " for c in s).split()
    return " ".join(sorted(toks))          # order-insensitive: "Silva David" == "David Silva"


@dataclass
class MatchResult:
    status: str                    # "linked" | "created-link" | "candidates" | "none"
    internal_id: int | None = None
    method: str = ""
    confidence: float = 0.0
    candidates: tuple = ()


def match_person(cat: Catalog, provider: str, external_id: str, name: str, birth_day: int, nation_assoc_id: int | None,
                 link: bool = True) -> MatchResult:
    existing = cat.resolve_ref(provider, "person", external_id)
    if existing is not None:
        return MatchResult("linked", existing, "provider-id", 1.0)
    target = normalise_name(name)
    rows = cat.conn.execute("SELECT id, name, birth_day, nation_assoc_id FROM persons WHERE role='player'"
                            + (" AND birth_day=?" if birth_day else " AND nation_assoc_id IS ?"),
                            (birth_day,) if birth_day else (nation_assoc_id,)).fetchall()
    same = [r for r in rows if normalise_name(r[1]) == target]
    if birth_day and nation_assoc_id is not None:
        exact = [r for r in same if r[3] == nation_assoc_id]
        # a provider id already attached to the candidate for this provider means a different real person
        exact = [r for r in exact if not cat.conn.execute(
            "SELECT 1 FROM external_refs WHERE provider=? AND entity_type='person' AND internal_id=?",
            (provider, r[0])).fetchone()]
        if len(exact) == 1:
            if link:
                cat.insert_refs([(provider, "person", str(external_id), exact[0][0], "exact-key", 0.9)])
            return MatchResult("created-link" if link else "candidates", exact[0][0], "exact-key", 0.9,
                               tuple(r[0] for r in exact))
        if len(exact) > 1:
            return MatchResult("candidates", None, "ambiguous", 0.0, tuple(r[0] for r in exact))
    cands = tuple(r[0] for r in same)
    return MatchResult("candidates" if cands else "none", None, "name-only-not-linked" if cands else "", 0.0, cands)


def link_provider_ids(cat: Catalog, entity_type: str, internal_id: int, provider: str, external_id: str,
                      method: str = "manual", confidence: float = 1.0) -> None:
    """Attach another provider's id to an already known internal entity (e.g. a Sofascore id to a TM-sourced player)."""
    cur = cat.resolve_ref(provider, entity_type, external_id)
    if cur is not None and cur != internal_id:
        raise ValueError(f"{provider}:{external_id} already linked to {cur}, refusing to relink to {internal_id}")
    if cur is None:
        cat.insert_refs([(provider, entity_type, str(external_id), internal_id, method, confidence)])
