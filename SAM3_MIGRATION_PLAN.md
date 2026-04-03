# Plan: Migrate SAM 2.1 to SAM 3.1

## Context

SAM 3.1 (Segment Anything Model 3.1) is Meta's latest segmentation model with 848M parameters, supporting text/point/box/mask prompts, and ~7x faster multi-object inference. This migration replaces the SAM 2.1 backbone in the plant segmentation app. The user has an RTX 5090 (32GB VRAM) on the primary machine and RTX 3080 (10GB) on a secondary machine. Both should handle SAM3's 848M param model.

## Key Decisions

- **API**: Use SAM3's high-level `handle_request()` / `handle_stream_request()` dispatcher API
- **Python**: Upgrade inference container to Python 3.12+
- **Resolution**: SAM3 auto-resizes inputs to 1008px internally, rescales outputs back. No multi-resolution presets needed, but the mechanism is transparent to the user
- **Checkpoints**: Switch from direct-download URLs to HuggingFace Hub download

---

## Phase 1: Package & Dependency Foundation

### 1.1 Replace `sam2/` with `sam3/`
- Clone `https://github.com/facebookresearch/sam3` into project root as `sam3/`
- Keep `sam2/` temporarily for reference, delete after migration complete

### 1.2 Update `setup.py`
**File**: `/home/jazz/plant-segmentation-app/setup.py`
- Change `NAME = "SAM-2"` → `NAME = "SAM-3"`
- Remove deps: `hydra-core`, `iopath`
- Add deps: `timm>=1.0.17`, `ftfy==6.1.1`, `regex`, `huggingface_hub`, `typing_extensions`
- Change `python_requires` from `>=3.10.0` to `>=3.12.0`
- Update CUDA extension paths from `sam2/csrc/` to `sam3/csrc/` (or remove if SAM3 doesn't have custom CUDA ops)

### 1.3 Update `pyproject.toml`
**File**: `/home/jazz/plant-segmentation-app/pyproject.toml`
- Change `torch>=2.5.1` to `torch>=2.7.0`

---

## Phase 2: Resolution Config Simplification

### 2.1 Simplify `resolution_config.py`
**File**: `/home/jazz/plant-segmentation-app/demo/backend/server/resolution_config.py`

SAM3 has a single model with fixed 1008px internal resolution (auto-resizes input, rescales output masks back). Changes:
- Collapse `RESOLUTION_CONFIGS` to a single entry for SAM3 (1008px)
- Simplify `get_config_path()` → no longer needed (SAM3 has no Hydra configs)
- Simplify `get_checkpoint_path()` → return single SAM3 checkpoint name
- Update memory estimation functions for SAM3's 848M param model
- Keep `get_chunk_size()`, `CHUNK_THRESHOLD`, `get_max_frames()`, `get_memory_per_frame()` but recalibrate values

### 2.2 Simplify `app_conf.py`
**File**: `/home/jazz/plant-segmentation-app/demo/backend/server/app_conf.py`
- `MODEL_SIZE` env var becomes optional/ignored (single model)
- Consider renaming `APP_ROOT` from `/opt/sam2` to `/opt/sam3`

---

## Phase 3: Core Inference Migration (handle_request API)

This is the largest change. The current `predictor.py` calls SAM2 methods directly. We're switching to SAM3's `handle_request()` dispatcher pattern.

### 3.1 Update imports
**File**: `/home/jazz/plant-segmentation-app/demo/backend/server/inference/predictor.py` (line 53)

```python
# OLD
from sam2.build_sam import build_sam2_video_predictor

# NEW
from sam3.model_builder import build_sam3_video_predictor
```

### 3.2 Update model building (lines 132-142)

```python
# OLD
self.predictor = build_sam2_video_predictor(
    model_cfg, checkpoint, device=device,
    hydra_overrides_extra=["++model.add_all_frames_to_correct_as_cond=true"],
)

# NEW
self.predictor = build_sam3_video_predictor(checkpoint=checkpoint)
# SAM3 manages its own device placement
```

### 3.3 Rewrite session management methods

Map current direct SAM2 API calls to SAM3's handle_request pattern:

| Current Method | SAM2 Call | SAM3 handle_request |
|---|---|---|
| `start_session()` | `predictor.init_state(video_path, ...)` | `handle_request({"type": "start_session", "resource_path": video_path})` |
| `add_points()` | `predictor.add_new_points_or_box(state, frame, obj, points, labels)` | `handle_request({"type": "add_prompt", "session_id", "frame_index", "points", "point_labels", "obj_id"})` |
| `add_mask()` | `predictor.add_new_mask(state, frame, obj, mask)` | Need to check if handle_request supports mask prompts, or use tracker directly |
| `propagate()` | `predictor.propagate_in_video(state, start, reverse)` | `handle_stream_request({"type": "propagate_in_video", "session_id", "propagation_direction": "forward"/"backward"})` |
| `clear_points_in_frame()` | `predictor.clear_all_prompts_in_frame(state, frame, obj)` | Need to check - may need to use tracker method directly |
| `remove_object()` | `predictor.remove_object(state, obj)` | `handle_request({"type": "remove_object", "session_id", "obj_id"})` |
| `reset_state()` | `predictor.reset_state(state)` | `handle_request({"type": "reset_session", "session_id"})` |
| `close_session()` | manual cleanup | `handle_request({"type": "close_session", "session_id"})` |

### 3.4 Key changes in session management

SAM3's `handle_request` manages sessions internally (stores inference_state in `self._all_inference_states`). This means:
- **Remove** manual `inference_state` dict tracking in `InferenceAPI.session_states`
- **Store** `session_id` (string) instead of raw inference_state dicts
- The `start_session` response returns a `session_id` that SAM3 manages internally

### 3.5 Handle internal state access (HIGH RISK)

The current code directly accesses `inference_state` dict internals in several places:
- `__clear_non_cond_outputs` (lines 1062-1079): accesses `output_dict_per_obj`, `frames_tracked_per_obj`
- `_extract_boundary_masks` (lines 841-864): accesses `output_dict_per_obj`, `obj_idx_to_id`
- `__clear_session_state` (lines 1172-1230): accesses many internal keys

With the handle_request API, we may not have direct access to these internals. Options:
1. Access `self.predictor._all_inference_states[session_id]` to reach the internal state (fragile but works)
2. Rewrite these methods to work through the public API only
3. Use a hybrid approach: handle_request for standard operations, direct tracker access for internal state inspection

**Recommendation**: Hybrid approach. Use handle_request for add_prompt/propagate/remove/reset, but access the underlying tracker's inference_state for chunked processing internals.

### 3.6 Update chunked video processing

The `ChunkedSessionState` and chunked processing logic (for videos >300 frames) need updates:
- Chunk init: use `handle_request({"type": "start_session"})` per chunk
- Point replay: use `handle_request({"type": "add_prompt"})` for each stored input
- Boundary mask seeding: may need direct tracker access for `add_new_mask`
- Chunk propagation: use `handle_stream_request({"type": "propagate_in_video"})`

### 3.7 Remove `sam2_image_predictor_dynamic.py`
**File**: `/home/jazz/plant-segmentation-app/demo/backend/server/inference/sam2_image_predictor_dynamic.py`

Not imported by predictor.py or inference_app.py. Safe to delete. If image prediction is needed later, use SAM3's `Sam3Processor` + `build_sam3_image_model()`.

---

## Phase 4: Docker & Infrastructure

### 4.1 Update `inference.Dockerfile`
**File**: `/home/jazz/plant-segmentation-app/inference.Dockerfile`

Changes:
- Base image: Use `pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime` (keep, but verify it has Python 3.12+; if not, find appropriate tag or use multi-stage build with Python 3.12)
- Replace `COPY sam2 ./sam2` with `COPY sam3 ./sam3`
- Replace `pip install -e .` SAM2 with SAM3 installation
- Remove direct `ADD` checkpoint download lines (4 URLs)
- Add HuggingFace checkpoint download:
  ```dockerfile
  ARG HF_TOKEN=""
  RUN huggingface-cli download facebook/sam3.1 \
      --local-dir ${APP_ROOT}/checkpoints \
      --token ${HF_TOKEN}
  ```
- Add new pip deps: `timm ftfy regex`
- Update `APP_ROOT` from `/opt/sam2` to `/opt/sam3`

### 4.2 Update `backend.Dockerfile`
**File**: `/home/jazz/plant-segmentation-app/backend.Dockerfile`

Same changes as inference.Dockerfile. Consider consolidating with inference.Dockerfile if they serve the same purpose.

### 4.3 Update `docker-compose.yaml`
**File**: `/home/jazz/plant-segmentation-app/docker-compose.yaml`
- Remove `MODEL_SIZE=base_plus` env var (or keep as no-op)
- Update image names from `sam2/*` to `sam3/*`
- Update `APP_ROOT` references
- Add `HF_TOKEN` build arg if needed

### 4.4 `video.Dockerfile` - NO CHANGES
Stays at Python 3.10, no PyTorch, no SAM dependency.

---

## Phase 5: API Endpoint Updates

### 5.1 Update `inference_app.py`
**File**: `/home/jazz/plant-segmentation-app/demo/backend/server/inference_app.py`

- `/set_model_size` endpoint: Make no-op or remove (single model)
- `/set_preset` endpoint: Make no-op or remove
- `/presets` endpoint: Return single preset entry for SAM3
- `/gpu_info` endpoint: Update estimates for SAM3's 848M param model
- `/model_info` endpoint: Return SAM3 model info (848M params, 1008px)

---

## Phase 6: Frontend Updates (minimal)

### 6.1 Simplify preset selector
**File**: `demo/frontend/src/common/components/settings/ModelPresetSelector.tsx` (or equivalent)
- Show single "SAM 3.1" entry or hide the selector entirely

### 6.2 Cosmetic updates (low priority)
- Update GitHub URL references from `sam2` to `sam3`
- Consider renaming `SAM2Model` references (can defer)

---

## Phase 7: Centerline & Post-Processing - NO CHANGES

Centerline algorithms (`skeletonize_plus.py`, `interekt_centerline.py`, etc.) and `video_app.py` work on exported BMP masks downstream of segmentation. No SAM dependency.

---

## Hardware Assessment

| Machine | GPU | VRAM | SAM3 Feasibility |
|---|---|---|---|
| Primary | RTX 5090 | 32GB | Excellent - plenty of headroom for 848M params |
| Secondary | RTX 3080 | 10GB | Should work but may need `offload_state_to_cpu` for long videos |

Both GPUs support CUDA 12.6+. The RTX 5090 (Blackwell) is well beyond SAM3's requirements.

---

## Implementation Order

1. Phase 1 (package/deps) - foundation, must come first
2. Phase 2 (resolution config) - predictor.py imports from here
3. Phase 3 (core inference) - the main work, largest change
4. Phase 4 (Docker) - can partially parallel with Phase 3
5. Phase 5 (API endpoints) - depends on Phase 3
6. Phase 6 (frontend) - last, depends on Phase 5

---

## Risks

| Risk | Severity | Mitigation |
|---|---|---|
| SAM3 handle_request doesn't support mask prompts (add_mask) | HIGH | Fall back to direct tracker method for mask operations |
| Internal inference_state dict structure changed | HIGH | Read SAM3 source, build adapter if needed |
| `add_all_frames_to_correct_as_cond` behavior missing in SAM3 | MEDIUM | Check SAM3 TrackerPredictor constructor args |
| HuggingFace checkpoint access requires approval/auth | MEDIUM | Apply for access, pass HF_TOKEN in Docker build |
| SAM3's 848M model too large for RTX 3080 (10GB) with long videos | MEDIUM | Enable CPU offloading for secondary machine |
| PyTorch Docker image doesn't have Python 3.12 | LOW | Use newer tag or multi-stage build |

---

## Verification Plan

1. **Build test**: `pip install -e .` succeeds with SAM3 in Python 3.12 venv
2. **Model load test**: `build_sam3_video_predictor()` loads checkpoint successfully
3. **Session test**: `handle_request(start_session)` → `handle_request(add_prompt with points)` → `handle_stream_request(propagate)` works end-to-end
4. **Mask quality**: Compare SAM3 output masks visually against SAM2 on same plant video
5. **Chunked video test**: Video >300 frames processes correctly with boundary mask passing
6. **Docker build**: `docker build -f inference.Dockerfile .` completes, container starts and loads model
7. **Frontend E2E**: Click points on video frame, propagate, verify masks render correctly
8. **Memory**: Monitor GPU memory during propagation on both RTX 5090 and RTX 3080
