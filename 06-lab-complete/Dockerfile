# ============================================================
# Production Dockerfile — multi-stage, non-root, HEALTHCHECK
# ============================================================

# ── Stage 1: builder — cài dependencies vào /install ─────────
FROM python:3.11-slim AS builder

WORKDIR /build
COPY requirements.txt .
# --prefix: gom toàn bộ package vào 1 thư mục để stage sau chỉ cần COPY
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


# ── Stage 2: runtime — chỉ chứa Python + package + code ──────
FROM python:3.11-slim AS runtime

# User non-root (không dùng root trong container)
RUN groupadd -r agent && useradd -r -g agent -d /app agent

WORKDIR /app

# Package đã cài ở builder → /usr/local (nằm sẵn trong PATH/PYTHONPATH của image)
COPY --from=builder /install /usr/local

# Chỉ copy code chạy app (benchmark-observability/ bị loại bởi .dockerignore)
COPY --chown=agent:agent app/ ./app/
COPY --chown=agent:agent utils/ ./utils/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000

USER agent

EXPOSE 8000

# Liveness theo PORT thật của container
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://localhost:%s/health' % os.environ.get('PORT','8000'), timeout=3)" || exit 1

# exec → uvicorn là PID 1, nhận SIGTERM trực tiếp khi `docker stop`
# ${PORT:-8000}: Railway/Render cấp PORT, chạy local dùng 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 2"]
