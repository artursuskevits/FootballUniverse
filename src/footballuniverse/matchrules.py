"""Substitution rules of a competition. Data, not code: the default is the current Laws of the Game option (five
substitutes, one more in extra time); a world may override any competition (``set_rules``; stored in ``meta`` and saved with
the world). No per-competition regulation has been checked yet, so every competition without an override is labelled
SYNTHETIC. Not modelled: substitution windows (stoppages) and return substitutions."""
from __future__ import annotations

import numpy as np

from .matchengine import SQUAD

DEFAULT = {"subs": 5, "extra_time_subs": 1, "bench": SQUAD - 11}


def set_rules(w, comp_id: int, subs: int | None = None, extra_time_subs: int | None = None, bench: int | None = None,
              status: str = "PARTIAL", source: str = "") -> dict:
    rule = {**DEFAULT, **w.meta.get("match_rules", {}).get(str(int(comp_id)), {}), "status": status, "source": source}
    for key, value, top in (("subs", subs, 11), ("extra_time_subs", extra_time_subs, 3), ("bench", bench, SQUAD - 11)):
        if value is not None:
            if not 0 <= int(value) <= top:
                raise ValueError(f"{key} must be between 0 and {top}")
            rule[key] = int(value)
    w.meta.setdefault("match_rules", {})[str(int(comp_id))] = rule
    return rule


def rules_for(w, comp_id: int) -> dict:
    return w.meta.get("match_rules", {}).get(str(int(comp_id)), {**DEFAULT, "status": "SYNTHETIC", "source": "engine default"})


def arrays(w, comps: np.ndarray) -> tuple:
    """(max substitutions, extra-time substitutions, bench size) per match."""
    over = w.meta.get("match_rules", {})
    out = np.array([[r["subs"], r["extra_time_subs"], r["bench"]] for r in (over.get(str(c), DEFAULT) for c in comps.tolist())],
                   dtype=np.int64).reshape(len(comps), 3)
    return out[:, 0], out[:, 1], out[:, 2]
