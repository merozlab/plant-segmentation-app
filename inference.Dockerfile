# syntax=docker/dockerfile:1
# Torch 2.10.0 is the version sam3 pins in its README and the version the
# flash-attn-3 cu128 wheel is built against. Older torch (e.g. 2.7) is missing
# AOT Inductor symbols (aoti_torch_create_device_guard) that FA3 needs.
ARG BASE_IMAGE=pytorch/pytorch:2.10.0-cuda12.8-cudnn9-runtime

FROM ${BASE_IMAGE}

# Install uv from official image
COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /uvx /bin/

# uv configuration. pytorch:2.10.0 dropped the /opt/conda layout — Python is
# now /usr/bin/python3 on a Debian base that's PEP 668 externally-managed, so
# we install into a venv that inherits torch + CUDA libs from the base image.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH
RUN uv venv --system-site-packages /opt/venv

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
RUN --mount=type=cache,id=uv-cache,target=/root/.cache/uv,sharing=locked \
    uv pip install ./sam3

# Install demo requirements (our setup.py extras + additional deps)
COPY setup.py README.md ./
RUN --mount=type=cache,id=uv-cache,target=/root/.cache/uv,sharing=locked \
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
    pycocotools">=2.0.8" \
    scipy">=1.11"
# scipy backs the CPU connected-components fallback in predictor.py. sam3's
# GPU connected-components paths (cc_torch, Triton CC kernel) don't work on
# RTX 5090 / SM120, and sam3 only lists scikit-image under its notebooks/train
# extras, so no labeling backend ships in the runtime image otherwise.

# Note: FlashAttention 3 is NOT installed. FA3 only targets Hopper (H100/H200)
# and data-center Blackwell (B200/B300). Consumer Blackwell (RTX 5090, SM120)
# and Ampere are unsupported. If you're on a Hopper/B200 host, add:
#   RUN uv pip install flash-attn-3 --no-deps --index-url https://download.pytorch.org/whl/cu128
# and flip use_fa3=True in predictor.py for an additional ~1.3-1.7x speedup.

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
