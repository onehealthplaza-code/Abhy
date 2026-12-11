# One-container image for hosts whose free plan allows a single public service (used by render.yaml).
# It runs the Next.js site on $PORT (public), the API on 127.0.0.1:8000 (private to the container) and
# the scheduled-jobs loop. For production at scale use docker-compose.prod.yml (separate services) instead.
# Build context: the repository root.

FROM node:22-slim AS web
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# The site proxies /api/* to the API inside the same container; this address is fixed at build time.
ENV API_INTERNAL_URL=http://127.0.0.1:8000 NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 \
    STORAGE_DIR=/data/storage LOG_FORMAT=json
COPY --from=web /usr/local/bin/node /usr/local/bin/node
WORKDIR /app/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY --from=web /app/.next/standalone /app/web
COPY --from=web /app/.next/static /app/web/.next/static
COPY deploy/render/start.sh /app/start.sh
RUN useradd --create-home --uid 10001 nexora && mkdir -p /data/storage && chown -R nexora /data /app/web \
    && chmod +x /app/start.sh
USER nexora
EXPOSE 10000
CMD ["/app/start.sh"]
