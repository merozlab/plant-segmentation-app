# Copyright (c) Meta Platforms, Inc. and affiliates.
# All rights reserved.
# This source code is licensed under the license found in the
# LICENSE file in the root directory of this source tree.

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

APP_ROOT = os.getenv("APP_ROOT", "/opt/sam2")

API_URL = os.getenv("API_URL", "http://localhost:7263")

def _detect_total_gpu_memory_mb():
    """Return total CUDA GPU memory in MB, or None if no CUDA GPU is available.

    Kept defensive so a missing/broken torch install never prevents the backend
    from booting; in that case we fall back to the conservative default.
    """
    if os.environ.get("SAM2_DEMO_FORCE_CPU_DEVICE", "0") == "1":
        return None
    try:
        import torch

        if torch.cuda.is_available():
            return torch.cuda.get_device_properties(0).total_memory / (1024 ** 2)
    except Exception as e:  # pragma: no cover - defensive
        logger.warning(f"Could not detect GPU memory for startup model selection: {e}")
    return None


# Startup model selection.
#
# If MODEL_SIZE is set explicitly (env var), honor it as an override. Otherwise
# pick a variant that fits the available GPU memory: base_plus loads on an 8GB
# GPU but runs out of memory during temporal propagation across a full sequence,
# so low-memory GPUs default to the lighter small/tiny variants that can finish a
# run. Users can still override this from the model selector in the interface.
_MODEL_SIZE_ENV = os.getenv("MODEL_SIZE")
if _MODEL_SIZE_ENV:
    MODEL_SIZE = _MODEL_SIZE_ENV
    logger.info(f"MODEL_SIZE set explicitly via environment: {MODEL_SIZE}")
else:
    from resolution_config import select_model_size_for_memory

    _total_gpu_mb = _detect_total_gpu_memory_mb()
    MODEL_SIZE = select_model_size_for_memory(_total_gpu_mb)
    if _total_gpu_mb is not None:
        logger.info(
            f"MODEL_SIZE auto-selected as '{MODEL_SIZE}' for {_total_gpu_mb:.0f} MB GPU"
        )
    else:
        logger.info(
            f"MODEL_SIZE auto-selected as '{MODEL_SIZE}' (no CUDA GPU detected)"
        )

# Resolution follows the selected model's default unless explicitly overridden.
if os.getenv("MODEL_RESOLUTION"):
    MODEL_RESOLUTION = int(os.getenv("MODEL_RESOLUTION"))
else:
    from resolution_config import get_default_resolution

    MODEL_RESOLUTION = get_default_resolution(MODEL_SIZE)

# Feature flags
# Set to "true" for local development, "false" for production
IS_LOCAL_DEPLOYMENT = os.getenv("IS_LOCAL_DEPLOYMENT", "true").lower() == "true"

logger.info(f"using model size {MODEL_SIZE}")
logger.info(f"local deployment mode: {IS_LOCAL_DEPLOYMENT}")

FFMPEG_NUM_THREADS = int(os.getenv("FFMPEG_NUM_THREADS", "1"))

# Path for all data used in API
# i guess this is where you would configure s3
DATA_PATH = Path(os.getenv("DATA_PATH", "/data"))

# Max duration an uploaded video can have in seconds. The default is 40
# seconds.
MAX_UPLOAD_VIDEO_DURATION = float(os.environ.get("MAX_UPLOAD_VIDEO_DURATION", "40"))

# If set, it will define which video is returned by the default video query for
# desktop
DEFAULT_VIDEO_PATH = os.getenv("DEFAULT_VIDEO_PATH")

# Prefix for gallery videos
GALLERY_PREFIX = "gallery"

# Path where all gallery videos are stored
GALLERY_PATH = DATA_PATH / GALLERY_PREFIX

# Prefix for uploaded videos
UPLOADS_PREFIX = "uploads"

# Path where all uploaded videos are stored
UPLOADS_PATH = DATA_PATH / UPLOADS_PREFIX

# Prefix for video posters (1st frame of video)
POSTERS_PREFIX = "posters"

# Path where all posters are stored
POSTERS_PATH = DATA_PATH / POSTERS_PREFIX

# Path where local folders are mounted (for folder upload feature)
LOCAL_FOLDERS_PATH = DATA_PATH / "local_folders"

# Make sure any of those paths exist
os.makedirs(DATA_PATH, exist_ok=True)
os.makedirs(GALLERY_PATH, exist_ok=True)
os.makedirs(UPLOADS_PATH, exist_ok=True)
os.makedirs(POSTERS_PATH, exist_ok=True)
os.makedirs(LOCAL_FOLDERS_PATH, exist_ok=True)
