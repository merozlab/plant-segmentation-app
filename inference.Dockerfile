# syntax=docker/dockerfile:1
ARG BASE_IMAGE=pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime

FROM ${BASE_IMAGE}

# Install uv from official image
COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /uvx /bin/

# uv configuration — install into system Python, compile bytecode, use copy mode for cache mounts
ENV UV_SYSTEM_PYTHON=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Gunicorn environment variables
ENV GUNICORN_WORKERS=1 \
    GUNICORN_THREADS=2 \
    GUNICORN_PORT=5000

# SAM 3 environment variables
ENV APP_ROOT=/opt/sam3 \
    PYTHONUNBUFFERED=1

# Static ffmpeg — no apt-get needed
COPY --from=mwader/static-ffmpeg:8.1 /ffmpeg /usr/local/bin/
COPY --from=mwader/static-ffmpeg:8.1 /ffprobe /usr/local/bin/

# Install SAM3 from its own pyproject.toml (the sam3 Python package is at sam3/sam3/)
COPY sam3 ./sam3
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install ./sam3

# Install demo requirements (our setup.py extras + additional deps)
COPY setup.py README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install . && \
    uv pip install \
    einops \
    opencv-python-headless \
    psutil \
    Flask">=3.0.3" \
    Flask-Cors">=5.0.0" \
    gunicorn">=23.0.0" \
    strawberry-graphql">=0.243.0" \
    av">=13.0.0" \
    eva-decord">=0.6.1" \
    imagesize">=1.4.1" \
    dataclasses-json">=0.6.7" \
    pycocotools">=2.0.8"

# Copy backend server files
RUN mkdir -p ${APP_ROOT}/server
COPY demo/backend/server/app_conf.py ${APP_ROOT}/server/
COPY demo/backend/server/resolution_config.py ${APP_ROOT}/server/
COPY demo/backend/server/data ${APP_ROOT}/server/data
COPY demo/backend/server/inference ${APP_ROOT}/server/inference
COPY demo/backend/server/inference_app.py ${APP_ROOT}/server/

# Checkpoint download — skip by default when using docker-compose (mounts ./checkpoints)
# To bake into image: --build-arg DOWNLOAD_CKPT=1 --build-arg HF_TOKEN=hf_...
ARG DOWNLOAD_CKPT=0
ARG HF_TOKEN=""
RUN mkdir -p ${APP_ROOT}/checkpoints && \
    if [ "${DOWNLOAD_CKPT}" = "1" ]; then \
        python -c "\
from huggingface_hub import hf_hub_download; \
import os; \
token = os.environ.get('HF_TOKEN') or None; \
hf_hub_download('facebook/sam3.1', 'sam3.1_multiplex.pt', local_dir=os.environ['APP_ROOT'] + '/checkpoints', token=token); \
hf_hub_download('facebook/sam3.1', 'config.json', local_dir=os.environ['APP_ROOT'] + '/checkpoints', token=token)"; \
    else \
        echo "Skipping checkpoint download. Mount at ${APP_ROOT}/checkpoints/"; \
    fi

WORKDIR ${APP_ROOT}/server

CMD gunicorn --worker-tmp-dir /dev/shm \
    --worker-class gthread inference_app:app \
    --log-level info \
    --access-logfile /dev/stdout \
    --log-file /dev/stderr \
    --workers ${GUNICORN_WORKERS} \
    --threads ${GUNICORN_THREADS} \
    --bind 0.0.0.0:${GUNICORN_PORT} \
    --timeout 300 \
    --graceful-timeout 300
