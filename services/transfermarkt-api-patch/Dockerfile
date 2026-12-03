# Reproducible fix of the local transfermarkt-api (felipeall/transfermarkt-api bee4c49, image footballgame-transfermarkt-api:latest).
# Clubs without a stadium or without squad figures made /clubs/{id}/profile fail with HTTP 500 (response validation).
# The original image is not modified; build:  docker build -t footballgame-transfermarkt-api:bee4c49-patched services/transfermarkt-api-patch
FROM footballgame-transfermarkt-api:latest
RUN F=/app/app/schemas/clubs/profile.py \
 && cp "$F" "$F.orig" \
 && sed -i -E 's/stadium_name: str\r?$/stadium_name: Optional[str] = None/; s/stadium_seats: int\r?$/stadium_seats: Optional[int] = None/' "$F" \
 && sed -i -E '8,11s/: int\r?$/: Optional[int] = None/; 8,11s/: float\r?$/: Optional[float] = None/' "$F" \
 && grep -q "stadium_name: Optional\[str\] = None" "$F" && grep -q "foreigners: Optional\[int\] = None" "$F"
# Competition pages: the season tab link has no season_id any more -> seasonId None -> HTTP 500. Fall back to the requested season.
COPY patch_competition_clubs.py /tmp/patch_competition_clubs.py
RUN python /tmp/patch_competition_clubs.py && grep -q "FootballUniverse patch" /app/app/services/competitions/clubs.py
# Club profiles: every required scalar field optional (e.g. currentTransferRecord missing on small clubs -> HTTP 500).
COPY patch_optional_fields.py /tmp/patch_optional_fields.py
RUN python /tmp/patch_optional_fields.py && grep -q "FU-optional" /app/app/schemas/clubs/profile.py
# Heights "1 87m" / "1'87m" and member counts "1.874.350" -> HTTP 500 on squads and profiles.
COPY patch_parse_numbers.py /tmp/patch_parse_numbers.py
RUN python /tmp/patch_parse_numbers.py && grep -q "FU-numbers" /app/app/schemas/base.py
