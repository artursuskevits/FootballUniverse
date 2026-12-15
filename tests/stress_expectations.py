"""What the long stress runs expect from the regulations. Shared with ``test_stress_structure.py``, which checks the same
facts in seconds: an out-of-date expectation must not be discovered after forty minutes of simulation."""
CONFEDS = {"UEFA", "CONMEBOL", "CONCACAF", "AFC", "CAF", "OFC", "FIFA"}
STRESS_SEASONS = 3
UEFA_SEASONS = (2026, 2027, 2028)
UEFA_CUPS = ("UCL", "UEL", "UECL")
UEFA_LEAGUE_PHASE_CLUBS = 108                       # 36 in each of the three league phases
FINISHED_EDITIONS = tuple(f"{c}:{s}" for c in ("CONMEBOL", "CONCACAF") for s in (2026, 2027, 2028))
COMPETITIONS = {"UEFA": {"UCL", "UEL", "UECL"}, "CONMEBOL": {"LIB", "SUD", "REC"}, "CONCACAF": {"CC"}}
FULL_MIN_CLUBS = 9000                              # the pinned full world builds 9,026 clubs and 196,029 real persons
FULL_MIN_REAL_PERSONS = 190000
