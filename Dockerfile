# KEGE TERMINAL — tek imaj: React arayüzü derlenir, FastAPI ile sunulur.
# ---- 1) Arayüz derlemesi ----
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2) Python çalışma zamanı ----
FROM python:3.12-slim-bookworm AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    APP_ENV=production FRONTEND_DIST=/app/frontend/dist DATA_DIR=/data
RUN useradd --create-home --uid 10001 kege && mkdir -p /data && chown kege:kege /data
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist /app/frontend/dist
RUN rm -rf data tests .venv && chown -R kege:kege /app
USER kege
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=4).status==200 else 1)"
# Tek işçi süreci: tarayıcı (scanner) API ile aynı süreçte çalışır; lider kilidi ikinci kopyayı STANDBY yapar.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
