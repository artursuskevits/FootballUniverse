"""A game server for checking by hand or by script, kept away from the player's saved games.

    .venv\\Scripts\\python scripts/qa_server.py <saves folder> [--port 8765]

It refuses a folder that is, or is inside, the repository's ``saves``."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
        print(__doc__)
        return 2
    folder = Path(sys.argv[1]).resolve()
    own = (ROOT / "saves").resolve()
    if folder == own or own in folder.parents:
        print(f"refused: {folder} is the player's saves folder")
        return 2
    from footballuniverse.api.app import main as serve
    rest = sys.argv[2:]
    return serve(["--saves", str(folder), *(rest if "--port" in rest else ["--port", "8765", *rest])])


if __name__ == "__main__":
    raise SystemExit(main())
