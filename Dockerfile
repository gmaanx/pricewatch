# Stage 1: Build Vite + React + TypeScript Frontend
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: Hardened Python 3.13 Slim Runtime
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PRICEWATCH_HOST=0.0.0.0 \
    PRICEWATCH_PORT=8000 \
    PRICEWATCH_DB_PATH=/app/data/db/pricewatch.db \
    PRICEWATCH_EXPORT_DIR=/app/data/exports

RUN groupadd --gid 1001 pricewatch && \
    useradd --uid 1001 --gid pricewatch --shell /bin/sh --create-home pricewatch

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=pricewatch:pricewatch backend ./backend
COPY --chown=pricewatch:pricewatch samples ./samples
COPY --from=frontend-builder --chown=pricewatch:pricewatch /build/frontend/dist ./frontend/dist

RUN mkdir -p /app/data/db /app/data/exports && \
    chown -R pricewatch:pricewatch /app/data

USER 1001
EXPOSE 8000

HEALTHCHECK --interval=20s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request, sys; r = urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4); sys.exit(0 if r.status == 200 else 1)"]

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "15"]
