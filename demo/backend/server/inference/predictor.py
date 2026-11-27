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


def _install_cpu_connected_components_fallback() -> None:
    """Force SAM3's connected-components onto the CPU/skimage backend.

    fill_holes_in_mask_scores() (enabled via fill_hole_area/sprinkle_removal_area)
    calls sam3.perflib.connected_components.connected_components(). On CUDA with
    no cc_torch built, that dispatches to a Triton kernel which fails to launch
    on RTX 5090 / consumer Blackwell (SM120) — "Triton Error [CUDA]: invalid
    argument" from _local_prop_kernel — the same SM120 gap that disables FA3.

    sam3_tracker_utils._get_connected_components_with_padding imports the symbol
    locally at call time, so replacing the module attribute is enough. We only
    patch when cc_torch is absent, so if a working GPU backend is ever installed
    this override silently disengages. Masks here are small and this runs only
    during hole-filling, so the GPU<->CPU round trip is cheap; counts use
    np.bincount (the stock CPU impl loops in Python per component).
    """
    import sam3.perflib.connected_components as _cc

    if _cc.HAS_CC_TORCH:
        return  # fast native CUDA backend available; nothing to patch

    # scipy.ndimage.label, not skimage: scikit-image isn't installed in the
    # runtime image (sam3 lists it only under notebooks/train extras), whereas
    # scipy is pulled in explicitly for this fallback (see inference.Dockerfile).
    # generate_binary_structure(2, 2) is 8-connectivity, matching cc_torch and
    # skimage's default so results don't change versus the GPU path.
    from scipy.ndimage import label as _label, generate_binary_structure

    _structure = generate_binary_structure(2, 2)

    def _connected_components_cpu_safe(input_tensor):
        orig_device = input_tensor.device
        out_shape = input_tensor.shape
        x = input_tensor
        if x.dim() == 4 and x.shape[1] == 1:
            x = x.squeeze(1)
        assert x.dim() == 3, "Input tensor must be (B, H, W) or (B, 1, H, W)."

        arr = x.detach().to("cpu", torch.uint8).numpy()
        labels_out = np.empty_like(arr, dtype=np.int32)
        counts_out = np.empty_like(arr, dtype=np.int32)
        for b in range(arr.shape[0]):
            lab, _ = _label(arr[b], structure=_structure)
            lab = lab.astype(np.int32)
            sizes = np.bincount(lab.ravel())
            sizes[0] = 0  # background carries size 0, matching the stock impl
            labels_out[b] = lab
            counts_out[b] = sizes[lab]

        labels_t = torch.from_numpy(labels_out).to(orig_device).view(out_shape)
        counts_t = torch.from_numpy(counts_out).to(orig_device).view(out_shape)
        return labels_t, counts_t

    _cc.connected_components = _connected_components_cpu_safe
    logger.info(
        "patched sam3 connected_components -> CPU/scipy.ndimage (cc_torch absent; "
        "Triton CC kernel unsupported on this GPU)"
    )


_install_cpu_connected_components_fallback()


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
        force_cpu_device = os.environ.get("SAM_DEMO_FORCE_CPU_DEVICE", "0") == "1"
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

        # Performance flags (~2x speedup, per SAM3 docs at
        # sam3/model_builder.py:1265). use_fa3 is disabled: FlashAttention 3
        # only targets Hopper (H100/H200) and data-center Blackwell (B200/B300).
        # Consumer Blackwell (SM120, e.g. RTX 5090) is unsupported — enabling it
        # crashes at the first attention call.
        # compile=True selects torch.compile's "max-autotune" mode
        # (sam3/model_builder.py:970) for ~2x faster steady-state inference.
        # warm_up=False keeps the loading screen fast: instead of paying the
        # autotune cost in a forward pass at __init__ (which stalls startup
        # while Inductor benchmarks every matmul/conv kernel), it's deferred to
        # the first user segmentation request. So the first click hangs once,
        # then subsequent requests are fast. The Inductor/Triton cache volumes
        # in docker-compose.yaml persist that work across restarts, so the
        # stall only happens on the first run (or after a cache invalidation).
        self.predictor = build_sam3_multiplex_video_predictor(
            checkpoint_path=checkpoint_path,
            use_fa3=False,
            use_rope_real=True,
            compile=True,
            warm_up=False,
        )

        # Treat every frame that receives a correction click as a conditioning
        # frame, not just the initial annotation frame. Without this, the
        # re-propagation flow ("move to frame N, add a correction point,
        # re-propagate") stores the new point's output in non_cond_frame_outputs,
        # so far-away frames never attend to it via memory and the correction
        # has only a local effect. Default in Sam3VideoTrackingMultiplexDemo is
        # False; the equivalent of SAM2's
        # `++model.add_all_frames_to_correct_as_cond=true` hydra override.
        self.predictor.model.tracker.model.add_all_frames_to_correct_as_cond = True

        # Re-enable mask post-processing that the multiplex builder disables.
        # SAM masks are predicted low-res then upsampled, so they come out with
        # holes (background specks inside the object) and sprinkles (foreground
        # specks outside it). The multiplex build path sets the cleanup area to
        # 0 (model_builder.py:1180,1192), which makes fill_holes_in_mask_scores()
        # early-return and do nothing — leaving the spotty masks.
        #
        # fill_hole_area is the ONLY effective knob: in this sam3 version
        # fill_holes_in_mask_scores() ignores its sprinkle_removal_area argument
        # and derives both thresholds from fill_hole_area (sam3_tracker_utils.py:
        # 400 fills bg holes <= area; :412 removes fg sprinkles <= min(area,
        # half-mask)). So one value controls both, in video-resolution pixels.
        # Raising it is safe for sprinkle removal (capped at half the mask, so it
        # can't eat the object) but risky for hole-filling — too high merges
        # legitimate gaps, e.g. between leaves. The attr is read at inference
        # time. Exposed via env so it's tunable through docker-compose.yaml with
        # a plain restart (no image rebuild); default 100px.
        self.predictor.model.fill_hole_area = int(
            os.environ.get("SAM_FILL_HOLE_AREA", "100")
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

            # Single-user demo: close all prior sessions before starting a new one.
            # Each session caches per-frame backbone features (~hundreds of MB to
            # several GB) which only release when the session is closed.
            for old_sid in list(self.predictor._all_inference_states.keys()):
                logger.info(f"auto-closing old session: {old_sid}")
                self._clear_propagation_caches(old_sid)
                self.predictor.close_session(old_sid)
                self.session_states.pop(old_sid, None)
            self._empty_cache_and_log("auto-close")

            offload_video_to_cpu = self.device.type in ["mps", "cuda"]

            logger.info("memory before start_session:")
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

            logger.info("memory after start_session:")
            self._log_memory_stats()

            return StartSessionResponse(session_id=session_id)

    def close_session(self, request: CloseSessionRequest) -> CloseSessionResponse:
        self.session_states.pop(request.session_id, None)
        self._clear_propagation_caches(request.session_id)
        result = self.predictor.handle_request({
            "type": "close_session",
            "session_id": request.session_id,
        })
        self._empty_cache_and_log("close_session")
        return CloseSessionResponse(success=result.get("is_success", True))

    def _empty_cache_and_log(self, label: str):
        """Run torch.cuda.empty_cache() and log how much it actually freed.

        If 'reserved' barely drops, PyTorch's caching pool was nearly empty —
        meaning live tensors still hold the memory and Python refs to them
        weren't released. If 'allocated' is high after close_session, there's
        a reference leak somewhere upstream (output dicts still in flight,
        unconsumed propagation generators, etc.).
        """
        if self.device.type != "cuda":
            return
        before_alloc = torch.cuda.memory_allocated()
        before_reserved = torch.cuda.memory_reserved()
        torch.cuda.empty_cache()
        after_alloc = torch.cuda.memory_allocated()
        after_reserved = torch.cuda.memory_reserved()
        mib = 1024 ** 2
        logger.info(
            f"empty_cache@{label}: "
            f"allocated {before_alloc / mib:.0f} -> {after_alloc / mib:.0f} MiB "
            f"(Δ {(before_alloc - after_alloc) / mib:.0f}), "
            f"reserved {before_reserved / mib:.0f} -> {after_reserved / mib:.0f} MiB "
            f"(Δ {(before_reserved - after_reserved) / mib:.0f})"
        )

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

        # binary_masks shape: (num_objs, H, W). pycocotools.encode accepts
        # a Fortran-contiguous (H, W, N) uint8 array and encodes all masks in
        # one C call — faster than calling encode per mask.
        masks_hwn = np.asfortranarray(
            np.asarray(binary_masks, dtype=np.uint8).transpose(1, 2, 0)
        )
        rles = encode_masks(masks_hwn)
        return [
            PropagateDataValue(
                object_id=int(obj_id),
                mask=Mask(size=rle["size"], counts=rle["counts"].decode()),
            )
            for obj_id, rle in zip(obj_ids, rles)
        ]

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
            # Find the tracker inference state for this object
            # (SAM3 internally names these "sam2_inference_states")
            tracker_states = inference_state.get("sam2_inference_states", [])
            if tracker_states:
                tracker_state = tracker_states[0]
                frame_idx, obj_ids, _low_res_masks, video_res_masks = tracker.add_new_mask(
                    inference_state=tracker_state,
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
                logger.info("memory before propagation:")
                self._log_memory_stats()

                # Clear tracker non-conditioning outputs before re-propagation.
                # Without this, the tracker reuses stale masks from the previous
                # propagation instead of recomputing with new/modified points.
                self._clear_tracker_non_cond_outputs(session_id)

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

                    if outputs is None:
                        continue

                    rle_mask_list = self._outputs_to_rle(outputs)
                    yield PropagateDataResponse(
                        frame_index=frame_idx,
                        results=rle_mask_list,
                    )

            except Exception:
                logger.exception("propagation failed")
                self._log_memory_stats()
                raise
            finally:
                # Free GPU memory: the multiplex model caches per-frame backbone
                # features and binary masks during propagation. Without cleanup,
                # 128 frames of cached features can consume >30GB VRAM.
                self._clear_propagation_caches(session_id)
                logger.info("memory after propagation:")
                self._log_memory_stats()
                logger.info(f"propagation ended in session {session_id}")

    def _clear_tracker_non_cond_outputs(self, session_id: str):
        """Clear tracker non-conditioning outputs before re-propagation.

        Forces the tracker to recompute all frames using the latest conditioning
        frames (which include any new/negative points the user added). The SAM3
        multiplex model doesn't do this automatically, so we do it here.
        """
        try:
            session = self.predictor._all_inference_states.get(session_id)
            if session is None:
                return
            inference_state = session["state"]

            # SAM3 internally names tracker states "sam2_inference_states"
            for tracker_state in inference_state.get("sam2_inference_states", []):
                for obj_output in tracker_state.get("output_dict_per_obj", {}).values():
                    obj_output.get("non_cond_frame_outputs", {}).clear()
                tracker_state.get("output_dict", {}).get("non_cond_frame_outputs", {}).clear()
                tracker_state.get("frames_already_tracked", {}).clear()
        except Exception:
            # Don't raise — propagation would still produce results, just stale ones.
            # Surface the traceback so a SAM3 upgrade that renames these keys is visible.
            logger.exception("error clearing tracker non-cond outputs (re-propagation may show stale masks)")

    def _clear_propagation_caches(self, session_id: str):
        """Free GPU memory held by per-frame backbone feature caches after propagation.

        The multiplex model caches backbone features (image tensors + multi-scale
        ViT outputs) for every frame during propagation. On a 128-frame video this
        can exceed 30GB. We clear only these features — the model's tracking state,
        cached_frame_outputs, and action_history are preserved so that refinement
        (negative points, remove object) and re-propagation work correctly.
        """
        try:
            session = self.predictor._all_inference_states.get(session_id)
            if session is None:
                return
            inference_state = session["state"]

            # Clear per-frame backbone feature cache (biggest memory consumer)
            # Preserve non-frame entries (text features keyed by string, tracking_bounds)
            feature_cache = inference_state.get("feature_cache", {})
            cleared = 0
            for k in list(feature_cache):
                if isinstance(k, int):
                    del feature_cache[k]
                    cleared += 1

            logger.info(f"cleared {cleared} frame feature caches for session {session_id}")
            self._empty_cache_and_log(f"clear_caches[{cleared}]")
        except Exception:
            logger.exception("error clearing propagation caches")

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
        logger.info(f"  System RAM: Total={vm.total / 1024**2:.0f}MB, Available={vm.available / 1024**2:.0f}MB ({vm.percent:.1f}% used)")

        process = psutil.Process(os.getpid())
        process_mem = process.memory_info()
        logger.info(f"  Process RSS: {process_mem.rss / 1024**2:.0f}MB")

        if torch.cuda.is_available():
            logger.info(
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
