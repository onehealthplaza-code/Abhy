#!/bin/bash
# Start-up for the one-container image: migrate + seed, then API, jobs loop and website.
# If any of the three stops, the container exits so the host restarts it.
set -e
cd /app/backend
python -m app.seed $( [ "${NEXORA_LOAD_DEMO:-false}" = "true" ] && echo --demo )   # runs migrations; safe to repeat
uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1 &
python -m app.jobs all --loop 900 &
cd /app/web
PORT="${PORT:-10000}" HOSTNAME=0.0.0.0 node server.js &
wait -n
exit 1
