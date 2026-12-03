"""Club organisations and their teams (architecture for reserve/B/youth teams; youth simulation itself is NOT started).

A row of the ``clubs`` table is a TEAM. ``org_id`` = 0 means an independent first team that is its own organisation;
a reserve/B/U23/U21/U19/U18 team has ``org_id`` = the id of its organisation's first team and its own ``team_type``.
* A player keeps ONE ``person_id`` whichever team of the organisation he plays for (``persons.club_id`` = current team);
  moving between teams of one organisation is an internal assignment, never a new person or a transfer.
* Competition rights are separate from registration: what a reserve team may do (play in the main pyramid, highest tier,
  share a division with its first team, enter cups, qualify internationally) is regulation data (``pyramid.py``
  ``eligibility``; ``cups``/``continental`` entry filters), not hard-coded per country.
"""
from __future__ import annotations

import numpy as np

from .ids import Kind

TEAM_TYPES = {0: "first team", 1: "reserve (II)", 2: "B team", 3: "U23", 4: "U21", 5: "U19", 6: "U18", 7: "other age group"}
FIRST = 0


def org_of(w, club_id: int) -> int:
    """Organisation id of a team = its first team's id."""
    cl = w.tables["clubs"]
    o = int(cl.cols["org_id"][cl.row(club_id)])
    return o if o else int(club_id)


def is_first_team(w, club_id: int) -> bool:
    cl = w.tables["clubs"]
    return int(cl.cols["team_type"][cl.row(club_id)]) == FIRST


def teams_of(w, org: int) -> list:
    cl = w.tables["clubs"]
    ids = cl.ids()
    return [org] + [int(c) for c in ids[(cl.col("org_id") == org) & (ids != org)].tolist()]


def first_team_mask(w, ids: np.ndarray) -> np.ndarray:
    cl = w.tables["clubs"]
    return np.array([int(cl.cols["team_type"][cl.row(int(c))]) == FIRST for c in ids.tolist()], dtype=bool)


def add_team(w, org: int, team_type: int, name: str | None = None, comp_id: int = 0) -> int:
    """Create a team of an existing organisation (same association, region; registration follows the first team)."""
    if team_type == FIRST:
        raise ValueError("an organisation has exactly one first team")
    cl = w.tables["clubs"]
    r = cl.row(org)
    if int(cl.cols["team_type"][r]) != FIRST:
        raise ValueError("teams belong to the organisation's first team")
    tid = int(w.ids.allocate_many(Kind.CLUB, 1)[0])
    cl.append(np.array([tid]), assoc_id=int(cl.cols["assoc_id"][r]), balance=0, reputation=max(1, int(cl.cols["reputation"][r]) - 25),
              founded_day=w.calendar.today, alive=1, comp_id=comp_id, origin=int(cl.cols["origin"][r]), org_id=org,
              team_type=team_type, region=int(cl.cols["region"][r]),
              name=[name or f"{cl.str_cols['name'][r]} {('II', 'II', 'B', 'U23', 'U21', 'U19', 'U18', 'Youth')[team_type]}"])
    w.version += 1
    w.log_event("TeamCreated", {"org": int(org), "team": tid, "type": TEAM_TYPES[team_type]})
    return tid


def move_player(w, person_id: int, team_id: int) -> None:
    """Internal move between teams of ONE organisation (same person id; not a transfer)."""
    pt, cl = w.tables["persons"], w.tables["clubs"]
    r = pt.row(person_id)
    cur = int(pt.cols["club_id"][r])
    if not cur or org_of(w, cur) != org_of(w, team_id):
        raise ValueError("internal moves are only between teams of the same organisation")
    pt.cols["club_id"][r] = team_id
    w.version += 1
    w.log_event("PlayerAssignedToTeam", {"person": int(person_id), "from": cur, "to": int(team_id)})
