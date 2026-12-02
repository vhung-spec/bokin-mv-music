# BOKIN MV Studio — image chạy app (API FastAPI + giao diện đã build sẵn trong frontend/dist).
#
#   docker build -t bokin-mv-studio .
#   docker compose up -d            # khuyên dùng, xem docker-compose.yml và docs/VAN_HANH.md
#
# Dữ liệu (SQLite + media) nằm ở /data (gắn volume), cấu hình ở /app/config.toml (gắn file, chỉ đọc).
# Khóa API chỉ truyền bằng biến môi trường (ANTHROPIC_API_KEY, ELEVENLABS_API_KEY, OPENAI_API_KEY).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    BOKIN_DATA_DIR=/data \
    BOKIN_CONFIG=/app/config.toml

# ffmpeg/ffprobe: dựng video, đọc nhạc. fonts-dejavu-core: chữ tiếng Việt trên ảnh phác thảo. curl: HEALTHCHECK.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Cài thư viện trước để lớp này được cache khi chỉ sửa mã nguồn
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

# Chạy bằng user thường. UID/GID nên trùng chủ sở hữu thư mục ./data trên máy chủ (mặc định 1000:1000).
ARG BOKIN_UID=1000
ARG BOKIN_GID=1000
RUN groupadd --gid "${BOKIN_GID}" bokin \
    && useradd --uid "${BOKIN_UID}" --gid "${BOKIN_GID}" --home-dir /app --no-create-home --shell /usr/sbin/nologin bokin \
    && mkdir -p /data \
    && chown bokin:bokin /data

COPY backend/bokin backend/bokin
COPY frontend/dist frontend/dist
COPY workflows workflows
COPY tools tools
COPY config.example.toml config.example.toml
# Cấu hình mặc định = config mẫu (giống scripts/install.sh); docker-compose.yml gắn ./config.toml đè lên.
COPY config.example.toml config.toml

USER bokin
WORKDIR /app/backend
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

# Luôn nghe 0.0.0.0:8000 trong container ([server] host/port trong config.toml không áp dụng ở đây;
# đổi cổng phía máy chủ bằng BOKIN_PORT trong docker-compose.yml). Chỉ 1 tiến trình: hàng đợi tác vụ
# và SQLite nằm trong tiến trình này, KHÔNG thêm --workers.
CMD ["python", "-m", "uvicorn", "bokin.main:app", "--host", "0.0.0.0", "--port", "8000"]
