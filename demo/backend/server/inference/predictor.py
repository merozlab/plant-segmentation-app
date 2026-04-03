# Copyright (c) Meta Platforms, Inc. and affiliates.
# All rights reserved.
# This source code is licensed under the license found in the
# LICENSE file in the root directory of this source tree.

import contextlib
import json
import logging
import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Any, Dict, Generator, List, Optional

import numpy as np
import torch
from app_conf import APP_ROOT, MODEL_SIZE, UPLOADS_PATH
from resolution_config import (
    get_checkpoint_path,
    get_model_info,
    get_max_frames,
    get_memory_per_frame,
    CHUNK_THRESHOLD,
    get_chunk_size,
    RESOLUTION_CONFIGS,
)
from inference.data_types import (
    AddMaskRequest,
    AddPointsRequest,
    CancelPorpagateResponse,
    CancelPropagateInVideoRequest,
    ClearPointsInFrameRequest,
    ClearPointsInVideoRequest,
    ClearPointsInVideoResponse,
    CloseSessionRequest,
    CloseSessionResponse,
    Mask,
    PropagateDataResponse,
    PropagateDataValue,
    PropagateInVideoRequest,
    RemoveObjectRequest,
    RemoveObjectResponse,
    StartSessionRequest,
    StartSessionResponse,
)
from pycocotools.mask import decode as decode_masks, encode as encode_masks
from sam3.model_builder import build_sam3_multiplex_video_predictor


logger = logging.getLogger(__name__)


class InferenceAPI:

    def __init__(self) -> None:
        super(InferenceAPI, self).__init__()

        self.session_states: Dict[str, Any] = {}
        self.score_thresh = 0

        # SAM3 has fixed 1008px internal resolution
        self.model_size = "sam3"
        self.resolution = 1008
        self.model_info = get_model_info()

        # Select device
        force_cpu_device = os.environ.get("SAM2_DEMO_FORCE_CPU_DEVICE", "0") == "1"
        if force_cpu_device:
            logger.info("forcing CPU device for SAM3 demo")
        if torch.cuda.is_available() and not force_cpu_device:
            device = torch.device("cuda")
        elif torch.backends.mps.is_available() and not force_cpu_device:
            device = torch.device("mps")
        else:
            device = torch.device("cpu")
        logger.info(f"using device: {device}")

        self.device = device

        # Build SAM3.1 multiplex predictor
        # Uses handle_request / handle_stream_request API
        checkpoint = Path(APP_ROOT) / "checkpoints" / get_checkpoint_path()
        checkpoint_path = str(checkpoint) if checkpoint.exists() else None

        logger.info(f"Initializing SAM 3.1 multiplex (848M params, 1008px)")
        logger.info(f"Checkpoint: {checkpoint_path or 'auto-download from HuggingFace'}")

        self.predictor = build_sam3_multiplex_video_predictor(
            checkpoint_path=checkpoint_path,
            use_fa3=False,
            use_rope_real=False,
            compile=False,
        )
        self.inference_lock = Lock()

    def reload_model(self, model_size: str = None, resolution: int = None):
        """SAM3 has a single model — this is a no-op for backward compatibility."""
        logger.info("SAM3 has a single model; reload_model is a no-op")
        return True

    def autocast_context(self):
        # The multiplex predictor enters bf16 autocast in __init__, but that's
        # thread-local and doesn't persist into gunicorn gthread workers.
        # We re-enter it on every request to be safe.
        if self.device.type == "cuda":
            return torch.autocast("cuda", dtype=torch.bfloat16)
        else:
            return contextlib.nullcontext()

    def start_session(self, request: StartSessionRequest) -> StartSessionResponse:
        with self.autocast_context(), self.inference_lock:
            session_id = str(uuid.uuid4())

            # Clean up old sessions if we have more than 2 active
            if len(self.predictor._all_inference_states) > 2:
                logger.warning(f"[MEMORY DEBUG] Cleaning up old sessions")
                sessions_to_close = sorted(self.predictor._all_inference_states.keys())[:-2]
                for old_sid in sessions_to_close:
                    logger.warning(f"[MEMORY DEBUG] Auto-closing old session: {old_sid}")
                    self.predictor.close_session(old_sid)

            offload_video_to_cpu = self.device.type in ["mps", "cuda"]

            logger.warning(f"[MEMORY DEBUG] Before start_session:")
            self._log_memory_stats()

            result = self.predictor.handle_request({
                "type": "start_session",
                "resource_path": request.path,
                "session_id": session_id,
                "offload_video_to_cpu": offload_video_to_cpu,
            })

            session_id = result["session_id"]

            # Store local metadata for cancel support
            self.session_states[session_id] = {"canceled": False}

            logger.warning(f"[MEMORY DEBUG] After start_session:")
            self._log_memory_stats()

            return StartSessionResponse(session_id=session_id)

    def close_session(self, request: CloseSessionRequest) -> CloseSessionResponse:
        self.session_states.pop(request.session_id, None)
        result = self.predictor.handle_request({
            "type": "close_session",
            "session_id": request.session_id,
        })
        if self.device.type == "cuda":
            torch.cuda.empty_cache()
        return CloseSessionResponse(success=result.get("is_success", True))

    def _save_frame_json(self, session_id: str, response: PropagateDataResponse):
        """Save a frame response as JSON for the maskify endpoint."""
        try:
            output_dir = UPLOADS_PATH / session_id
            output_dir.mkdir(parents=True, exist_ok=True)
            frame_filename = output_dir / f"frame_{response.frame_index:05d}.json"
            frame_data = {
                "frame_index": response.frame_index,
                "results": [
                    {
                        "object_id": r.object_id,
                        "mask": {"size": r.mask.size, "counts": r.mask.counts},
                    }
                    for r in response.results
                ],
            }
            with open(frame_filename, "w") as f:
                json.dump(frame_data, f, indent=2)
        except Exception as e:
            logger.error(f"Error saving frame JSON: {e}")

    def _outputs_to_rle(self, outputs) -> List[PropagateDataValue]:
        """Convert SAM3 outputs dict (with out_obj_ids + out_binary_masks) to RLE mask list."""
        if not isinstance(outputs, dict):
            logger.warning(f"_outputs_to_rle: unexpected type {type(outputs)}")
            return []
        obj_ids = outputs.get("out_obj_ids", np.array([]))
        binary_masks = outputs.get("out_binary_masks", np.array([]))

        if len(obj_ids) == 0 or len(binary_masks) == 0:
            return []

        # binary_masks shape: (num_objs, H, W)
        results = []
        for obj_id, mask in zip(obj_ids, binary_masks):
            mask_uint8 = np.array(mask, dtype=np.uint8, order="F")
            rle = encode_masks(mask_uint8)
            rle["counts"] = rle["counts"].decode()
            results.append(PropagateDataValue(
                object_id=int(obj_id),
                mask=Mask(size=rle["size"], counts=rle["counts"]),
            ))
        return results

    def add_points(
        self, request: AddPointsRequest, test: str = ""
    ) -> PropagateDataResponse:
        with self.autocast_context(), self.inference_lock:
            result = self.predictor.handle_request({
                "type": "add_prompt",
                "session_id": request.session_id,
                "frame_index": request.frame_index,
                "points": request.points,
                "point_labels": request.labels,
                "clear_old_points": request.clear_old_points,
                "obj_id": request.object_id,
            })

            frame_idx = result["frame_index"]
            outputs = result["outputs"]

            if outputs is None:
                rle_mask_list = []
            else:
                rle_mask_list = self._outputs_to_rle(outputs)

            response = PropagateDataResponse(
                frame_index=frame_idx,
                results=rle_mask_list,
            )
            self._save_frame_json(request.session_id, response)
            return response

    def add_mask(self, request: AddMaskRequest) -> PropagateDataResponse:
        """Add a mask on a specific video frame.

        SAM3.1 multiplex add_prompt doesn't support direct mask input,
        so we decode the RLE mask and pass it as a dense mask via the tracker.
        """
        with self.autocast_context(), self.inference_lock:
            session_id = request.session_id
            frame_idx = request.frame_index
            obj_id = request.object_id
            rle_mask = {
                "counts": request.mask.counts,
                "size": request.mask.size,
            }

            # Get the internal inference state to access tracker directly
            session = self.predictor._get_session(session_id)
            inference_state = session["state"]

            mask = decode_masks(rle_mask)

            logger.info(
                f"add mask on frame {frame_idx} in session {session_id}: {obj_id=}, {mask.shape=}"
            )

            # Use the underlying tracker for mask operations
            tracker = self.predictor.model.tracker
            # Find the sam2 inference state for this object
            sam2_states = inference_state.get("sam2_inference_states", [])
            if sam2_states:
                # Use first available state
                sam2_state = sam2_states[0]
                frame_idx, obj_ids, _low_res_masks, video_res_masks = tracker.add_new_mask(
                    inference_state=sam2_state,
                    frame_idx=frame_idx,
                    obj_id=obj_id,
                    mask=torch.tensor(mask > 0),
                )
                masks_binary = (video_res_masks > self.score_thresh)[:, 0].cpu().numpy()
                rle_mask_list = []
                for oid, m in zip(obj_ids, masks_binary):
                    mask_rle = encode_masks(np.array(m, dtype=np.uint8, order="F"))
                    mask_rle["counts"] = mask_rle["counts"].decode()
                    rle_mask_list.append(PropagateDataValue(
                        object_id=oid,
                        mask=Mask(size=mask_rle["size"], counts=mask_rle["counts"]),
                    ))
            else:
                # Fallback: return the mask as-is
                masks_binary = np.array(mask > 0, dtype=np.uint8)
                rle_result = encode_masks(np.asfortranarray(masks_binary))
                rle_result["counts"] = rle_result["counts"].decode()
                rle_mask_list = [PropagateDataValue(
                    object_id=obj_id,
                    mask=Mask(size=rle_result["size"], counts=rle_result["counts"]),
                )]

            return PropagateDataResponse(
                frame_index=frame_idx,
                results=rle_mask_list,
            )

    def clear_points_in_frame(
        self, request: ClearPointsInFrameRequest
    ) -> PropagateDataResponse:
        """Remove all input points in a specific frame."""
        with self.autocast_context(), self.inference_lock:
            # Add an empty point set to clear — SAM3 add_prompt with clear_old_points=True
            # and zero points effectively clears the frame
            result = self.predictor.handle_request({
                "type": "add_prompt",
                "session_id": request.session_id,
                "frame_index": request.frame_index,
                "points": torch.zeros((0, 2), dtype=torch.float32),
                "point_labels": torch.zeros((0,), dtype=torch.int32),
                "clear_old_points": True,
                "obj_id": request.object_id,
            })

            frame_idx = result["frame_index"]
            outputs = result["outputs"]

            if outputs is None:
                rle_mask_list = []
            else:
                rle_mask_list = self._outputs_to_rle(outputs)

            return PropagateDataResponse(
                frame_index=frame_idx,
                results=rle_mask_list,
            )

    def clear_points_in_video(
        self, request: ClearPointsInVideoRequest
    ) -> ClearPointsInVideoResponse:
        """Remove all input points in all frames throughout the video."""
        with self.autocast_context(), self.inference_lock:
            result = self.predictor.handle_request({
                "type": "reset_session",
                "session_id": request.session_id,
            })
            return ClearPointsInVideoResponse(success=result.get("is_success", True))

    def remove_object(self, request: RemoveObjectRequest) -> RemoveObjectResponse:
        """Remove an object id from the tracking state."""
        with self.autocast_context(), self.inference_lock:
            result = self.predictor.handle_request({
                "type": "remove_object",
                "session_id": request.session_id,
                "frame_index": 0,
                "obj_id": request.object_id,
            })

            frame_idx = result.get("frame_index", 0)
            outputs = result.get("outputs")

            if outputs is None:
                return RemoveObjectResponse(results=[])

            rle_mask_list = self._outputs_to_rle(outputs)
            return RemoveObjectResponse(results=[
                PropagateDataResponse(
                    frame_index=frame_idx,
                    results=rle_mask_list,
                )
            ])

    def propagate_in_video(
        self, request: PropagateInVideoRequest
    ) -> Generator[PropagateDataResponse, None, None]:
        """Propagate existing input points in all frames to track the object across video."""
        session_id = request.session_id
        start_frame_idx = request.start_frame_index

        with self.autocast_context(), self.inference_lock:
            try:
                local_state = self.session_states.get(session_id, {})
                local_state["canceled"] = False

                logger.info(
                    f"propagate in video in session {session_id}: "
                    f"start_frame_idx={start_frame_idx}"
                )
                logger.warning(f"[MEMORY DEBUG] Before propagation:")
                self._log_memory_stats()

                frame_count = 0
                for result in self.predictor.handle_stream_request({
                    "type": "propagate_in_video",
                    "session_id": session_id,
                    "propagation_direction": "both",
                    "start_frame_index": start_frame_idx,
                }):
                    if local_state.get("canceled", False):
                        self.predictor.handle_request({
                            "type": "cancel_propagation",
                            "session_id": session_id,
                        })
                        return None

                    frame_idx = result["frame_index"]
                    outputs = result["outputs"]

                    # Debug: log first few frames to diagnose empty results
                    if frame_count < 3:
                        if outputs is None:
                            logger.warning(f"[PROPAGATE DEBUG] frame {frame_idx}: outputs is None")
                        elif isinstance(outputs, dict):
                            keys = list(outputs.keys())
                            obj_ids = outputs.get("out_obj_ids")
                            masks = outputs.get("out_binary_masks")
                            logger.warning(
                                f"[PROPAGATE DEBUG] frame {frame_idx}: keys={keys}, "
                                f"obj_ids={obj_ids if obj_ids is not None else 'MISSING'} "
                                f"(type={type(obj_ids).__name__ if obj_ids is not None else 'N/A'}, "
                                f"len={len(obj_ids) if obj_ids is not None else 0}), "
                                f"masks shape={masks.shape if hasattr(masks, 'shape') else 'NO SHAPE'} "
                                f"(type={type(masks).__name__ if masks is not None else 'N/A'})"
                            )
                        else:
                            logger.warning(f"[PROPAGATE DEBUG] frame {frame_idx}: outputs type={type(outputs)}")
                    frame_count += 1

                    if outputs is None:
                        continue

                    rle_mask_list = self._outputs_to_rle(outputs)
                    yield PropagateDataResponse(
                        frame_index=frame_idx,
                        results=rle_mask_list,
                    )

            except Exception as e:
                logger.error(f"[MEMORY DEBUG] Exception during propagation: {type(e).__name__}: {e}")
                self._log_memory_stats()
                raise
            finally:
                logger.warning(f"[MEMORY DEBUG] After propagation:")
                self._log_memory_stats()
                logger.info(f"propagation ended in session {session_id}")

    def cancel_propagate_in_video(
        self, request: CancelPropagateInVideoRequest
    ) -> CancelPorpagateResponse:
        local_state = self.session_states.get(request.session_id, {})
        local_state["canceled"] = True
        return CancelPorpagateResponse(success=True)

    def _log_memory_stats(self):
        """Log detailed memory statistics for debugging."""
        import psutil

        vm = psutil.virtual_memory()
        logger.warning(f"  System RAM: Total={vm.total / 1024**2:.0f}MB, Available={vm.available / 1024**2:.0f}MB ({vm.percent:.1f}% used)")

        process = psutil.Process(os.getpid())
        process_mem = process.memory_info()
        logger.warning(f"  Process RSS: {process_mem.rss / 1024**2:.0f}MB")

        if torch.cuda.is_available():
            logger.warning(
                f"  GPU: Allocated={torch.cuda.memory_allocated() / 1024**2:.0f}MB, "
                f"Reserved={torch.cuda.memory_reserved() / 1024**2:.0f}MB, "
                f"Free={( torch.cuda.get_device_properties(0).total_memory - torch.cuda.memory_reserved()) / 1024**2:.0f}MB"
            )

    def get_model_info(self) -> Dict[str, Any]:
        """Get comprehensive model information including resolution and resource usage."""
        gpu_memory_info = {}
        if torch.cuda.is_available():
            gpu_memory_info = {
                "gpu_memory_used_mb": torch.cuda.memory_allocated() // 1024**2,
                "gpu_memory_reserved_mb": torch.cuda.memory_reserved() // 1024**2,
                "gpu_memory_total_mb": torch.cuda.get_device_properties(0).total_memory // 1024**2,
            }

        available_memory = gpu_memory_info.get("gpu_memory_total_mb", 10000)
        estimated_max_frames = get_max_frames(self.model_size, self.resolution, available_memory)
        memory_per_frame = get_memory_per_frame(self.model_size, self.resolution)

        return {
            "model_size": self.model_size,
            "resolution": self.resolution,
            "model_info": self.model_info,
            "estimated_max_frames": estimated_max_frames,
            "memory_per_frame_mb": memory_per_frame,
            "device": str(self.device),
            "active_sessions": len(self.predictor._all_inference_states),
            **gpu_memory_info
        }

    def get_resource_usage(self) -> Dict[str, Any]:
        """Get current resource usage statistics."""
        return {
            "active_sessions": len(self.predictor._all_inference_states),
            "model_size": self.model_size,
            "resolution": self.resolution,
            "memory_per_frame_mb": get_memory_per_frame(self.model_size, self.resolution),
            "device": str(self.device),
        }
