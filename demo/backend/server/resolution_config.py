# Copyright (c) Meta Platforms, Inc. and affiliates.
# All rights reserved.
# This source code is licensed under the license found in the
# LICENSE file in the root directory of this source tree.

"""
Resolution configuration for SAM3.
SAM3 has a single model with fixed 1008px internal resolution.
Input is auto-resized, output masks are rescaled back to original dimensions.
"""

import os
from typing import Dict, List, Optional

# SAM3 single model configuration
# SAM3 auto-resizes inputs to 1008px internally and rescales outputs back
RESOLUTION_CONFIGS = {
    "sam3": {
        "resolutions": [1008],
        "default_resolution": 1008,
        "max_resolution": 1008,
        "memory_multiplier": 3.5,
        "description": "SAM 3.1 — 848M params, 1008px internal resolution",
    },
}

# Memory requirements per frame (in MB) at 1008px
BASE_MEMORY_REQUIREMENTS = {
    "sam3": 4.0,
}

# Legacy constant kept for reference
GPU_MEMORY_BASELINE = 2000

# Single preset for SAM3
PRESET_CONFIGS = {
    "default": {
        "model_size": "sam3",
        "resolution": 1008,
        "name": "SAM 3.1",
        "description": "High quality segmentation with 848M parameter model",
        "technical_detail": "SAM 3.1 @ 1008px",
    },
}


def get_model_resolutions(model_size: str = "sam3") -> List[int]:
    """Get supported resolutions for the model."""
    return [1008]


def get_default_resolution(model_size: str = "sam3") -> int:
    """Get default resolution."""
    return 1008


def get_max_resolution(model_size: str = "sam3") -> int:
    """Get maximum resolution."""
    return 1008


def get_memory_per_frame_from_dimensions(width: int, height: int) -> float:
    """
    Calculate memory per frame based on actual video dimensions.
    Formula: bytes_per_frame = width * height * 3 * 10

    The 10x multiplier accounts for SAM3 overhead (video decoding, preprocessing,
    embeddings, tracking state).
    """
    bytes_per_frame = width * height * 3 * 10
    return bytes_per_frame / (1024 ** 2)


def get_memory_per_frame(model_size: str = "sam3", resolution: int = 1008) -> float:
    """
    Calculate memory requirements per frame.
    Uses 1008px square as the reference resolution.
    """
    return get_memory_per_frame_from_dimensions(resolution, resolution)


def get_max_frames(model_size: str = "sam3", resolution: int = 1008, available_memory_mb: int = None) -> int:
    """
    Estimate maximum frames that can be processed given available memory.
    Uses 85% of available system memory for video frames.
    """
    if available_memory_mb is None:
        import psutil
        available_memory_mb = psutil.virtual_memory().available / (1024 ** 2)

    memory_per_frame = get_memory_per_frame(model_size, resolution)

    max_allowed_mb = available_memory_mb * 0.85

    if max_allowed_mb <= 0:
        return 10

    max_frames = int(max_allowed_mb / memory_per_frame)
    return max(10, min(max_frames, 1000))


def get_config_path(model_size: str = "sam3", resolution: int = 1008) -> str:
    """SAM3 does not use Hydra configs. Returns None."""
    return None


def get_checkpoint_path(model_size: str = "sam3") -> str:
    """Get checkpoint file path for SAM3."""
    return "sam3.1_multiplex.pt"


def validate_resolution(model_size: str = "sam3", resolution: int = 1008) -> bool:
    """SAM3 has a fixed internal resolution; always valid."""
    return True


def get_model_info(model_size: str = "sam3") -> Dict:
    """Get information about the SAM3 model."""
    config = RESOLUTION_CONFIGS["sam3"]
    return {
        "model_size": "sam3",
        "resolutions": config["resolutions"],
        "default_resolution": config["default_resolution"],
        "max_resolution": config["max_resolution"],
        "description": config["description"],
        "memory_multiplier": config["memory_multiplier"],
        "checkpoint": get_checkpoint_path(),
        "params": "848M",
    }


def get_all_model_info() -> Dict[str, Dict]:
    """Get information about all available models."""
    return {"sam3": get_model_info()}


def get_resolution_from_env() -> Optional[int]:
    """Get resolution from environment variable if set."""
    resolution_str = os.getenv("SAM3_RESOLUTION")
    if resolution_str:
        try:
            return int(resolution_str)
        except ValueError:
            pass
    return None


def get_optimal_resolution(model_size: str = "sam3", available_memory_mb: int = 10000) -> int:
    """SAM3 uses fixed 1008px resolution."""
    return 1008


def get_preset_config(preset_name: str) -> Optional[Dict]:
    """Get configuration for a preset."""
    return PRESET_CONFIGS.get(preset_name, PRESET_CONFIGS["default"])


def get_all_presets() -> Dict[str, Dict]:
    """Get all available preset configurations."""
    return PRESET_CONFIGS


# --- Chunked video processing configuration ---

CHUNK_THRESHOLD = 300
MIN_CHUNK_SIZE = 50
MAX_CHUNK_SIZE = 300
DEFAULT_CHUNK_SIZE = 200


def get_chunk_size(width: int, height: int, model_size: str = "sam3") -> int:
    """
    Calculate chunk size that fits in ~60% of available RAM.
    Returns a frame count per chunk, clamped between MIN_CHUNK_SIZE and MAX_CHUNK_SIZE.
    """
    import psutil

    available_mb = psutil.virtual_memory().available / (1024 ** 2)

    config = RESOLUTION_CONFIGS["sam3"]
    memory_multiplier = config["memory_multiplier"]

    bytes_per_frame = width * height * 3 * memory_multiplier
    mb_per_frame = bytes_per_frame / (1024 ** 2)

    if mb_per_frame <= 0:
        return DEFAULT_CHUNK_SIZE

    target_mb = available_mb * 0.60
    chunk_size = int(target_mb / mb_per_frame)

    return max(MIN_CHUNK_SIZE, min(chunk_size, MAX_CHUNK_SIZE))
