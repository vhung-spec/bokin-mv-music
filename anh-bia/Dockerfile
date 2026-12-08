# App Ảnh bìa YouTube — image chạy app (API FastAPI + giao diện đã build sẵn trong frontend/dist).
# App RIÊNG, không phụ thuộc BOKIN MV Studio: dữ liệu, tài khoản, cổng riêng.
#
#   cd anh-bia && docker compose up -d --build      # xem docker-compose.yml và README.md
#
# Dữ liệu (SQLite + ảnh) ở /data (gắn volume), cấu hình ở /app/config.toml (gắn file, chỉ đọc).
# Khóa Claude API chỉ truyền bằng biến môi trường ANTHROPIC_API_KEY.
# Model tách nền ca sĩ tự tải lần đầu vào /data/models (nằm trong volume: chỉ tải một lần).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    ANHBIA_DATA_DIR=/data \
    ANHBIA_CONFIG=/app/config.toml

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

ARG APP_UID=1000
ARG APP_GID=1000
RUN groupadd --gid "${APP_GID}" anhbia \
    && useradd --uid "${APP_UID}" --gid "${APP_GID}" --home-dir /app --no-create-home --shell /usr/sbin/nologin anhbia \
    && mkdir -p /data \
    && chown anhbia:anhbia /data

COPY backend/anhbia backend/anhbia
COPY frontend/dist frontend/dist
COPY config.example.toml config.example.toml
COPY config.example.toml config.toml

USER anhbia
WORKDIR /app/backend
VOLUME ["/data"]
EXPOSE 8010

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8010/api/health || exit 1

CMD ["python", "-m", "uvicorn", "anhbia.main:app", "--host", "0.0.0.0", "--port", "8010"]
