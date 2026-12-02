"""Reference data: the six confederations and the national football associations.

The list lives in ``fifa_members.txt`` (CONFED|FIFA code|FIFA name), taken from FIFA's own public data on 2026-12-02
(New Caledonia confirmed as FIFA/OFC member). ``assert_reference_complete`` pins counts, uniqueness and per-confederation sizes.
"""
from __future__ import annotations

import re
import unicodedata

CONFEDERATIONS = (
    ("UEFA", "Union of European Football Associations"),
    ("CONMEBOL", "South American Football Confederation"),
    ("CONCACAF", "Confederation of North, Central America and Caribbean Association Football"),
    ("CAF", "Confederation of African Football"),
    ("AFC", "Asian Football Confederation"),
    ("OFC", "Oceania Football Confederation"),
)

from pathlib import Path

_FILE = Path(__file__).with_name("fifa_members.txt")
EXPECTED_COUNTS = {"UEFA": 55, "CONMEBOL": 10, "CONCACAF": 35, "CAF": 54, "AFC": 46, "OFC": 11}


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def associations_full() -> list:
    """Ordered (confederation, FIFA code, name). Order = confederation order of CONFEDERATIONS, then file order."""
    rows = []
    for line in _FILE.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            c, code, name = line.split("|")
            rows.append((c, code, name))
    order = {c: i for i, (c, _) in enumerate(CONFEDERATIONS)}
    return sorted(rows, key=lambda r: order[r[0]])        # stable: keeps file order inside a confederation


def associations() -> list:
    return [(c, n, "member") for c, _, n in associations_full()]


def assert_reference_complete() -> None:
    a = associations_full()
    assert len(a) == 211, len(a)
    assert len({n for _, _, n in a}) == 211 and len({k for _, k, _ in a}) == 211
    for code, exp in EXPECTED_COUNTS.items():
        got = sum(1 for c, _, _ in a if c == code)
        assert got == exp, (code, got, exp)
