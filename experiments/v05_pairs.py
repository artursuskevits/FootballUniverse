"""Compare each controlled experiment with its control run (same seed): the target country, season by season.

    python experiments/v05_pairs.py DIR SEED [CODE:KIND ...]   files DIR/pair_<seed>_<kind>_<CODE>.json and pair_<seed>_control.json"""
import json
import sys
from pathlib import Path

KEYS = ("strength", "reputation", "revenue", "crisis", "youth_index", "infrastructure", "coaching", "investment", "sold_abroad", "export_fees")


def main() -> None:
    d, seed = Path(sys.argv[1]), sys.argv[2]
    pairs = sys.argv[3:] or ["EST:develop", "GHA:academy", "CHN:boom", "ENG:crisis"]
    ctl = json.loads((d / f"pair_{seed}_control.json").read_text(encoding="utf-8"))
    for pair in pairs:
        code, kind = pair.split(":")
        f = d / f"pair_{seed}_{kind}_{code}.json"
        if not f.exists():
            continue
        run = json.loads(f.read_text(encoding="utf-8"))
        print(f"== seed {seed} {kind}:{code} (intervention - control)")
        for i, (a, b) in enumerate(zip(run["seasons"], ctl["seasons"])):
            x, y = a["countries"].get(code, {}), b["countries"].get(code, {})
            row = {k: round(x[k] - y[k], 3) for k in KEYS if k in x and k in y}
            print(f" season {i + 1}", row, "| control", {k: y[k] for k in ("strength", "revenue", "crisis") if k in y})
        chain = [c for c in run.get("chain", []) if c["type"] in ("OwnerChanged", "FinancialCrisis", "FinancialRecovery", "InvestmentStarted", "InvestmentEnded")]
        print(" events:", len(run.get("chain", [])), "notable:", len(chain))
        print(" watch counts:", [s.get("watch_counts") for s in run["seasons"]][-1])


if __name__ == "__main__":
    main()
