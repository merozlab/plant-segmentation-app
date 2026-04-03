# filepath: /home/jazz/alex/plant-segmentation-app/demo/backend/server/inference_app.py
# Copyright (c) Meta Platforms, Inc. and affiliates.
# All rights reserved.
# This source code is licensed under the license found in the
# LICENSE file in the root directory of this source tree.

import logging
from typing import Any, Generator
import requests
import os
import json

import app_conf
from app_conf import (
    API_URL,
    GALLERY_PATH,
    GALLERY_PREFIX,
    POSTERS_PATH,
    POSTERS_PREFIX,
    UPLOADS_PATH,
    UPLOADS_PREFIX,
)
from resolution_config import get_default_resolution
from data.loader import preload_data
from data.schema import schema
from data.store import set_videos
from flask import Flask, make_response, Request, request, Response, send_from_directory
from flask_cors import CORS
from inference.data_types import PropagateDataResponse, PropagateInVideoRequest
from inference.multipart import MultipartResponseBuilder
from inference.predictor import InferenceAPI
from strawberry.flask.views import GraphQLView

logger = logging.getLogger(__name__)

VIDEO_API_URL = os.getenv("VIDEO_API_URL", "http://localhost:7264")

app = Flask(__name__)
cors = CORS(app, supports_credentials=True)

videos = preload_data()
set_videos(videos)

inference_api = InferenceAPI()


@app.route("/healthy")
def healthy() -> Response:
    return make_response("OK", 200)


@app.route("/model_info")
def model_info() -> Response:
    """Get comprehensive model information including resolution and resource usage."""
    try:
        info = inference_api.get_model_info()
        return make_response(json.dumps(info), 200, {"Content-Type": "application/json"})
    except Exception as e:
        logger.error(f"Error getting model info: {e}")
        return make_response(json.dumps({"error": str(e)}), 500, {"Content-Type": "application/json"})


@app.route("/resource_usage")
def resource_usage() -> Response:
    """Get current resource usage statistics."""
    try:
        usage = inference_api.get_resource_usage()
        return make_response(json.dumps(usage), 200, {"Content-Type": "application/json"})
    except Exception as e:
        logger.error(f"Error getting resource usage: {e}")
        return make_response(json.dumps({"error": str(e)}), 500, {"Content-Type": "application/json"})


@app.route(f"/{GALLERY_PREFIX}/<path:path>", methods=["GET"])
def send_gallery_video(path: str) -> Response:
    try:
        return send_from_directory(
            GALLERY_PATH,
            path,
        )
    except:
        raise ValueError("resource not found")


@app.route(f"/{POSTERS_PREFIX}/<path:path>", methods=["GET"])
def send_poster_image(path: str) -> Response:
    try:
        return send_from_directory(
            POSTERS_PATH,
            path,
        )
    except:
        raise ValueError("resource not found")


@app.route(f"/{UPLOADS_PREFIX}/<path:path>", methods=["GET"])
def send_uploaded_video(path: str):
    try:
        return send_from_directory(
            UPLOADS_PATH,
            path,
        )
    except:
        raise ValueError("resource not found")


@app.route("/propagate_in_video", methods=["POST"])
def propagate_in_video() -> Response:
    data = request.json
    args = {
        "session_id": data["session_id"],
        "start_frame_index": data.get("start_frame_index", 0),
    }
    boundary = "frame"
    frame = gen_track_with_mask_stream(boundary, **args)
    return Response(frame, mimetype="multipart/x-savi-stream; boundary=" + boundary)


@app.route("/gpu_info", methods=["GET"])
def gpu_info() -> Response:
    """Return GPU memory information and estimated frame capacity for SAM3."""
    try:
        import torch
        from resolution_config import get_model_info

        sam3_info = get_model_info()

        if not torch.cuda.is_available():
            return make_response(
                {
                    "gpu_available": False,
                    "total_memory": 0,
                    "model_estimates": {
                        "sam3": {
                            "max_frames": 500,
                            "memory_per_frame": "~4MB",
                            "resolutions": sam3_info["resolutions"],
                            "default_resolution": sam3_info["default_resolution"],
                            "description": sam3_info["description"],
                        }
                    },
                    "current_resolution": 1008,
                },
                200,
            )

        # Get GPU memory info
        total_memory = torch.cuda.get_device_properties(0).total_memory
        allocated_memory = torch.cuda.memory_allocated(0)
        reserved_memory = torch.cuda.memory_reserved(0)
        available_memory = total_memory - reserved_memory

        # Memory per frame estimate for SAM3 (848M params)
        mem_per_frame = 4 * 1024**2  # ~4MB per frame

        base_memory_overhead = 3 * 1024**3  # 3GB base model overhead for SAM3's 848M params
        usable_memory = max(0, available_memory - base_memory_overhead - (512 * 1024**2))
        estimated_frames = max(0, int(usable_memory / mem_per_frame))

        model_estimates = {
            "sam3": {
                "max_frames": estimated_frames,
                "memory_per_frame": "~4.0MB",
                "resolutions": sam3_info["resolutions"],
                "default_resolution": sam3_info["default_resolution"],
                "description": sam3_info["description"],
            }
        }

        return make_response(
            {
                "gpu_available": True,
                "total_memory": total_memory,
                "allocated_memory": allocated_memory,
                "reserved_memory": reserved_memory,
                "available_memory": available_memory,
                "model_estimates": model_estimates,
                "current_resolution": 1008,
            },
            200,
        )

    except Exception as e:
        from resolution_config import get_model_info
        sam3_info = get_model_info()

        return make_response(
            {
                "error": str(e),
                "gpu_available": False,
                "model_estimates": {
                    "sam3": {
                        "max_frames": 500,
                        "memory_per_frame": "~4MB",
                        "resolutions": sam3_info["resolutions"],
                        "default_resolution": sam3_info["default_resolution"],
                        "description": sam3_info["description"],
                    }
                },
                "current_resolution": 1008,
            },
            200,
        )


@app.route("/set_model_size", methods=["POST"])
def set_model_size() -> Response:
    """SAM3 has a single model — this endpoint is kept for backward compatibility."""
    return make_response(
        {
            "status": "success",
            "model_size": "sam3",
            "message": "SAM3 uses a single model. No change needed.",
        },
        200,
    )


@app.route("/presets", methods=["GET"])
def get_presets() -> Response:
    """Get all available preset configurations with memory estimates."""
    try:
        from resolution_config import get_all_presets, get_memory_per_frame, get_max_frames
        import psutil

        presets = get_all_presets()

        # Get available system memory
        available_memory_mb = psutil.virtual_memory().available / (1024 ** 2)

        for preset_name, config in presets.items():
            model_size = config["model_size"]
            resolution = config["resolution"]

            memory_per_frame = get_memory_per_frame(model_size, resolution)
            max_frames = get_max_frames(model_size, resolution, int(available_memory_mb))

            config["memory_per_frame_mb"] = round(memory_per_frame, 2)
            config["estimated_max_frames"] = max_frames

        return make_response(json.dumps(presets), 200, {"Content-Type": "application/json"})

    except Exception as e:
        logger.error(f"Error getting presets: {e}")
        return make_response(json.dumps({"error": str(e)}), 500, {"Content-Type": "application/json"})


@app.route("/set_preset", methods=["POST"])
def set_preset() -> Response:
    """SAM3 has a single preset — kept for backward compatibility."""
    return make_response(json.dumps({
        "status": "success",
        "preset": "default",
        "model_size": "sam3",
        "resolution": 1008,
        "message": "SAM3 uses a single model configuration.",
    }), 200, {"Content-Type": "application/json"})


def gen_track_with_mask_stream(
    boundary: str,
    session_id: str,
    start_frame_index: int,
) -> Generator[bytes, None, None]:
    with inference_api.autocast_context():
        request = PropagateInVideoRequest(
            type="propagate_in_video",
            session_id=session_id,
            start_frame_index=start_frame_index,
        )
        output_dir = UPLOADS_PATH / session_id
        output_dir.mkdir(parents=True, exist_ok=True)
        for chunk in inference_api.propagate_in_video(request=request):
            if True:
                try:
                    # Get frame data as JSON
                    frame_data = json.loads(chunk.to_json())

                    # Determine frame number (assuming it's in the frame data or use an index)
                    frame_idx = frame_data.get("frame_index", -1)

                    # Save to file - either as JSON or process into image if needed
                    frame_filename = output_dir / f"frame_{frame_idx:05d}.json"
                    with open(frame_filename, "w") as f:
                        json.dump(frame_data, f, indent=2)

                    logger.debug(f"Saved frame {frame_idx} to {frame_filename}")
                except Exception as e:
                    logger.error(f"Error saving frame: {str(e)}")

            yield MultipartResponseBuilder.build(
                boundary=boundary,
                headers={
                    "Content-Type": "application/json; charset=utf-8",
                    "Frame-Current": "-1",
                    # Total frames minus the reference frame
                    "Frame-Total": "-1",
                    "Mask-Type": "RLE[]",
                },
                body=chunk.to_json().encode("UTF-8"),
            ).get_message()


class MyGraphQLView(GraphQLView):
    def get_context(self, request: Request, response: Response) -> Any:
        return {"inference_api": inference_api}


# Add GraphQL route to Flask app.
app.add_url_rule(
    "/graphql",
    view_func=MyGraphQLView.as_view(
        "graphql_view",
        schema=schema,
        allow_queries_via_get=False,
        multipart_uploads_enabled=True,
    ),
)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
