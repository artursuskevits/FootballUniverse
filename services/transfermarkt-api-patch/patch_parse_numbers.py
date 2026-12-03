"""Heights written "1 87m" / "1'87m" and member counts written "1.874.350" (dots as thousands separators) made squad and
club-profile answers fail with HTTP 500 (response validation). Height: keep the digits; integers: drop dot thousands separators."""
p = "/app/app/schemas/base.py"
s = open(p).read()
if "FU-numbers" not in s:
    open(p + ".before_numbers", "w").write(s)
    old_h = '        return int(v.replace(",", "").replace("m", "").replace("\u060c", ""))\n'
    new_h = '        digits = "".join(ch for ch in v if ch.isdigit())  # FU-numbers: "1,87m", "1 87m", "1\'87m" -> 187\n        return int(digits) if digits else None\n'
    old_i = '            value_str = v.lower().replace("\u20ac", "").replace("+", "").replace("\'", "").strip()\n'
    new_i = old_i + '            if re.fullmatch(r"\d{1,3}(\.\d{3})+", value_str):  # FU-numbers: "1.874.350" -> 1874350\n                value_str = value_str.replace(".", "")\n'
    assert s.count(old_h) == 1 and s.count(old_i) == 1, "upstream code changed: patch not applied"
    s = s.replace(old_h, new_h).replace(old_i, new_i)
    open(p, "w").write(s)
