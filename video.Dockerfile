# syntax=docker/dockerfile:1
FROM python:3.12-slim

# Install uv from official image
COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /uvx /bin/

# uv configuration
ENV UV_SYSTEM_PYTHON=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Environment variables
ENV APP_ROOT=/opt/sam3 \
    PYTHONUNBUFFERED=1 \
    FLASK_APP=video_app \
    FLASK_ENV=production

# Static ffmpeg — no apt-get needed
COPY --from=mwader/static-ffmpeg:8.1 /ffmpeg /usr/local/bin/
COPY --from=mwader/static-ffmpeg:8.1 /ffprobe /usr/local/bin/

# Install Python dependencies (all have pre-built wheels for linux/amd64)
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install \
    werkzeug==2.2.3 \
    Flask==2.2.3 \
    Flask-Cors==3.0.10 \
    requests==2.28.2 \
    gunicorn">=23.0.0" \
    av">=13.0.0" \
    eva-decord">=0.6.1" \
    opencv-python-headless">=4.7.0" \
    numpy">=1.24.4" \
    scipy">=1.14.1" \
    pandas">=2.0.3" \
    scikit-image">=0.25.2" \
    pillow">=9.4.0" \
    pycocotools">=2.0.8" \
    dataclasses-json">=0.6.7" \
    imagesize">=1.4.1" \
    iopath">=0.1.10"

# Copy app code last (changes most often)
RUN mkdir -p ${APP_ROOT}/server
COPY demo/backend/server/*.py ${APP_ROOT}/server/

WORKDIR ${APP_ROOT}/server

CMD gunicorn --worker-tmp-dir /dev/shm \
    --worker-class gthread video_app:app \
    --log-level info \
    --access-logfile /dev/stdout \
    --log-file /dev/stderr \
    --workers 2 \
    --threads 2 \
    --bind 0.0.0.0:5000 \
    --timeout 60
