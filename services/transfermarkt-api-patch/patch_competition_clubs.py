p = "/app/app/services/competitions/clubs.py"
s = open(p).read()
old = '''            "season_id",
        )'''
new = '''            "season_id",
        ) or (str(self.season_id) if self.season_id else None)   # FootballUniverse patch: tab link without season_id'''
if "FootballUniverse patch" not in s:
    assert old in s
    open(p + ".orig", "w").write(s)
    open(p, "w").write(s.replace(old, new))
