"""Make every required scalar field of the club-profile schema Optional (missing on many small-club pages -> HTTP 500)."""
import re
p = "/app/app/schemas/clubs/profile.py"
s = open(p).read()
if "# FU-optional" not in s:
    open(p + ".before_optional", "w").write(s)
    s = re.sub(r"^(\s+\w+): (str|int|float|date|bool|HttpUrl)\s*$", r"\1: Optional[\2] = None", s, flags=re.M)
    s += "\n# FU-optional: every scalar field optional (FootballUniverse patch)\n"
    open(p, "w").write(s)
