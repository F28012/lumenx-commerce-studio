"""Local ComfyUI execution helpers for Playground (independent of Commerce).

Reuses the neutral Core adapter (``src.models.comfyui_provider``) and shared
stateless workflow builders (``src.models.comfyui_workflows``).
"""

from __future__ import annotations

import os
import re
import secrets
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Tuple

from .models import PlaygroundGeneration, PlaygroundMode
from ...models.comfyui_provider import (
    ComfyUIProvider,
    ComfyUIProviderError,
    DEFAULT_COMFYUI_BASE_URL,
)
from ...models.comfyui_workflows import (
    I2I_STRENGTH_PRESETS,
    apply_i2i_strength_override,
    detect_local_comfyui_presets,
    image_dimensions_for_comfy,
    wan_dimensions_for_aspect,
    wan_frame_count,
)
from ...utils.generation_intent import IntentValidationError
from ...utils.media_refs import resolve_local_media_path

LOCAL_ZIMAGE_T2I_MODEL_ID = "comfyui/z-image-turbo-t2i"
LOCAL_ZIMAGE_I2I_MODEL_ID = "comfyui/z-image-turbo-i2i"
LOCAL_QWEN_IMAGE_EDIT_MODEL_ID = "comfyui/qwen-image-edit-2511"
LOCAL_WAN22_I2V_MODEL_ID = "comfyui/wan2.2-i2v-4step"
LOCAL_WAN22_T2V_MODEL_ID = "comfyui/wan2.2-t2v-4step"

LOCAL_COMFYUI_MODEL_IDS = frozenset({
    LOCAL_ZIMAGE_T2I_MODEL_ID,
    LOCAL_ZIMAGE_I2I_MODEL_ID,
    LOCAL_QWEN_IMAGE_EDIT_MODEL_ID,
    LOCAL_WAN22_I2V_MODEL_ID,
    LOCAL_WAN22_T2V_MODEL_ID,
})

_SIZE_RE = re.compile(r"^(\d+)\s*[x*×]\s*(\d+)$", re.IGNORECASE)
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")
_DEFAULT_NEG_VIDEO = (
    "blurry, distorted, morphing, flickering, low quality, jittery camera, watermark, text"
)


def is_local_comfyui_model(model_id: Optional[str]) -> bool:
    return bool(model_id and model_id in LOCAL_COMFYUI_MODEL_IDS)


def validate_local_comfyui_request(gen: PlaygroundGeneration) -> None:
    """Fail fast on invalid mode or missing media for local ComfyUI models."""
    prompt = (gen.prompt or "").strip()
    if not prompt:
        raise IntentValidationError("Local ComfyUI generation requires a non-empty prompt")

    if gen.model_id == LOCAL_WAN22_I2V_MODEL_ID:
        if gen.mode != PlaygroundMode.I2V:
            raise IntentValidationError("Wan 2.2 I2V requires mode 'i2v'")
        if not gen.input_media:
            raise IntentValidationError("Wan 2.2 I2V requires a starting reference image")
    elif gen.model_id == LOCAL_WAN22_T2V_MODEL_ID:
        if gen.mode != PlaygroundMode.T2V:
            raise IntentValidationError("Wan 2.2 T2V requires mode 't2v'")
    elif gen.model_id == LOCAL_QWEN_IMAGE_EDIT_MODEL_ID:
        if gen.mode not in (PlaygroundMode.T2I, PlaygroundMode.I2I):
            raise IntentValidationError("Qwen-Image-Edit 2511 requires an image mode")
        if not gen.input_media:
            raise IntentValidationError("Qwen-Image-Edit 2511 requires at least 1 input reference image")
    elif gen.model_id == LOCAL_ZIMAGE_I2I_MODEL_ID:
        if gen.mode not in (PlaygroundMode.T2I, PlaygroundMode.I2I):
            raise IntentValidationError("Z-Image Turbo I2I requires an image mode")
        if not gen.input_media:
            raise IntentValidationError("Z-Image Turbo I2I requires an input image")
    elif gen.model_id == LOCAL_ZIMAGE_T2I_MODEL_ID:
        if gen.mode not in (PlaygroundMode.T2I, PlaygroundMode.I2I):
            raise IntentValidationError("Z-Image Turbo requires an image mode")
    else:
        raise IntentValidationError(f"Unsupported local ComfyUI model: {gen.model_id}")


def resolve_comfyui_base_url(
    *,
    runtime_environment: Any = None,
    env: Optional[Mapping[str, Any]] = None,
) -> str:
    """Resolve COMFYUI_BASE_URL from explicit snapshot, runtime environment, or process env."""
    if env is not None:
        raw = env.get("COMFYUI_BASE_URL")
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    if runtime_environment is not None and hasattr(runtime_environment, "get"):
        raw = runtime_environment.get("COMFYUI_BASE_URL")
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    raw_env = os.environ.get("COMFYUI_BASE_URL", "").strip()
    return raw_env or DEFAULT_COMFYUI_BASE_URL


def parse_image_size(raw: Any, default: Tuple[int, int] = (1024, 1024)) -> Tuple[int, int]:
    """Parse 'WxH' / 'W*H' / 'W×H' into ComfyUI-safe dimensions snapped to multiples of 16."""
    if isinstance(raw, str):
        match = _SIZE_RE.match(raw.strip())
        if match:
            return image_dimensions_for_comfy(int(match.group(1)), int(match.group(2)), max_edge=1536)
    return image_dimensions_for_comfy(default[0], default[1], max_edge=1536)


def _resolve_seed(raw: Any) -> int:
    if isinstance(raw, bool):
        return secrets.randbelow(2147483647)
    if isinstance(raw, (int, float)) and raw >= 0:
        return int(raw) % 2147483647
    if isinstance(raw, str) and raw.strip().isdigit():
        return int(raw.strip()) % 2147483647
    return secrets.randbelow(2147483647)


def _safe_stem(generation_id: str, attempt_id: str) -> str:
    raw = f"{generation_id}_{attempt_id}"
    cleaned = _SAFE_ID_RE.sub("_", raw).strip("_")
    return cleaned[:120] or f"local_{secrets.token_hex(6)}"


def _wait_for_comfy_artifact(
    provider: ComfyUIProvider,
    prompt_id: str,
    *,
    target_kind: str,
    max_wait: float,
    poll_interval_sec: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + max_wait
    artifacts: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        result = provider.poll_history(prompt_id)
        status = result.get("status")
        if status == "failed":
            raise ComfyUIProviderError(
                f"ComfyUI 执行失败：{result.get('error') or 'unknown error'}",
                code="execution_failed",
            )
        if status == "succeeded":
            artifacts = result.get("outputs") or []
            break
        time.sleep(poll_interval_sec)

    if not artifacts:
        raise ComfyUIProviderError(
            f"ComfyUI 在 {int(max_wait)} 秒内未返回输出产物（prompt_id={prompt_id}）。",
            code="timeout",
        )
    return next((a for a in artifacts if a.get("kind") == target_kind), artifacts[0])


def _t2i_dimensions_for_aspect(aspect_ratio: str, *, resolution: str = "480P") -> Tuple[int, int]:
    ratio = (aspect_ratio or "16:9").strip()
    tier = (resolution or "480P").strip().upper()
    max_edge = 1280 if tier in ("480P", "540P", "720P") else 1024
    ratio_map = {
        "16:9": (16, 9),
        "9:16": (9, 16),
        "4:3": (4, 3),
        "3:4": (3, 4),
        "4:5": (4, 5),
        "1:1": (1, 1),
    }
    rw, rh = ratio_map.get(ratio, (16, 9))
    if rw >= rh:
        return image_dimensions_for_comfy(max_edge, int(round(max_edge * rh / rw)), max_edge=max_edge)
    return image_dimensions_for_comfy(int(round(max_edge * rw / rh)), max_edge, max_edge=max_edge)


def execute_local_comfyui_attempt(
    *,
    gen: PlaygroundGeneration,
    attempt_id: str,
    data_dir: Path,
    base_url: str,
    timeout_sec: Optional[float] = None,
    poll_interval_sec: float = 2.0,
    provider_factory: Callable[..., ComfyUIProvider] = ComfyUIProvider,
) -> dict[str, str]:
    """Run one local ComfyUI image or video attempt and store output under ``data_dir/playground/``."""
    provider = provider_factory(base_url=base_url)
    health = provider.health_check()
    if not health.get("reachable"):
        detail = health.get("error") or f"Cannot reach ComfyUI at {provider.base_url}"
        raise ComfyUIProviderError(
            f"本地 ComfyUI 未启动或无法连接（{detail}）。请先启动 ComfyUI Desktop 后重试。",
            code="unreachable",
        )

    models = provider.list_available_models()
    preset_info = detect_local_comfyui_presets(models, filename_prefix_root="lumenx_playground")
    workflows = preset_info.get("workflows") or {}

    params = gen.parameters or {}
    seed = _resolve_seed(params.get("seed"))
    prompt_text = (gen.prompt or "").strip()
    is_t2v = gen.model_id == LOCAL_WAN22_T2V_MODEL_ID
    is_video = gen.model_id in (LOCAL_WAN22_I2V_MODEL_ID, LOCAL_WAN22_T2V_MODEL_ID)

    if is_video:
        workflow = workflows.get("i2v")
        if not workflow:
            raise ComfyUIProviderError(
                "未检测到完整的 Wan 2.2 I2V 模型组合（需要 high/low noise UNET、umt5_xxl、wan_2.1_vae）。",
                code="model_missing",
            )
        aspect_ratio = str(params.get("aspect_ratio") or params.get("ratio") or "16:9")
        resolution = str(params.get("resolution") or "480P").strip().upper()
        if is_t2v:
            # Two-stage local T2V: synthesize first frame via Z-Image Turbo, then animate via Wan 2.2.
            t2i_wf = workflows.get("scene_t2i")
            if not t2i_wf:
                raise ComfyUIProviderError(
                    "本地文生视频需要 Z-Image Turbo 生成首帧（未检测到 z_image_turbo_bf16 / qwen_3_4b / ae.safetensors）。",
                    code="model_missing",
                )
            frame_w, frame_h = _t2i_dimensions_for_aspect(aspect_ratio, resolution=resolution)
            t2i_pid = provider.submit_workflow(
                t2i_wf,
                variables={
                    "PROMPT": prompt_text,
                    "NEGATIVE_PROMPT": "",
                    "WIDTH": frame_w,
                    "HEIGHT": frame_h,
                    "SEED": seed,
                },
                client_id="lumenx-playground",
            )
            frame_art = _wait_for_comfy_artifact(
                provider,
                t2i_pid,
                target_kind="image",
                max_wait=timeout_sec if timeout_sec is not None else 300.0,
                poll_interval_sec=poll_interval_sec,
            )
            first_frame_dir = data_dir / "playground" / "images"
            first_frame_dir.mkdir(parents=True, exist_ok=True)
            frame_suffix = Path(str(frame_art.get("filename") or "")).suffix.lower() or ".png"
            first_frame_path = first_frame_dir / f"{_safe_stem(gen.id, attempt_id)}_keyframe{frame_suffix}"
            provider.download_output(frame_art, first_frame_path)
            uploaded_name = provider.upload_image(first_frame_path)
        else:
            if not gen.input_media:
                raise IntentValidationError("Wan 2.2 I2V requires a starting reference image")
            src_path = resolve_local_media_path(gen.input_media[0], output_root=str(data_dir))
            if not src_path or not os.path.isfile(src_path):
                raise ComfyUIProviderError("找不到起始参考图文件，请重新上传后再试。", code="missing_input")
            uploaded_name = provider.upload_image(Path(src_path))

        width, height = wan_dimensions_for_aspect(aspect_ratio, resolution=resolution)
        raw_duration = params.get("duration", 3)
        try:
            duration_sec = max(2, min(5, int(round(float(raw_duration)))))
        except (TypeError, ValueError):
            duration_sec = 3
        frame_count = wan_frame_count(duration_sec, fps=24)
        neg_prompt = (gen.negative_prompt or "").strip() or _DEFAULT_NEG_VIDEO
        variables: dict[str, Any] = {
            "PRODUCT_IMAGE": uploaded_name,
            "PROMPT": prompt_text,
            "NEGATIVE_PROMPT": neg_prompt,
            "WIDTH": width,
            "HEIGHT": height,
            "FRAME_COUNT": frame_count,
            "DURATION": duration_sec,
            "SEED": seed,
        }
        max_wait = timeout_sec if timeout_sec is not None else 900.0
        target_kind = "video"
        output_subdir = data_dir / "playground" / "videos"
        default_suffix = ".mp4"
    elif gen.model_id == LOCAL_QWEN_IMAGE_EDIT_MODEL_ID:
        import copy as _copy

        workflow = workflows.get("edit")
        if not workflow:
            raise ComfyUIProviderError(
                "未检测到完整的 Qwen-Image-Edit 2511 模型组合（需要 qwen_image_edit_2511、qwen_2.5_vl_7b、qwen_image_vae）。",
                code="model_missing",
            )
        if not gen.input_media:
            raise IntentValidationError("Qwen-Image-Edit 2511 requires at least 1 input reference image")
        width, height = parse_image_size(params.get("size"), default=(1024, 1280))
        uploaded_names: list[str] = []
        for media_ref in list(gen.input_media)[:3]:
            src_path = resolve_local_media_path(media_ref, output_root=str(data_dir))
            if not src_path or not os.path.isfile(src_path):
                raise ComfyUIProviderError("找不到输入参考图文件，请重新上传后再试。", code="missing_input")
            uploaded_names.append(provider.upload_image(Path(src_path)))

        # Attach optional image2 / image3 reference inputs dynamically for TextEncodeQwenImageEditPlus
        if len(uploaded_names) > 1:
            workflow = _copy.deepcopy(workflow)
            encoder_node = workflow.get("9")
            if isinstance(encoder_node, dict) and isinstance(encoder_node.get("inputs"), dict):
                for idx, up_name in enumerate(uploaded_names[1:], start=2):
                    load_id = f"load_ref_{idx}"
                    scale_id = f"scale_ref_{idx}"
                    workflow[load_id] = {"class_type": "LoadImage", "inputs": {"image": up_name}}
                    workflow[scale_id] = {
                        "class_type": "ImageScaleToTotalPixels",
                        "inputs": {
                            "image": [load_id, 0],
                            "upscale_method": "lanczos",
                            "megapixels": 1.0,
                            "resolution_steps": 16,
                        },
                    }
                    encoder_node["inputs"][f"image{idx}"] = [scale_id, 0]

        variables = {
            "PRODUCT_IMAGE": uploaded_names[0],
            "PROMPT": prompt_text,
            "NEGATIVE_PROMPT": "",
            "WIDTH": width,
            "HEIGHT": height,
            "SEED": seed,
        }
        max_wait = timeout_sec if timeout_sec is not None else 360.0
        target_kind = "image"
        output_subdir = data_dir / "playground" / "images"
        default_suffix = ".png"
    else:
        use_i2i = bool(gen.input_media)
        slot = "scene" if use_i2i else "scene_t2i"
        workflow = workflows.get(slot)
        if not workflow:
            raise ComfyUIProviderError(
                "未检测到完整的 Z-Image Turbo 模型组合（需要 z_image_turbo_bf16、qwen_3_4b、ae.safetensors）。",
                code="model_missing",
            )
        width, height = parse_image_size(params.get("size"), default=(1024, 1024))
        variables = {
            "PROMPT": prompt_text,
            "NEGATIVE_PROMPT": (gen.negative_prompt or "").strip(),
            "WIDTH": width,
            "HEIGHT": height,
            "SEED": seed,
        }
        if use_i2i:
            src_path = resolve_local_media_path(gen.input_media[0], output_root=str(data_dir))
            if not src_path or not os.path.isfile(src_path):
                raise ComfyUIProviderError("找不到输入参考图文件，请重新上传后再试。", code="missing_input")
            uploaded_name = provider.upload_image(Path(src_path))
            variables["PRODUCT_IMAGE"] = uploaded_name
            raw_strength = str(params.get("strength_preset") or "balanced").strip().lower()
            strength = raw_strength if raw_strength in I2I_STRENGTH_PRESETS else "balanced"
            workflow = apply_i2i_strength_override(workflow, strength)

        max_wait = timeout_sec if timeout_sec is not None else 300.0
        target_kind = "image"
        output_subdir = data_dir / "playground" / "images"
        default_suffix = ".png"

    prompt_id = provider.submit_workflow(
        workflow,
        variables=variables,
        client_id="lumenx-playground",
    )
    chosen = _wait_for_comfy_artifact(
        provider,
        prompt_id,
        target_kind=target_kind,
        max_wait=max_wait,
        poll_interval_sec=poll_interval_sec,
    )
    suffix = Path(str(chosen.get("filename") or "")).suffix.lower() or default_suffix
    output_subdir.mkdir(parents=True, exist_ok=True)
    dest_path = output_subdir / f"{_safe_stem(gen.id, attempt_id)}{suffix}"
    provider.download_output(chosen, dest_path)

    return {
        "media_path": dest_path.relative_to(data_dir).as_posix(),
        "media_type": str(chosen.get("kind") or target_kind),
    }
