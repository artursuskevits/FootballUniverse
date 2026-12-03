# Football Data Service = the existing upstream transfermarkt-api image (kept untouched as a backup) + the fds extension.
# Build:  docker build -t footballuniverse-data-service:0.1 services/football-data-service
FROM footballgame-transfermarkt-api:latest
ENV PYTHONUNBUFFERED=1 FDS_DATA=/data
WORKDIR /srv
COPY fds /srv/fds
COPY upstream /srv/upstream
ENV PYTHONPATH=/srv:/srv/upstream:/app
VOLUME /data
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "fds.main:get_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
