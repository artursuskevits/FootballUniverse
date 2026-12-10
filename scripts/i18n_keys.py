"""List the translatable strings of the browser and what a dictionary is missing.

    python scripts/i18n_keys.py            # keys used in web/src that the Russian dictionary does not have
    python scripts/i18n_keys.py --unused   # dictionary entries that no source file mentions

A key is the first argument of t() / N_() and, for tn(), the singular and plural English forms (the dictionary is keyed by the
plural and holds a list [one, few, many]).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "web" / "src"
_STR = r'"((?:[^"\\\n]|\\.)*)"'
T_RE = re.compile(r"(?<![\w.])(?:t|N_)\(\s*" + _STR)
TN_RE = re.compile(r"(?<![\w.])tn\((?:[^()\"]|\((?:[^()\"]|\([^()\"]*\))*\))*?,\s*" + _STR + r",\s*" + _STR)


def _unescape(s: str) -> str:
    return json.loads(f'"{s}"')


def used_keys(src: Path = SRC) -> tuple[set, set]:
    """(plain keys, plural keys)"""
    plain, plural = set(), set()
    for f in sorted(src.rglob("*.ts*")):
        if "i18n" in f.parts:
            continue
        text = f.read_text(encoding="utf-8")
        plain.update(_unescape(m) for m in T_RE.findall(text))
        plural.update(_unescape(other) for _one, other in TN_RE.findall(text))
    # money units live in the translation module itself
    plain.update({"bn|money", "m|money", "k|money"})
    return plain, plural


def dictionary(lang: str = "ru") -> dict:
    return json.loads((SRC / "i18n" / "locales" / lang / "ui.json").read_text(encoding="utf-8"))


def main() -> int:
    plain, plural = used_keys()
    d = dictionary()
    if "--unused" in sys.argv:
        for k in sorted(set(d) - plain - plural):
            print(json.dumps(k, ensure_ascii=False))
        return 0
    missing = sorted(k for k in plain if not isinstance(d.get(k), str))
    missing_n = sorted(k for k in plural if not isinstance(d.get(k), list))
    for k in missing:
        print(json.dumps(k, ensure_ascii=False))
    for k in missing_n:
        print("PLURAL", json.dumps(k, ensure_ascii=False))
    print(f"# {len(plain) + len(plural)} keys used, {len(missing) + len(missing_n)} missing", file=sys.stderr)
    return 1 if missing or missing_n else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
