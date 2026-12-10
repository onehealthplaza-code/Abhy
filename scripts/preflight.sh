#!/usr/bin/env sh
# Run the go-live checks inside the production API container (read-only: nothing is charged or sent).
set -e
cd "$(dirname "$0")/.."
docker compose -f docker-compose.prod.yml run --rm api python -m app.preflight
